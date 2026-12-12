import { useCallback, useEffect, useRef, useState } from 'react';
import { GitBranch, Quote } from 'lucide-react';

/**
 * 选中 AI 回答里的文字后，在选区上方浮出「在新分支中追问」。
 * 只对机器人消息生效——用户自己的话没必要再开分支。
 */
export function SelectionPopup({
  containerRef,
  onCreate,
  onQuote,
}: {
  containerRef: React.RefObject<HTMLElement | null>;
  onCreate?: (args: { seq: number; selectedText: string }) => void;
  onQuote: (args: { seq: number; selectedText: string }) => void;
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
        selectedRef.current = { seq, text: text.slice(0, 4000) };
        const box = container.getBoundingClientRect();
        setPos({
          x: Math.min(Math.max(rect.left + rect.width / 2 - box.left, 120), Math.max(120, box.width - 120)),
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

  function choose(action: typeof onQuote) {
    const picked = selectedRef.current;
    window.getSelection()?.removeAllRanges();
    hide();
    if (picked) action({ seq: picked.seq, selectedText: picked.text });
  }

  const buttonClass = 'flex items-center gap-1.5 rounded-md px-2 py-1.5 hover:bg-accent focus-visible:outline-ring';
  return (
    <div
      data-selection-popup
      role="group"
      aria-label="选段操作"
      onMouseDown={(e) => e.preventDefault()}
      style={{ left: pos.x, top: pos.y, transform: 'translate(-50%, -100%)' }}
      className="pop-in absolute z-20 flex items-center rounded-lg border border-border bg-popover p-1 text-[0.6875rem] whitespace-nowrap text-popover-foreground shadow-md"
    >
      <button type="button" className={buttonClass} onClick={() => choose(onQuote)}>
        <Quote className="size-3" aria-hidden="true" />
        引用选段
      </button>
      {onCreate && (
        <button type="button" className={buttonClass} onClick={() => choose(onCreate)}>
          <GitBranch className="size-3" aria-hidden="true" />
          在新分支中追问
        </button>
      )}
    </div>
  );
}