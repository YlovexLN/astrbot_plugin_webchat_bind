import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export type TokenUnit = 'en' | 'zh';

/** 总 token 的紧凑显示：英文始终 M，中文 万/亿；默认英文。 */
export function formatTokenTotal(total: number, unit: TokenUnit = 'en'): string {
  const n = Math.max(0, Number(total) || 0);
  const trim = (value: number) => value.toFixed(1).replace(/\.0$/, '');
  if (unit === 'zh') {
    if (n >= 1e8) return `${trim(n / 1e8)}亿`;
    if (n >= 1e4) return `${trim(n / 1e4)}万`;
    return String(Math.round(n));
  }
  const m = n / 1e6;
  if (m >= 1) return `${trim(m)}M`;
  return `${m.toFixed(3).replace(/0+$/, '').replace(/\.$/, '')}M`;
}
