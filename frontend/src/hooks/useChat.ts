import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  api,
  defaultConvId,
  newConvId,
  rememberConv,
  type Conversation,
  type Delta,
  type Me,
  type Message,
  type ProfileState,
  type SendOptions,
} from '@/lib/api';
import { useConvStream, type ConnState } from './useConvStream';

/**
 * 等待占位的兜底时长。正常情况轮不到它：有内容的增量、正式回复、发送失败都会先撤掉占位。
 * 它只兜「内核既不回消息也不报错」这种静默卡住的情况。
 */
const PENDING_TIMEOUT_MS = 180_000;

export type ChatState = {
  me: Me | null;
  loading: boolean;
  conv: string;
  messages: Message[];
  conversations: Conversation[];
  sending: boolean;
  /** 已发出问题、模型还没开始回应：界面显示等待动画 */
  pendingReply: boolean;
  /** 在模型回复过程中插话的消息 seq（等它自己的回复开始后自动消失） */
  interjections: Set<number>;
  connected: ConnState;
  hasMore: boolean;
  loadingMore: boolean;
  maxUploadMb: number;
  pluginVersion: string;
  signedIn: boolean;
};

export function useChat() {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [conv, setConv] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [sending, setSending] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [maxUploadMb, setMaxUploadMb] = useState(16);
  const [pluginVersion, setPluginVersion] = useState('—');
  const [profiles, setProfiles] = useState<ProfileState | null>(null);
  /** 配置请求序号：快速切会话时丢弃过期响应 */
  const profileReq = useRef(0);
  const [streamSeq, setStreamSeq] = useState(0);
  const [deltas, setDeltas] = useState<Delta[]>([]);
  const [pendingReply, setPendingReply] = useState(false);
  const [interjections, setInterjections] = useState<Set<number>>(new Set());
  const seen = useRef<Set<number>>(new Set());
  /**
   * 等待占位：发出问题那一刻就挂上，模型开始回应（有内容的增量 / 正式消息 /
   * 发送失败 / 超时）才撤。afterSeq 是「我这次提问的 seq」，比它大的 bot 消息
   * 才算回应，避免重连回放出来的旧消息把占位提前撤掉。
   */
  const pending = useRef<{ active: boolean; afterSeq: number }>({ active: false, afterSeq: 0 });
  const pendingTimer = useRef<number | null>(null);
  /** 已经见过的最新 seq，发消息时用它划出「之后的才算回复」的分界线 */
  const latestSeq = useRef(0);

  const clearPending = useCallback(() => {
    if (pendingTimer.current !== null) {
      window.clearTimeout(pendingTimer.current);
      pendingTimer.current = null;
    }
    if (!pending.current.active) return;
    pending.current.active = false;
    setPendingReply(false);
  }, []);

  const startPending = useCallback(() => {
    pending.current = { active: true, afterSeq: latestSeq.current };
    setPendingReply(true);
    if (pendingTimer.current !== null) window.clearTimeout(pendingTimer.current);
    // 兜底：内核既不回消息也不报错时，别让占位一直转下去
    pendingTimer.current = window.setTimeout(clearPending, PENDING_TIMEOUT_MS);
  }, [clearPending]);

  // 卸载时把兜底定时器清掉
  useEffect(
    () => () => {
      if (pendingTimer.current !== null) window.clearTimeout(pendingTimer.current);
    },
    [],
  );

  const onDelta = useCallback(
    (delta: Delta) => {
      // 增量里只要有正文 / 思考 / 工具，就说明回复气泡已经在渲染，占位撤掉。
      // 只有 token 统计（usage）的增量不算：那种气泡没有任何「在想」的提示。
      if (delta.parts.some((p) => p.type !== 'usage')) clearPending();
      setDeltas((prev) => {
        const i = prev.findIndex((d) => d.stream_id === delta.stream_id);
        if (i === -1) return [...prev, delta];
        const next = [...prev];
        next[i] = delta;
        return next;
      });
    },
    [clearPending],
  );

  const onStreamEnd = useCallback(
    (streamId: string) => {
      clearPending();
      // 等正式消息进来后再撤；这里只标记，落库消息的 seq 到达时由 push 清掉
      setDeltas((prev) => prev.filter((d) => d.stream_id !== streamId));
    },
    [clearPending],
  );

  const push = useCallback(
    (msg: Message) => {
      latestSeq.current = Math.max(latestSeq.current, msg.seq);
      // 这次提问的回复到了（出错时内核也会回一条提示）：占位撤掉
      if (msg.role === 'bot' && pending.current.active && msg.seq > pending.current.afterSeq) {
        clearPending();
      }
      // 这条回复已经答到这里了，之前的插话标记可以撤掉
      if (msg.role === 'bot') {
        setInterjections((prev) => {
          if (!prev.size) return prev;
          const next = new Set(prev);
          let changed = false;
          for (const seq of prev) {
            if (seq < msg.seq) {
              next.delete(seq);
              changed = true;
            }
          }
          return changed ? next : prev;
        });
      }
      setMessages((prev) => {
        if (seen.current.has(msg.seq)) return prev;
        seen.current.add(msg.seq);
        const next = [...prev, msg];
        next.sort((a, b) => a.seq - b.seq);
        return next;
      });
    },
    [clearPending],
  );

  const refreshConversations = useCallback(async () => {
    try {
      const res = await api.conversations();
      setConversations(res.items);
    } catch {
      /* 侧栏失败不影响主流程 */
    }
  }, []);

  const openConversation = useCallback(
    async (next: string) => {
      seen.current = new Set();
      clearPending();
      setMessages([]);
      setDeltas([]);
      setHasMore(false);
      setConv(next);
      setProfiles(null);
      const profileSeq = ++profileReq.current;
      if (me?.uid) rememberConv(me.uid, next);
      try {
        const res = await api.messages(next, undefined, 50);
        for (const m of res.items) {
          if (!seen.current.has(m.seq)) {
            seen.current.add(m.seq);
            setMessages((prev) => [...prev, m].sort((a, b) => a.seq - b.seq));
          }
        }
        setHasMore(res.has_more);
        setStreamSeq(res.items.at(-1)?.seq ?? 0);
        latestSeq.current = res.items.at(-1)?.seq ?? 0;
      } catch {
        setStreamSeq(0);
        latestSeq.current = 0;
      }
      void refreshConversations();
      // 人格随会话变，切会话后重新取一次
      void api
        .me(next)
        .then(setMe)
        .catch(() => {});
      // 配置文件按会话独立，切会话后重新取；失败就隐藏入口，不影响聊天
      void api
        .profiles(next)
        .then((res) => {
          if (profileReq.current === profileSeq) setProfiles(res);
        })
        .catch(() => {
          if (profileReq.current === profileSeq) setProfiles(null);
        });
    },
    [refreshConversations, clearPending, me?.uid],
  );

  const boot = useCallback(async () => {
    setLoading(true);
    try {
      const meRes = await api.me();
      setMe(meRes);
      const cfg = await api.publicConfig().catch(() => ({ max_upload_mb: 16, platform: 'webchat_bind', version: '—' }));
      setMaxUploadMb(cfg.max_upload_mb || 16);
      setPluginVersion(cfg.version || '—');
      await openConversation(defaultConvId(meRes.uid));
    } catch {
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, [openConversation]);

  useEffect(() => {
    void boot();
  }, [boot]);

  const { state: connected, bump } = useConvStream({
    conv,
    initialSeq: streamSeq,
    onMessage: push,
    onDelta,
    onStreamEnd,
    // 内核执行了 /new 之类：只切自己的会话，别的账号的通知忽略
    onConvSwitch: (payload) => {
      if (!payload.conv || (me?.uid && payload.uid !== me.uid)) return;
      void openConversation(payload.conv);
    },
    onUnauthorized: () => setMe(null),
  });

  const send = useCallback(
    async (text: string, opts: SendOptions = {}) => {
      const body = text.trim();
      const hasMedia = (opts.images?.length ?? 0) + (opts.records?.length ?? 0) > 0;
      if ((!body && !hasMedia) || sending) return;
      // 「插话」：当前这条回复还在等待/输出，消息会排到它后面处理
      const duringReply = deltas.length > 0 || pending.current.active;
      setSending(true);
      // 立刻显示等待动画：不等 POST 返回，更不等第一个 token
      startPending();
      try {
        const res = await api.send(conv, body, opts);
        latestSeq.current = Math.max(latestSeq.current, res.seq);
        pending.current.afterSeq = latestSeq.current;
        if (duringReply) {
          setInterjections((prev) => new Set(prev).add(res.seq));
        }
        bump(res.seq);
        void refreshConversations();
      } catch (err) {
        clearPending();
        throw err;
      } finally {
        setSending(false);
      }
    },
    [conv, sending, deltas.length, bump, refreshConversations, startPending, clearPending],
  );

  const loadOlder = useCallback(async () => {
    if (loadingMore || !hasMore) return;
    const oldest = messages[0]?.seq;
    if (!oldest) return;
    setLoadingMore(true);
    try {
      const res = await api.messages(conv, oldest, 50);
      setMessages((prev) => {
        const map = new Map<number, Message>();
        for (const m of [...res.items, ...prev]) map.set(m.seq, m);
        return [...map.values()].sort((a, b) => a.seq - b.seq);
      });
      for (const m of res.items) seen.current.add(m.seq);
      setHasMore(res.has_more);
    } finally {
      setLoadingMore(false);
    }
  }, [conv, hasMore, loadingMore, messages]);

  const login = useCallback(
    async (account: string, password: string) => {
      await api.login(account, password);
      await boot();
    },
    [boot],
  );

  const refreshMe = useCallback(async (convId?: string) => {
    const meRes = await api.me(convId);
    setMe(meRes);
    return meRes;
  }, []);

  const refreshProfiles = useCallback(async () => {
    if (!conv) return;
    const seq = ++profileReq.current;
    const res = await api.profiles(conv);
    if (profileReq.current === seq) setProfiles(res);
  }, [conv]);

  const applyProfile = useCallback(
    async (id: string) => {
      if (!conv) throw new Error('还没有选择会话');
      const res = await api.setProfile(conv, id);
      setProfiles((prev) => (prev ? { ...prev, selected: res.selected } : prev));
      // 配置可能带不同人格，顺手刷新一次标题
      void api.me(conv).then(setMe).catch(() => {});
    },
    [conv],
  );

  const logout = useCallback(async () => {
    await api.logout().catch(() => {});
    setMe(null);
    setMessages([]);
    setDeltas([]);
    setConversations([]);
    setProfiles(null);
    profileReq.current += 1;
    seen.current = new Set();
    latestSeq.current = 0;
    clearPending();
  }, [clearPending]);

  const createConversation = useCallback(async () => {
    if (!me) return;
    const fresh = newConvId(me.uid);
    await openConversation(fresh);
  }, [me, openConversation]);

  const renameConversation = useCallback(
    async (convId: string, title: string) => {
      await api.renameConversation(convId, title);
      await refreshConversations();
    },
    [refreshConversations],
  );

  const deleteConversation = useCallback(
    async (convId: string) => {
      await api.deleteConversation(convId);
      // 删掉的正是当前会话：开一个新的，避免停留在已不存在的对话上
      if (convId === conv && me) {
        await openConversation(newConvId(me.uid));
      } else {
        await refreshConversations();
      }
    },
    [openConversation, refreshConversations, me, conv],
  );

  return useMemo(
    () => ({
      me,
      loading,
      conv,
      messages,
      deltas,
      conversations,
      sending,
      pendingReply,
      interjections,
      connected,
      hasMore,
      loadingMore,
      maxUploadMb,
      pluginVersion,
      profiles,
      signedIn: !!me,
      send,
      loadOlder,
      refreshMe,
      login,
      logout,
      openConversation,
      createConversation,
      renameConversation,
      deleteConversation,
      refreshProfiles,
      applyProfile,
    }),
    [
      me,
      loading,
      conv,
      messages,
      deltas,
      conversations,
      sending,
      pendingReply,
      interjections,
      connected,
      hasMore,
      loadingMore,
      maxUploadMb,
      pluginVersion,
      profiles,
      refreshMe,
      send,
      loadOlder,
      login,
      logout,
      openConversation,
      createConversation,
      renameConversation,
      deleteConversation,
      refreshProfiles,
      applyProfile,
    ],
  );
}

export type Chat = ReturnType<typeof useChat>;