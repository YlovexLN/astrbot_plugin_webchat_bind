import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDown, Menu, MessageSquare, Moon, Sun } from 'lucide-react';
import { partText, type Delta, type Message } from '@/lib/api';
import type { Chat } from '@/hooks/useChat';
import { Button } from '@/components/ui/button';
import { MessageItem } from './MessageItem';
import { PendingReply } from './PendingReply';
import { Composer, type ComposerHandle } from './Composer';
import { ConfigSwitcher } from './ConfigSwitcher';
import { SelectionPopup } from './SelectionPopup';
import { cn, type TokenUnit } from '@/lib/utils';

export function Thread({
  chat,
  onMenu,
  prefs,
  theme,
  onToggleTheme,
  onCreateThread,
}: {
  chat: Chat;
  onMenu?: () => void;
  prefs?: { showReasoning: boolean; showTools: boolean; tokenUnit?: TokenUnit };
  theme?: 'light' | 'dark';
  onToggleTheme?: () => void;
  onCreateThread?: (args: { seq: number; selectedText: string }) => void;
}) {
  const scroller = useRef<HTMLDivElement | null>(null);
  const content = useRef<HTMLDivElement | null>(null);
  const composer = useRef<ComposerHandle | null>(null);
  const [quote, setQuote] = useState<{ seq: number; text: string } | null>(null);
  const [atBottom, setAtBottom] = useState(true);
  // 跟随逻辑跑在 ResizeObserver / 滚动回调里，要拿最新值，所以另存一份 ref
  const atBottomRef = useRef(true);

  const markAtBottom = useCallback((next: boolean) => {
    atBottomRef.current = next;
    setAtBottom(next);
  }, []);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = 'smooth') => {
    const el = scroller.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior });
  }, []);

  /**
   * 内容高度一变就跟到底（流式增长、代码块/图片撑高、占位换成正式回复……）。
   *
   * 以前按「消息条数」判断要不要滚，漏掉了两件事：
   * 1. 等待占位（+1）换成正式回复（+1）时条数不变，可那一条比胶囊高得多；
   * 2. 同一条消息在流式过程中逐字变高，条数更是不变。
   * 结果就是回复跑到视口下面，而且间距一旦超过阈值，atBottom 变 false，后面全都不跟了。
   */
  useEffect(() => {
    const el = scroller.current;
    const box = content.current;
    if (!el || !box) return;
    const ro = new ResizeObserver(() => {
      if (!atBottomRef.current) return;
      el.scrollTop = el.scrollHeight;
    });
    ro.observe(box);
    // 手机端：输入法弹起/收起、地址栏收放只改变容器高度，内容高度不变，
    // 而且不会触发滚动事件 —— 只观察内容的话 atBottom 会一直是过期值。
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  /** 最新一条已落库的 AI 回复；只有它变化时才在结束后回底 */
  const lastBotSeq = useMemo(() => {
    for (let i = chat.messages.length - 1; i >= 0; i--) {
      if (chat.messages[i].role === 'bot') return chat.messages[i].seq;
    }
    return 0;
  }, [chat.messages]);

  /**
   * 回复落库后无条件回底：用户可能在看动画的间隙上翻过，但这条回复是他自己问出来的，
   * 结束时要让他看到。流式过程中仍然不抢滚动（见上面的 ResizeObserver）。
   */
  useEffect(() => {
    if (!lastBotSeq) return;
    markAtBottom(true);
    requestAnimationFrame(() => scrollToBottom('smooth'));
    // 只在「最新回复换成另一条」时触发
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastBotSeq]);

  // 换会话时才无条件落底
  useEffect(() => {
    atBottomRef.current = true;
    setAtBottom(true);
    requestAnimationFrame(() => scrollToBottom('auto'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chat.conv]);

  async function handleScroll() {
    const el = scroller.current;
    if (!el) return;
    markAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < 80);
    if (el.scrollTop < 80 && chat.hasMore && !chat.loadingMore) {
      const before = el.scrollHeight;
      await chat.loadOlder();
      requestAnimationFrame(() => {
        const node = scroller.current;
        if (node) node.scrollTop += node.scrollHeight - before;
      });
    }
  }

  function quoteMsg(m: Message) {
    setQuote({ seq: m.seq, text: partText(m.parts).slice(0, 120) || '[媒体]' });
    composer.current?.focus();
  }

  async function send(text: string, media: { images?: string[]; records?: string[] }) {
    const q = quote;
    setQuote(null);
    // 发出问题就意味着「我要看这条回复」：无条件进入跟随模式，
    // 否则手机上键盘收起/视口变化留下的几十像素偏差会把它挡在 80px 阈值外。
    markAtBottom(true);
    await chat.send(text, { quote: q ? { seq: q.seq } : undefined, ...media });
    requestAnimationFrame(() => scrollToBottom());
  }

  const online = chat.connected === 'open';

  return (
    <div className="flex h-full min-h-0 min-w-0 flex-col bg-background">
      <header className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-3 sm:px-6">
        {onMenu && (
          <Button
            variant="ghost"
            size="icon"
            onClick={onMenu}
            className="-ml-1 size-8 rounded-md text-muted-foreground lg:hidden"
            aria-label="打开会话列表"
          >
            <Menu className="size-4" strokeWidth={1.7} />
          </Button>
        )}
        <div className="min-w-0 flex-1">
          <h1
            className="truncate text-sm font-medium"
            title={chat.me?.persona_id ? `人格 id：${chat.me.persona_id}` : undefined}
          >
            {chat.me?.persona_name || chat.me?.persona_id || '未指定人格'}
          </h1>
          <p
            className={cn(
              'truncate text-[0.625rem] text-muted-foreground',
              chat.me?.source === 'qq' ? 'font-sans' : 'num font-mono',
            )}
          >
            {chat.me?.source === 'qq' ? (
              <>
                <span>QQ 私聊</span>
                <span className="hidden sm:inline"> · 回复不会发到 QQ</span>
                <span className="sm:hidden"> · 不发 QQ</span>
              </>
            ) : chat.conv ? (
              `会话 ${chat.conv.split('!').pop() ?? chat.conv}`
            ) : (
              ''
            )}
          </p>
        </div>
        <ConfigSwitcher chat={chat} />
        {onToggleTheme && (
          <Button
            variant="ghost"
            size="icon"
            onClick={onToggleTheme}
            className="size-8 shrink-0 text-muted-foreground hover:text-foreground lg:hidden"
            aria-label={theme === 'dark' ? '切换到亮色' : '切换到暗色'}
          >
            {theme === 'dark' ? <Sun className="size-4" strokeWidth={1.7} /> : <Moon className="size-4" strokeWidth={1.7} />}
          </Button>
        )}
        {(() => {
          const label = online ? '在线' : chat.connected === 'connecting' ? '连接中' : '重连中';
          return (
            <span
              className="flex shrink-0 items-center gap-1.5 rounded-full border border-border px-2 py-0.5 text-[0.6875rem] whitespace-nowrap text-muted-foreground"
              title={online ? '实时连接正常' : '实时连接中断，正在重连'}
              aria-label={label}
            >
              <span
                className={cn(
                  'size-1.5 shrink-0 rounded-full',
                  online ? 'bg-primary' : chat.connected === 'closed' ? 'bg-destructive' : 'bg-fg-faint',
                )}
              />
              {/* 窄屏只留圆点：胶囊高度不变，只是把文字收起来，不占用标题宽度 */}
              <span>{label}</span>
            </span>
          );
        })()}
      </header>

      <div className="chat-surface relative min-h-0 flex-1">
        {onCreateThread && (
          <SelectionPopup
            containerRef={scroller}
            onCreate={(args) => {
              window.getSelection()?.removeAllRanges();
              onCreateThread(args);
            }}
          />
        )}
        <div
          ref={scroller}
          onScroll={() => void handleScroll()}
          className="stable-gutter flex h-full flex-col overflow-y-auto overscroll-contain px-4 py-4 sm:px-8"
          role="log"
          aria-live="polite"
          aria-label="消息记录"
        >
          <div ref={content} className="mx-auto flex w-full max-w-[var(--content-max)] flex-1 flex-col gap-4">
            {chat.loadingMore && (
              <p className="py-1 text-center font-mono text-[0.625rem] text-muted-foreground">正在加载更早的消息…</p>
            )}

            {chat.messages.length === 0 && chat.deltas.length === 0 && !chat.pendingReply && (
              <div className="flex flex-1 flex-col items-center justify-center text-center">
                <div className="mb-5 flex size-14 items-center justify-center rounded-2xl border border-border">
                  <MessageSquare className="size-6 text-muted-foreground" strokeWidth={1.5} />
                </div>
                <p className="text-xl font-medium text-foreground">还没有消息</p>
                {/* 宽度给足，让这句话在桌面端保持一行；窄屏再自然换行 */}
                <p className="mt-2 max-w-[34rem] text-[0.9375rem] leading-relaxed text-balance text-muted-foreground">
                  发出的消息会进入 AstrBot 的对话管线，回复会实时推到这里。
                </p>
              </div>
            )}

            {chat.messages.map((m) => (
              <div key={m.seq}>
                <div className="msg-in">
                  <MessageItem
                    message={m}
                    onQuote={quoteMsg}
                    showReasoning={prefs?.showReasoning ?? true}
                    showTools={prefs?.showTools ?? true}
                    tokenUnit={prefs?.tokenUnit ?? 'en'}
                    interjected={chat.interjections.has(m.seq)}
                  />
                </div>
              </div>
            ))}

            {/* 流式增量：必须排在正式消息后面，否则还没落库的回复会跑到提问上方 */}
            {chat.deltas.map((d) => {
              return (
                <div key={`delta-${d.stream_id}`} className="msg-in">
                  <MessageItem
                    message={{
                      seq: Number.MAX_SAFE_INTEGER,
                      uid: d.uid,
                      conv: d.conv,
                      role: 'bot',
                      parts: d.parts,
                      ts: d.ts,
                    } satisfies Message}
                    showReasoning={prefs?.showReasoning ?? true}
                    showTools={prefs?.showTools ?? true}
                    tokenUnit={prefs?.tokenUnit ?? 'en'}
                    running
                  />
                </div>
              );
            })}

            {/* 发出问题后、模型开始回应前：本地占位，不等任何网络往返。
                增量一到 useChat 就会撤掉它，这里不再额外看 deltas 状态。 */}
            {chat.pendingReply && <PendingReply />}
          </div>
        </div>

        {!atBottom && chat.messages.length > 3 && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              markAtBottom(true);
              scrollToBottom();
            }}
            className="absolute bottom-4 left-1/2 -translate-x-1/2 gap-1.5 rounded-full text-[0.6875rem] text-muted-foreground"
          >
            <ArrowDown className="size-3" strokeWidth={2} />
            回到最新
          </Button>
        )}
      </div>

      <Composer
        ref={composer}
        disabled={chat.connected === 'closed'}
        sending={chat.sending}
        maxUploadMb={chat.maxUploadMb}
        quote={quote}
        hint={chat.me?.source === 'qq' ? '发消息…（只留在 Web，不会发到 QQ）' : undefined}
        onClearQuote={() => setQuote(null)}
        onSend={send}
      />
    </div>
  );
}