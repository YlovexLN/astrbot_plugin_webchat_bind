import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Copy, Info, Pause, Play, Reply, Wrench, X } from 'lucide-react';
import { formatTime, mediaUrl, type Message } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Markdown } from './Markdown';
import { cn, formatTokenTotal, type TokenUnit } from '@/lib/utils';

type UsagePart = {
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

type ToolPart = { type: 'tool'; name: string; args?: string; status?: string; result?: string };

function formatInt(n?: number): string {
  return (Number(n) || 0).toLocaleString('en-US');
}

/**
 * 消息里的图片：按自然尺寸区分表情包与普通图。
 * - 方形/近方形小图（最大边 ≤ 768）：按表情包缩到 128px 高 / 160px 宽；
 * - 其它图片：最高 320px，避免大图撑爆气泡。
 * 只设 max，不放大；点击仍打开原图。
 */
function MessageImage({ mediaId, alt = '图片' }: { mediaId: string; alt?: string }) {
  const [sticker, setSticker] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const src = mediaUrl(mediaId);
  return (
    <>
      <button
        type="button"
        onClick={() => dialogRef.current?.showModal()}
        className="block cursor-zoom-in"
        aria-label="查看原图"
        title="查看原图"
      >
        <img
          src={src}
          alt={alt}
          loading="lazy"
          data-testid="message-image"
          data-sticker={sticker ? '1' : '0'}
          onLoad={(e) => {
            const w = e.currentTarget.naturalWidth;
            const h = e.currentTarget.naturalHeight;
            if (!w || !h) return;
            const ratio = w / h;
            setSticker(Math.max(w, h) <= 1024 && ratio >= 0.6 && ratio <= 1.67);
          }}
          className={cn(
            'w-auto rounded-xl border border-border object-contain',
            sticker ? 'max-h-32 max-w-[min(100%,10rem)]' : 'max-h-40 max-w-[min(100%,15rem)]',
          )}
        />
      </button>
      <dialog
        ref={dialogRef}
        data-testid="image-viewer"
        aria-label="查看原图"
        className="fixed inset-0 m-0 h-full w-full max-h-none max-w-none overflow-visible border-0 bg-transparent p-0 shadow-none backdrop:bg-black/70 open:flex items-center justify-center"
        onClick={(e) => {
          if (e.target === e.currentTarget) e.currentTarget.close();
        }}
      >
        <img src={src} alt={alt} className="max-h-[86vh] max-w-[88vw] rounded-xl object-contain" />
        <button
          type="button"
          onClick={() => dialogRef.current?.close()}
          className="fixed right-4 top-4 z-10 flex size-8 items-center justify-center rounded-full border border-border bg-background text-muted-foreground shadow-md transition-colors hover:text-foreground focus-visible:outline-none focus-visible:text-foreground"
          aria-label="关闭"
          title="关闭"
        >
          <X className="size-4" strokeWidth={2} />
        </button>
      </dialog>
    </>
  );
}

/** 运行时长的小文案：数字照常显示，语气活泼一点 */
function runLabelFor(sec?: number | null): string {
  const s = Number(sec || 0);
  if (!s || s <= 0) return '答完啦';
  const dur = formatDuration(s);
  if (s < 3) return `咻！${dur}搞定`;
  if (s < 10) return `${dur}就答完啦`;
  return `认认真真答了 ${dur}`;
}

/** 数字按实际值显示：2.2 → "2.2 秒"，5 → "5 秒"，65 → "1 分 05 秒" */
function formatDuration(sec?: number | null): string {
  const s = Number(sec || 0);
  if (!s || s <= 0) return '';
  if (s < 60) {
    // 保留一位小数：21.5 就显示 21.5，不要四舍五入成 22
    return `${Number(Math.max(0.1, s).toFixed(1))} 秒`;
  }
  const m = Math.floor(s / 60);
  const rest = Math.round(s % 60);
  return `${m} 分 ${String(rest).padStart(2, '0')} 秒`;
}

/**
 * 写剪贴板：Async Clipboard 只在安全上下文（https / localhost）可用。
 * 局域网 http 下拿不到时不再用已废弃的 execCommand，改为选中正文提示用户 Ctrl+C。
 */
async function writeClipboard(text: string): Promise<boolean> {
  try {
    if (!navigator.clipboard || !window.isSecureContext) return false;
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

function ToolRow({ tool }: { tool: ToolPart }) {
  const [open, setOpen] = useState(false);
  const detail = [tool.args, tool.result].filter(Boolean).join('\n\n');
  return (
    <div className="overflow-hidden rounded-lg border border-border bg-card">
      <button
        type="button"
        onClick={() => detail && setOpen((v) => !v)}
        aria-expanded={open}
        className={cn(
          'flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs text-muted-foreground',
          detail && 'transition-colors hover:text-foreground',
        )}
      >
        <Wrench className="size-3 shrink-0" strokeWidth={1.8} />
        <span className="shrink-0 font-mono">{tool.name}</span>
        {tool.status && <span className="shrink-0 font-mono text-[0.625rem] text-muted-foreground">{tool.status}</span>}
        {detail && (
          <ChevronDown
            className={cn('ml-auto size-3.5 shrink-0 transition-transform', open && 'rotate-180')}
            strokeWidth={2}
          />
        )}
      </button>
      {open && detail && (
        <pre className="max-h-64 overflow-y-auto border-t border-border px-3 py-2 font-mono text-[0.6875rem] leading-relaxed whitespace-pre-wrap text-muted-foreground">
          {detail}
        </pre>
      )}
    </div>
  );
}

export function MessageItem({
  message,
  onQuote,
  showReasoning = true,
  showTools = true,
  running = false,
  tokenUnit = 'en',
  interjected = false,
}: {
  message: Message;
  onQuote?: (m: Message) => void;
  showReasoning?: boolean;
  showTools?: boolean;
  /** 这条回复还在生成中（流式气泡）：运行标题带动画、详情自动展开 */
  running?: boolean;
  /** token 总消耗单位：en=M，zh=万/亿 */
  tokenUnit?: TokenUnit;
  /** 用户消息：这条是模型回复过程中插进来的 */
  interjected?: boolean;
}) {
  const mine = message.role === 'user';
  const [playing, setPlaying] = useState(false);
  const [audio, setAudio] = useState<HTMLAudioElement | null>(null);
  const [runOpen, setRunOpen] = useState(running);
  // 思考正文默认收起；生成过程中也不自动展开，用户点「思考了 N 次」才展开
  const [thinkOpen, setThinkOpen] = useState(false);
  // 生成中的等待秒数：从 1 秒开始每秒递增，结束后自动清掉
  const [elapsed, setElapsed] = useState(0);
  const [copied, setCopied] = useState(false);
  const [copyHint, setCopyHint] = useState('');
  const [infoOpen, setInfoOpen] = useState(false);
  const [infoPos, setInfoPos] = useState<{ left: number; top: number } | null>(null);
  const infoBtnRef = useRef<HTMLButtonElement | null>(null);
  const infoPopRef = useRef<HTMLDivElement | null>(null);
  const textRef = useRef<HTMLDivElement | null>(null);
  const copyTimer = useRef<number | null>(null);

  const texts = message.parts.filter((p) => p.type === 'text') as { type: 'text'; text: string }[];
  const images = message.parts.filter((p) => p.type === 'image') as { type: 'image'; media_id: string }[];
  const records = message.parts.filter((p) => p.type === 'record') as { type: 'record'; media_id: string }[];
  const reasonings = showReasoning
    ? (message.parts.filter((p) => p.type === 'reasoning') as { type: 'reasoning'; text: string }[])
    : [];
  const tools = showTools ? (message.parts.filter((p) => p.type === 'tool') as ToolPart[]) : [];
  const usage = message.parts.find((p) => p.type === 'usage') as UsagePart | undefined;

  const hasRun = !mine && (running || reasonings.length > 0 || tools.length > 0 || !!usage);
  /** 没有思考也没有工具时，标题只是展示耗时，不可展开 */
  const canExpand = reasonings.length > 0 || tools.length > 0;
  const runLabel = running ? '小跑着来啦' : runLabelFor(usage?.duration);
  const replyText = texts.map((t) => t.text).join('\n\n').trim();

  useEffect(() => () => {
    if (copyTimer.current !== null) window.clearTimeout(copyTimer.current);
  }, []);

  useEffect(() => {
    if (!running) {
      setElapsed(0);
      return;
    }
    const started = Date.now();
    setElapsed(0);
    const timer = window.setInterval(() => {
      setElapsed(Math.max(0, Math.floor((Date.now() - started) / 1000)));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  /**
   * token 明细用原生 popover：
   * - 自动进顶级层，不再需要 portal 和 z-index；
   * - 点外部 / 按 Esc 由浏览器负责关闭；
   * - 位置仍用 JS 算（CSS 锚点定位目前 Edge 还不支持，见 css-layout 指南）。
   */
  useLayoutEffect(() => {
    const pop = infoPopRef.current;
    if (!pop) return;
    if (!infoOpen) {
      if (pop.matches(':popover-open')) pop.hidePopover();
      return;
    }
    if (!pop.matches(':popover-open')) {
      try {
        pop.showPopover();
      } catch {
        /* 极老浏览器没有 popover：仍然显示（退化成普通绝对定位元素） */
      }
    }
    const btn = infoBtnRef.current;
    if (!btn) return;
    const r = btn.getBoundingClientRect();
    const w = pop.offsetWidth || 208;
    const h = pop.offsetHeight || 160;
    const gap = 8;
    const left = Math.min(Math.max(8, r.left), Math.max(8, window.innerWidth - w - 8));
    const below = r.bottom + gap;
    const top = below + h > window.innerHeight - 8 ? Math.max(8, r.top - h - gap) : below;
    setInfoPos({ left, top });
  }, [infoOpen]);

  // popover 的关闭（点外部 / Esc）会派发 toggle 事件，把它同步回 React 状态
  useEffect(() => {
    const pop = infoPopRef.current;
    if (!pop) return;
    const onToggle = (e: Event) => {
      if ((e as Event & { newState?: string }).newState === 'closed') {
        setInfoOpen(false);
        setInfoPos(null);
      }
    };
    pop.addEventListener('toggle', onToggle);
    return () => pop.removeEventListener('toggle', onToggle);
  }, []);

  // 滚动 / 改窗口大小后坐标失效，直接收起
  useEffect(() => {
    if (!infoOpen) return;
    const close = () => {
      setInfoOpen(false);
      setInfoPos(null);
    };
    window.addEventListener('scroll', close, true);
    window.addEventListener('resize', close);
    return () => {
      window.removeEventListener('scroll', close, true);
      window.removeEventListener('resize', close);
    };
  }, [infoOpen]);

  function toggleAudio(e: React.MouseEvent) {
    e.preventDefault();
    if (!audio) return;
    if (audio.paused) void audio.play();
    else audio.pause();
  }

  async function onCopy() {
    if (!replyText) return;
    const ok = await writeClipboard(replyText);
    if (copyTimer.current !== null) window.clearTimeout(copyTimer.current);
    if (ok) {
      setCopied(true);
      copyTimer.current = window.setTimeout(() => setCopied(false), 1600);
      return;
    }
    // 没有 Async Clipboard：选中正文，让用户按 Ctrl+C
    const el = textRef.current;
    if (el) {
      const range = document.createRange();
      range.selectNodeContents(el);
      const sel = window.getSelection();
      sel?.removeAllRanges();
      sel?.addRange(range);
    }
    setCopyHint('已选中，按 Ctrl+C');
    copyTimer.current = window.setTimeout(() => setCopyHint(''), 2600);
  }

  const infoRows: { label: string; value: string }[] = [];
  if (usage) {
    if (usage.model) infoRows.push({ label: '模型', value: usage.model });
    if (typeof usage.total === 'number' && usage.total > 0) {
      infoRows.push({ label: '总计 Token', value: formatInt(usage.total) });
    }
    if (typeof usage.cached === 'number') infoRows.push({ label: '输入（缓存）', value: formatInt(usage.cached) });
    if (typeof usage.other === 'number') infoRows.push({ label: '输入（其他）', value: formatInt(usage.other) });
    if (typeof usage.cached !== 'number' && typeof usage.other !== 'number' && typeof usage.input === 'number') {
      infoRows.push({ label: '输入 Token', value: formatInt(usage.input) });
    }
    if (typeof usage.output === 'number') infoRows.push({ label: '输出 Token', value: formatInt(usage.output) });
    if (usage.first_token) infoRows.push({ label: '首字时间', value: `${usage.first_token}s` });
    if (usage.duration) infoRows.push({ label: '耗时', value: `${usage.duration}s` });
  }

  return (
    <div
      data-seq={message.seq}
      data-role={message.role}
      className={cn('group flex w-full items-start', mine ? 'justify-end' : 'justify-start')}
    >
      <div
        className={cn(
          'flex min-w-0 max-w-[min(100%,46rem)] flex-col gap-1.5',
          mine ? 'items-end' : 'w-full items-start',
        )}
      >
        {/* 运行标题：回复上方，展开后才是思考与工具；流式时自动展开，落库后默认折叠 */}
        {hasRun &&
          (canExpand ? (
            <button
              type="button"
              data-testid="run-header"
              onClick={() => setRunOpen((v) => !v)}
              aria-expanded={runOpen}
              className="flex w-full max-w-full items-center gap-1.5 rounded-lg py-1 pr-3 pl-1 text-xs whitespace-nowrap text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
            >
              <span className="num whitespace-nowrap" data-testid="run-label">{runLabel}</span>
              {running && (
                <span className="wait-dots shrink-0" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
              )}
              {running && elapsed > 0 && (
                <span className="num shrink-0 text-[0.6875rem] tabular-nums" data-testid="run-timer">
                  {elapsed} 秒
                </span>
              )}
              <ChevronDown
                className={cn('ml-auto size-3.5 shrink-0 transition-transform', runOpen && 'rotate-180')}
                strokeWidth={1.8}
              />
            </button>
          ) : (
            <span className="flex w-full items-center gap-1.5 text-xs whitespace-nowrap text-muted-foreground">
              <span className="num whitespace-nowrap" data-testid="run-label">{runLabel}</span>
              {running && (
                <span className="wait-dots shrink-0" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
              )}
              {running && elapsed > 0 && (
                <span className="num shrink-0 text-[0.6875rem] tabular-nums" data-testid="run-timer">
                  {elapsed} 秒
                </span>
              )}
            </span>
          ))}

        {hasRun && runOpen && (
          <div data-testid="run-details" className="flex w-full max-w-[min(100%,46rem)] flex-col gap-2">
            {reasonings.length > 0 && (
              <div className="overflow-hidden rounded-xl border border-dashed border-border bg-card/60">
                <button
                  type="button"
                  data-testid="think-toggle"
                  onClick={() => setThinkOpen((v) => !v)}
                  aria-expanded={thinkOpen}
                  className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-muted-foreground transition-colors hover:text-foreground"
                >
                  <span className="shrink-0 whitespace-nowrap">{running ? '思考中' : `思考了 ${reasonings.length} 次`}</span>
                  <ChevronDown
                    className={cn('ml-auto size-3.5 shrink-0 transition-transform', thinkOpen && 'rotate-180')}
                    strokeWidth={2}
                  />
                </button>
                {thinkOpen && (
                  <pre className="max-h-72 overflow-y-auto border-t border-border px-3 py-2 font-mono text-[0.6875rem] leading-relaxed whitespace-pre-wrap text-muted-foreground">
                    {reasonings.map((r) => r.text).join('\n\n')}
                  </pre>
                )}
              </div>
            )}

            {tools.length > 0 && (
              <div className="flex w-full flex-col gap-1.5">
                {tools.map((tool, i) => (
                  <ToolRow key={`t${i}`} tool={tool} />
                ))}
              </div>
            )}
          </div>
        )}

        {texts.length > 0 && (
          <div
            ref={textRef}
            className={cn(
              'chat-text rounded-2xl text-[0.9375rem] leading-[1.75] break-words whitespace-pre-wrap',
              // 规范：用户消息轻灰底，AI 消息透明无边框
              mine ? 'border border-border bg-chat-user px-4 py-2.5' : 'bg-chat-assistant px-0 py-0.5',
            )}
          >
            {texts.map((t, i) => (
              <div key={i} className={cn('[overflow-wrap:anywhere]', i > 0 && 'mt-1.5')}>
                {/* 用户消息按用户输入原样显示，AI 回复走 Markdown */}
                {mine ? <span className="whitespace-pre-wrap">{t.text}</span> : <Markdown text={t.text} />}
              </div>
            ))}
          </div>
        )}

        {images.map((img) => (
          <MessageImage key={img.media_id} mediaId={img.media_id} />
        ))}

        {records.map((rec) => (
          <div key={rec.media_id}>
            <Button
              variant="outline"
              size="sm"
              onClick={toggleAudio}
              className="gap-2 rounded-xl text-muted-foreground"
              aria-label={playing ? '暂停语音' : '播放语音'}
            >
              {playing ? <Pause className="size-3" strokeWidth={2} /> : <Play className="size-3" strokeWidth={2} />}
              <span className="font-mono text-[0.6875rem] tracking-wide">语音</span>
            </Button>
            <audio
              ref={setAudio}
              src={mediaUrl(rec.media_id)}
              preload="none"
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onEnded={() => setPlaying(false)}
            />
          </div>
        ))}

        <div className={cn('flex items-center gap-2 px-0.5', mine && 'flex-row-reverse')}>
          <time className="num font-mono text-[0.625rem] text-muted-foreground">{formatTime(message.ts)}</time>

          {!mine && usage && typeof usage.total === 'number' && usage.total > 0 && (
            <span
              data-testid="token-total"
              className="num shrink-0 font-mono text-[0.625rem] text-muted-foreground"
              title={`总 token：${formatInt(usage.total)}`}
              aria-label={`总 token ${formatTokenTotal(usage.total, tokenUnit)}`}
            >
              {formatTokenTotal(usage.total, tokenUnit)}
            </span>
          )}

          {copyHint && (
            <span role="status" className="text-[0.625rem] text-muted-foreground">
              {copyHint}
            </span>
          )}

          {!mine && replyText && (
            <button
              type="button"
              data-testid="copy-reply"
              onClick={() => void onCopy()}
              className="flex size-6 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              aria-label={copied ? '已复制' : '复制回复'}
              title={copied ? '已复制' : '复制回复'}
            >
              {copied ? <Check className="size-3" strokeWidth={2} /> : <Copy className="size-3" strokeWidth={1.8} />}
            </button>
          )}

          {!mine && infoRows.length > 0 && (
            <button
              ref={infoBtnRef}
              type="button"
              data-testid="info-toggle"
              onClick={() => setInfoOpen((v) => !v)}
              aria-expanded={infoOpen}
              className="flex size-6 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              aria-label="Token 用量"
              title="Token 用量"
            >
              <Info className="size-3" strokeWidth={1.8} />
            </button>
          )}

          {mine && interjected && (
            <span
              data-testid="interjection-chip"
              className="rounded-full border border-border px-1.5 py-px text-[0.625rem] leading-relaxed text-muted-foreground"
              title="回复进行中插入的消息，当前回复结束后处理"
            >
              插话
            </span>
          )}

          {onQuote && (
            <button
              type="button"
              onClick={() => onQuote(message)}
              className="flex size-6 items-center justify-center rounded-full text-muted-foreground opacity-70 transition-colors hover:bg-accent hover:text-foreground focus-visible:opacity-100 sm:opacity-0 sm:group-hover:opacity-100"
              aria-label="引用回复"
              title="引用回复"
            >
              <Reply className="size-3" strokeWidth={1.8} />
            </button>
          )}
        </div>

        {!mine && infoRows.length > 0 && (
          <div
            ref={infoPopRef}
            popover="auto"
            data-testid="info-panel"
            role="dialog"
            aria-label="Token 用量"
            style={{
              left: infoPos?.left ?? -9999,
              top: infoPos?.top ?? -9999,
              right: 'auto',
              bottom: 'auto',
              margin: 0,
            }}
            className="fixed z-50 w-52 rounded-lg border border-border bg-popover p-2 text-[0.6875rem] text-popover-foreground shadow-[var(--shadow-2)]"
          >
            {infoRows.map((row) => (
              <div key={row.label} className="flex items-center justify-between gap-3 py-0.5">
                <span className="shrink-0 text-muted-foreground">{row.label}</span>
                <span className="num truncate">{row.value}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
