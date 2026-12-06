import { useCallback, useEffect, useState } from 'react';

export type Prefs = {
  /** 显示模型思考过程 */
  showReasoning: boolean;
  /** 显示工具调用记录 */
  showTools: boolean;
  /** 侧栏折叠：桌面端收起为图标条 */
  sidebarCollapsed: boolean;
};

const KEY = 'wcb.prefs';
const DEFAULTS: Prefs = { showReasoning: true, showTools: true, sidebarCollapsed: false };

function read(): Prefs {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return DEFAULTS;
    const parsed = JSON.parse(raw);
    return { ...DEFAULTS, ...parsed };
  } catch {
    return DEFAULTS;
  }
}

export function usePrefs() {
  const [prefs, setPrefs] = useState<Prefs>(() => (typeof window === 'undefined' ? DEFAULTS : read()));

  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify(prefs));
  }, [prefs]);

  const setPref = useCallback(<K extends keyof Prefs>(key: K, value: Prefs[K]) => {
    setPrefs((prev) => ({ ...prev, [key]: value }));
  }, []);

  return { prefs, setPref };
}