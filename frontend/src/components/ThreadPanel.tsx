import { useCallback, useEffect, useRef, useState } from 'react';
import { Loader2, SendHorizontal, Trash2, X } from 'lucide-react';
import { api, partText, type Thread, type ThreadMessage } from '@/lib/api';
import { Markdown } from './Markdown';
import { Button } from '@/components/ui/button';
import { Separator } from '@/components/ui/separator';
import { cn } from '@/lib/utils';

/** 分支面板：从主对话里选中一段话另开的独立追问窗口。 */
export function ThreadPanel({
  thread,
  onClose,
  onDeleted,
}: {
  thread: Thread;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const [items, setItems] = useState<ThreadMessage[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const listRef = useRef<HTMLDivElement>(null);

  const scrollDown = useCallback(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, []);

  const load = useCallback(async () => {
    try {
      const res = await api.threadMessages(thread.id);
      setItems(res.items);
    } catch {
      setErr('加载分支失败');
    } finally {
      setLoading(false);
      requestAnimationFrame(scrollDown);
    }
  }, [thread.id, scrollDown]);

  useEffect(() => {
    void load();
  }, [load]);

  // 主对话里的回复落到分支后会通过事件刷新；这里轮询兜底，保证不会停在旧内容
  useEffect(() => {
    const timer = setInterval(() => {
      void api
        .threadMessages(thread.id)
        .then((res) => {
          if (res.items.length !== items.length) {
            setItems(res.items);
            requestAnimationFrame(scrollDown);
          }
        })
        .catch(() => {});
    }, 3000);
    return () => clearInterval(timer);
  }, [thread.id, items.length, scrollDown]);

  async function send() {
    const value = text.trim();
    if (!value || busy) return;
    setBusy(true);
    setErr('');
    setText('');
    try {
      await api.postThreadMessage(thread.id, value);
      // 乐观插入用户这条，回复由轮询补上
      setItems((prev) => [
        ...prev,
        { seq: Date.now(), thread_id: thread.id, role: 'user', parts: [{ type: 'text', text: value }], ts: Date.now() },
      ]);
      requestAnimationFrame(scrollDown);
    } catch {
      setErr('发送失败');
      setText(value);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="flex h-full min-h-0 w-full flex-col border-l border-border bg-card md:w-[26rem]">
      <header className="flex shrink-0 items-center gap-2 px-3 py-2.5">
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-semibold">分支追问</p>
          <p className="truncate text-[0.6875rem] text-muted-foreground">回复只留在这个分支里</p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="size-7 text-muted-foreground hover:text-destructive"
          aria-label="删除分支"
          title="删除分支"
          onClick={() => {
            void api.deleteThread(thread.id).then(onDeleted).catch(() => setErr('删除失败'));
          }}
        >
          <Trash2 className="size-3.5" strokeWidth={1.8} />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          className="size-7 text-muted-foreground"
          aria-label="关闭分支"
          title="关闭"
          onClick={onClose}
        >
          <X className="size-3.5" strokeWidth={1.9} />
        </Button>
      </header>
      <Separator />

      {thread.selected_text && (
        <blockquote className="mx-3 mt-3 shrink-0 border-l-2 border-border bg-muted/40 px-3 py-2 text-[0.6875rem] leading-relaxed text-muted-foreground">
          <span className="mb-1 block text-[0.625rem] tracking-wide opacity-70">选中的原文</span>
          <span className="line-clamp-4 whitespace-pre-wrap">{thread.selected_text}</span>
        </blockquote>
      )}

      <div ref={listRef} className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
        {loading && (
          <p className="flex items-center gap-1.5 text-[0.6875rem] text-muted-foreground">
            <Loader2 className="size-3 animate-spin" /> 加载中…
          </p>
        )}
        {!loading && items.length === 0 && (
          <p className="py-8 text-center text-[0.6875rem] text-muted-foreground">还没有追问，从下面开始聊</p>
        )}
        <div className="flex flex-col gap-3">
          {items.map((m) => (
            <div key={m.seq} className={cn('flex flex-col gap-1', m.role === 'user' ? 'items-end' : 'items-start')}>
              <div
                className={cn(
                  'max-w-full rounded-xl px-3 py-2 text-[0.8125rem] leading-[1.7]',
                  m.role === 'user'
                    ? 'bg-chat-user text-foreground'
                    : 'bg-chat-assistant px-0 text-foreground',
                )}
              >
                {m.role === 'bot' ? (
                  <Markdown text={partText(m.parts)} />
                ) : (
                  <span className="whitespace-pre-wrap [overflow-wrap:anywhere]">{partText(m.parts)}</span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {err && <p className="px-3 pb-1 text-[0.6875rem] text-destructive">{err}</p>}

      <div className="shrink-0 px-3 pb-3">
        <div className="flex items-end gap-2 rounded-xl border border-border bg-background px-2.5 py-2 focus-within:border-ring">
          <textarea
            rows={1}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void send();
              }
            }}
            placeholder="在这个分支里继续追问…"
            aria-label="分支输入框"
            className="max-h-32 min-h-[28px] flex-1 resize-none border-0 bg-transparent px-2 py-1 text-[0.8125rem] leading-[1.6] outline-none"
          />
          <Button
            type="button"
            size="icon"
            onClick={() => void send()}
            disabled={busy || !text.trim()}
            className="size-8 shrink-0 rounded-full"
            aria-label="发送"
          >
            <SendHorizontal className="size-4" strokeWidth={1.8} />
          </Button>
        </div>
      </div>
    </section>
  );
}
