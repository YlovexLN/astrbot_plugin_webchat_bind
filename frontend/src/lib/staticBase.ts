declare global {
  interface Window {
    /** 静态资源 CDN 前缀；由后端在 index.html 注入，构建时也可由 VITE_STATIC_CDN_BASE 预置。 */
    __WCB_STATIC_BASE__?: string;
  }
}

function normalizeBase(value: unknown): string {
  if (typeof value !== 'string') return '';
  const raw = value.trim();
  if (!raw) return '';

  // 只允许绝对 URL 或协议相对 URL，避免把 /api 这种同源路径当成 CDN
  if (/^https?:\/\//i.test(raw) || raw.startsWith('//')) {
    try {
      const probe = new URL(raw.startsWith('//') ? `https:${raw}` : raw, window.location.href);
      if (probe.protocol !== 'http:' && probe.protocol !== 'https:') return '';
      if (!probe.hostname) return '';
    } catch {
      return '';
    }
    return raw.replace(/\/+$/, '');
  }
  return '';
}

/** 把站点根路径的静态资源映射到 CDN 前缀；未配置 CDN 时原样返回。 */
export function staticBase(rootPath: string): string {
  const base = normalizeBase(window.__WCB_STATIC_BASE__);
  if (!base) return rootPath;
  const path = rootPath.startsWith('/') ? rootPath : `/${rootPath}`;
  return `${base}${path}`;
}
