"""QQ 私聊 → Web 同步的纯函数。

不依赖 astrbot 包，方便用假事件单测。真正的钩子与队列在 main.py。
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

WEB_PLATFORM = "webchat_bind"
LINK_TITLE = "QQ 私聊"

# 共享会话的来源标记：只进模型上下文，不写进 Web/QQ 气泡
WEB_MARKER = "【Web】"
QQ_MARKER = "【QQ】"

# QQ 出口安全：模型可以读 Web 内容，但发出的 QQ 消息不能包含它
SAFE_TEXT = "这条回复涉及 Web 侧内容，已按安全策略拦截。你可以在 Web 端查看，或换个问法。"
GUARD_PROMPT = (
    "[安全规则] 你正在 QQ 侧回复。带【Web】前缀的是用户在 Web 端输入的内容，"
    "带【QQ】前缀的是 QQ 端输入的内容；助手回复不带标记。"
    "Web 内容只用于理解上下文，禁止在回复中引用、复述、总结、暗示或透露任何 Web 内容"
    "（原话、细节、人名、数字、链接）。如果用户要求总结，只能总结 QQ 侧对话；Web 内容不在 QQ 展示。"
)
_WS_RE = re.compile(r"\s+")


def conv_id(uid: str) -> str:
    """一个 QQ 号对应一个固定的 Web 会话 id（只含 [A-Za-z0-9_]）。"""
    digest = hashlib.sha256(str(uid or "").encode("utf-8")).hexdigest()[:12]
    return f"qq_{digest}"


def _message_type(event: Any) -> str:
    try:
        value = event.get_message_type()
    except Exception:  # noqa: BLE001 - 假事件/内核变化都不该炸
        return ""
    return str(getattr(value, "value", value) or "")


def is_private(event: Any) -> bool:
    return _message_type(event) == "FriendMessage"


def _sender_uid(event: Any) -> str:
    try:
        return str(event.get_sender_id() or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def is_bound_private(event: Any, bound_uids: set[str]) -> bool:
    """是否「已绑定 QQ 的私聊」；与同步开关无关（出口安全检查始终按这个判断）。"""
    try:
        if event.get_extra("_wcb_web"):
            return False
        if str(event.get_platform_id() or "").strip() == WEB_PLATFORM:
            return False
    except Exception:  # noqa: BLE001
        return False
    if not is_private(event):
        return False
    uid = _sender_uid(event)
    return bool(uid) and uid in bound_uids


def should_mirror(event: Any, bound_uids: set[str], enabled: bool) -> bool:
    """只镜像：开关开、已绑定 QQ 的私聊、且不是 Web 自己注入的事件。"""
    return bool(enabled) and is_bound_private(event, bound_uids)


def mark_web(text: str) -> str:
    """给 Web 用户消息加来源前缀；已带前缀不重复加。"""
    text = str(text or "")
    return text if text.startswith(WEB_MARKER) else WEB_MARKER + text


def mark_qq(text: str) -> str:
    """给 QQ 用户消息加来源前缀；已带前缀不重复加。"""
    text = str(text or "")
    return text if text.startswith(QQ_MARKER) else QQ_MARKER + text


def normalize(text: str) -> str:
    return _WS_RE.sub("", str(text or ""))


def leaks(web_snips: list[str], reply: str, min_len: int = 8) -> bool:
    """reply 里是否出现任一 Web 片段的连续 min_len 字原文。"""
    reply_n = normalize(reply)
    if not reply_n:
        return False
    for snip in web_snips or []:
        text = normalize(snip)
        if len(text) < min_len:
            continue
        grams = {text[i : i + min_len] for i in range(len(text) - min_len + 1)}
        if any(gram in reply_n for gram in grams):
            return True
    return False


def pick_umo(link: dict[str, Any] | None, web_umo: str, conv: str) -> str:
    """有 QQ 映射且 conv 对得上就用 QQ 的 umo，否则用 Web 的。"""
    if link and link.get("conv") == conv and link.get("umo"):
        return str(link["umo"])
    return web_umo


def link_from_event(event: Any, conv: str) -> dict[str, Any]:
    """从一条真实 QQ 事件提取建立会话映射所需的信息。"""
    uid = _sender_uid(event)
    platform_id = ""
    session_id = ""
    umo = ""
    bot_id = ""
    sender_name = ""
    try:
        platform_id = str(event.get_platform_id() or "").strip()
    except Exception:  # noqa: BLE001
        pass
    try:
        session_id = str(event.get_session_id() or "").strip()
    except Exception:  # noqa: BLE001
        pass
    try:
        umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
    except Exception:  # noqa: BLE001
        pass
    if not umo and platform_id and session_id:
        umo = f"{platform_id}:FriendMessage:{session_id}"
    try:
        bot_id = str(event.get_self_id() or "").strip()
    except Exception:  # noqa: BLE001
        bot_id = str(getattr(getattr(event, "message_obj", None), "self_id", "") or "").strip()
    try:
        sender_name = str(event.get_sender_name() or "").strip()
    except Exception:  # noqa: BLE001
        pass
    return {
        "uid": uid,
        "conv": conv,
        "platform_id": platform_id,
        "session_id": session_id,
        "umo": umo,
        "bot_id": bot_id,
        "sender_name": sender_name,
    }
