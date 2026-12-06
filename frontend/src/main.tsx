import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './App';
import { TooltipProvider } from '@/components/ui/tooltip';

// 首屏前先定主题，避免闪白/闪黑
(() => {
  const saved = localStorage.getItem('wcb.theme');
  const dark =
    saved === 'dark' ||
    ((saved === null || saved === 'system') && !window.matchMedia('(prefers-color-scheme: light)').matches);
  document.documentElement.classList.toggle('dark', dark);
})();

// 移动端输入法弹出时 100dvh 不一定跟着变，用 visualViewport 兜底
const root = document.documentElement;
function syncViewport() {
  const vv = window.visualViewport;
  const h = vv ? vv.height : window.innerHeight;
  root.style.setProperty('--app-h', `${Math.round(h)}px`);
}
syncViewport();
window.addEventListener('resize', syncViewport, { passive: true });
window.visualViewport?.addEventListener('resize', syncViewport, { passive: true });
window.visualViewport?.addEventListener('scroll', syncViewport, { passive: true });

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <TooltipProvider delayDuration={400}>
      <App />
    </TooltipProvider>
  </StrictMode>,
);
