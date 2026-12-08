"""事件构造与回复回传。

5.1 注入：照提示词里 v4.30.2 实测通过的方式构造 AstrBotMessage + AstrMessageEvent，
     然后 put_nowait 进 event queue。
5.2 回传：覆写 send，交给 plugin.on_reply，并 **一定** await super().send()。

分条策略见 ReplyMerger（验收第 4 条：同一 turn 间隔 < 1200ms 的文本合并）。
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import re
import time
import uuid
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain
from astrbot.api.message_components import Image, Plain, Record
from astrbot.api.platform import (
    AstrBotMessage,
    MessageMember,
    MessageType,
    PlatformMetadata,
)

PLATFORM_NAME = "webchat_bind"

# 必须大于 AstrBot 分段回复（segmented_reply.interval）的间隔上限，
# 否则每一段都会被判成新消息，一条回复裂成十几个气泡。
MERGE_WINDOW = 3.2  # 秒

META = PlatformMetadata(
    name=PLATFORM_NAME,
    description="Web 前端（绑定 QQ）",
    id=PLATFORM_NAME,
    support_proactive_message=False,
    support_streaming_message=True,
)

# 事件专用的平台元数据：name 用 "webchat" 是为了让内核走它自己的 webchat 分支
# （只有这条分支才下发 tool_call / agent_stats / reasoning）。
# id 保持 webchat_bind —— AstrMessageEvent 用 id 构造 umo，改了历史上下文就断了。
EVENT_META = PlatformMetadata(
    name="webchat",
    description=META.description,
    id=PLATFORM_NAME,
    support_proactive_message=False,
    support_streaming_message=True,
)

_DATA_URL_RE = re.compile(r"^data:(?P<mime>[\w.+-]+/[\w.+-]+)?;base64,(?P<body>.*)$", re.DOTALL)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def build_message_id() -> str:
    return uuid.uuid4().hex


def qq_meta(platform_id: str) -> PlatformMetadata:
    """与真实 QQ 事件同 umo，但 name 保持 webchat 以拿到结构化输出。

    id 决定事件的 unified_msg_origin；name 决定内核是否下发
    tool_call / agent_stats / reasoning，所以两者必须分开设置。
    """
    return PlatformMetadata(
        name="webchat",
        description=META.description,
        id=platform_id or PLATFORM_NAME,
        support_proactive_message=False,
        support_streaming_message=True,
    )


def build_event(
    plugin,
    uid: str,
    nickname: str,
    conv: str,
    parts: list[dict[str, Any]],
    msg_id: str,
    *,
    platform_meta: PlatformMetadata | None = None,
    session_id: str | None = None,
    self_id: str = "",
) -> "WebChatEvent":
    """把 web 端的 parts 变成一条 AstrBot 事件。媒体 part 需已带本地绝对路径 path。"""
    text = "".join(str(p.get("text") or "") for p in parts if p.get("type") == "text").strip()
    has_media = any(p.get("type") in ("image", "record") for p in parts)
    if not text and has_media:
        # 纯图片/语音时也给 pipeline 一点可读文本，免得 message_str 为空被跳过
        text = "[图片]"

    abm = AstrBotMessage()
    abm.self_id = self_id or PLATFORM_NAME
    abm.sender = MessageMember(uid, nickname)  # uid 就是 QQ 号字符串
    abm.type = MessageType.FRIEND_MESSAGE
    abm.session_id = session_id or f"{PLATFORM_NAME}!{uid}!{conv}"
    abm.message_id = msg_id
    abm.message_str = text
    abm.timestamp = int(time.time())
    abm.group = None
    abm.raw_message = None

    components: list[Any] = []
    if text:
        components.append(Plain(text))
    for part in parts:
        kind = part.get("type")
        if kind not in ("image", "record"):
            continue
        path = str(part.get("path") or "")
        if not path:
            continue
        if kind == "image":
            components.append(Image.fromFileSystem(path))
        else:
            components.append(_make_record(path))
    abm.message = components

    event = WebChatEvent(
        message_str=text,
        message_obj=abm,
        platform_meta=platform_meta or EVENT_META,
        session_id=abm.session_id,
        plugin=plugin,
        msg_id=msg_id,
        conv=conv,
        uid=uid,
    )
    # 所有 Web 注入事件都打标记：QQ 旁听钩子据此跳过，避免回环
    event.set_extra("_wcb_web", True)
    # 不要在这里预置 is_wake / is_at_or_wake_command：
    # 内核 WakingCheckStage 用 `for wake_prefix in [] if is_wake else wake_prefixes`
    # 决定是否剥离唤醒前缀，预置 True 会让整个剥离循环被跳过，"/new" 永远匹配不到指令。
    # 交给内核正常唤醒判定：私聊分支会把两者置 True，并顺手剥掉 "/"。
    return event


def _make_record(path: str) -> Record:
    try:
        comp = Record(file=path, url=path)
    except TypeError:
        comp = Record(path)
    for attr in ("file", "path"):
        if hasattr(comp, attr):
            try:
                setattr(comp, attr, path)
            except (AttributeError, TypeError):
                pass
    return comp


class WebChatEvent(AstrMessageEvent):
    def __init__(self, *args, plugin, msg_id: str, conv: str, uid: str = "", **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._plugin = plugin
        self._msg_id = msg_id
        self._web_conv = conv
        self._web_uid = uid

    async def send(self, message: MessageChain) -> None:
        # 内核把整轮思考写进 extra；这里摘出来交给插件，摘完清空避免重复
        await self._take_reasoning()
        try:
            if message is not None:
                await self._plugin.on_reply(self._msg_id, self.session_id, self._web_conv, self._web_uid, message)
        except Exception as exc:  # noqa: BLE001 - 抓回复失败绝不能中断内核自己的发送
            logger.debug(f"[webchat_bind] on_reply 出错：{exc!r}")
        # /new 之类只改内核的 conversation_id；这里比对 cid，变了就让 Web 端换会话。
        # 放在发送后、且用 msg_id 去重：指令回执也走 send，只处理一次。
        try:
            await self._plugin.maybe_switch_conv(
                self._web_uid,
                self._web_conv,
                self._msg_id,
                self.unified_msg_origin,
                message,
            )
        except Exception as exc:  # noqa: BLE001 - 切换失败绝不能影响内核发送
            logger.debug(f"[webchat_bind] 会话切换检查出错：{exc!r}")
        await super().send(message)

    async def _take_reasoning(self) -> None:
        """从 event extra 里取思考过程。

        内核在 astr_agent_runtime/hooks.py 无条件写 _llm_reasoning_content；
        全局开关打开时 stage.py 还会额外写 _webchat_pending_reasoning。
        取完立刻置 None，同一条消息不会重复计入。
        """
        reasoning = ""
        for extra_key in ("_webchat_pending_reasoning", "_llm_reasoning_content"):
            try:
                value = self.get_extra(extra_key)
            except Exception:  # noqa: BLE001
                continue
            if value:
                try:
                    self.set_extra(extra_key, None)
                except Exception:  # noqa: BLE001
                    pass
                if not reasoning:
                    reasoning = str(value)
        if not reasoning:
            return
        try:
            await self._plugin.on_reasoning(
                self._msg_id, self.session_id, self._web_conv, self._web_uid, reasoning
            )
        except Exception as exc:  # noqa: BLE001 - 思考失败绝不能影响正文
            logger.debug(f"[webchat_bind] on_reasoning 出错：{exc!r}")

    async def send_streaming(self, generator, use_fallback: bool = False) -> None:
        """流式输出：把生成器里的每一段增量交给插件，同时保持内核默认行为。

        平台名已经由 EVENT_META 固定为 "webchat"（id 仍是 webchat_bind），
        所以这里不需要再临时伪装——伪装只覆盖 send，盖不住生成阶段。
        """
        try:
            async for chain in generator:
                try:
                    await self._plugin.on_reply(
                        self._msg_id, self.session_id, self._web_conv, self._web_uid, chain, streaming=True
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.debug(f"[webchat_bind] 流式片段处理出错：{exc!r}")
                await self._deliver(chain)
        finally:
            # 流结束：把攒下的内容作为一条正式消息交出去
            try:
                await self._plugin.on_stream_end(
                    self._msg_id, self.session_id, self._web_conv, self._web_uid
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug(f"[webchat_bind] 流收尾失败：{exc!r}")
        parent = getattr(super(), "send_streaming", None)
        if parent is None:
            return
        try:
            await parent(generator, use_fallback)
        except Exception as exc:  # noqa: BLE001
            # 基类实现变化不该影响插件；流式内容已经在上面送达前端了
            logger.debug(f"[webchat_bind] 基类 send_streaming 异常：{exc!r}")

    async def _deliver(self, chain: MessageChain) -> None:
        """流式增量直接交给平台发送逻辑。"""
        await AstrMessageEvent.send(self, chain)


async def parts_from_components(components: list[Any], materialize) -> list[dict[str, Any]]:
    """把 QQ 消息组件转成插件库里的 parts（文本为主，媒体尽力而为）。

    materialize: async (kind, comp) -> part | None，由插件提供（存媒体/限流）。
    """
    parts: list[dict[str, Any]] = []
    for comp in components or []:
        if isinstance(comp, Plain):
            text = clean_text(getattr(comp, "text", "") or "")
            if text:
                parts.append({"type": "text", "text": text})
            continue
        if isinstance(comp, (Image, Record)):
            kind = "image" if isinstance(comp, Image) else "record"
            part = None
            try:
                part = await materialize(kind, comp)
            except Exception as exc:  # noqa: BLE001 - 单张媒体失败不能影响整条消息
                logger.debug(f"[webchat_bind] 镜像媒体失败：{exc!r}")
            parts.append(part or {"type": "text", "text": "[图片]" if kind == "image" else "[语音]"})
    return parts


def clean_text(text: str) -> str:
    return _ANSI_RE.sub("", text or "").strip()


class ReplyMerger:
    """把一个 turn 里的碎片回复合并成尽量少的消息。

    用法：每次 MessageChain 到达时调用 `feed(key, chain)`；它会在窗口结束后
    调用 `on_message(key, parts)`。窗口规则（验收第 4 条）：

    - 间隔 **< 1200ms** 的文本合并进上一条；恰好 1200ms 视为新一段
    - 图片/语音紧跟着上一段文字（间隔 < 窗口）时并进同一条
    - 已经出现媒体之后又来文字，先交出上一条
    - `flush(key)` 立刻交出；`flush_all()` 用于插件卸载
    """

    def __init__(self, on_message, materialize, window: float | None = None) -> None:
        self._on_message = on_message  # (key, parts) -> None，不 await
        self._materialize = materialize  # async (kind, comp) -> part | None
        # 合并窗口可配置：必须大于分段回复的间隔上限，否则一条回复会裂成多条
        self.window = max(0.3, float(window or MERGE_WINDOW))
        self._pending: dict[str, dict[str, Any]] = {}
        self._reasoning: dict[str, list[str]] = {}
        self._last_stats: dict[str, list[dict[str, Any]]] = {}
        self._timers: dict[str, asyncio.Task] = {}
        self._lock = asyncio.Lock()
        self._on_reasoning = None  # (key, text) -> None
        self._on_delta = None  # (key, parts, stats, reasoning) -> None

    def bind_reasoning_sink(self, handler) -> None:
        self._on_reasoning = handler

    def bind_delta_sink(self, handler) -> None:
        self._on_delta = handler

    def _flush_reasoning(self, key: str) -> None:
        self._reasoning.pop(key, None)

    def take_stats(self, key: str) -> list[dict[str, Any]]:
        """取走这一轮的 token 统计。_flush 会先把它暂存在 _last_stats，供 sink 读取。"""
        stats = self._last_stats.pop(key, None)
        if stats:
            return stats
        pending = self._pending.get(key) or {}
        return list(pending.get("stats") or [])

    def take_reasoning(self, key: str) -> str:
        """取走这一轮攒下的思考过程（拼成一段），没有就返回空串。"""
        chunks = self._reasoning.pop(key, None)
        if not chunks:
            return ""
        return "\n".join(c for c in chunks if c).strip()

    async def feed(self, key: str, chain: MessageChain, streaming: bool = False) -> None:
        chain_type = getattr(chain, "type", None) or "normal"

        # 工具调用与 token 统计：流式、非流式共用同一套处理。
        # 非流式（segmented_reply 打开时就走这条）以前把它们整个跳过了，所以工具全丢。
        if chain_type in ("tool_call", "tool_call_result", "agent_stats"):
            async with self._lock:
                self._absorb_meta(key, chain_type, getattr(chain, "chain", None) or [], streaming=streaming)
            return

        # 流式：每段增量实时推给前端；这条消息的真实落库只发生一次（在 end 或窗口结束时）
        if streaming:
            await self._feed_streaming(key, chain, chain_type)
            return

        if chain_type == "end":
            # 这一轮结束：把攒着的正文交出去（内核目前不发 end，但语义要正确）
            async with self._lock:
                self._emit(key)
            return
        if chain_type == "reasoning":
            # 思考过程不进正文气泡，单独聚成一段 reasoning 交给前端折叠显示
            text = "".join(
                clean_text(getattr(c, "text", "") or "") for c in (getattr(chain, "chain", None) or [])
            )
            if not text:
                return
            async with self._lock:
                buf = self._reasoning.setdefault(key, [])
                buf.append(text)
            if self._on_reasoning:
                self._on_reasoning(key, text)
            return
        segments = getattr(chain, "chain", None) or []
        async with self._lock:
            for comp in segments:
                await self._absorb(key, comp)

    def _pending_for(self, key: str) -> dict[str, Any]:
        pending = self._pending.get(key)
        if pending is None:
            pending = self._pending[key] = {"parts": [], "last": time.monotonic(), "has_media": False}
        return pending

    def _absorb_meta(
        self, key: str, chain_type: str, segments: list[Any], streaming: bool = True
    ) -> None:
        """接管 tool_call / tool_call_result / agent_stats。

        以前这段逻辑只写在 _feed_streaming 里，非流式路径完全走不到，
        所以分段回复模式下工具调用一个都不显示。这里流式非流式共用。
        """
        pending = self._pending_for(key)

        if chain_type == "agent_stats":
            for comp in segments:
                data = getattr(comp, "data", None)
                if isinstance(data, dict):
                    pending.setdefault("stats", []).append(data)
            if streaming:
                self._emit_delta(key, [], pending.get("stats"))
            return

        if chain_type == "tool_call":
            for comp in segments:
                data = getattr(comp, "data", None)
                if not isinstance(data, dict):
                    continue
                pending["parts"].append(
                    {
                        "type": "tool",
                        "name": str(data.get("name") or "tool"),
                        "args": str(data.get("args") or "")[:400],
                        "status": "running",
                    }
                )
        else:  # tool_call_result
            for comp in segments:
                data = getattr(comp, "data", None)
                result = ""
                if isinstance(data, dict):
                    result = str(data.get("result") or data.get("content") or "")[:400]
                for part in reversed(pending["parts"]):
                    if part.get("type") == "tool" and part.get("status") == "running":
                        part["status"] = "done"
                        if result:
                            part["result"] = result
                        break
        if streaming:
            self._emit_delta(key, pending["parts"], None)

    @staticmethod
    def _settle_parts(parts: list[dict[str, Any]]) -> None:
        """把还挂着 running 的工具标记成结束。"""
        for part in parts:
            if part.get("type") == "tool" and part.get("status") == "running":
                part["status"] = "done"

    def _settle_tools(self, key: str) -> None:
        """按 key 结算（还在 pending 里的时候用）。

        内核的 tool_call_result 分支要求 platform_id == "webchat"（runner.py:279），
        我们的 id 保留 webchat_bind，收不到结果链。于是用「后面来正文了」当结束信号，
        否则前端会一直转圈。
        """
        pending = self._pending.get(key)
        if pending:
            self._settle_parts(pending["parts"])

    def feed_reasoning(self, key: str, text: str) -> None:
        """外部（event extra）塞进来的思考过程。"""
        if not text:
            return
        buf = self._reasoning.setdefault(key, [])
        buf.append(text)
        self._emit_delta(key, None, None, reasoning="".join(buf))

    async def _feed_streaming(self, key: str, chain: MessageChain, chain_type: str) -> None:
        pending = self._pending.get(key)
        if pending is None:
            pending = self._pending[key] = {
                "parts": [],
                "last": time.monotonic(),
                "has_media": False,
                "streaming": True,
                "seq": None,
            }
        pending["streaming"] = True

        if chain_type == "agent_stats":
            for comp in getattr(chain, "chain", None) or []:
                data = getattr(comp, "data", None)
                if isinstance(data, dict):
                    pending.setdefault("stats", []).append(data)
            self._emit_delta(key, [], pending.get("stats"))
            return

        if chain_type in ("tool_call", "tool_call_result"):
            for comp in getattr(chain, "chain", None) or []:
                data = getattr(comp, "data", None)
                if not isinstance(data, dict):
                    continue
                if chain_type == "tool_call":
                    pending["parts"].append(
                        {
                            "type": "tool",
                            "name": str(data.get("name") or "tool"),
                            "args": str(data.get("args") or "")[:400],
                            "status": "running",
                        }
                    )
                else:
                    for part in reversed(pending["parts"]):
                        if part.get("type") == "tool" and part.get("status") == "running":
                            part["status"] = "done"
                            break
            self._emit_delta(key, pending["parts"], None)
            return

        if chain_type == "reasoning":
            text = "".join(
                clean_text(getattr(c, "text", "") or "") for c in (getattr(chain, "chain", None) or [])
            )
            if text:
                buf = self._reasoning.setdefault(key, [])
                buf.append(text)
                self._emit_delta(key, None, None, reasoning="".join(buf))
            return

        if chain_type == "break":
            # 内核用它表示一段结束；正文继续留在这条消息里，不另起一条
            return

        for comp in getattr(chain, "chain", None) or []:
            if isinstance(comp, Plain):
                text = clean_text(comp.text)
                if not text:
                    continue
                last = pending["parts"][-1] if pending["parts"] else None
                if last and last.get("type") == "text":
                    last["text"] = f"{last['text']}{text}"
                else:
                    pending["parts"].append({"type": "text", "text": text})
                pending["last"] = time.monotonic()
            elif isinstance(comp, (Image, Record)):
                kind = "image" if isinstance(comp, Image) else "record"
                part = await self._materialize(kind, comp)
                if part:
                    pending["parts"].append(part)
        self._emit_delta(key, pending["parts"], None, reasoning="".join(self._reasoning.get(key, [])))

    def _emit_delta(
        self,
        key: str,
        parts: list[dict[str, Any]] | None,
        stats: list[dict[str, Any]] | None,
        reasoning: str = "",
    ) -> None:
        if not self._on_delta:
            return
        try:
            self._on_delta(key, parts or [], stats or [], reasoning)
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"[webchat_bind] 流式下发失败：{exc!r}")

    async def _absorb(self, key: str, comp: Any) -> None:
        now = time.monotonic()
        if isinstance(comp, Plain):
            # 正文来了说明工具链已经结束（收不到 tool_call_result），先结算掉
            self._settle_tools(key)
            text = clean_text(comp.text)
            if not text:
                return
            pending = self._pending.get(key)
            if pending and (pending["has_media"] or now - pending["last"] >= self.window):
                self._emit(key)
                pending = None
            if pending is None:
                pending = self._pending[key] = {"parts": [], "last": now, "has_media": False}
            pending["parts"].append({"type": "text", "text": text})
            pending["last"] = now
            self._arm(key)
        elif isinstance(comp, (Image, Record)):
            kind = "image" if isinstance(comp, Image) else "record"
            part = await self._materialize(kind, comp)
            if not part:
                return
            pending = self._pending.get(key)
            if pending and now - pending["last"] < self.window:
                pending["parts"].append(part)
                pending["has_media"] = True
                pending["last"] = now
            else:
                self._emit(key)
                self._pending[key] = {"parts": [part], "last": now, "has_media": True}
            self._arm(key)

    @staticmethod
    def _merge_text_parts(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """相邻的文本段用换行接成一段。

        分段插件切分时把分隔符吃掉了，不接回会粘成「嗯 你倒是会挑毛病那我换个说法」。
        """
        out: list[dict[str, Any]] = []
        for part in parts:
            if (
                part.get("type") == "text"
                and out
                and out[-1].get("type") == "text"
            ):
                prev = str(out[-1].get("text") or "")
                cur = str(part.get("text") or "")
                if prev and cur:
                    out[-1] = {"type": "text", "text": f"{prev}\n{cur}"}
                    continue
            out.append(part)
        return out

    def _arm(self, key: str) -> None:
        timer = self._timers.pop(key, None)
        if timer is not None and not timer.done():
            timer.cancel()
        self._timers[key] = asyncio.create_task(self._fire_later(key))

    async def _fire_later(self, key: str) -> None:
        try:
            await asyncio.sleep(self.window + 0.02)
        except asyncio.CancelledError:
            return
        self._emit(key)

    def _emit(self, key: str) -> None:
        timer = self._timers.pop(key, None)
        if timer is not None and not timer.done():
            timer.cancel()
        pending = self._pending.pop(key, None)
        if pending and pending.get("stats"):
            # 先暂存 token 统计：sink 里会调 take_stats 取走它
            self._last_stats[key] = list(pending["stats"])
        if not pending:
            self._reasoning.pop(key, None)
            return
        # 先结算再取快照：顺序反了的话，落库的仍是 status=running
        # 注意：这里必须结算 pending 自己的 parts。_emit 已经把它从 _pending 里 pop 出来了，
        # 再调 _settle_tools(key) 会取到空字典，工具就永远停在 running。
        self._settle_parts(pending["parts"])
        parts = [p for p in pending["parts"] if p.get("type") != "text" or str(p.get("text") or "").strip()]
        parts = self._merge_text_parts(parts)
        if not parts:
            self._reasoning.pop(key, None)
            return
        try:
            self._on_message(key, parts)
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"[webchat_bind] 合并回传出错：{exc!r}")

    def flush(self, key: str) -> None:
        self._emit(key)

    def flush_all(self) -> None:
        for key in list(self._pending.keys()):
            self._emit(key)
        for timer in self._timers.values():
            timer.cancel()
        self._timers.clear()


async def decode_media_component(comp: Any) -> tuple[bytes, str]:
    """把 Image/Record 变成 (bytes, mime)。优先 convert_to_base64()。"""
    mime = ""
    if isinstance(comp, Record) and getattr(comp, "format", None):
        fmt = str(comp.format).lower()
        mime = {"wav": "audio/wav", "mp3": "audio/mpeg", "silk": "audio/silk", "silkx": "audio/silk", "amr": "audio/amr"}.get(fmt, "")
        if not mime and fmt.isalnum():
            mime = f"audio/{fmt}"
    b64 = ""
    try:
        b64 = await comp.convert_to_base64() or ""
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"[webchat_bind] convert_to_base64 失败，尝试读本地文件：{exc!r}")
    if b64:
        match = _DATA_URL_RE.match(b64.strip())
        mime = (match.group("mime") if match else "") or mime
        payload = match.group("body") if match else b64
        try:
            return base64.b64decode(payload, validate=False), mime
        except (binascii.Error, ValueError):
            return b"", mime
    path = getattr(comp, "file", None) or getattr(comp, "path", None) or getattr(comp, "url", None)
    if path:
        try:
            from pathlib import Path as _P

            data = await asyncio.to_thread(_P(str(path)).read_bytes)
            return data, mime
        except OSError:
            pass
    return b"", mime