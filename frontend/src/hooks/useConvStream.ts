import { useCallback, useEffect, useRef, useState } from 'react';
import type { Delta, Message } from '@/lib/api';

export type ConnState = 'connecting' | 'open' | 'closed';

type Options = {
  conv: string;
  initialSeq: number;
  onMessage: (msg: Message) => void;
  onDelta?: (delta: Delta) => void;
  onStreamEnd?: (streamId: string) => void;
  /** 内核换了会话（例如执行了 /new）：切到 conv */
  onConvSwitch?: (payload: { uid: string; conv: string; old_conv?: string }) => void;
  onUnauthorized: () => void;
};

/**
 * 会话级 SSE。断线自动重连，每次带 last_seq —— 服务端先回放 seq > last_seq 的消息，
 * 再进实时流，所以不丢也不重。
 */
export function useConvStream({
  conv,
  initialSeq,
  onMessage,
  onDelta,
  onStreamEnd,
  onConvSwitch,
  onUnauthorized,
}: Options) {
  const [state, setState] = useState<ConnState>('connecting');
  const lastSeq = useRef(initialSeq);
  const esRef = useRef<EventSource | null>(null);
  const timer = useRef<number | null>(null);
  const retry = useRef(0);
  const closed = useRef(false);
  const handlers = useRef({ onMessage, onDelta, onStreamEnd, onConvSwitch, onUnauthorized });
  handlers.current = { onMessage, onDelta, onStreamEnd, onConvSwitch, onUnauthorized };

  const bump = useCallback((seq: number) => {
    if (typeof seq === 'number' && seq > lastSeq.current) lastSeq.current = seq;
  }, []);

  useEffect(() => {
    closed.current = false;
    retry.current = 0;
    lastSeq.current = initialSeq;

    const open = () => {
      if (closed.current) return;
      setState('connecting');
      const q = new URLSearchParams({
        conv,
        last_seq: String(lastSeq.current),
        t: String(Date.now()),
      });
      const es = new EventSource(`/api/events?${q.toString()}`, { withCredentials: true });
      esRef.current = es;

      es.addEventListener('ready', (ev) => {
        retry.current = 0;
        setState('open');
        try {
          const payload = JSON.parse((ev as MessageEvent).data);
          bump(payload.last_seq);
        } catch {
          /* 忽略坏帧 */
        }
      });

      es.addEventListener('message', (ev) => {
        try {
          const msg = JSON.parse((ev as MessageEvent).data) as Message;
          bump(msg.seq);
          handlers.current.onMessage(msg);
        } catch {
          /* 单条坏数据不该断开连接 */
        }
      });

      es.addEventListener('delta', (ev) => {
        try {
          handlers.current.onDelta?.(JSON.parse((ev as MessageEvent).data) as Delta);
        } catch {
          /* 坏帧忽略 */
        }
      });

      es.addEventListener('stream_end', (ev) => {
        try {
          const payload = JSON.parse((ev as MessageEvent).data) as { stream_id: string };
          handlers.current.onStreamEnd?.(payload.stream_id);
        } catch {
          /* 坏帧忽略 */
        }
      });

      // 跨会话通知：内核 /new 之后新会话还没有订阅者，只能靠全局广播
      es.addEventListener('conv_switch', (ev) => {
        try {
          const payload = JSON.parse((ev as MessageEvent).data) as {
            uid: string;
            conv: string;
            old_conv?: string;
          };
          handlers.current.onConvSwitch?.(payload);
        } catch {
          /* 坏帧忽略 */
        }
      });

      es.onerror = () => {
        es.close();
        esRef.current = null;
        setState('closed');
        if (closed.current) return;
        const delay = Math.min(8000, 500 * 2 ** retry.current);
        retry.current += 1;
        timer.current = window.setTimeout(() => {
          void probe();
        }, delay);
      };
    };

    const probe = async () => {
      if (closed.current) return;
      try {
        const res = await fetch('/api/me', { credentials: 'same-origin' });
        if (res.status === 401 || res.status === 403) {
          handlers.current.onUnauthorized();
          return;
        }
      } catch {
        /* 网络还没恢复，继续退避 */
      }
      open();
    };

    open();

    return () => {
      closed.current = true;
      if (timer.current !== null) window.clearTimeout(timer.current);
      esRef.current?.close();
      esRef.current = null;
    };
  }, [conv, initialSeq, bump]);

  return { state, bump };
}
