import { useEffect, useState } from 'react';
import { Command as CommandIcon } from 'lucide-react';
import { api, type Command } from '@/lib/api';
import { cn } from '@/lib/utils';

/** 输入 / 时弹出的内置指令补全。选中只做文本替换，指令照常作为消息发进 pipeline。 */
export function CommandsMenu({
  query,
  active,
  onPick,
}: {
  query: string;
  active: boolean;
  onPick: (cmd: Command) => void;
}) {
  const [items, setItems] = useState<Command[]>([]);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    api
      .commands(query)
      .then((res) => {
        if (!cancelled) setItems(res.items);
      })
      .catch(() => {
        if (!cancelled) setItems([]);
      });
    return () => {
      cancelled = true;
    };
  }, [query, active]);

  useEffect(() => setIndex(0), [query]);

  if (!active || items.length === 0) return null;

  return (
    <div
      className="absolute bottom-full left-0 right-0 z-20 mb-2 max-h-64 overflow-y-auto rounded-xl border border-border bg-popover p-1 shadow-lg"
      role="listbox"
      aria-label="内置指令"
      onKeyDown={(e) => {
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          setIndex((i) => Math.min(i + 1, items.length - 1));
        } else if (e.key === 'ArrowUp') {
          e.preventDefault();
          setIndex((i) => Math.max(i - 1, 0));
        }
      }}
      tabIndex={-1}
    >
      {items.map((cmd, i) => (
        <button
          key={cmd.name}
          type="button"
          role="option"
          aria-selected={i === index}
          onMouseEnter={() => setIndex(i)}
          onClick={() => onPick(cmd)}
          className={cn(
            'flex w-full items-baseline gap-2 rounded-lg px-2.5 py-1.5 text-left transition-colors',
            i === index ? 'bg-secondary' : 'hover:bg-secondary/60',
          )}
        >
          <CommandIcon className="size-3 shrink-0 self-center text-muted-foreground" strokeWidth={2} />
          <span className="shrink-0 font-mono text-xs text-foreground">
            /{cmd.name}
            {cmd.args ? <span className="text-muted-foreground"> {cmd.args}</span> : null}
          </span>
          <span className="min-w-0 flex-1 truncate text-[0.6875rem] text-muted-foreground">{cmd.desc}</span>
          {cmd.group && (
            <span className="shrink-0 rounded border border-border px-1 text-[0.625rem] text-muted-foreground">{cmd.group}</span>
          )}
        </button>
      ))}
    </div>
  );
}

export type CommandsMenuHandle = { pickActive: () => boolean };

export function isMenuActive(text: string): boolean {
  const t = text.trim();
  return t.startsWith('/') && !t.includes(' ');
}
