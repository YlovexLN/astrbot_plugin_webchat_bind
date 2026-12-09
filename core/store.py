"""SQLite 存储层。

- 库文件：plugin_data/astrbot_plugin_webchat_bind/chat.db（WAL）
- 媒体：plugin_data/astrbot_plugin_webchat_bind/media/<uuid>.<ext>
- 所有 sqlite 调用都丢进 asyncio.to_thread，不阻塞事件循环
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

# 允许作为消息内容落库的分段类型
PART_TEXT = "text"
PART_IMAGE = "image"
PART_RECORD = "record"
PART_REASONING = "reasoning"  # 模型的思考过程，前端可折叠显示、可关闭
PART_TOOL = "tool"  # 工具调用记录：{name, args, status}
PART_USAGE = "usage"  # 模型名与 token 用量：{model, input, output, total}
ALLOWED_PARTS = {PART_TEXT, PART_IMAGE, PART_RECORD, PART_REASONING, PART_TOOL, PART_USAGE}

MEDIA_LIMIT = 50

_EXT_BY_MIME = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/bmp": "bmp",
    "image/avif": "avif",
    "image/x-icon": "ico",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/amr": "amr",
    "audio/aac": "aac",
    "audio/mp4": "m4a",
}

_MIME_BY_EXT = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "bmp": "image/bmp",
    "avif": "image/avif",
    "ico": "image/x-icon",
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
    "wav": "audio/wav",
    "ogg": "audio/ogg",
    "opus": "audio/opus",
    "amr": "audio/amr",
    "aac": "audio/aac",
    "m4a": "audio/mp4",
}

def sniff_media_mime(data: bytes) -> str:
    """从文件魔数识别图片/音频类型；识别不了返回空串。

    上游 Image 组件经常只给裸 base64（没有 data URL 的 MIME），
    这里兜底，避免历史 .bin 与新建媒体都按 application/octet-stream 下载。
    """
    if not data:
        return ""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    if data[:4] in (b"\x00\x00\x01\x00", b"\x00\x00\x02\x00"):
        return "image/x-icon"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"avif", b"avis"):
            return "image/avif"
        if brand in (b"M4A ", b"mp42", b"isom", b"iso2"):
            return "audio/mp4"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data.startswith(b"ID3") or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"#!AMR"):
        return "audio/amr"
    if data[:4] == b"fLaC":
        return "audio/flac"
    return ""


# 每条一个 execute：sqlite3 一次只能执行一条语句
_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS messages(
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        uid TEXT NOT NULL,
        conv TEXT NOT NULL,
        role TEXT NOT NULL,
        parts TEXT NOT NULL,
        ts INTEGER NOT NULL,
        msg_id TEXT,
        source TEXT NOT NULL DEFAULT 'web'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS conv_titles(
        uid TEXT NOT NULL,
        conv TEXT NOT NULL,
        title TEXT NOT NULL,
        updated_ts INTEGER NOT NULL,
        PRIMARY KEY(uid, conv)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS qq_links(
        uid TEXT PRIMARY KEY,
        conv TEXT NOT NULL,
        platform_id TEXT NOT NULL,
        session_id TEXT NOT NULL,
        umo TEXT NOT NULL,
        bot_id TEXT,
        sender_name TEXT,
        updated_ts INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS threads(
        id TEXT PRIMARY KEY,
        uid TEXT NOT NULL,
        conv TEXT NOT NULL,
        parent_seq INTEGER NOT NULL,
        selected_text TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '',
        created_ts INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS thread_messages(
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        thread_id TEXT NOT NULL,
        role TEXT NOT NULL,
        parts TEXT NOT NULL,
        ts INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_conv_seq ON messages(conv, seq)",
    "CREATE INDEX IF NOT EXISTS idx_thread_conv ON threads(conv, created_ts)",
    "CREATE INDEX IF NOT EXISTS idx_thread_msg ON thread_messages(thread_id, seq)",
)


def _dumps(parts: list[dict[str, Any]]) -> str:
    return json.dumps(parts, ensure_ascii=False, separators=(",", ":"))


def _loads(raw: str) -> list[dict[str, Any]]:
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _row_to_message(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "seq": row["seq"],
        "uid": row["uid"],
        "conv": row["conv"],
        "role": row["role"],
        "parts": _loads(row["parts"]),
        "ts": row["ts"],
        "msg_id": row["msg_id"],
        "source": row["source"],
    }


class Store:
    def __init__(self, db_path: Path, media_dir: Path) -> None:
        self.db_path = db_path
        self.media_dir = media_dir
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    # ---------- 生命周期 ----------

    async def init(self) -> None:
        await asyncio.to_thread(self.media_dir.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(self._open)

    def _open(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=5000")
        for stmt in _SCHEMA:
            conn.execute(stmt)
        # 老库补 source 列（消息来源：web / qq）
        columns = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
        if "source" not in columns:
            conn.execute("ALTER TABLE messages ADD COLUMN source TEXT NOT NULL DEFAULT 'web'")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_conv_source ON messages(conv, source)")
        conn.commit()
        self._conn = conn

    async def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            await asyncio.to_thread(conn.close)

    # ---------- 消息 ----------

    def _insert_sync(
        self,
        uid: str,
        conv: str,
        role: str,
        parts: list[dict[str, Any]],
        msg_id: str | None,
        source: str = "web",
    ) -> dict[str, Any]:
        assert self._conn is not None, "store 未初始化"
        ts = int(time.time() * 1000)
        cur = self._conn.execute(
            "INSERT INTO messages(uid, conv, role, parts, ts, msg_id, source) VALUES(?,?,?,?,?,?,?)",
            (uid, conv, role, _dumps(parts), ts, msg_id, source),
        )
        self._conn.commit()
        return {
            "seq": int(cur.lastrowid),
            "uid": uid,
            "conv": conv,
            "role": role,
            "parts": parts,
            "ts": ts,
            "msg_id": msg_id,
            "source": source,
        }

    async def append(
        self,
        uid: str,
        conv: str,
        role: str,
        parts: list[dict[str, Any]],
        msg_id: str | None = None,
        display: list[dict[str, Any]] | None = None,
        source: str = "web",
    ) -> dict[str, Any]:
        """落一条消息。display 是给前端看的样子；不传就和 parts 一致。

        引用回复时 parts 里会带「（引用 xx：yyy）」这种给模型看的上下文，
        display 只留用户真正打的那句话。
        """
        stored = display if display is not None else parts
        stored = [p for p in stored if isinstance(p, dict) and p.get("type") in ALLOWED_PARTS]
        if not stored:
            raise ValueError("消息内容为空")
        source = "qq" if str(source) == "qq" else "web"
        async with self._lock:
            return await asyncio.to_thread(self._insert_sync, uid, conv, role, stored, msg_id, source)

    def _history_sync(self, conv: str, before_seq: int | None, limit: int) -> list[dict[str, Any]]:
        assert self._conn is not None, "store 未初始化"
        if before_seq is None:
            rows = self._conn.execute(
                "SELECT * FROM messages WHERE conv=? ORDER BY seq DESC LIMIT ?",
                (conv, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM messages WHERE conv=? AND seq<? ORDER BY seq DESC LIMIT ?",
                (conv, before_seq, limit),
            ).fetchall()
        return [_row_to_message(r) for r in reversed(rows)]

    async def history(self, conv: str, before_seq: int | None = None, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 50), 200))
        return await asyncio.to_thread(self._history_sync, conv, before_seq, limit)

    def _conversations_sync(self, uid: str) -> list[dict[str, Any]]:
        assert self._conn is not None, "store 未初始化"
        rows = self._conn.execute(
            """
            SELECT m.conv AS conv, m.seq AS seq, m.ts AS ts, m.role AS role, m.parts AS parts
            FROM messages m
            JOIN (SELECT conv, MAX(seq) AS max_seq FROM messages WHERE uid=? GROUP BY conv) t
              ON m.seq = t.max_seq
            ORDER BY m.seq DESC
            """,
            (uid,),
        ).fetchall()
        titles = {
            r["conv"]: r["title"]
            for r in self._conn.execute("SELECT conv, title FROM conv_titles WHERE uid=?", (uid,)).fetchall()
        }
        out: list[dict[str, Any]] = []
        for row in rows:
            parts = _loads(row["parts"])
            preview = ""
            for part in parts:
                if part.get("type") == PART_TEXT:
                    preview = str(part.get("text", ""))[:120]
                    break
                if part.get("type") == PART_IMAGE:
                    preview = "[图片]"
                    break
                if part.get("type") == PART_RECORD:
                    preview = "[语音]"
                    break
            out.append(
                {
                    "conv": row["conv"],
                    "last_seq": row["seq"],
                    "ts": row["ts"],
                    "role": row["role"],
                    "preview": preview,
                    "title": titles.get(row["conv"], ""),
                }
            )
        return out

    async def conversations(self, uid: str) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._conversations_sync, uid)

    def _recent_web_sync(self, conv: str, limit: int, max_chars: int) -> list[str]:
        assert self._conn is not None, "store 未初始化"
        rows = self._conn.execute(
            "SELECT parts FROM messages WHERE conv=? AND source='web' ORDER BY seq DESC LIMIT ?",
            (conv, max(1, min(int(limit or 20), 200))),
        ).fetchall()
        out: list[str] = []
        total = 0
        cap = max(200, min(int(max_chars or 6000), 50000))
        for row in rows:
            texts = [
                str(p.get("text") or "").strip()
                for p in _loads(row["parts"])
                if p.get("type") == PART_TEXT and str(p.get("text") or "").strip()
            ]
            text = "\n".join(texts)
            if not text:
                continue
            remaining = cap - total
            if remaining <= 0:
                break
            if len(text) > remaining:
                text = text[:remaining]
            out.append(text)
            total += len(text)
            if total >= cap:
                break
        return out

    async def recent_web(self, conv: str, limit: int = 20, max_chars: int = 6000) -> list[str]:
        """该会话里 source=web 的最近文本片段（供 QQ 出口检查用）。"""
        return await asyncio.to_thread(self._recent_web_sync, conv, limit, max_chars)

    def _since_sync(self, conv: str, last_seq: int, limit: int) -> list[dict[str, Any]]:
        assert self._conn is not None, "store 未初始化"
        rows = self._conn.execute(
            "SELECT * FROM messages WHERE conv=? AND seq>? ORDER BY seq ASC LIMIT ?",
            (conv, last_seq, limit),
        ).fetchall()
        return [_row_to_message(r) for r in rows]

    async def since(self, conv: str, last_seq: int, limit: int = 500) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._since_sync, conv, int(last_seq), limit)

    def _max_seq_sync(self, conv: str) -> int:
        assert self._conn is not None, "store 未初始化"
        row = self._conn.execute("SELECT MAX(seq) AS m FROM messages WHERE conv=?", (conv,)).fetchone()
        return int(row["m"] or 0)

    async def max_seq(self, conv: str) -> int:
        return await asyncio.to_thread(self._max_seq_sync, conv)

    def _drop_conv_sync(self, uid: str, conv: str, keep_seq: int | None) -> list[str]:
        assert self._conn is not None, "store 未初始化"
        if keep_seq is None:
            rows = self._conn.execute("SELECT parts FROM messages WHERE uid=? AND conv=?", (uid, conv)).fetchall()
            self._conn.execute("DELETE FROM messages WHERE uid=? AND conv=?", (uid, conv))
        else:
            rows = self._conn.execute(
                "SELECT parts FROM messages WHERE uid=? AND conv=? AND seq< ?", (uid, conv, keep_seq)
            ).fetchall()
            self._conn.execute("DELETE FROM messages WHERE uid=? AND conv=? AND seq< ?", (uid, conv, keep_seq))
        # 整条会话被删掉时，标题也一起清掉
        if keep_seq is None:
            self._conn.execute("DELETE FROM conv_titles WHERE uid=? AND conv=?", (uid, conv))
        self._conn.commit()
        orphans: list[str] = []
        for row in rows:
            for part in _loads(row["parts"]):
                if part.get("type") in (PART_IMAGE, PART_RECORD) and part.get("media_id"):
                    orphans.append(str(part["media_id"]))
        return orphans

    async def drop_conversation(self, uid: str, conv: str, keep_seq: int | None = None) -> list[str]:
        """删除会话（或保留 keep_seq 之后的部分），返回可回收的 media_id。"""
        return await asyncio.to_thread(self._drop_conv_sync, uid, conv, keep_seq)

    def _set_title_sync(self, uid: str, conv: str, title: str) -> None:
        assert self._conn is not None, "store 未初始化"
        title = (title or "").strip()[:120]
        if title:
            self._conn.execute(
                "INSERT INTO conv_titles(uid, conv, title, updated_ts) VALUES(?,?,?,?) "
                "ON CONFLICT(uid, conv) DO UPDATE SET title=excluded.title, updated_ts=excluded.updated_ts",
                (uid, conv, title, int(time.time() * 1000)),
            )
        else:
            self._conn.execute("DELETE FROM conv_titles WHERE uid=? AND conv=?", (uid, conv))
        self._conn.commit()

    async def set_title(self, uid: str, conv: str, title: str) -> None:
        """重命名会话；传空字符串等于恢复成用首条消息做标题。"""
        await asyncio.to_thread(self._set_title_sync, uid, conv, title)

    def _ensure_title_sync(self, uid: str, conv: str, title: str) -> None:
        assert self._conn is not None, "store 未初始化"
        title = (title or "").strip()[:120]
        if not title:
            return
        self._conn.execute(
            "INSERT INTO conv_titles(uid, conv, title, updated_ts) VALUES(?,?,?,?) "
            "ON CONFLICT(uid, conv) DO NOTHING",
            (uid, conv, title, int(time.time() * 1000)),
        )
        self._conn.commit()

    async def ensure_title(self, uid: str, conv: str, title: str) -> None:
        """只在会话还没有标题时写入，不覆盖用户改名。"""
        await asyncio.to_thread(self._ensure_title_sync, uid, conv, title)

    # ---------- QQ 私聊同步 ----------

    def _list_qq_links_sync(self) -> dict[str, dict[str, Any]]:
        assert self._conn is not None, "store 未初始化"
        rows = self._conn.execute("SELECT * FROM qq_links").fetchall()
        # 只返回业务字段：updated_ts 不参与映射比较，否则每条消息都会被判成“变了”
        return {
            row["uid"]: {
                "uid": row["uid"],
                "conv": row["conv"],
                "platform_id": row["platform_id"],
                "session_id": row["session_id"],
                "umo": row["umo"],
                "bot_id": row["bot_id"] or "",
                "sender_name": row["sender_name"] or "",
            }
            for row in rows
        }

    async def list_qq_links(self) -> dict[str, dict[str, Any]]:
        return await asyncio.to_thread(self._list_qq_links_sync)

    def _upsert_qq_link_sync(
        self,
        uid: str,
        conv: str,
        platform_id: str,
        session_id: str,
        umo: str,
        bot_id: str = "",
        sender_name: str = "",
    ) -> None:
        assert self._conn is not None, "store 未初始化"
        self._conn.execute(
            "INSERT INTO qq_links(uid, conv, platform_id, session_id, umo, bot_id, sender_name, updated_ts) "
            "VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(uid) DO UPDATE SET conv=excluded.conv, platform_id=excluded.platform_id, "
            "session_id=excluded.session_id, umo=excluded.umo, bot_id=excluded.bot_id, "
            "sender_name=excluded.sender_name, updated_ts=excluded.updated_ts",
            (
                uid,
                conv,
                platform_id,
                session_id,
                umo,
                bot_id or "",
                sender_name or "",
                int(time.time() * 1000),
            ),
        )
        self._conn.commit()

    async def upsert_qq_link(
        self,
        uid: str,
        conv: str,
        platform_id: str,
        session_id: str,
        umo: str,
        bot_id: str = "",
        sender_name: str = "",
    ) -> None:
        await asyncio.to_thread(
            self._upsert_qq_link_sync, uid, conv, platform_id, session_id, umo, bot_id, sender_name
        )

    # ---------- 分支（Thread） ----------
    #
    # 分支完全存在插件自己的库里，不碰内核的 thread 表：
    # 一条分支 = (所属会话, 从哪条消息分出来, 选中的原文) + 后续若干条消息。

    def _create_thread_sync(
        self, uid: str, conv: str, parent_seq: int, selected_text: str, title: str
    ) -> dict[str, Any]:
        assert self._conn is not None, "store 未初始化"
        thread_id = uuid.uuid4().hex[:12]
        ts = int(time.time() * 1000)
        self._conn.execute(
            "INSERT INTO threads(id, uid, conv, parent_seq, selected_text, title, created_ts) "
            "VALUES(?,?,?,?,?,?,?)",
            (thread_id, uid, conv, parent_seq, selected_text, title[:120], ts),
        )
        self._conn.commit()
        return {
            "id": thread_id,
            "conv": conv,
            "parent_seq": parent_seq,
            "selected_text": selected_text,
            "title": title[:120],
            "created_ts": ts,
        }

    async def create_thread(
        self, uid: str, conv: str, parent_seq: int, selected_text: str, title: str = ""
    ) -> dict[str, Any]:
        async with self._lock:
            return await asyncio.to_thread(
                self._create_thread_sync, uid, conv, parent_seq, selected_text, title
            )

    def _threads_sync(self, uid: str, conv: str) -> list[dict[str, Any]]:
        assert self._conn is not None, "store 未初始化"
        rows = self._conn.execute(
            "SELECT * FROM threads WHERE uid=? AND conv=? ORDER BY created_ts ASC",
            (uid, conv),
        ).fetchall()
        return [dict(r) for r in rows]

    async def threads(self, uid: str, conv: str) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._threads_sync, uid, conv)

    def _thread_sync(self, uid: str, thread_id: str) -> dict[str, Any] | None:
        assert self._conn is not None, "store 未初始化"
        row = self._conn.execute(
            "SELECT * FROM threads WHERE id=? AND uid=?", (thread_id, uid)
        ).fetchone()
        if not row:
            return None
        return dict(row)

    async def thread(self, uid: str, thread_id: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._thread_sync, uid, thread_id)

    def _append_thread_sync(
        self, thread_id: str, role: str, parts: list[dict[str, Any]]
    ) -> dict[str, Any]:
        assert self._conn is not None, "store 未初始化"
        ts = int(time.time() * 1000)
        cur = self._conn.execute(
            "INSERT INTO thread_messages(thread_id, role, parts, ts) VALUES(?,?,?,?)",
            (thread_id, role, _dumps(parts), ts),
        )
        self._conn.commit()
        return {
            "seq": int(cur.lastrowid),
            "thread_id": thread_id,
            "role": role,
            "parts": parts,
            "ts": ts,
        }

    async def append_thread(
        self, thread_id: str, role: str, parts: list[dict[str, Any]]
    ) -> dict[str, Any]:
        parts = [p for p in parts if isinstance(p, dict) and p.get("type") in ALLOWED_PARTS]
        if not parts:
            raise ValueError("消息内容为空")
        async with self._lock:
            return await asyncio.to_thread(self._append_thread_sync, thread_id, role, parts)

    def _thread_messages_sync(self, thread_id: str) -> list[dict[str, Any]]:
        assert self._conn is not None, "store 未初始化"
        rows = self._conn.execute(
            "SELECT * FROM thread_messages WHERE thread_id=? ORDER BY seq ASC", (thread_id,)
        ).fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "seq": r["seq"],
                    "thread_id": r["thread_id"],
                    "role": r["role"],
                    "parts": _loads(r["parts"]),
                    "ts": r["ts"],
                }
            )
        return out

    async def thread_messages(self, thread_id: str) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._thread_messages_sync, thread_id)

    def _delete_thread_sync(self, uid: str, thread_id: str) -> bool:
        assert self._conn is not None, "store 未初始化"
        row = self._conn.execute(
            "SELECT id FROM threads WHERE id=? AND uid=?", (thread_id, uid)
        ).fetchone()
        if not row:
            return False
        self._conn.execute("DELETE FROM thread_messages WHERE thread_id=?", (thread_id,))
        self._conn.execute("DELETE FROM threads WHERE id=?", (thread_id,))
        self._conn.commit()
        return True

    async def delete_thread(self, uid: str, thread_id: str) -> bool:
        async with self._lock:
            return await asyncio.to_thread(self._delete_thread_sync, uid, thread_id)

    # ---------- 媒体 ----------

    async def save_media(self, data: bytes, mime: str = "") -> dict[str, str]:
        mime = (mime or "").split(";")[0].strip().lower()
        if not mime or mime not in _EXT_BY_MIME:
            sniffed = sniff_media_mime(data)
            if sniffed:
                mime = sniffed
        ext = _EXT_BY_MIME.get(mime, "")
        if not ext:
            ext = "bin"
        name = f"{uuid.uuid4().hex}.{ext}"
        path = self.media_dir / name
        await asyncio.to_thread(path.write_bytes, data)
        return {"media_id": name, "mime": mime or _MIME_BY_EXT.get(ext, "application/octet-stream")}

    async def read_media(self, media_id: str) -> tuple[bytes, str] | None:
        safe = Path(media_id).name
        if not safe or safe != media_id or ".." in safe:
            return None
        path = self.media_dir / safe
        try:
            data = await asyncio.to_thread(path.read_bytes)
        except OSError:
            return None
        ext = safe.rsplit(".", 1)[-1].lower()
        mime = _MIME_BY_EXT.get(ext, "application/octet-stream")
        if mime == "application/octet-stream":
            sniffed = sniff_media_mime(data)
            if sniffed:
                mime = sniffed
        return data, mime

    async def delete_media(self, media_id: str) -> None:
        safe = Path(media_id).name
        if not safe or safe != media_id:
            return
        try:
            await asyncio.to_thread((self.media_dir / safe).unlink)
        except OSError:
            pass