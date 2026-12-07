import { useEffect, useState } from 'react';
import { Check, ChevronDown, SlidersHorizontal } from 'lucide-react';
import type { Chat } from '@/hooks/useChat';
import { ApiError } from '@/lib/api';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { cn } from '@/lib/utils';

/**
 * 聊天页顶部的「对话配置」入口：显示当前会话生效的 AstrBot 配置文件，
 * 点开是「选择配置文件」对话框。切换只写当前会话的 umo 路由，与官方 webchat 一致。
 */
export function ConfigSwitcher({ chat }: { chat: Chat }) {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState('');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const state = chat.profiles;
  const selectedId = state?.selected?.id ?? '';

  // 打开时拉一次最新列表（dashboard 里可能刚改过）
  useEffect(() => {
    if (!open) return;
    setPending(selectedId);
    setError('');
    setLoading(true);
    chat
      .refreshProfiles()
      .catch((err: unknown) => {
        setError(err instanceof ApiError ? err.message : '配置加载失败');
      })
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // 刷新回来后同步选中项
  useEffect(() => {
    if (open && selectedId) setPending(selectedId);
  }, [open, selectedId]);

  async function apply() {
    if (!pending || saving) return;
    setSaving(true);
    setError('');
    try {
      await chat.applyProfile(pending);
      setOpen(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '切换失败，请重试');
    } finally {
      setSaving(false);
    }
  }

  if (!state?.supported || !state.selected) return null;

  return (
    <>
      <Button
        type="button"
        variant="outline"
        size="icon"
        onClick={() => setOpen(true)}
        className="h-7 w-auto shrink-0 gap-1.5 rounded-full border-border bg-transparent px-2 text-[0.6875rem] font-normal text-muted-foreground shadow-none hover:bg-accent hover:text-foreground sm:px-2.5"
        aria-label={`切换对话配置，当前：${state.selected.name}`}
        title={`对话配置：${state.selected.name}`}
        data-testid="config-switcher"
      >
        <SlidersHorizontal className="size-3.5" strokeWidth={1.7} />
        <span className="max-w-[4.5rem] truncate sm:max-w-[8rem]" data-testid="config-current">
          {state.selected.name}
        </span>
        <ChevronDown className="hidden size-3" strokeWidth={1.8} />
      </Button>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-[26rem]" data-testid="config-dialog">
          <DialogHeader className="text-left">
            <DialogTitle>选择配置文件</DialogTitle>
            <DialogDescription>
              只对当前会话生效；应用后，之后的消息使用该配置。
            </DialogDescription>
          </DialogHeader>

          <div
            role="radiogroup"
            aria-label="配置文件"
            className="max-h-[min(60vh,22rem)] overflow-y-auto pr-1"
          >
            {loading ? (
              <p className="py-6 text-center text-xs text-muted-foreground">正在加载配置…</p>
            ) : state.items.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">
                {error || '暂无可选配置，请先在 AstrBot 配置页创建。'}
              </p>
            ) : (
              <div className="flex flex-col gap-1.5">
                {state.items.map((item) => {
                  const active = pending === item.id;
                  return (
                    <label
                      key={item.id}
                      className={cn(
                        'flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2.5 transition-colors focus-within:ring-2 focus-within:ring-ring',
                        active ? 'border-ring bg-secondary' : 'border-border hover:bg-accent',
                      )}
                      data-testid={`config-option-${item.id}`}
                    >
                      <input
                        type="radio"
                        name="wcb-config-profile"
                        value={item.id}
                        checked={active}
                        onChange={() => setPending(item.id)}
                        className="sr-only"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-xs text-foreground">{item.name}</span>
                        <span className="num block truncate font-mono text-[0.6875rem] text-muted-foreground">
                          {item.id}
                        </span>
                      </span>
                      <Check
                        className={cn(
                          'size-4 shrink-0 transition-opacity',
                          active ? 'opacity-100' : 'opacity-0',
                        )}
                        strokeWidth={2}
                        aria-hidden
                      />
                    </label>
                  );
                })}
              </div>
            )}
          </div>

          {error && state.items.length > 0 && (
            <p className="text-[0.6875rem] leading-relaxed text-destructive" data-testid="config-error">
              {error}
            </p>
          )}

          <DialogFooter className="flex-col sm:flex-row">
            <Button
              type="button"
              variant="ghost"
              onClick={() => setOpen(false)}
              className="text-muted-foreground"
            >
              取消
            </Button>
            <Button
              type="button"
              onClick={() => void apply()}
              disabled={saving || loading || !pending || pending === state.selected.id}
              data-testid="config-apply"
            >
              {saving ? '应用中…' : '应用'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
