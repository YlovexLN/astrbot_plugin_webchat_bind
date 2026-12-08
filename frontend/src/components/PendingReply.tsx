import { useEffect, useState } from 'react';

/**
 * 等待回复的占位：发出问题后立刻出现，首个回复内容接管时消失。
 *
 * 这里刻意不写「思考中」——思考（reasoning）有可能没开，模型也可能直接就吐正文，
 * 所以只表达「回复正在路上」。文案每隔一会儿换一句，三点错峰蹦跳，配色仍走中性灰。
 */
const PHRASES = ['马上就来～', '正在赶来的路上', '这就回你～', '让文字先飞一会儿'];

export function PendingReply() {
  const [index, setIndex] = useState(() => Math.floor(Math.random() * PHRASES.length));
  // 等待秒数：和运行标题一致，从 1 秒开始每秒递增；占位卸载即停止
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => setIndex((i) => (i + 1) % PHRASES.length), 2400);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const started = Date.now();
    const timer = window.setInterval(() => {
      setElapsed(Math.max(0, Math.floor((Date.now() - started) / 1000)));
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div data-testid="pending-reply" className="msg-in flex w-full items-start">
      <div className="flex min-w-0 max-w-[min(100%,46rem)] items-center gap-2 rounded-full border border-dashed border-border bg-card/60 px-3.5 py-1.5 text-xs text-muted-foreground">
        {/* 轮换的文案对读屏是噪音：只播报一次静态状态，可见文案交给 aria-hidden */}
        <span className="sr-only">正在等待回复</span>
        <span aria-hidden="true" className="flex min-w-0 items-center gap-2">
          <span key={index} className="wait-phrase reason-sweep shrink-0 font-medium">
            {PHRASES[index]}
          </span>
          <span className="wait-dots shrink-0">
            <span />
            <span />
            <span />
          </span>
          {elapsed > 0 && (
            <span className="num shrink-0 text-[0.6875rem] tabular-nums" data-testid="pending-timer">
              {elapsed} 秒
            </span>
          )}
        </span>
      </div>
    </div>
  );
}
