import { useCallback, useEffect, useRef, useState } from 'react';
import { GitBranch } from 'lucide-react';

/**
 * 选中 AI 回答里的文字后，在选区上方浮出「在新分支中追问」。
 * 只对机器人消息生效——用户自己的话没必要再开分支。
 */
export function SelectionPopup({
  containerRef,
  onCreate,
}: {
  containerRef: React.RefObject<HTMLElement | null>;
  onCreate: (args: { seq: number; selectedText: string }) => void;
}) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const selectedRef = useRef<{ seq: number; text: string } | null>(null);
  // 注意：这里的 text 就是选中原文，交给上层时转成 selectedText

  const hide = useCallback(() => setPos(null), []);

  useEffect(() => {
    const host = containerRef.current;
    if (!host) return;
    const container: HTMLElement = host;

    function onUp() {
      // 等一帧，让选区稳定下来
      requestAnimationFrame(() => {
        const sel = window.getSelection();
        const text = sel?.toString().trim() ?? '';
        if (!sel || sel.isCollapsed || text.length < 2) {
          hide();
          return;
        }
        const anchorNode = sel.anchorNode;
        if (!anchorNode || !container.contains(anchorNode)) {
          hide();
          return;
        }
        // 找到这条消息（带 data-seq 的最近祖先）
        let el: HTMLElement | null =
          anchorNode.nodeType === Node.ELEMENT_NODE
            ? (anchorNode as HTMLElement)
            : anchorNode.parentElement;
        let seq = 0;
        while (el && el !== container) {
          const v = el.getAttribute('data-seq');
          if (v) {
            seq = Number(v);
            break;
          }
          el = el.parentElement;
        }
        // 只在机器人消息上出现
        const role = el?.getAttribute('data-role');
        if (!seq || role !== 'bot') {
          hide();
          return;
        }
        const rects = sel.getRangeAt(0).getClientRects();
        const rect = rects[rects.length - 1] ?? sel.getRangeAt(0).getBoundingClientRect();
        const host = container.getBoundingClientRect();
        selectedRef.current = { seq, text: text.slice(0, 4000) };
        const box = container.getBoundingClientRect();
        setPos({
          x: Math.min(Math.max(rect.left + rect.width / 2 - box.left, 70), box.width - 70),
          y: Math.max(rect.top - box.top - 10, 8),
        });
      });
    }

    function onDocDown(e: MouseEvent) {
      const target = e.target as HTMLElement;
      if (!target.closest('[data-selection-popup]')) hide();
    }

    document.addEventListener('mouseup', onUp);
    document.addEventListener('touchend', onUp);
    document.addEventListener('mousedown', onDocDown);
    return () => {
      document.removeEventListener('mouseup', onUp);
      document.removeEventListener('touchend', onUp);
      document.removeEventListener('mousedown', onDocDown);
    };
  }, [containerRef, hide]);

  if (!pos) return null;

  return (
    <button
      type="button"
      data-selection-popup
      onMouseDown={(e) => e.preventDefault()}
      onClick={(e) => {
        e.stopPropagation();
        const picked = selectedRef.current;
        window.getSelection()?.removeAllRanges();
        hide();
        if (picked) onCreate({ seq: picked.seq, selectedText: picked.text });
      }}
      style={{ left: pos.x, top: pos.y, transform: 'translate(-50%, -100%)' }}
      className="pop-in absolute z-20 flex items-center gap-1.5 rounded-lg border border-border bg-popover px-2.5 py-1.5 text-[0.6875rem] whitespace-nowrap text-popover-foreground shadow-md hover:bg-accent"
    >
      <GitBranch className="size-3" strokeWidth={1.9} />
      在新分支中追问
    </button>
  );
}