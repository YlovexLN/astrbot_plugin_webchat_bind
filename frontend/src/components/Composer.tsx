import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type ClipboardEvent as ReactClipboardEvent,
  type DragEvent as ReactDragEvent,
} from 'react';
import { Plus, SendHorizontal, X } from 'lucide-react';
import { ApiError, type Command, type SendOptions } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { CommandsMenu, isMenuActive } from './CommandsMenu';
import { cn } from '@/lib/utils';

export type ComposerHandle = { focus: () => void };

type Attachment = { id: string; kind: 'image' | 'record'; name: string; dataUrl: string };

type Props = {
  disabled?: boolean;
  sending?: boolean;
  maxUploadMb: number;
  quote: { seq: number; text: string } | null;
  onClearQuote: () => void;
  onSend: (text: string, media: Pick<SendOptions, 'images' | 'records'>) => Promise<void>;
};

export const Composer = forwardRef<ComposerHandle, Props>(function Composer(
  { disabled, sending, maxUploadMb, quote, onClearQuote, onSend },
  ref,
) {
  const [text, setText] = useState('');
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [error, setError] = useState('');
  const taRef = useRef<HTMLTextAreaElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  // 窄屏放不下长提示，会把输入框撑成两行——这里换成短占位
  const [narrow, setNarrow] = useState(() =>
    typeof window === 'undefined' ? false : window.matchMedia('(max-width: 639px)').matches,
  );
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 639px)');
    const onChange = () => setNarrow(mq.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  const menuActive = isMenuActive(text);
  const menuQuery = menuActive ? text.trim().slice(1).split(' ')[0] : '';

  useImperativeHandle(ref, () => ({
    focus: () => taRef.current?.focus(),
  }));

  // 拖偏到页面其它地方时也别让浏览器直接打开图片
  useEffect(() => {
    const prevent = (e: DragEvent) => {
      if (e.dataTransfer && Array.from(e.dataTransfer.types).includes('Files')) {
        e.preventDefault();
      }
    };
    window.addEventListener('dragover', prevent);
    window.addEventListener('drop', prevent);
    return () => {
      window.removeEventListener('dragover', prevent);
      window.removeEventListener('drop', prevent);
    };
  }, []);

  function autosize() {
    const el = taRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
    el.style.overflowY = el.scrollHeight > 200 ? 'auto' : 'hidden';
  }

  function reset() {
    setText('');
    setAttachments([]);
    if (taRef.current) taRef.current.style.height = 'auto';
  }

  // crypto.randomUUID 只在 HTTPS/localhost 可用；局域网 HTTP 下会直接抛异常，
  // 导致粘贴/上传在生成附件 id 时静默失败。这里给一个非安全上下文回退。
  function newAttachmentId(): string {
    const c = typeof globalThis !== 'undefined' ? globalThis.crypto : undefined;
    if (c && typeof c.randomUUID === 'function') {
      try {
        return c.randomUUID();
      } catch {
        /* 非安全上下文可能直接抛错，走回退 */
      }
    }
    return `a${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
  }

  function readAsDataUrl(file: File): Promise<string> {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }

  function extractFiles(data: DataTransfer | null): File[] {
    if (!data) return [];
    const files = Array.from(data.files || []);
    if (files.length) return files;
    const out: File[] = [];
    for (const item of Array.from(data.items || [])) {
      if (item.kind !== 'file') continue;
      const file = item.getAsFile();
      if (file && (file.type.startsWith('image/') || file.type.startsWith('audio/'))) out.push(file);
    }
    return out;
  }

  function hasFileDrag(data: DataTransfer | null): boolean {
    return !!data && Array.from(data.types || []).includes('Files');
  }

  function onPaste(e: ReactClipboardEvent<HTMLTextAreaElement>) {
    const files = extractFiles(e.clipboardData);
    if (!files.length) return;
    e.preventDefault();
    void addFiles(files);
  }

  function onDragEnter(e: ReactDragEvent<HTMLDivElement>) {
    if (!hasFileDrag(e.dataTransfer) || disabled) return;
    e.preventDefault();
    setDragging(true);
  }

  function onDragOver(e: ReactDragEvent<HTMLDivElement>) {
    if (!hasFileDrag(e.dataTransfer)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  }

  function onDragLeave(e: ReactDragEvent<HTMLDivElement>) {
    if (!hasFileDrag(e.dataTransfer)) return;
    const next = e.relatedTarget as Node | null;
    if (!next || !e.currentTarget.contains(next)) setDragging(false);
  }

  function onDrop(e: ReactDragEvent<HTMLDivElement>) {
    if (!hasFileDrag(e.dataTransfer)) return;
    e.preventDefault();
    setDragging(false);
    if (disabled) return;
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length) void addFiles(files);
  }

  async function addFiles(list: FileList | File[] | null) {
    if (!list || disabled) return;
    setError('');
    let next = [...attachments];
    for (const file of Array.from(list)) {
      const isImage = file.type.startsWith('image/');
      const isAudio = file.type.startsWith('audio/');
      if (!isImage && !isAudio) {
        setError('只能发送图片或语音');
        continue;
      }
      if (file.size > maxUploadMb * 1024 * 1024) {
        setError(`单个附件不能超过 ${maxUploadMb} MB`);
        continue;
      }
      if (next.length >= 9) {
        setError('一次最多 9 个附件');
        break;
      }
      next.push({
        id: newAttachmentId(),
        kind: isImage ? 'image' : 'record',
        name: file.name || (isImage ? '图片' : '语音'),
        dataUrl: await readAsDataUrl(file),
      });
    }
    setAttachments(next);
  }

  async function submit() {
    const body = text.trim();
    if (disabled || sending) return;
    if (!body && attachments.length === 0) return;
    const media = {
      images: attachments.filter((a) => a.kind === 'image').map((a) => a.dataUrl),
      records: attachments.filter((a) => a.kind === 'record').map((a) => a.dataUrl),
    };
    reset();
    setError('');
    try {
      await onSend(body, media);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof Error && err.message ? err.message : '发送失败，请重试');
      setText(body);
    }
  }

  function pickCommand(cmd: Command) {
    const next = `/${cmd.name} `;
    setText(next);
    requestAnimationFrame(() => {
      taRef.current?.focus();
      taRef.current?.setSelectionRange(next.length, next.length);
    });
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    // 指令补全开着时，上下键与 Tab 交给菜单
    if (menuActive && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault();
      const menu = document.getElementById('commands-menu');
      menu?.dispatchEvent(new KeyboardEvent('keydown', { key: e.key, bubbles: true }));
      return;
    }
    if (e.key !== 'Enter') return;
    // 中文输入法组字过程中回车是上屏，不是发送
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (e.shiftKey) return;
    e.preventDefault();
    void submit();
  }

  return (
    <div
      data-testid="composer"
      onDragEnter={onDragEnter}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
      className={cn(
        'relative shrink-0 bg-background px-3 pt-2 pb-[max(0.75rem,env(safe-area-inset-bottom,0px))] sm:px-6',
        dragging && 'bg-secondary/30',
      )}
    >
      {dragging && (
        <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center rounded-xl border-2 border-dashed border-ring bg-background/80 text-xs text-foreground">
          松开以添加图片/语音
        </div>
      )}
      <div className="mx-auto w-full max-w-[var(--content-max)]">
        {quote && (
          <div className="mb-2 flex items-start gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs text-muted-foreground">
            <ReplyIcon />
            <span className="min-w-0 flex-1 truncate">{quote.text}</span>
            <button type="button" onClick={onClearQuote} className="text-muted-foreground hover:text-foreground" aria-label="取消引用">
              <X className="size-3.5" strokeWidth={2} />
            </button>
          </div>
        )}

        {error && (
          <p className="mb-2 text-xs text-destructive" role="alert">
            {error}
          </p>
        )}

        <div className="relative">
          <div
            id="commands-menu"
            onClick={(e) => {
              const target = (e.target as HTMLElement).closest('[role="option"]');
              if (target) {
                const name = target.querySelector('span')?.textContent?.replace(/^\//, '').split(' ')[0];
                if (name) pickCommand({ name, desc: '' });
              }
            }}
          >
            <CommandsMenu query={menuQuery} active={menuActive} onPick={pickCommand} />
          </div>
        <div
          data-testid="composer-card"
          className={cn(
            'rounded-2xl border border-border bg-card px-2.5 py-2 shadow-[var(--shadow-1)] transition-[color,box-shadow,border-color]',
            'focus-within:border-ring focus-within:ring-2 focus-within:ring-ring/15',
          )}
        >
          {attachments.length > 0 && (
            <div className="mb-2 flex flex-wrap gap-2">
              {attachments.map((item) => (
                <div key={item.id} className="relative rounded-lg border border-border bg-card p-1">
                  {item.kind === 'image' ? (
                    <img src={item.dataUrl} alt={item.name} className="size-16 rounded object-cover" />
                  ) : (
                    <div className="flex h-16 w-24 items-center justify-center gap-1.5 px-2 text-xs text-muted-foreground">
                      <PlayTiny />
                      语音
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={() => setAttachments((prev) => prev.filter((a) => a.id !== item.id))}
                    className="absolute -top-1.5 -right-1.5 flex size-4 items-center justify-center rounded-full border border-border bg-background text-muted-foreground hover:text-foreground"
                    aria-label="移除附件"
                  >
                    <X className="size-2" strokeWidth={3} />
                  </button>
                </div>
              ))}
            </div>
          )}
          <div className="flex items-end gap-2">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            disabled={disabled}
            onClick={() => fileRef.current?.click()}
            className="size-8 shrink-0 rounded-full text-muted-foreground hover:text-foreground"
            aria-label="添加图片或语音"
            title="添加图片或语音"
          >
            <Plus className="size-4" strokeWidth={1.9} />
          </Button>
          <input
            ref={fileRef}
            type="file"
            accept="image/*,audio/*"
            multiple
            className="hidden"
            onChange={(e) => {
              void addFiles(e.currentTarget.files);
              e.currentTarget.value = '';
            }}
          />
          <Textarea
            ref={taRef}
            rows={1}
            value={text}
            disabled={disabled}
            placeholder={
              disabled
                ? '未连接'
                : narrow
                  ? '发消息…'
                  : '发消息…（Enter 发送，Shift+Enter 换行）'
            }
            aria-label="消息输入框"
            onChange={(e) => {
              setText(e.target.value);
              autosize();
            }}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
            onContextMenu={() => taRef.current?.focus()}
            className="max-h-[200px] min-h-[30px] flex-1 resize-none border-0 bg-transparent px-2 py-1 text-sm leading-[1.6] shadow-none focus-visible:ring-0 dark:bg-transparent"
          />
          <Button
            type="button"
            size="icon"
            onClick={() => void submit()}
            disabled={disabled || sending || (!text.trim() && attachments.length === 0)}
            className="size-8 shrink-0 rounded-full"
            aria-label="发送"
            title="发送"
          >
            <SendHorizontal className="size-4" strokeWidth={1.8} />
          </Button>
          </div>
        </div>
        </div>
      </div>

    </div>
  );
});

function ReplyIcon() {
  return (
    <svg className="mt-0.5 size-3 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M9 17l-5-5 5-5" />
      <path d="M4 12h9a7 7 0 017 7v1" />
    </svg>
  );
}

function PlayTiny() {
  return (
    <svg width="11" height="11" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M8 5.5v13l11-6.5z" />
    </svg>
  );
}
