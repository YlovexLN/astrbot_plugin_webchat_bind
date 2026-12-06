"""astrbot_plugin_webchat_bind — 独立的深色 Web 聊天界面，按账号绑定 QQ 号。

边界（不要破坏）：
- 不改 AstrBot 内核、不 monkey patch、不注册 dashboard web api / views
- 不自己写 platform adapter：只是往 event queue 塞一个构造好的事件
- on_reply 里不 await 慢操作：媒体解码、落库、推 SSE 都丢给独立 worker
- 端口监听失败只记日志，不向上抛，不能因此让 AstrBot 起不来
"""

from __future__ import annotations

import asyncio
import time
import traceback
from pathlib import Path
from typing import Any

from aiohttp import web

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.star import Context, Star

from .core import events as ev
from .core.auth import AuthManager
from .core.http_api import WebApi
from .core.sse import Broadcaster
from .core.store import Store

try:  # v4.30.0+
    from astrbot.api.util import get_astrbot_data_path
except ImportError:  # pragma: no cover - 老版本兜底
    from astrbot.core.utils.astrbot_path import get_astrbot_data_path  # type: ignore[no-redef]

PLUGIN_NAME = "astrbot_plugin_webchat_bind"
PLATFORM_NAME = ev.PLATFORM_NAME

QUEUE_MAX = 512
LOG_PREFIX = "[webchat_bind]"


class WebChatBind(Star):
    def __init__(self, context: Context, config: Any) -> None:
        super().__init__(context)
        self.config = config
        self.logger = logger
        self._plugin_dir = Path(__file__).resolve().parent
        self._data_dir = Path(get_astrbot_data_path()) / "plugin_data" / PLUGIN_NAME
        self.web_dir = self._plugin_dir / "web"

        self.store = Store(self._data_dir / "chat.db", self._data_dir / "media")
        self.auth = AuthManager(
            data_dir=self._data_dir,
            secret_path=self._data_dir / "cookie_secret.bin",
            accounts_file=self._data_dir / "accounts.json",
            logger=logger,
            session_days=int(self.cfg("session_days", 30) or 30),
            cookie_secure=bool(self.cfg("cookie_secure", False)),
            public_origin=str(self.cfg("public_origin", "") or ""),
            rate_limit=int(self.cfg("login_rate_limit", 5) or 5),
        )
        self.broadcaster = Broadcaster(logger)
        self.api = WebApi(self)

        self._inbound: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=QUEUE_MAX)
        self._workers: list[asyncio.Task] = []
        self._merger = ev.ReplyMerger(
            self._merge_sink,
            self._materialize,
            window=float(self.cfg("merge_window", ev.MERGE_WINDOW) or ev.MERGE_WINDOW),
        )
        self._merger.bind_reasoning_sink(self._reasoning_sink)
        self._merger.bind_delta_sink(self._delta_sink)
        self._running = False
        self.start_error: str | None = None
        # 分支提问的 seq -> (thread_id, conv)；回复落库时据此归到分支而不是主会话
        self.pending_thread_conv: dict[int, tuple[str, str]] = {}
        # msg_id -> 注入时刻：内核没给 duration 时用它兜底算「运行了 X 秒」
        self._turn_started: dict[str, float] = {}

    # ---------- 配置 ----------

    def cfg(self, key: str, default: Any = None) -> Any:
        try:
            value = self.config.get(key, default)
        except Exception:  # noqa: BLE001
            return default
        return default if value is None else value

    # ---------- 生命周期 ----------

    async def initialize(self) -> None:
        try:
            await self.store.init()
            self.auth.load()
            await asyncio.to_thread(self.auth.sync_accounts, str(self.cfg("accounts", "") or ""))
        except Exception as exc:  # noqa: BLE001
            self.start_error = f"初始化失败：{exc!r}"
            self.logger.error(f"{LOG_PREFIX} {self.start_error}")
            self.logger.error(traceback.format_exc())
            return

        host = str(self.cfg("listen_host", "0.0.0.0") or "0.0.0.0")
        port = int(self.cfg("listen_port", 6200) or 6200)
        try:
            await self.api.start(host, port)
        except OSError as exc:
            self.start_error = f"端口 {host}:{port} 监听失败：{exc}"
            self.logger.error(f"{LOG_PREFIX} {self.start_error}（AstrBot 其余功能不受影响）")
            return
        except Exception as exc:  # noqa: BLE001
            self.start_error = f"HTTP 服务启动失败：{exc!r}"
            self.logger.error(f"{LOG_PREFIX} {self.start_error}")
            self.logger.error(traceback.format_exc())
            return

        self._running = True
        for i in range(2):
            task = asyncio.create_task(self._worker(i), name=f"webchat_bind-worker-{i}")
            self._workers.append(task)

        if not str(self.cfg("public_origin", "") or "").strip():
            self.logger.warning(f"{LOG_PREFIX} public_origin 未配置，写接口退化为同源校验（需能拿到 Host 头）")
        self.logger.info(f"{LOG_PREFIX} Web 聊天界面已启动： http://{host}:{port}  （平台名 {PLATFORM_NAME}）")

    async def terminate(self) -> None:
        self._running = False
        self._merger.flush_all()
        for task in self._workers:
            task.cancel()
        for task in self._workers:
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._workers.clear()
        try:
            await self.api.stop()
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} 停止 HTTP 服务异常：{exc!r}")
        try:
            await self.store.close()
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} 关闭数据库异常：{exc!r}")
        self.logger.info(f"{LOG_PREFIX} 已停止，端口已释放")

    async def resolve_persona(self, conv: str, uid: str) -> dict[str, str | None]:
        """取这条会话生效的 persona。

        读内核的 PersonaManager：会话级配置里选了就用它，否则是系统默认。
        任何异常都吞掉——显示人格只是锦上添花，不能影响登录与聊天。
        """
        umo = f"{PLATFORM_NAME}:FriendMessage:{PLATFORM_NAME}!{uid}!{conv}" if conv else ""
        manager = getattr(self.context, "persona_manager", None)
        if manager is None or not umo:
            return {"persona_id": None, "persona_name": None}
        try:
            persona_id, persona, _ = await manager.resolve_selected_persona(
                umo=umo, platform_name=PLATFORM_NAME
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} 解析 persona 失败：{exc!r}")
            return {"persona_id": None, "persona_name": None}
        name = persona.get("name") if isinstance(persona, dict) else None
        return {"persona_id": persona_id, "persona_name": name}

    # ---------- 注入 pipeline ----------

    def inject_parts(self, user: dict[str, Any], conv: str, parts: list[dict[str, Any]], seq: int) -> None:
        """构造事件并塞进 event queue。由 HTTP 层在用户消息落库后调用。"""
        msg_id = ev.build_message_id()
        self._turn_started[msg_id] = time.monotonic()
        event = ev.build_event(
            plugin=self,
            uid=str(user["uid"]),
            nickname=str(user.get("name") or ""),
            conv=conv,
            parts=parts,
            msg_id=msg_id,
        )
        self.context.get_event_queue().put_nowait(event)
        self.logger.debug(f"{LOG_PREFIX} 注入 seq={seq} umo={event.unified_msg_origin}")

    # ---------- 回复 ----------

    async def on_reply(
        self,
        msg_id: str,
        session_id: str,
        conv: str,
        uid: str,
        chain: MessageChain,
        streaming: bool = False,
    ) -> None:
        """在 event.send / send_streaming 里被调用。这里只做最快的事：入队。"""
        try:
            self._inbound.put_nowait(
                {
                    "msg_id": msg_id,
                    "session_id": session_id,
                    "conv": conv,
                    "uid": uid or self._uid_from_conv(conv),
                    "chain": chain,
                    "streaming": streaming,
                }
            )
        except asyncio.QueueFull:
            self.logger.warning(f"{LOG_PREFIX} 回传队列已满，丢弃一条回复片段")

    async def on_reasoning(self, msg_id: str, session_id: str, conv: str, uid: str, text: str) -> None:
        """思考过程单独入队，不进正文。"""
        if not text:
            return
        try:
            self._inbound.put_nowait(
                {
                    "msg_id": msg_id,
                    "session_id": session_id,
                    "conv": conv,
                    "uid": uid or self._uid_from_conv(conv),
                    "chain": None,
                    "streaming": False,
                    "_reasoning": text,
                }
            )
        except asyncio.QueueFull:
            self.logger.warning(f"{LOG_PREFIX} 回传队列已满，思考过程被丢弃")

    async def on_stream_end(self, msg_id: str, session_id: str, conv: str, uid: str) -> None:
        """流式生成结束：把这条流交出去落库（只交一次）。"""
        try:
            self._inbound.put_nowait(
                {
                    "msg_id": msg_id,
                    "session_id": session_id,
                    "conv": conv,
                    "uid": uid or self._uid_from_conv(conv),
                    "chain": None,
                    "streaming": False,
                    "_flush": True,
                }
            )
        except asyncio.QueueFull:
            self.logger.warning(f"{LOG_PREFIX} 回传队列已满，流收尾被丢弃")

    async def _worker(self, index: int) -> None:
        while True:
            try:
                item = await self._inbound.get()
            except asyncio.CancelledError:
                return
            try:
                key = f"{item['conv']}|{item['uid']}|{item['msg_id']}"
                if item.get("_reasoning"):
                    self._merger.feed_reasoning(key, str(item["_reasoning"]))
                elif item.get("_flush"):
                    self._merger.flush(key)
                else:
                    await self._merger.feed(key, item["chain"], streaming=bool(item.get("streaming")))
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                self.logger.error(f"{LOG_PREFIX} worker 处理回复失败：{exc!r}")
            finally:
                self._inbound.task_done()

    async def _materialize(self, kind: str, comp: Any) -> dict[str, Any] | None:
        try:
            data, mime = await ev.decode_media_component(comp)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning(f"{LOG_PREFIX} 解码{kind}失败：{exc!r}")
            return None
        if not data:
            return None
        limit = max(1, int(self.cfg("max_upload_mb", 16) or 16)) * 1024 * 1024
        if len(data) > limit:
            self.logger.warning(f"{LOG_PREFIX} {kind} 超过 {limit} 字节，已丢弃")
            return None
        try:
            info = await self.store.save_media(data, mime)
        except OSError as exc:
            self.logger.error(f"{LOG_PREFIX} 保存{kind}失败：{exc!r}")
            return None
        return {"type": kind, "media_id": info["media_id"], "mime": info["mime"]}

    def _reasoning_sink(self, key: str, text: str) -> None:
        """思考过程：只记在内存，turn 结束时随正文一起落库（见 _persist_reply）。

        这里什么都不做是有意的——每段 reasoning 都写一次库会把 SQLite 打满，
        而前端在回复完成前不需要逐字展示思考。
        """
        return

    def _delta_sink(self, key: str, parts: list[dict[str, Any]], stats: list[dict], reasoning: str) -> None:
        """流式增量：推 SSE 给前端，不落库。

        前端按 conv 维护一条「正在生成」的临时消息，用同一个 key 反复覆盖。
        """
        bits = key.split("|")
        if len(bits) != 3:
            return
        conv, uid, msg_id = bits
        payload: dict[str, Any] = {
            "conv": conv,
            "uid": uid,
            "stream_id": msg_id,
            "parts": list(parts),
            "ts": int(time.time() * 1000),
        }
        if reasoning:
            payload["parts"] = [{"type": "reasoning", "text": reasoning}, *payload["parts"]]
        usage = self._stats_to_usage(stats)
        if usage:
            payload["parts"] = [*payload["parts"], usage]
        self.broadcaster.publish([payload], event="delta")

    def _stats_to_usage(self, stats: list[dict]) -> dict[str, Any] | None:
        """把内核的 agent_stats 变成前端要显示的 token 用量。"""
        for item in reversed(stats):
            usage = item.get("token_usage") or {}
            if not isinstance(usage, dict):
                continue
            inp = usage.get("input_other") or 0
            cached = usage.get("input_cached") or 0
            out = usage.get("output") or 0
            total = (inp or 0) + (cached or 0) + (out or 0)
            if total <= 0 and not item.get("duration"):
                continue
            return {
                "type": "usage",
                "model": self._current_model_name(),
                "input": int(inp or 0) + int(cached or 0),
                # 明细：缓存命中 / 未命中部分分开给前端显示
                "cached": int(cached or 0),
                "other": int(inp or 0),
                "output": int(out or 0),
                "total": total,
                "duration": round(float(item.get("duration") or 0), 2) or None,
                "first_token": round(float(item.get("time_to_first_token") or 0), 2) or None,
            }
        return None

    def _current_model_name(self) -> str:
        """尽量拿到当前模型名；拿不到就返回空串，前端不显示。"""
        try:
            provider = self.context.provider_manager.get_using_provider()
        except Exception:  # noqa: BLE001
            provider = None
        if provider is None:
            return ""
        for attr in ("model_name", "model"):
            value = getattr(provider, attr, None)
            if isinstance(value, str) and value:
                return value
        meta = getattr(provider, "meta", None)
        name = getattr(meta, "model", None) or getattr(meta, "id", None)
        return str(name) if name else ""

    def _merge_sink(self, key: str, parts: list[dict[str, Any]]) -> None:
        bits = key.split("|")
        if len(bits) != 3:
            self.logger.error(f"{LOG_PREFIX} 回复 key 不合法：{key!r}")
            return
        conv, uid, msg_id = bits
        # 把这一轮攒下的思考过程放在正文前面作为一个分段
        reasoning = self._merger.take_reasoning(key)
        parts_extra: list[dict[str, Any]] = []
        stats = self._merger.take_stats(key)
        usage = self._stats_to_usage(stats)
        # 内核没回 agent_stats 时，用「注入 → 落库」的墙钟时间兜底，
        # 保证前端「运行了 X 秒」总有数可显示。
        started = self._turn_started.pop(msg_id, None)
        if started is not None:
            elapsed = round(time.monotonic() - started, 2)
            if usage and not usage.get("duration"):
                usage["duration"] = elapsed
            elif not usage and elapsed > 0:
                usage = {"type": "usage", "duration": elapsed}
        if usage:
            parts_extra.append(usage)
        if reasoning:
            parts = [{"type": "reasoning", "text": reasoning}, *parts, *parts_extra]
        else:
            parts = [*parts, *parts_extra]
        try:
            asyncio.create_task(self._persist_reply(conv, uid, msg_id, parts))
        except RuntimeError:
            pass  # 事件循环已关闭（卸载中）

    def _take_thread_for(self, conv: str) -> str | None:
        """取走这条会话上最早挂起的分支提问（一问一答，先进先出）。"""
        for seq, (thread_id, c) in list(self.pending_thread_conv.items()):
            if c == conv:
                self.pending_thread_conv.pop(seq, None)
                return thread_id
        return None

    @staticmethod
    def _uid_from_conv(conv: str) -> str:
        """只有 webchat_bind!<uid>!<conv> 这种老格式才能反解出 uid。"""
        bits = conv.split("!")
        return bits[1] if len(bits) >= 3 and bits[0] == PLATFORM_NAME else ""

    async def _persist_reply(self, conv: str, uid: str, msg_id: str, parts: list[dict[str, Any]]) -> None:
        try:
            if not uid:
                self.logger.error(f"{LOG_PREFIX} 回复缺少 uid，会话 {conv} 无法落库")
                return
            # 这一轮是分支里问的？是就落到分支表，不进主会话
            thread_id = self._take_thread_for(conv)
            if thread_id:
                await self.store.append_thread(thread_id, "bot", parts)
                return
            message = await self.store.append(uid, conv, "bot", parts, msg_id or None)
            self.broadcaster.publish([message])
            if msg_id:
                # 告诉前端：这条流式消息已经落库成正式消息，可以撤掉临时气泡了
                self.broadcaster.publish_stream_end(conv, msg_id)
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"{LOG_PREFIX} 回复落库失败：{exc!r}")

    # ---------- 一个空的命令，确保这个 Star 被正常注册 ----------

    @filter.command("webchat")
    async def webchat_command(self, event: AstrMessageEvent):
        """查看 Web 私聊前端的状态。"""
        if not self._running:
            yield event.plain_result(f"Web 私聊前端未运行\n{self.start_error or ''}".strip())
            return
        host = str(self.cfg("listen_host", "0.0.0.0") or "0.0.0.0")
        port = int(self.cfg("listen_port", 6200) or 6200)
        yield event.plain_result(
            f"Web 私聊前端运行中：http://{host}:{port}\n"
            f"在线标签页：{self.broadcaster.subscriber_count()}"
        )