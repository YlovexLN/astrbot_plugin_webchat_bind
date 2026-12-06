import { useCallback, useEffect, useState } from 'react';

export type ThemeMode = 'light' | 'dark' | 'system';
export type ResolvedTheme = 'light' | 'dark';

const KEY = 'wcb.theme';
const ORDER: ThemeMode[] = ['system', 'light', 'dark'];

function readMode(): ThemeMode {
  const saved = localStorage.getItem(KEY);
  return saved === 'light' || saved === 'dark' || saved === 'system' ? saved : 'system';
}

function systemTheme(): ResolvedTheme {
  if (typeof window === 'undefined') return 'dark';
  return window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
}

function resolve(mode: ThemeMode): ResolvedTheme {
  return mode === 'system' ? systemTheme() : mode;
}

function apply(theme: ResolvedTheme) {
  const root = document.documentElement;
  root.classList.toggle('dark', theme === 'dark');
  root.style.colorScheme = theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', theme === 'dark' ? '#080808' : '#fafafa');
}

/**
 * 三档主题：system（默认）/ light / dark。
 * 选择持久化在 localStorage，切换不刷新页面；system 时跟随系统实时变化。
 */
export function useTheme() {
  const [mode, setModeState] = useState<ThemeMode>(() =>
    typeof window === 'undefined' ? 'system' : readMode(),
  );
  const [resolved, setResolved] = useState<ResolvedTheme>(() =>
    typeof window === 'undefined' ? 'dark' : resolve(readMode()),
  );

  useEffect(() => {
    const next = resolve(mode);
    setResolved(next);
    apply(next);
    localStorage.setItem(KEY, mode);
  }, [mode]);

  // system 模式下跟随系统变化
  useEffect(() => {
    if (mode !== 'system') return;
    const mq = window.matchMedia('(prefers-color-scheme: light)');
    const onChange = () => {
      const next = systemTheme();
      setResolved(next);
      apply(next);
    };
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, [mode]);

  const setMode = useCallback((next: ThemeMode) => setModeState(next), []);

  /** 在 亮/暗 之间切换（会把 system 变成显式选择） */
  const toggle = useCallback(() => {
    setModeState((prev) => (resolve(prev) === 'dark' ? 'light' : 'dark'));
  }, []);

  const cycle = useCallback(() => {
    setModeState((prev) => ORDER[(ORDER.indexOf(prev) + 1) % ORDER.length]);
  }, []);

  return { mode, theme: resolved, setMode, toggle, cycle };
}
