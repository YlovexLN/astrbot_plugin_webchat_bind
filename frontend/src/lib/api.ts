export type Part =
  | { type: 'text'; text: string }
  | { type: 'image'; media_id: string; mime?: string }
  | { type: 'record'; media_id: string; mime?: string }
  | { type: 'reasoning'; text: string }
  | { type: 'tool'; name: string; args?: string; status?: string; result?: string }
  | {
      type: 'usage';
      model?: string;
      input?: number;
      output?: number;
      total?: number;
      /** 命中缓存的输入 token */
      cached?: number;
      /** 未命中缓存的输入 token */
      other?: number;
      duration?: number | null;
      first_token?: number | null;
    };

/** 流式增量：同一 stream_id 反复覆盖，只是预览，不落库 */
export type Delta = {
  conv: string;
  uid: string;
  stream_id: string;
  parts: Part[];
  ts: number;
};

export type Command = { name: string; args?: string; desc: string; group?: string };

export type Message = {
  seq: number;
  uid: string;
  conv: string;
  role: 'user' | 'bot' | string;
  parts: Part[];
  ts: number;
  msg_id?: string | null;
  /** qq = 从 QQ 私聊镜像来的消息；web = Web 端产生 */
  source?: 'qq' | 'web';
};

export type Conversation = {
  /** 用户自定义标题，空表示用首条消息自动生成 */
  title?: string;
  /** qq = 从 QQ 私聊镜像过来的会话 */
  source?: 'qq' | 'web';
  conv: string;
  last_seq: number;
  ts: number;
  role: string;
  preview: string;
};

export type Thread = {
  id: string;
  conv: string;
  parent_seq: number;
  selected_text: string;
  title: string;
  created_ts: number;
};

export type ThreadMessage = {
  seq: number;
  thread_id: string;
  role: 'user' | 'bot';
  parts: Part[];
  ts: number;
};

export type ConfigProfile = { id: string; name: string };

/** AstrBot 配置文件（profile）列表与当前会话生效项 */
export type ProfileState = {
  supported: boolean;
  items: ConfigProfile[];
  selected: ConfigProfile | null;
};

export type Me = {
  uid: string;
  name: string;
  account: string;
  /** 这条会话真正使用的 umo（QQ 私聊会话是 QQ 的 umo） */
  umo?: string;
  /** qq = 这条会话与 QQ 私聊共用上下文 */
  source?: 'qq' | 'web';
  /** 这条会话生效的 persona id（内核未提供时为 null） */
  persona_id?: string | null;
  persona_name?: string | null;
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    credentials: 'same-origin',
    headers: init.body ? { 'Content-Type': 'application/json' } : undefined,
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body && typeof body.error === 'string') detail = body.error;
    } catch {
      /* 非 JSON 响应就用状态文本 */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export type SendOptions = { quote?: { seq: number; selectedText?: string }; images?: string[]; records?: string[] };

export const api = {
  me: (conv?: string) => request<Me>(conv ? `/api/me?conv=${encodeURIComponent(conv)}` : '/api/me'),
  login: (account: string, password: string) =>
    request<{ uid: string; name: string }>('/api/login', {
      method: 'POST',
      body: JSON.stringify({ account, password }),
    }),
  logout: () => request<{ ok: boolean }>('/api/logout', { method: 'POST' }),
  publicConfig: () => request<{ max_upload_mb: number; platform: string; version?: string }>('/api/config'),
  profiles: (conv: string) =>
    request<ProfileState>(`/api/config/profile?conv=${encodeURIComponent(conv)}`),
  setProfile: (conv: string, id: string) =>
    request<{ ok: boolean; selected: ConfigProfile }>('/api/config/profile', {
      method: 'POST',
      body: JSON.stringify({ conv, id }),
    }),
  commands: (q = '') => request<{ items: Command[] }>(`/api/commands?q=${encodeURIComponent(q)}`),
  updateAccount: (payload: {
    current_password: string;
    new_password?: string;
    uid?: string;
    nickname?: string;
  }) =>
    request<{ ok: boolean; account: string; uid: string; name: string }>('/api/account', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  conversations: () => request<{ items: Conversation[] }>('/api/conversations'),
  renameConversation: (conv: string, title: string) =>
    request<{ ok: boolean; conv: string; title: string }>('/api/conversations/rename', {
      method: 'POST',
      body: JSON.stringify({ conv, title }),
    }),
  createThread: (payload: { conv: string; parent_seq: number; selected_text: string; title?: string }) =>
    request<Thread>('/api/threads', { method: 'POST', body: JSON.stringify(payload) }),
  threads: (conv: string) => request<{ items: Thread[] }>(`/api/threads?conv=${encodeURIComponent(conv)}`),
  threadMessages: (threadId: string) =>
    request<{ thread: Thread; items: ThreadMessage[] }>(
      `/api/threads/messages?thread_id=${encodeURIComponent(threadId)}`,
    ),
  postThreadMessage: (threadId: string, text: string) =>
    request<{ seq: number; ts: number; thread_id: string }>('/api/threads/messages', {
      method: 'POST',
      body: JSON.stringify({ thread_id: threadId, text }),
    }),
  deleteThread: (threadId: string) =>
    request<{ ok: boolean }>(`/api/threads?thread_id=${encodeURIComponent(threadId)}`, { method: 'DELETE' }),
  deleteConversation: (conv: string) =>
    request<{ ok: boolean }>(`/api/conversations?conv=${encodeURIComponent(conv)}`, { method: 'DELETE' }),
  messages: (conv: string, beforeSeq?: number, limit = 50) => {
    const q = new URLSearchParams({ conv, limit: String(limit) });
    if (beforeSeq) q.set('before_seq', String(beforeSeq));
    return request<{ items: Message[]; has_more: boolean }>(`/api/messages?${q.toString()}`);
  },
  send: (conv: string, text: string, opts: SendOptions = {}) =>
    request<{ seq: number; ts: number }>('/api/messages', {
      method: 'POST',
      body: JSON.stringify({ conv, text, ...opts }),
    }),
};

export function mediaUrl(mediaId: string): string {
  return `/media/${encodeURIComponent(mediaId)}`;
}

export function partText(parts: Part[]): string {
  return parts
    .filter((p) => p.type === 'text' || p.type === 'image' || p.type === 'record')
    .map((p) => (p.type === 'text' ? (p as { text: string }).text : p.type === 'image' ? '[图片]' : '[语音]'))
    .join(' ')
    .trim();
}

export function isCommand(text: string): boolean {
  return (text || '').trim().startsWith('/');
}

export function formatTime(ts: number): string {
  const d = new Date(ts);
  const now = new Date();
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  if (d.toDateString() === now.toDateString()) return `${hh}:${mm}`;
  const md = `${d.getMonth() + 1}月${d.getDate()}日`;
  return d.getFullYear() === now.getFullYear() ? `${md} ${hh}:${mm}` : `${d.getFullYear()}/${md} ${hh}:${mm}`;
}

const CONV_KEY = 'wcb.conv';

/** 记住当前会话，下次打开页面直接回到这里 */
export function rememberConv(uid: string, conv: string): void {
  try {
    if (uid && conv) localStorage.setItem(`${CONV_KEY}.${uid}`, conv);
  } catch {
    /* 隐私模式下 localStorage 可能不可用，忽略 */
  }
}

export function defaultConvId(uid: string): string {
  const key = `${CONV_KEY}.${uid}`;
  const existing = localStorage.getItem(key);
  if (existing && /^[A-Za-z0-9_-]{1,32}$/.test(existing)) return existing;
  const fresh = `w${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;
  localStorage.setItem(key, fresh);
  return fresh;
}

export function newConvId(uid: string): string {
  const key = `${CONV_KEY}.${uid}`;
  const fresh = `w${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;
  localStorage.setItem(key, fresh);
  return fresh;
}