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
from astrbot.api.event import AstrMessageEvent, MessageChain, MessageEventResult, filter
from astrbot.api.star import Context, Star

from .core import events as ev
from .core import qq_sync as qqs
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
# 内核 /new 之后，Web 端为这次切换新建会话的默认标题
NEW_CONV_TITLE = "新对话"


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
        # QQ 私聊同步：uid -> link（conv/platform_id/session_id/umo/bot_id）
        self._qq_links: dict[str, dict[str, Any]] = {}
        # umo -> 最近一次见到的内核 conversation_id；变了说明执行过 /new 之类
        self._conv_cid: dict[str, str] = {}
        # msg_id 已经处理过 cid 切换，避免流式多段重复处理
        self._cid_checked: set[str] = set()
        self._sync_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._sync_tasks: list[asyncio.Task] = []
        self._sync_persist_tasks: set[asyncio.Task] = set()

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
            self._qq_links = await self.store.list_qq_links()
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
        sync_task = asyncio.create_task(self._sync_worker(), name="webchat_bind-sync")
        self._sync_tasks.append(sync_task)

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
        for task in self._sync_tasks:
            task.cancel()
        for task in self._sync_tasks:
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._sync_tasks.clear()
        for task in list(self._sync_persist_tasks):
            task.cancel()
        self._sync_persist_tasks.clear()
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
        umo = self.effective_umo(uid, conv) if conv else ""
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
        uid = str(user["uid"])
        # 「QQ 私聊」会话：用真实 QQ 的 umo 与平台 id 注入，模型才能看到 QQ 前文。
        # name 仍是 webchat（见 ev.qq_meta），结构化输出不受影响；回复仍走 WebChatEvent。
        link = self._qq_links.get(uid)
        extra_kwargs: dict[str, Any] = {}
        if (
            link
            and link.get("conv") == conv
            and link.get("platform_id")
            and link.get("session_id")
        ):
            extra_kwargs = {
                "platform_meta": ev.qq_meta(str(link["platform_id"])),
                "session_id": str(link["session_id"]),
                "self_id": str(link.get("bot_id") or ""),
            }
        event = ev.build_event(
            plugin=self,
            uid=uid,
            nickname=str(user.get("name") or ""),
            conv=conv,
            parts=parts,
            msg_id=msg_id,
            **extra_kwargs,
        )
        # 记下注入前该 umo 的 cid 作为基线：回复阶段再比对，就能知道内核有没有换会话
        umo = event.unified_msg_origin
        if umo not in self._conv_cid:
            cid = self._curr_cid(umo)
            if cid:
                self._conv_cid[umo] = cid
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
        usage = self._stats_to_usage(stats, self.effective_umo(uid, conv))
        if usage:
            payload["parts"] = [*payload["parts"], usage]
        self.broadcaster.publish([payload], event="delta")

    def _stats_to_usage(self, stats: list[dict], umo: str = "") -> dict[str, Any] | None:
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
                "model": self._current_model_name(umo),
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

    def web_umo(self, uid: str, conv: str) -> str:
        """纯 Web 会话的 umo。"""
        return f"{PLATFORM_NAME}:FriendMessage:{PLATFORM_NAME}!{uid}!{conv}"

    def effective_umo(self, uid: str, conv: str) -> str:
        """该会话真正使用的 umo：QQ 私聊会话用真实 QQ 的，其余用 Web 的。"""
        return qqs.pick_umo(self._qq_links.get(str(uid)), self.web_umo(uid, conv), conv)

    def is_qq_conv(self, uid: str, conv: str) -> bool:
        link = self._qq_links.get(str(uid))
        return bool(link and link.get("conv") == conv)

    def qq_conv_set(self, uid: str) -> set[str]:
        link = self._qq_links.get(str(uid))
        return {str(link["conv"])} if link and link.get("conv") else set()

    # ---------- 内核会话切换（/new 等）同步 ----------

    def _curr_cid(self, umo: str) -> str:
        """同步读内核该 umo 的 conversation_id；拿不到返回空串。

        接口可能不存在、也可能签名不同，全部 getattr 兜底：
        失败只意味着「不切换会话」，绝不能影响消息收发。
        """
        manager = getattr(self.context, "conversation_manager", None)
        getter = getattr(manager, "get_curr_conversation_id", None) if manager else None
        if not callable(getter):
            return ""
        try:
            try:
                value = getter(umo)
            except TypeError:
                value = getter(umo=umo)
        except Exception:  # noqa: BLE001
            return ""
        if asyncio.iscoroutine(value):
            value.close()
            return ""
        return str(value or "")

    async def _curr_cid_async(self, umo: str) -> str:
        manager = getattr(self.context, "conversation_manager", None)
        getter = getattr(manager, "get_curr_conversation_id", None) if manager else None
        if not callable(getter):
            return ""
        try:
            try:
                value = getter(umo)
            except TypeError:
                value = getter(umo=umo)
            if asyncio.iscoroutine(value):
                value = await value
        except Exception:  # noqa: BLE001
            return ""
        return str(value or "")

    async def maybe_switch_conv(
        self, uid: str, conv: str, msg_id: str, umo: str, message: Any
    ) -> None:
        """内核 cid 变了（典型是 /new）就给 Web 端换一条会话。

        判定只用 cid 是否真的变化，不看回复文本、不看时间差。
        """
        if not msg_id or msg_id in self._cid_checked:
            return
        self._cid_checked.add(msg_id)
        if len(self._cid_checked) > 4096:  # 防止无限增长
            self._cid_checked.clear()
            self._cid_checked.add(msg_id)
        cid = await self._curr_cid_async(umo)
        if not cid:
            return
        prev = self._conv_cid.get(umo)
        self._conv_cid[umo] = cid
        if not prev or prev == cid:
            return
        try:
            await self._spawn_new_conv(uid, conv, msg_id, message)
        except Exception as exc:  # noqa: BLE001 - 换会话失败不影响这条回复
            self.logger.warning(f"{LOG_PREFIX} 切换 Web 会话失败：{exc!r}")

    async def _spawn_new_conv(self, uid: str, old_conv: str, msg_id: str, message: Any) -> None:
        """为 uid 建一条新的 Web 会话，并把这次的回执也放进去。"""
        new_conv = f"c{int(time.time() * 1000):x}"
        parts: list[dict[str, Any]] = []
        try:
            parts = await ev.parts_from_components(
                list(getattr(message, "chain", None) or []) if message is not None else [],
                self._materialize,
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} 回执转 parts 失败：{exc!r}")
        if not parts:
            # 指令没有可展示的回执时也要留一条，否则新会话没有消息，
            # _conversations_sync 按 messages 聚合，侧栏里根本看不到它
            parts = [{"type": "text", "text": NEW_CONV_TITLE}]
        msg = await self.store.append(uid, new_conv, "bot", parts, msg_id or None)
        self.broadcaster.publish([msg])
        await self.store.ensure_title(uid, new_conv, NEW_CONV_TITLE)
        self.logger.info(f"{LOG_PREFIX} 内核会话已切换，Web 新会话 {new_conv}（原 {old_conv}）")
        self.broadcaster.publish_global(
            "conv_switch",
            {"uid": str(uid), "conv": new_conv, "old_conv": old_conv},
        )

    def _current_model_name(self, umo: str = "") -> str:
        """尽量拿到当前会话配置里的模型名；拿不到就返回空串，前端不显示。"""
        manager = getattr(self.context, "provider_manager", None)
        provider = None
        try:
            if manager is not None:
                if umo:
                    try:
                        provider = manager.get_using_provider(umo=umo)
                    except TypeError:  # 老版本没有 umo 参数
                        provider = manager.get_using_provider()
                else:
                    provider = manager.get_using_provider()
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
        usage = self._stats_to_usage(stats, self.effective_umo(uid, conv))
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

    # ---------- QQ 私聊同步 ----------

    def _sync_enabled(self) -> bool:
        return bool(self.cfg("qq_sync", False))

    def _enqueue_sync(self, item: dict[str, Any]) -> None:
        try:
            self._sync_queue.put_nowait(item)
        except asyncio.QueueFull:
            self.logger.warning(f"{LOG_PREFIX} QQ 同步队列已满，丢弃一条消息")

    async def _persist_link(self, link: dict[str, Any]) -> None:
        try:
            await self.store.upsert_qq_link(
                uid=str(link.get("uid") or ""),
                conv=str(link.get("conv") or ""),
                platform_id=str(link.get("platform_id") or ""),
                session_id=str(link.get("session_id") or ""),
                umo=str(link.get("umo") or ""),
                bot_id=str(link.get("bot_id") or ""),
                sender_name=str(link.get("sender_name") or ""),
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} 保存 QQ 会话映射失败：{exc!r}")

    def _spawn_link_persist(self, link: dict[str, Any]) -> None:
        task = asyncio.create_task(self._persist_link(link))
        self._sync_persist_tasks.add(task)
        task.add_done_callback(self._sync_persist_tasks.discard)

    @filter.event_message_type(filter.EventMessageType.PRIVATE_MESSAGE)
    async def on_qq_private_message(self, event: AstrMessageEvent) -> None:
        """旁听 QQ 私聊入站消息：做出口安全检查，并按需镜像到 Web。

        只做轻量判断 + 一次片段查询 + 入队；落库与媒体解码交给 _sync_worker。
        """
        try:
            bound = self.auth.bound_uids()
            if not qqs.is_bound_private(event, bound):
                return
            uid = str(event.get_sender_id() or "").strip()
            if not uid:
                return
            conv = qqs.conv_id(uid)

            # 出口安全检查：共享会话里有 Web 内容时，记录片段并关闭 QQ 流式，
            # 否则逐字发到 QQ 后无法再拦截。
            existing = self._qq_links.get(uid)
            if existing and existing.get("conv") == conv:
                try:
                    snips = await self.store.recent_web(conv, limit=20, max_chars=6000)
                except Exception as exc:  # noqa: BLE001
                    snips = []
                    self.logger.debug(f"{LOG_PREFIX} 读取 Web 片段失败：{exc!r}")
                if snips:
                    event.set_extra("_wcb_web_snips", snips)
                    event.set_extra("enable_streaming", False)

                # 共享会话里给模型一个 QQ 来源标记；message_obj 不改，镜像/气泡保持原话
                text = str(getattr(event, "message_str", "") or "")
                if not text.lstrip().startswith("/"):
                    event.message_str = qqs.mark_qq(text)

            # 同步开关只控制「是否镜像新消息」；出口安全检查始终按已有共享会话执行。
            if not self._sync_enabled():
                return

            link = qqs.link_from_event(event, conv)
            if link.get("platform_id") and link.get("session_id") and link.get("umo"):
                if self._qq_links.get(uid) != link:
                    self._qq_links[uid] = link
                    self._spawn_link_persist(link)
                    self.logger.info(
                        f"{LOG_PREFIX} 已建立 QQ 私聊同步：{uid} -> {link['umo']}"
                    )
            message_obj = getattr(event, "message_obj", None)
            components = list(getattr(message_obj, "message", None) or [])
            self._enqueue_sync(
                {
                    "uid": uid,
                    "conv": conv,
                    "role": "user",
                    "components": components,
                    "msg_id": str(getattr(message_obj, "message_id", "") or "") or None,
                }
            )
        except Exception as exc:  # noqa: BLE001 - 旁听失败绝不能影响 QQ 主流程
            self.logger.debug(f"{LOG_PREFIX} 旁听 QQ 入站消息失败：{exc!r}")

    @filter.on_llm_request()
    async def on_qq_llm_request(self, event: AstrMessageEvent, req: Any) -> None:
        """QQ 侧的 LLM 请求：加一条只读安全规则，Web 内容不得出现在回复里。"""
        try:
            if not event.get_extra("_wcb_web_snips"):
                return
            if event.get_extra("_wcb_guard_prompted"):
                return
            event.set_extra("_wcb_guard_prompted", True)
            current = str(getattr(req, "system_prompt", "") or "")
            setattr(req, "system_prompt", current + "\n\n" + qqs.GUARD_PROMPT)
        except Exception as exc:  # noqa: BLE001 - 提示词失败不能让 QQ 主流程坏掉
            self.logger.debug(f"{LOG_PREFIX} 注入 QQ 安全规则失败：{exc!r}")

    @staticmethod
    def _result_text(result: Any) -> str:
        """把待发送消息链里的可读文本拼起来（含思考/工具数据，宁可多查）。"""
        chunks: list[str] = []
        for comp in getattr(result, "chain", None) or []:
            text = getattr(comp, "text", None)
            if isinstance(text, str) and text.strip():
                chunks.append(text)
            data = getattr(comp, "data", None)
            if isinstance(data, dict):
                for key in ("content", "text", "result", "args"):
                    value = data.get(key)
                    if isinstance(value, str) and value.strip():
                        chunks.append(value)
        return "\n".join(chunks)

    @filter.on_decorating_result()
    async def on_qq_decorating_result(self, event: AstrMessageEvent) -> None:
        """发送前检查：QQ 回复若含 Web 原文片段，整条替换成安全提示。"""
        try:
            snips = event.get_extra("_wcb_web_snips")
            if not snips:
                return
            result = event.get_result()
            if result is None:
                return
            text = self._result_text(result)
            if not text or not qqs.leaks(snips, text):
                return
            event.set_result(MessageEventResult().message(qqs.SAFE_TEXT))
            self.logger.warning(f"{LOG_PREFIX} QQ 回复命中 Web 内容，已拦截（{len(text)} 字）")
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} QQ 出口检查失败：{exc!r}")

    @filter.after_message_sent()
    async def on_qq_after_message_sent(self, event: AstrMessageEvent) -> None:
        """旁听 QQ 侧已发出的 bot 回复，镜像到同一个 Web 会话。

        放在发送后而不是发送前：流式输出时发送前钩子可能拿不到正文，
        而 after_message_sent 在流式/非流式都会触发；正文为空时用 on_llm_response 的文本兜底。
        """
        try:
            if not qqs.should_mirror(event, self.auth.bound_uids(), self._sync_enabled()):
                return
            if event.get_extra("_wcb_mirrored"):
                return
            uid = str(event.get_sender_id() or "").strip()
            if not uid:
                return
            result = event.get_result()
            components = list(getattr(result, "chain", None) or []) if result is not None else []
            fallback = str(event.get_extra("_wcb_llm_text") or "").strip()
            if not components and not fallback:
                return
            event.set_extra("_wcb_mirrored", True)
            message_obj = getattr(event, "message_obj", None)
            self._enqueue_sync(
                {
                    "uid": uid,
                    "conv": qqs.conv_id(uid),
                    "role": "bot",
                    "components": components,
                    "text_fallback": fallback[:8000],
                    "msg_id": str(getattr(message_obj, "message_id", "") or "") or None,
                }
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} 旁听 QQ 回复失败：{exc!r}")
        # 用户在 QQ 侧执行 /new：共享同一个 umo，Web 端也要跟着换会话
        try:
            umo = event.unified_msg_origin
            if umo and self._qq_links.get(str(event.get_sender_id() or "")):
                await self.maybe_switch_conv(
                    str(event.get_sender_id() or ""),
                    qqs.conv_id(str(event.get_sender_id() or "")),
                    str(getattr(getattr(event, "message_obj", None), "message_id", "") or ""),
                    umo,
                    event.get_result(),
                )
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} QQ 侧会话切换同步失败：{exc!r}")

    @filter.on_llm_response()
    async def on_qq_llm_response(self, event: AstrMessageEvent, response: Any) -> None:
        """流式回复时 after_message_sent 可能拿不到正文，这里先记一份文本兜底。"""
        try:
            if not qqs.should_mirror(event, self.auth.bound_uids(), self._sync_enabled()):
                return
            text = str(
                getattr(response, "completion_text", "")
                or getattr(response, "text", "")
                or ""
            ).strip()
            if text:
                event.set_extra("_wcb_llm_text", text[:8000])
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"{LOG_PREFIX} 记录 QQ 回复文本失败：{exc!r}")

    async def _sync_worker(self) -> None:
        """把旁听到的 QQ 消息落库并推 SSE；失败只记日志，不影响收发。"""
        while True:
            try:
                item = await self._sync_queue.get()
            except asyncio.CancelledError:
                return
            try:
                parts = await ev.parts_from_components(
                    list(item.get("components") or []), self._materialize
                )
                if not parts and item.get("text_fallback"):
                    parts = [{"type": "text", "text": str(item["text_fallback"])}]
                if not parts:
                    continue
                message = await self.store.append(
                    str(item["uid"]),
                    str(item["conv"]),
                    str(item["role"]),
                    parts,
                    item.get("msg_id"),
                    source="qq",
                )
                await self.store.ensure_title(str(item["uid"]), str(item["conv"]), qqs.LINK_TITLE)
                self.broadcaster.publish([message])
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                self.logger.error(f"{LOG_PREFIX} QQ 同步落库失败：{exc!r}")
            finally:
                self._sync_queue.task_done()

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