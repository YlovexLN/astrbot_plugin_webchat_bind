"""aiohttp 路由层：唯一对外入口（默认 6200）。

路由注册顺序很重要：/api/* 与 /media/* 先注册，SPA 兜底 /{tail:.*} 最后。
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import mimetypes
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aiohttp import web

from . import commands
from . import config_profiles as profiles
from . import events as ev
from . import qq_sync as qqs
from .auth import COOKIE_NAME, FAIL_DELAY
from .sse import Broadcaster, ping_loop, ready_frame

PAGE_LIMIT = 50
# 会话 id：与创建会话时的规则一致，同时拒绝 ':' / '!'，避免拼出非法 umo
_CONV_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
# index.html 里的 /assets/... 引用，兼容构建期已加上 CDN 前缀的产物
_ASSET_REF_RE = re.compile(
    r"""(?:src|href)\s*=\s*["'](?:(?:https?:)?//[^"'\s/]+)?(/assets/[^"']+)["']"""
)
_STATIC_BASE_RE = re.compile(r"""window\.__WCB_STATIC_BASE__\s*=\s*["'][^"']*["']\s*;""")
_MANIFEST_ICON_RE = re.compile(r"""("src"\s*:\s*["'])([^"']+)(["'])(\s*,\s*"sizes")""")
# 内容 hash 文件名：<stem>.<10+ hex>.<ext>，与 Vite hashPublicAssets 插件一致
_HASHED_ASSET_RE = re.compile(r"\.[0-9a-f]{10,}\.[A-Za-z0-9]+$")


def _normalize_cdn_base(value: Any) -> str:
    """只接受 http(s) 或协议相对的绝对 CDN 域名；其他值一律当作未配置。"""
    raw = str(value or "").strip()
    if not raw:
        return ""
    if not (raw.startswith("//") or re.match(r"^https?://", raw, re.IGNORECASE)):
        return ""
    probe = f"https:{raw}" if raw.startswith("//") else raw
    try:
        parts = urlsplit(probe)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https"):
        return ""
    if not parts.hostname or parts.username or parts.password:
        return ""
    if parts.query or parts.fragment:
        return ""
    # 保留协议相对写法，浏览器会跟随页面协议
    return raw.rstrip("/")


@lru_cache(maxsize=4)
def _plugin_version(metadata_path: str) -> str:
    """从 metadata.yaml 读版本号；缓存避免每个 /api/config 都读盘。"""
    try:
        for line in Path(metadata_path).read_text(encoding="utf-8").splitlines():
            match = re.match(r"^version:\s*([\w.+-]+)", line.strip())
            if match:
                return match.group(1)
    except OSError:
        pass
    return "unknown"


def _json(data: Any, status: int = 200, *, no_store: bool = True) -> web.Response:
    resp = web.json_response(data, status=status, dumps=lambda o: json.dumps(o, ensure_ascii=False))
    if no_store:
        resp.headers["Cache-Control"] = "no-store"
    return resp


class WebApi:
    def __init__(self, plugin) -> None:
        self.plugin = plugin
        self.logger = plugin.logger
        self.config = plugin.config
        self.store = plugin.store
        self.auth = plugin.auth
        self.broadcaster: Broadcaster = plugin.broadcaster
        self.web_dir: Path = plugin.web_dir
        self._app: web.Application | None = None
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self._streams: set[asyncio.Task] = set()

    # ---------- 构建 ----------

    def build_app(self) -> web.Application:
        max_mb = int(self.plugin.cfg("max_upload_mb", 16) or 16)
        app = web.Application(client_max_size=max(1, max_mb) * 1024 * 1024)

        # --- API 先行 ---
        app.router.add_post("/api/login", self.h_login)
        app.router.add_post("/api/logout", self.h_logout)
        app.router.add_get("/api/me", self.h_me)
        app.router.add_get("/api/config", self.h_public_config)
        app.router.add_get("/api/config/profile", self.h_get_profile)
        app.router.add_post("/api/config/profile", self.h_set_profile)
        app.router.add_get("/api/commands", self.h_commands)
        app.router.add_post("/api/account", self.h_update_account)
        app.router.add_get("/api/conversations", self.h_conversations)
        app.router.add_post("/api/conversations", self.h_create_conversation)
        app.router.add_delete("/api/conversations", self.h_delete_conversation)
        app.router.add_post("/api/conversations/rename", self.h_rename_conversation)
        app.router.add_post("/api/threads", self.h_create_thread)
        app.router.add_get("/api/threads", self.h_threads)
        app.router.add_get("/api/threads/messages", self.h_thread_messages)
        app.router.add_post("/api/threads/messages", self.h_post_thread_message)
        app.router.add_delete("/api/threads", self.h_delete_thread)
        app.router.add_get("/api/messages", self.h_messages)
        app.router.add_post("/api/messages", self.h_post_message)
        app.router.add_get("/api/events", self.h_events)
        app.router.add_get("/media/{media_id}", self.h_media)

        # --- SPA 兜底最后 ---
        app.router.add_get("/", self.h_spa)
        app.router.add_get("/{tail:.*}", self.h_spa)

        app.middlewares.append(self._security_headers)
        self._app = app
        return app

    @web.middleware
    async def _security_headers(self, request: web.Request, handler):
        resp = await handler(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------- 生命周期 ----------

    async def start(self, host: str, port: int) -> None:
        app = self.build_app()
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, host, port, reuse_address=True)
        await self._site.start()

    async def stop(self) -> None:
        for task in list(self._streams):
            task.cancel()
        self._streams.clear()
        await self.broadcaster.shutdown()
        if self._runner is not None:
            try:
                await self._runner.cleanup()
            except Exception as exc:  # noqa: BLE001
                self.logger.debug(f"[webchat_bind] aiohttp 清理异常：{exc!r}")
        self._runner = None
        self._site = None

    # ---------- 工具 ----------

    def _client_ip(self, request: web.Request) -> str:
        peer = request.headers.get("X-Forwarded-For", "")
        if peer:
            return peer.split(",")[0].strip()
        return request.remote or "unknown"

    def _current_user(self, request: web.Request) -> dict[str, Any] | None:
        return self.auth.read_cookie(request.cookies.get(COOKIE_NAME))

    def _require_user(self, request: web.Request) -> dict[str, Any] | None:
        return self._current_user(request)

    async def _body(self, request: web.Request) -> dict[str, Any]:
        if not request.can_read_body:
            return {}
        try:
            data = await request.json()
        except (json.JSONDecodeError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _check_origin(self, request: web.Request) -> bool:
        return self.auth.origin_ok(request.headers.get("Origin"), request.headers.get("Host"))

    # ---------- 鉴权接口 ----------

    async def h_login(self, request: web.Request) -> web.Response:
        ip = self._client_ip(request)
        if self.auth.blocked(ip):
            await asyncio.sleep(FAIL_DELAY)
            return _json({"error": "尝试过于频繁，请稍后再试"}, 429)
        body = await self._body(request)
        account = str(body.get("account") or "").strip()
        password = str(body.get("password") or "")
        if not account or not password:
            await asyncio.sleep(FAIL_DELAY)
            return _json({"error": "账号或密码错误"}, 401)
        user = await asyncio.to_thread(self.auth.authenticate, account, password)
        if not user:
            self.auth.note_failure(ip)
            await asyncio.sleep(FAIL_DELAY)
            return _json({"error": "账号或密码错误"}, 401)
        cookie_value = self.auth.issue_cookie(user["uid"], user["account"], user["nickname"])
        resp = _json({"uid": user["uid"], "name": user["nickname"]})
        resp.set_cookie(
            COOKIE_NAME,
            cookie_value,
            path="/",
            httponly=True,
            samesite="Strict",
            max_age=self.auth.session_days * 86400,
            secure=self.auth.cookie_secure,
        )
        self.logger.info(f"[webchat_bind] {account} 登录成功 -> QQ {user['uid']}")
        return resp

    async def h_logout(self, request: web.Request) -> web.Response:
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        resp = _json({"ok": True})
        resp.del_cookie(COOKIE_NAME, path="/")
        return resp

    async def h_me(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        conv = str(request.query.get("conv") or "").strip()
        persona = await self.plugin.resolve_persona(conv, user["uid"])
        umo = self.plugin.effective_umo(user["uid"], conv) if conv else ""
        source = "qq" if conv and self.plugin.is_qq_conv(user["uid"], conv) else "web"
        return _json(
            {
                "uid": user["uid"],
                "name": user["name"],
                "account": user["account"],
                **persona,
                "umo": umo,
                "source": source,
            }
        )

    async def h_public_config(self, request: web.Request) -> web.Response:
        return _json(
            {
                "max_upload_mb": int(self.plugin.cfg("max_upload_mb", 16) or 16),
                "platform": ev.PLATFORM_NAME,
                "version": _plugin_version(str(self.web_dir.parent / "metadata.yaml")),
            }
        )

    async def h_get_profile(self, request: web.Request) -> web.Response:
        """当前会话生效的配置文件与全部可选配置。"""
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        conv = str(request.query.get("conv") or "").strip()
        if not conv:
            return _json({"error": "缺少 conv"}, 400)
        if not _CONV_RE.fullmatch(conv):
            return _json({"error": "会话 id 不合法"}, 400)
        if not profiles.supported(self.plugin):
            return _json({"supported": False, "items": [], "selected": None})
        try:
            items = profiles.list_profiles(self.plugin)
        except profiles.ProfileError as exc:
            self.logger.warning(f"[webchat_bind] 读取配置文件列表失败：{exc}")
            return _json({"error": str(exc)}, 500)
        umo = self.plugin.effective_umo(user["uid"], conv)
        selected = profiles.resolve_profile(self.plugin, umo)
        return _json({"supported": True, "items": items, "selected": selected})

    async def h_set_profile(self, request: web.Request) -> web.Response:
        """把当前会话切到指定配置文件（写内核 umo 路由）。"""
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        body = await self._body(request)
        conv = str(body.get("conv") or "").strip()
        conf_id = str(body.get("id") or "").strip()
        if not conv:
            return _json({"error": "缺少 conv"}, 400)
        if not _CONV_RE.fullmatch(conv):
            return _json({"error": "会话 id 不合法"}, 400)
        if not conf_id:
            return _json({"error": "缺少配置文件 id"}, 400)
        if not profiles.supported(self.plugin):
            return _json({"error": "当前 AstrBot 不支持配置文件切换"}, 400)
        umo = self.plugin.effective_umo(user["uid"], conv)
        try:
            selected = await profiles.apply_profile(self.plugin, umo, conf_id)
        except profiles.ProfileError as exc:
            return _json({"error": str(exc)}, 400)
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"[webchat_bind] 切换配置文件失败：{exc!r}")
            return _json({"error": "切换配置失败"}, 500)
        self.logger.info(
            f"[webchat_bind] {user['account']} 会话 {conv} 配置 -> {selected.get('id')}"
        )
        return _json({"ok": True, "selected": selected})

    async def h_commands(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        q = str(request.query.get("q") or "")
        return _json({"items": commands.search(q)})

    async def h_update_account(self, request: web.Request) -> web.Response:
        """改自己的昵称 / 绑定 QQ / 密码。必须带当前密码。"""
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        body = await self._body(request)
        cur = str(body.get("current_password") or "")
        new_pw = body.get("new_password")
        uid = body.get("uid")
        nickname = body.get("nickname")
        if not cur:
            return _json({"error": "请填写当前密码"}, 400)
        ok, err = await asyncio.to_thread(
            self.auth.update_profile,
            user["account"],
            current_password=cur,
            new_password=str(new_pw) if isinstance(new_pw, str) and new_pw else None,
            uid=str(uid) if isinstance(uid, str) else None,
            nickname=str(nickname) if isinstance(nickname, str) else None,
        )
        if not ok:
            return _json({"error": err}, 400)
        prof = self.auth.profile(user["account"]) or {}
        # 昵称变了要重新发 cookie，否则界面上的名字还是旧的
        resp = _json({"ok": True, "account": prof.get("account"), "uid": prof.get("uid"), "name": prof.get("nickname")})
        resp.set_cookie(
            COOKIE_NAME,
            self.auth.issue_cookie(prof.get("uid", ""), prof.get("account", ""), prof.get("nickname", "")),
            path="/",
            httponly=True,
            samesite="Strict",
            max_age=self.auth.session_days * 86400,
            secure=self.auth.cookie_secure,
        )
        return resp

    # ---------- 业务接口 ----------

    async def h_conversations(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        rows = await self.store.conversations(user["uid"])
        qq_convs = self.plugin.qq_conv_set(user["uid"])
        for item in rows:
            item["source"] = "qq" if item.get("conv") in qq_convs else "web"
        return _json({"items": rows})

    async def h_create_conversation(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        body = await self._body(request)
        conv = str(body.get("conv") or "").strip()
        if not conv:
            conv = f"c{int(time.time() * 1000):x}"
        if not conv.isalnum() or len(conv) > 64:
            return _json({"error": "会话 id 不合法"}, 400)
        return _json({"conv": conv})

    # ---------- 分支 ----------

    async def h_create_thread(self, request: web.Request) -> web.Response:
        """从某条消息里选中一段文字，开一个分支。"""
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        body = await self._body(request)
        conv = str(body.get("conv") or "").strip()
        try:
            parent_seq = int(body.get("parent_seq"))
        except (TypeError, ValueError):
            return _json({"error": "缺少 parent_seq"}, 400)
        selected = str(body.get("selected_text") or "").strip()[:4000]
        if not conv:
            return _json({"error": "缺少 conv"}, 400)
        # 标题用选中文字的首行做默认值，侧栏列表里更好认
        title = str(body.get("title") or "").strip()[:120] or selected.replace("\n", " ")[:40]
        thread = await self.store.create_thread(user["uid"], conv, parent_seq, selected, title)
        return _json(thread)

    async def h_threads(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        conv = str(request.query.get("conv") or "").strip()
        if not conv:
            return _json({"error": "缺少 conv"}, 400)
        return _json({"items": await self.store.threads(user["uid"], conv)})

    async def h_thread_messages(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        thread_id = str(request.query.get("thread_id") or "").strip()
        if not thread_id:
            return _json({"error": "缺少 thread_id"}, 400)
        thread = await self.store.thread(user["uid"], thread_id)
        if not thread:
            return _json({"error": "分支不存在"}, 404)
        return _json({"thread": thread, "items": await self.store.thread_messages(thread_id)})

    async def h_post_thread_message(self, request: web.Request) -> web.Response:
        """在分支里追问。

        做法：把分支历史 + 选中原文拼成一段上下文，注入到**同一条会话**的 pipeline。
        这样回复仍然走同一套人设与记忆，只是模型看到的是分支上下文。
        """
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        body = await self._body(request)
        thread_id = str(body.get("thread_id") or "").strip()
        text = str(body.get("text") or "").strip()
        if not thread_id:
            return _json({"error": "缺少 thread_id"}, 400)
        if not text:
            return _json({"error": "内容为空"}, 400)
        if len(text) > 8000:
            return _json({"error": "消息过长"}, 413)
        thread = await self.store.thread(user["uid"], thread_id)
        if not thread:
            return _json({"error": "分支不存在"}, 404)

        history = await self.store.thread_messages(thread_id)
        user_msg = await self.store.append_thread(thread_id, "user", [{"type": "text", "text": text}])

        # 组装给模型看的上下文
        lines: list[str] = []
        if thread.get("selected_text"):
            lines.append("【分支上下文】用户从你之前的回答里选中了这段话：")
            lines.append(thread["selected_text"])
            lines.append("")
        if history:
            lines.append("【分支内已有对话】")
            for m in history:
                who = "用户" if m["role"] == "user" else "你"
                body_text = " ".join(
                    str(p.get("text", "")) for p in m["parts"] if p.get("type") == "text"
                ).strip()
                if body_text:
                    lines.append(f"{who}：{body_text}")
            lines.append("")
        lines.append("【现在的问题】" + text)
        pipeline_text = "\n".join(lines)
        if self.plugin.is_qq_conv(user["uid"], thread["conv"]):
            pipeline_text = qqs.mark_web(pipeline_text)

        try:
            self.plugin.inject_parts(
                user, thread["conv"], [{"type": "text", "text": pipeline_text}], int(user_msg["seq"])
            )
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"[webchat_bind] 分支注入失败：{exc!r}")
            return _json({"error": "消息未能送达 AstrBot"}, 500)

        # 记录这次分支提问，等回复回来时按 thread_id 归属
        self.plugin.pending_thread_conv[int(user_msg["seq"])] = (thread_id, thread["conv"])
        return _json({"seq": user_msg["seq"], "ts": user_msg["ts"], "thread_id": thread_id})

    async def h_delete_thread(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        thread_id = str(request.query.get("thread_id") or "").strip()
        if not thread_id:
            return _json({"error": "缺少 thread_id"}, 400)
        ok = await self.store.delete_thread(user["uid"], thread_id)
        if not ok:
            return _json({"error": "分支不存在"}, 404)
        return _json({"ok": True})

    async def h_rename_conversation(self, request: web.Request) -> web.Response:
        """给会话起名字；传空标题则恢复成按首条消息自动生成。"""
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        body = await self._body(request)
        conv = str(body.get("conv") or "").strip()
        title = body.get("title")
        if not conv:
            return _json({"error": "缺少会话 id"}, 400)
        # 会话存在性：至少要有一条该会话的消息
        if await self.store.max_seq(conv) <= 0:
            return _json({"error": "会话不存在"}, 404)
        await self.store.set_title(user["uid"], conv, str(title or ""))
        return _json({"ok": True, "conv": conv, "title": str(title or "").strip()[:120]})

    async def h_delete_conversation(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        conv = str(request.query.get("conv") or "").strip()
        keep_seq = request.query.get("keep_seq")
        if not conv:
            return _json({"error": "缺少 conv"}, 400)
        orphans = await self.store.drop_conversation(user["uid"], conv, int(keep_seq) if keep_seq else None)
        for media_id in orphans:
            await self.store.delete_media(media_id)
        return _json({"ok": True})

    async def h_messages(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        conv = str(request.query.get("conv") or "").strip()
        if not conv:
            return _json({"error": "缺少 conv"}, 400)
        before = request.query.get("before_seq")
        try:
            before_seq = int(before) if before else None
        except ValueError:
            before_seq = None
        limit = request.query.get("limit") or PAGE_LIMIT
        try:
            limit_i = int(limit)
        except ValueError:
            limit_i = PAGE_LIMIT
        rows = await self.store.history(conv, before_seq, limit_i)
        return _json({"items": rows, "has_more": len(rows) >= min(limit_i, 200)})

    async def h_post_message(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        if not self._check_origin(request):
            return _json({"error": "来源校验失败"}, 403)
        body = await self._body(request)
        conv = str(body.get("conv") or "").strip()
        text = str(body.get("text") or "").strip()
        quote = body.get("quote")
        if not conv:
            return _json({"error": "缺少 conv"}, 400)
        if len(text) > 8000:
            return _json({"error": "消息过长"}, 413)

        # 上行媒体：images / records 是 base64 字符串数组
        media_parts, media_error = await self._ingest_uploads(body)
        if media_error:
            return _json({"error": media_error}, 413 if "过大" in media_error else 400)
        if not text and not media_parts:
            return _json({"error": "内容为空"}, 400)

        # pipeline 文本可能带上引用上下文；库里只留用户原话（display）
        pipeline_text = text
        quote_seq = None
        if isinstance(quote, dict):
            try:
                quote_seq = int(quote.get("seq"))
            except (TypeError, ValueError):
                quote_seq = None
            if quote_seq:
                quoted = await self.store.history(conv, quote_seq + 1, 1)
                target = next((m for m in quoted if m["seq"] == quote_seq), None)
                if target:
                    selected = quote.get("selectedText")
                    excerpt = selected.strip()[:4000] if isinstance(selected, str) else ""
                    prefix = (
                        f"（引用 对方：{excerpt}）\n"
                        if excerpt and target.get("role") == "bot"
                        else self._quote_prefix(target)
                    )
                    if prefix:
                        pipeline_text = prefix + text

        # 共享会话里给模型一个来源标记；display 仍是用户原话，气泡不显示标记。
        # 命令不标记，避免 /reset 之类的指令匹配被前缀破坏。
        if self.plugin.is_qq_conv(user["uid"], conv) and not pipeline_text.lstrip().startswith("/"):
            pipeline_text = qqs.mark_web(pipeline_text)

        display = ([{"type": "text", "text": text}] if text else []) + media_parts
        user_msg = await self.store.append(user["uid"], conv, "user", display, None)
        self.broadcaster.publish([user_msg])
        try:
            # pipeline 收到的 parts：文本（可能带引用上下文）+ 媒体本地路径
            pipeline_parts: list[dict[str, Any]] = []
            if pipeline_text:
                pipeline_parts.append({"type": "text", "text": pipeline_text})
            for part in media_parts:
                pipeline_parts.append(
                    {
                        "type": part["type"],
                        "path": str(self.store.media_dir / part["media_id"]),
                    }
                )
            self.plugin.inject_parts(user, conv, pipeline_parts, user_msg["seq"])
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"[webchat_bind] 注入 pipeline 失败：{exc!r}")
            return _json({"error": "消息未能送达 AstrBot", "seq": user_msg["seq"]}, 500)
        return _json({"seq": user_msg["seq"], "ts": user_msg["ts"]})

    async def _ingest_uploads(self, body: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
        """把 base64 的图片/语音落成媒体文件，返回展示用 part 列表。"""
        parts: list[dict[str, Any]] = []
        limit = max(1, int(self.plugin.cfg("max_upload_mb", 16) or 16)) * 1024 * 1024
        for kind, key in (("image", "images"), ("record", "records")):
            raw_items = body.get(key) or []
            if not isinstance(raw_items, list):
                return [], f"{key} 必须是数组"
            if len(raw_items) > 9:
                return [], "一次最多发 9 个附件"
            for item in raw_items:
                if not isinstance(item, str):
                    return [], f"{key} 里只能放 base64 字符串"
                payload = item.strip()
                mime = ""
                if payload.startswith("data:"):
                    head, _, payload = payload.partition(",")
                    mime = head[5:].split(";")[0]
                try:
                    data = base64.b64decode(payload, validate=False)
                except (binascii.Error, ValueError):
                    return [], "附件解码失败"
                if not data:
                    return [], "附件为空"
                if len(data) > limit:
                    return [], f"附件过大（上限 {limit // 1024 // 1024} MB）"
                if kind == "image" and mime and not mime.startswith("image/"):
                    return [], "不是图片"
                if kind == "record" and mime and not mime.startswith("audio/"):
                    return [], "不是音频"
                info = await self.store.save_media(data, mime or ("image/png" if kind == "image" else "audio/mpeg"))
                parts.append({"type": kind, "media_id": info["media_id"], "mime": info["mime"]})
        return parts, ""

    @staticmethod
    def _quote_prefix(target: dict[str, Any]) -> str:
        pieces = []
        for part in target.get("parts") or []:
            if part.get("type") == "text":
                pieces.append(str(part.get("text") or ""))
            elif part.get("type") == "image":
                pieces.append("[图片]")
            elif part.get("type") == "record":
                pieces.append("[语音]")
        who = "我" if target.get("role") == "user" else "对方"
        snippet = "".join(pieces).strip()[:200]
        return f"（引用 {who}：{snippet}）\n" if snippet else ""

    # ---------- SSE ----------

    async def h_events(self, request: web.Request) -> web.StreamResponse:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        conv = str(request.query.get("conv") or "").strip()
        if not conv:
            return _json({"error": "缺少 conv"}, 400)
        try:
            last_seq = int(request.query.get("last_seq") or 0)
        except ValueError:
            last_seq = 0

        resp = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream; charset=utf-8",
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )
        await resp.prepare(request)

        pending = await self.store.since(conv, last_seq, limit=500)
        for msg in pending:
            await resp.write(ev_frame("message", msg))
        top = pending[-1]["seq"] if pending else last_seq
        await resp.write(ready_frame({"conv": conv, "last_seq": top}))

        self.broadcaster.subscribe(conv, resp)
        stop = asyncio.Event()
        task = asyncio.create_task(ping_loop(resp, stop, self.logger))
        self._streams.add(task)
        try:
            while not request.transport or not request.transport.is_closing():
                await asyncio.sleep(2.0)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        finally:
            stop.set()
            self.broadcaster.unsubscribe(conv, resp)
            task.cancel()
            self._streams.discard(task)
            try:
                await resp.write_eof()
            except Exception:  # noqa: BLE001
                pass
        return resp

    # ---------- 媒体 ----------

    async def h_media(self, request: web.Request) -> web.Response:
        user = self._require_user(request)
        if not user:
            return _json({"error": "未登录"}, 401)
        media_id = str(request.match_info.get("media_id") or "")
        hit = await self.store.read_media(media_id)
        if hit is None:
            return _json({"error": "文件不存在"}, 404)
        data, mime = hit
        resp = web.Response(body=data, content_type=mime)
        resp.headers["Cache-Control"] = "private, max-age=86400"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if mime.startswith(("image/", "audio/")):
            resp.headers["Content-Disposition"] = "inline"
        else:
            resp.headers["Content-Disposition"] = "attachment"
        return resp

    # ---------- 静态资源 ----------

    async def h_spa(self, request: web.Request) -> web.StreamResponse:
        tail = str(request.match_info.get("tail") or "").strip("/")
        if tail.startswith("api/") or tail == "api" or tail.startswith("media/"):
            return _json({"error": "not found"}, 404)
        web_dir = self.web_dir
        if not (web_dir / "index.html").exists():
            return web.Response(
                status=503,
                content_type="text/html",
                text=(
                    "<!doctype html><meta charset='utf-8'><title>Web 私聊前端</title>"
                    "<body style='background:#0c0b0e;color:#ded9d4;font:15px system-ui;padding:40px'>"
                    "<h1 style='font-weight:500'>前端还没构建</h1>"
                    "<p style='color:#8a8380'>在 frontend/ 目录执行 <code>npm ci &amp;&amp; npm run build</code>，"
                    "产物会写进插件的 web/ 目录。</p></body>"
                ),
            )
        if not tail:
            return await self._serve_index()
        if tail == "manifest.webmanifest":
            return await self._serve_manifest()
        candidate = (web_dir / tail).resolve()
        try:
            candidate.relative_to(web_dir.resolve())
        except ValueError:
            return _json({"error": "not found"}, 404)
        if candidate.is_file():
            return self._serve_file(candidate, tail)
        # SPA 路由：无扩展名的一律回 index.html
        if "." not in Path(tail).name:
            return await self._serve_index()
        return _json({"error": "not found"}, 404)

    def _missing_assets(self, html: str) -> list[str]:
        """找出 index.html 里引用了、但磁盘上不存在的 /assets/ 文件。

        产物同步不全时浏览器会白屏且没有任何提示，这里把它变成能看懂的报错。
        """
        refs = sorted(set(_ASSET_REF_RE.findall(html)))
        missing: list[str] = []
        for ref in refs:
            clean = ref.split("?", 1)[0].split("#", 1)[0]
            target = (self.web_dir / clean.lstrip("/")).resolve()
            try:
                target.relative_to(self.web_dir.resolve())
            except ValueError:
                missing.append(ref)
                continue
            if not target.is_file():
                missing.append(ref)
        return missing

    async def _serve_index(self) -> web.Response:
        index = self.web_dir / "index.html"
        html = await asyncio.to_thread(index.read_bytes)
        text = html.decode("utf-8", errors="replace")
        missing = self._missing_assets(text)
        if missing:
            items = "".join(f"<li><code>{m}</code></li>" for m in missing)
            return web.Response(
                status=503,
                content_type="text/html",
                charset="utf-8",
                body=(
                    "<!doctype html><meta charset='utf-8'><title>前端产物不完整</title>"
                    "<body style='background:#fafafa;color:#171717;font:15px system-ui;padding:40px;line-height:1.7'>"
                    "<h1 style='font-size:20px;font-weight:600'>前端产物不完整</h1>"
                    "<p><code>web/index.html</code> 引用了下面这些资源，但插件目录里没有：</p>"
                    f"<ul style='font-family:ui-monospace,monospace;font-size:13px'>{items}</ul>"
                    "<p>说明 <code>web/assets/</code> 没有跟着 index.html 一起同步过来。</p>"
                    "<p>处理办法：在插件源码目录执行 "
                    "<code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code>，"
                    "或重新解压完整安装包（<code>web/assets/</code> 必须在）。</p>"
                    "</body>"
                ).encode("utf-8"),
            )
        cdn_base = _normalize_cdn_base(self.plugin.cfg("static_cdn_base", ""))
        if cdn_base:
            asset_re = re.compile(r"""((?:src|href)\s*=\s*["'])[^"']*(/assets/[^"']+)(["'])""")
            text = asset_re.sub(lambda m: f'{m.group(1)}{cdn_base}{m.group(2)}{m.group(3)}', text)
            injected = f'window.__WCB_STATIC_BASE__ = "{cdn_base}";'
            if _STATIC_BASE_RE.search(text):
                text = _STATIC_BASE_RE.sub(injected, text, count=1)
            else:
                text = text.replace("<head>", f"<head>\n    <script>{injected}</script>", 1)
        resp = web.Response(text=text, content_type="text/html", charset="utf-8")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    async def _serve_manifest(self) -> web.Response:
        manifest = self.web_dir / "manifest.webmanifest"
        data = await asyncio.to_thread(manifest.read_bytes)
        cdn_base = _normalize_cdn_base(self.plugin.cfg("static_cdn_base", ""))
        text = data.decode("utf-8", errors="replace")
        if cdn_base:
            def rewrite(match: re.Match[str]) -> str:
                raw = match.group(2)
                parsed = urlsplit(raw[2:] if raw.startswith("//") else raw)
                path = parsed.path or "/"
                if not path.startswith("/"):
                    path = f"/{path}"
                return f'{match.group(1)}{cdn_base}{path}{match.group(3)}{match.group(4)}'

            text = _MANIFEST_ICON_RE.sub(rewrite, text)
        resp = web.Response(text=text, content_type="application/manifest+json", charset="utf-8")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    def _serve_file(self, path: Path, tail: str) -> web.Response:
        ctype, _ = mimetypes.guess_type(str(path))
        resp = web.FileResponse(path, headers={"Content-Type": ctype or "application/octet-stream"})
        versioned = tail.startswith("assets/") or bool(_HASHED_ASSET_RE.search(path.name))
        if versioned:
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif path.name in ("manifest.webmanifest", "index.html"):
            resp.headers["Cache-Control"] = "no-cache"
        else:
            resp.headers["Cache-Control"] = "public, max-age=86400"
        return resp


def ev_frame(event: str, data: dict[str, Any]) -> bytes:
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {body}\n\n".encode("utf-8")