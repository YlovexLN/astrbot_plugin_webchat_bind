import path from 'node:path';
import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { hashPublicAssets } from './hash-public-assets.ts';

// 产物直接写进插件目录的 web/，由 Python 侧静态 serve。
// 开发时 5173，/api 与 /media 代理到插件端口（默认 6200）。
function normalizeCdnBase(value: string | undefined): string {
  const raw = (value || '').trim();
  if (!raw) return '';
  if (!/^https?:\/\//i.test(raw) && !raw.startsWith('//')) return '';
  try {
    const probe = new URL(raw.startsWith('//') ? `https:${raw}` : raw);
    if (probe.protocol !== 'http:' && probe.protocol !== 'https:') return '';
    if (!probe.hostname) return '';
  } catch {
    return '';
  }
  return raw.replace(/\/+$/, '');
}

// 构建期可选：VITE_STATIC_CDN_BASE=https://cdn.example.com/wcb npm run build
// 运行时插件配置 static_cdn_base 会覆盖 index.html 里的资源前缀与注入值。
const buildCdnBase = normalizeCdnBase(loadEnv(process.env.NODE_ENV || 'production', process.cwd(), 'VITE_').VITE_STATIC_CDN_BASE);

export default defineConfig({
  plugins: [react(), tailwindcss(), hashPublicAssets()],
  base: buildCdnBase || '/',
  // 图标与 manifest 放在 frontend/public，构建时会被拷进 web/ 根目录
  publicDir: 'public',
  resolve: {
    alias: { '@': path.resolve(import.meta.dirname, './src') },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:6200', changeOrigin: false },
      '/media': { target: 'http://127.0.0.1:6200', changeOrigin: false },
    },
  },
  build: {
    outDir: '../web',
    emptyOutDir: true,
    target: 'es2022',
    assetsDir: 'assets',
    rollupOptions: {
      output: {
        entryFileNames: 'assets/app-[hash].js',
        chunkFileNames: 'assets/app-[hash].js',
        assetFileNames: (info) => {
          const name = info.names?.[0] ?? info.name ?? '';
          if (name.endsWith('.css')) return 'assets/app-[hash][extname]';
          return 'assets/[name]-[hash][extname]';
        },
      },
    },
  },
});
