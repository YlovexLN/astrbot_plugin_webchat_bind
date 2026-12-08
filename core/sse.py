"""SSE 广播与回放。

- 每个会话维护一份最近 N 条消息的内存环，断线重连带 last_seq 时先回放再进实时流
- 多个标签页共享同一个 uid：用 dict[conv, set[StreamResponse]] 广播
- 推送失败（客户端已断）的流会被顺手剔除，不会拖垮别的订阅者
"""

from __future__ import annotations

import asyncio
import collections
import json
from typing import Any, Iterable

from aiohttp import web

PING_INTERVAL = 15.0
REPLAY_LIMIT = 500


def _frame(event: str, data: dict[str, Any]) -> bytes:
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {body}\n\n".encode("utf-8")


class Broadcaster:
    def __init__(self, logger) -> None:
        self.logger = logger
        self._subs: dict[str, set[web.StreamResponse]] = {}
        self._ring: dict[str, collections.deque[dict[str, Any]]] = {}
        self._tasks: set[asyncio.Task] = set()

    # ---------- 订阅 ----------

    def subscribe(self, conv: str, response: web.StreamResponse) -> None:
        self._subs.setdefault(conv, set()).add(response)

    def unsubscribe(self, conv: str, response: web.StreamResponse) -> None:
        bucket = self._subs.get(conv)
        if not bucket:
            return
        bucket.discard(response)
        if not bucket:
            self._subs.pop(conv, None)

    def subscriber_count(self, conv: str | None = None) -> int:
        if conv is not None:
            return len(self._subs.get(conv, ()))
        return sum(len(v) for v in self._subs.values())

    def publish_stream_end(self, conv: str, stream_id: str) -> None:
        bucket = self._subs.get(conv)
        if not bucket:
            return
        data = _frame("stream_end", {"conv": conv, "stream_id": stream_id})
        for stream in list(bucket):
            task = asyncio.create_task(self._safe_write(conv, stream, data))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def shutdown(self) -> None:
        streams = [s for bucket in self._subs.values() for s in bucket]
        self._subs.clear()
        for task in list(self._tasks):
            task.cancel()
        self._tasks.clear()
        for stream in streams:
            try:
                await stream.write_eof()
            except Exception:  # noqa: BLE001 - 关停阶段任何异常都不该外溢
                pass

    # ---------- 回放 ----------

    def ring_since(self, conv: str, last_seq: int) -> list[dict[str, Any]]:
        ring = self._ring.get(conv)
        if not ring:
            return []
        return [m for m in ring if int(m.get("seq") or 0) > last_seq]

    def ring_top(self, conv: str) -> int:
        ring = self._ring.get(conv)
        return int(ring[-1]["seq"]) if ring else 0

    def _remember(self, messages: Iterable[dict[str, Any]]) -> None:
        for msg in messages:
            conv = str(msg.get("conv") or "")
            if not conv:
                continue
            ring = self._ring.get(conv)
            if ring is None:
                ring = self._ring[conv] = collections.deque(maxlen=REPLAY_LIMIT)
            if ring and int(ring[-1]["seq"]) >= int(msg["seq"]):
                continue  # 已经在环里了
            ring.append(msg)
        if len(self._ring) > 512:  # 会话太多时丢掉最久没动静的那批
            for key in list(self._ring.keys())[:-256]:
                self._ring.pop(key, None)

    # ---------- 广播 ----------

    def publish_global(self, event: str, payload: dict[str, Any]) -> None:
        """推给所有在线连接（不区分会话）。

        用于「内核换了会话」这类跨会话通知：订阅是按 conv 分的，
        新会话还没有任何订阅者，必须走全局广播。
        """
        streams = [stream for bucket in self._subs.values() for stream in bucket]
        if not streams:
            return
        data = _frame(event, payload)
        for stream in streams:
            task = asyncio.create_task(self._safe_write("", stream, data))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    def publish(self, messages: list[dict[str, Any]], event: str = "message") -> None:
        """把新消息推给所有订阅者。同步方法：调用方（worker）负责不阻塞。

        event="delta" 表示流式增量：只推给前端，不进回放环（回放以落库的正式消息为准）。
        """
        if not messages:
            return
        if event == "message":
            self._remember(messages)
        for msg in messages:
            conv = str(msg.get("conv") or "")
            bucket = self._subs.get(conv)
            if not bucket:
                continue
            data = _frame(event, msg)
            for stream in list(bucket):
                task = asyncio.create_task(self._safe_write(conv, stream, data))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

    async def _safe_write(self, conv: str, stream: web.StreamResponse, data: bytes) -> None:
        try:
            await stream.write(data)
        except (ConnectionResetError, RuntimeError, asyncio.CancelledError):
            self.unsubscribe(conv, stream)
        except Exception as exc:  # noqa: BLE001
            self.logger.debug(f"[webchat_bind] SSE 写入失败，剔除订阅：{exc!r}")
            self.unsubscribe(conv, stream)


async def ping_loop(stream: web.StreamResponse, stop: asyncio.Event, logger) -> None:
    """15 秒一条注释帧保活；客户端断开后由外层 finally 置位 stop。"""
    try:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=PING_INTERVAL)
                break
            except asyncio.TimeoutError:
                await stream.write(b": ping\n\n")
    except (ConnectionResetError, RuntimeError, asyncio.CancelledError):
        pass
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"[webchat_bind] SSE ping 结束：{exc!r}")


def ready_frame(payload: dict[str, Any]) -> bytes:
    return _frame("ready", payload)
