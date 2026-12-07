import { useState } from 'react';
import { Check, Monitor, Moon, PanelLeftClose, PanelLeftOpen, Pencil, Plus, Settings, Sun, Trash2, X } from 'lucide-react';
import { formatTime } from '@/lib/api';
import { staticBase } from '@/lib/staticBase';
import type { Chat } from '@/hooks/useChat';
import { Button } from '@/components/ui/button';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Separator } from '@/components/ui/separator';
import { cn } from '@/lib/utils';

type ThemeMode = 'light' | 'dark' | 'system';

const THEME_LABEL: Record<ThemeMode, string> = { system: '跟随系统', light: '亮色', dark: '暗色' };

function themeModeLabel(mode?: ThemeMode): string {
  return THEME_LABEL[mode ?? 'system'];
}

/** 循环顺序：跟随系统 → 暗色 → 亮色 → 跟随系统（和原来的点击行为一致） */
function nextThemeMode(mode?: ThemeMode): ThemeMode {
  if (mode === 'dark') return 'light';
  if (mode === 'light') return 'system';
  return 'dark';
}

function shorten(conv: string): string {
  const tail = conv.split('!').pop() ?? conv;
  return tail.length > 12 ? `${tail.slice(0, 12)}…` : tail;
}

export function Sidebar({
  chat,
  onSettings,
  theme,
  themeMode,
  onSetThemeMode,
  onToggleTheme,
  collapsed = false,
  onToggleCollapsed,
  onPicked,
}: {
  chat: Chat;
  onSettings: () => void;
  theme?: 'light' | 'dark';
  themeMode?: 'light' | 'dark' | 'system';
  onSetThemeMode?: (m: 'light' | 'dark' | 'system') => void;
  onToggleTheme?: () => void;
  /** 桌面端折叠为图标条 */
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
  /** 手机端抽屉里选中会话后关闭抽屉；桌面端不传 */
  onPicked?: () => void;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [confirmDel, setConfirmDel] = useState<string | null>(null);

  if (collapsed) {
    return (
      <div className="flex h-full min-h-0 w-full max-w-full flex-col items-center gap-1 overflow-hidden bg-sidebar py-4">
        <img
          src={staticBase('/icon-192.png')}
          alt="WebChat 独立前端"
          className="mb-1 size-9 rounded-full object-cover ring-1 ring-border"
        />
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={() => void chat.createConversation()}
          className="size-9 rounded-lg text-muted-foreground hover:text-foreground"
          aria-label="新会话"
          title="新会话"
        >
          <Plus className="size-4" strokeWidth={2} />
        </Button>
        <div className="min-h-0 w-full flex-1" />
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onToggleCollapsed}
          className="size-9 rounded-lg text-muted-foreground hover:text-foreground"
          aria-label="展开侧栏"
          title="展开侧栏"
        >
          <PanelLeftOpen className="size-4" strokeWidth={1.8} />
        </Button>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 w-full max-w-full flex-col overflow-hidden bg-sidebar">
      <div className="shrink-0 px-4 pt-4 pb-3">
        {/* 头像与标题垂直居中；标题给足宽度，放不下就折行，不截断 */}
        <div className="flex items-center gap-3">
          <img
            src={staticBase('/icon-192.png')}
            alt=""
            aria-hidden="true"
            className="size-10 shrink-0 rounded-full object-cover ring-1 ring-border"
          />
          <p className="min-w-0 flex-1 text-base leading-[1.4] font-bold tracking-tight [overflow-wrap:anywhere]">
            WebChat 独立前端
          </p>
          {onPicked && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={onPicked}
              className="-mr-1.5 size-8 shrink-0 rounded-md text-muted-foreground hover:text-foreground"
              aria-label="收起侧栏（顶部）"
              title="收起侧栏"
            >
              <PanelLeftClose className="size-4" strokeWidth={1.7} />
            </Button>
          )}
        </div>
        <Button
          variant="outline"
          onClick={() => void chat.createConversation()}
          className="mt-5 w-full gap-2 text-[0.8125rem] sm:h-8 sm:gap-1.5 sm:text-xs"
        >
          <Plus className="size-4 shrink-0 sm:size-3.5" strokeWidth={2} />
          新会话
        </Button>
      </div>

      <Separator />

      <ScrollArea className="min-h-0 w-full flex-1">
        <nav className="min-w-0 px-2 py-2" aria-label="会话列表">
          {chat.conversations.length === 0 && (
            <p className="px-3 py-6 text-center text-xs text-muted-foreground">还没有会话</p>
          )}
          {chat.conversations.map((item) => {
            const active = item.conv === chat.conv;
            const isEditing = editing === item.conv;
            const isConfirming = confirmDel === item.conv;
            const label = item.title || item.preview || '（空会话）';

            if (isEditing) {
              return (
                <div
                  key={item.conv}
                  className="mb-1 rounded-lg border border-border bg-secondary px-2 py-2"
                >
                  <input
                    autoFocus
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        void chat.renameConversation(item.conv, draft.trim());
                        setEditing(null);
                      } else if (e.key === 'Escape') {
                        setEditing(null);
                      }
                    }}
                    maxLength={60}
                    placeholder="给这个会话起个名字"
                    aria-label="会话名称"
                    className="w-full rounded-md border border-input bg-background px-2 py-1 text-xs outline-none focus-visible:border-ring"
                  />
                  <div className="mt-1.5 flex justify-end gap-1">
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      className="h-6 px-2 text-[0.6875rem] text-muted-foreground"
                      onClick={() => setEditing(null)}
                    >
                      <X className="size-3" strokeWidth={2} />
                      取消
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      className="h-6 px-2 text-[0.6875rem]"
                      onClick={() => {
                        void chat.renameConversation(item.conv, draft.trim());
                        setEditing(null);
                      }}
                    >
                      <Check className="size-3" strokeWidth={2.4} />
                      保存
                    </Button>
                  </div>
                </div>
              );
            }

            return (
              <div
                key={item.conv}
                className={cn(
                  // 卡片宽度由父级决定，内容再长也不能撑开容器
                  // 每条会话都有可见边框，方便区分、避免点错
                  'group/conv relative mb-2 w-full min-w-0 overflow-hidden rounded-xl border transition-[background-color,border-color,box-shadow] sm:mb-1.5',
                  active
                    ? 'border-border bg-card shadow-[var(--shadow-1)]'
                    : 'border-transparent bg-transparent hover:bg-card/80',
                )}
              >
                <div className="flex min-w-0 items-stretch">
                <button
                  type="button"
                  onClick={() => {
                  void chat.openConversation(item.conv);
                  // 手机端抽屉：选完会话就收起来，否则会盖住聊天区
                  onPicked?.();
                }}
                  aria-current={active ? 'true' : undefined}
                  title={label}
                  className="flex min-w-0 flex-1 flex-col items-stretch gap-2 px-3.5 py-3.5 text-left sm:gap-1 sm:px-3 sm:py-2"
                >
                  <span className="flex min-w-0 items-baseline justify-between gap-2">
                    {/* min-w-0 不能省：flex 子项默认 min-width:auto，truncate 会失效 */}
                    <span
                      className={cn(
                        'min-w-0 flex-1 truncate text-[0.8125rem] sm:text-xs',
                        active ? 'text-foreground' : 'text-muted-foreground',
                      )}
                    >
                      {label}
                    </span>
                    {/* 不要在这里 group-hover:hidden：时间消失会改变行高，卡片会一伸一缩 */}
                    {item.source === 'qq' && (
                      <span className="shrink-0 rounded-[4px] border border-border px-1 py-px text-[0.5625rem] leading-none text-muted-foreground">
                        QQ
                      </span>
                    )}
                    <time className="num shrink-0 font-mono text-[0.6875rem] text-muted-foreground sm:text-[0.625rem]">
                      {formatTime(item.ts)}
                    </time>
                  </span>
                  <span className="num block w-full truncate pr-20 font-mono text-[0.6875rem] text-muted-foreground [overflow-wrap:anywhere] sm:pr-0 sm:text-[0.625rem]">
                    {item.conv.split('!').pop()}
                  </span>
                </button>

                {/* 操作区：触屏没有 hover，小屏常显；宽屏悬停/聚焦才淡入。确认删除时收起，别压住确认按钮 */}
                {!isConfirming && (
                <div className="absolute right-2 bottom-2 flex items-center gap-1 rounded-md bg-card/90 px-1 py-0.5 shadow-sm transition-opacity sm:right-1.5 sm:bottom-1.5 sm:gap-0.5 sm:px-0.5 sm:py-0 sm:opacity-0 sm:group-hover/conv:opacity-100 sm:focus-within:opacity-100">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setDraft(item.title || '');
                      setEditing(item.conv);
                      setConfirmDel(null);
                    }}
                    aria-label="重命名会话"
                    title="重命名"
                    className="rounded p-2 text-muted-foreground hover:bg-background hover:text-foreground sm:p-1"
                  >
                    <Pencil className="size-3" strokeWidth={1.9} />
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setConfirmDel(item.conv);
                    }}
                    aria-label="删除会话"
                    title="删除"
                    className="rounded p-2 text-muted-foreground hover:bg-background hover:text-destructive sm:p-1"
                  >
                    <Trash2 className="size-3" strokeWidth={1.9} />
                  </button>
                </div>
                )}
                </div>

                {/* 确认区独立成行：之前塞在横向 flex 里，会和会话内容、浮动按钮叠在一起 */}
                {isConfirming && (
                  <div className="border-t border-border bg-background/80 px-3 py-2">
                    <p className="text-[0.6875rem] text-muted-foreground">删除这个会话？消息记录会一并清除。</p>
                    <div className="mt-1.5 flex justify-end gap-1">
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        className="h-6 px-2 text-[0.6875rem] text-muted-foreground"
                        onClick={() => setConfirmDel(null)}
                      >
                        取消
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        className="h-6 bg-destructive px-2 text-[0.6875rem] text-white hover:bg-destructive/90"
                        onClick={() => {
                          void chat.deleteConversation(item.conv);
                          setConfirmDel(null);
                        }}
                      >
                        删除
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </nav>
      </ScrollArea>

      <Separator />

      {/* 应用操作：一串 Tab 可达的命令，按导航（nav）标注，不做 role="menu"。
          手机抽屉里行高加大到 44px（触屏点击区），桌面 40px。 */}
      <nav aria-label="应用操作" className="flex shrink-0 flex-col gap-1 px-2 pt-2 pb-3">
        <p aria-hidden="true" className="px-2.5 pb-0.5 text-[0.625rem] font-medium tracking-[0.06em] text-muted-foreground">
          应用
        </p>
        {onSetThemeMode && onToggleTheme && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onSetThemeMode(nextThemeMode(themeMode))}
            className="h-11 w-full justify-start gap-2.5 rounded-xl px-2.5 text-[0.8125rem] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground lg:h-10"
            aria-label={`主题：${themeModeLabel(themeMode)}，点击切换到${themeModeLabel(nextThemeMode(themeMode))}`}
            title={`主题：${themeModeLabel(themeMode)}（点击切换）`}
          >
            {themeMode === 'system' ? (
              <Monitor className="size-4 shrink-0" strokeWidth={1.7} />
            ) : themeMode === 'dark' ? (
              <Moon className="size-4 shrink-0" strokeWidth={1.7} />
            ) : (
              <Sun className="size-4 shrink-0" strokeWidth={1.7} />
            )}
            <span className="min-w-0 flex-1 truncate text-left">主题</span>
            <span className="shrink-0 font-mono text-[0.625rem] text-muted-foreground">
              {themeModeLabel(themeMode)}
            </span>
          </Button>
        )}
        <Button
          variant="ghost"
          size="sm"
          onClick={onSettings}
          className="h-11 w-full justify-start gap-2.5 rounded-xl px-2.5 text-[0.8125rem] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground lg:h-10"
        >
          <Settings className="size-4 shrink-0" strokeWidth={1.7} />
          <span className="min-w-0 flex-1 truncate text-left">设置</span>
        </Button>
        <Button
          variant="ghost"
          size="sm"
          onClick={onToggleCollapsed ?? onPicked}
          className="h-11 w-full justify-start gap-2.5 rounded-xl px-2.5 text-[0.8125rem] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground lg:h-10"
          aria-label="收起侧栏"
          title="收起侧栏"
        >
          <PanelLeftClose className="size-4 shrink-0" strokeWidth={1.7} />
          <span className="min-w-0 flex-1 truncate text-left">收起侧栏</span>
        </Button>
      </nav>
    </div>
  );
}