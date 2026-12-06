import { memo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy } from 'lucide-react';
import { useEffect } from 'react';
import type { HighlighterCore } from 'shiki/core';
import { cn } from '@/lib/utils';

/** 代码块：左下角语言、右上角复制；shiki 高亮，纯中性主题。 */
function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [html, setHtml] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  // 主题切换后需要重新上色：用 MutationObserver 盯 <html class="dark">
  const [themeTick, setThemeTick] = useState(0);

  useEffect(() => {
    const el = document.documentElement;
    const ob = new MutationObserver(() => setThemeTick((n) => n + 1));
    ob.observe(el, { attributes: true, attributeFilter: ['class'] });
    return () => ob.disconnect();
  }, []);

  useEffect(() => {
    let alive = true;
    const language = (lang || 'text').toLowerCase();
    getHighlighter()
      .then(async (hl) => {
        const target = await resolveLang(hl, language);
        if (!alive) return;
        if (!target) {
          setHtml(null);
          return;
        }
        setHtml(
          hl.codeToHtml(code, { lang: target, theme: isDarkTheme() ? THEME_DARK : THEME_LIGHT }),
        );
      })
      .catch((err) => {
        console.warn('[markdown] 高亮失败，回退纯文本：', err);
        if (alive) setHtml(null);
      });
    return () => {
      alive = false;
    };
  }, [code, lang, themeTick]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* 剪贴板不可用时静默 */
    }
  }

  return (
    <div className="group/code relative my-2 overflow-hidden rounded-lg border border-border bg-chat-code">
      <div className="flex items-center justify-between border-b border-border px-3 py-1">
        <span className="font-mono text-[0.6875rem] text-muted-foreground">{lang || 'text'}</span>
        <button
          type="button"
          onClick={() => void copy()}
          className="flex items-center gap-1 rounded px-1.5 py-0.5 text-[0.6875rem] text-muted-foreground transition-colors hover:text-foreground"
          aria-label="复制代码"
        >
          {copied ? <Check className="size-3" strokeWidth={2.2} /> : <Copy className="size-3" strokeWidth={1.8} />}
          {copied ? '已复制' : '复制'}
        </button>
      </div>
      {html ? (
        <div
          className="mds-code overflow-x-auto p-3 text-[0.8125rem] leading-[1.6]"
          // shiki 输出的是静态 HTML，内容已在服务端转义
          dangerouslySetInnerHTML={{ __html: html }}
        />
      ) : (
        <pre className="overflow-x-auto p-3 font-mono text-[0.8125rem] leading-[1.6]">
          <code>{code}</code>
        </pre>
      )}
    </div>
  );
}

/** 全站只用一个高亮器实例，语言按需加载，避免把全部语法塞进主包。 */
/** 高亮配色跟随主题：亮色用浅底配色，暗色用深底配色，避免亮色下代码发灰看不清。 */
const THEME_DARK = 'github-dark';
const THEME_LIGHT = 'github-light';

function isDarkTheme(): boolean {
  if (typeof document === 'undefined') return true;
  return document.documentElement.classList.contains('dark');
}

/**
 * shiki 全量语法很大。这里用**静态 import 表**而不是拼字符串动态 import——
 * 后者打包器无法静态分析，产物里那个模块根本不存在，运行时静默回退成纯文本。
 */
const LANG_LOADERS = {
  typescript: () => import('shiki/langs/typescript.mjs'),
  tsx: () => import('shiki/langs/tsx.mjs'),
  javascript: () => import('shiki/langs/javascript.mjs'),
  jsx: () => import('shiki/langs/jsx.mjs'),
  json: () => import('shiki/langs/json.mjs'),
  shellscript: () => import('shiki/langs/shellscript.mjs'),
  python: () => import('shiki/langs/python.mjs'),
  html: () => import('shiki/langs/html.mjs'),
  css: () => import('shiki/langs/css.mjs'),
  markdown: () => import('shiki/langs/markdown.mjs'),
  yaml: () => import('shiki/langs/yaml.mjs'),
  sql: () => import('shiki/langs/sql.mjs'),
  go: () => import('shiki/langs/go.mjs'),
  rust: () => import('shiki/langs/rust.mjs'),
  java: () => import('shiki/langs/java.mjs'),
  c: () => import('shiki/langs/c.mjs'),
  cpp: () => import('shiki/langs/cpp.mjs'),
  diff: () => import('shiki/langs/diff.mjs'),
  xml: () => import('shiki/langs/xml.mjs'),
} as const;

/** 代码块里常见的语言别名 → shiki 的语法名 */
const ALIAS: Record<string, keyof typeof LANG_LOADERS> = {
  ts: 'typescript',
  js: 'javascript',
  py: 'python',
  sh: 'shellscript',
  shell: 'shellscript',
  bash: 'shellscript',
  zsh: 'shellscript',
  md: 'markdown',
  yml: 'yaml',
};

let highlighterPromise: Promise<HighlighterCore> | null = null;
const loadedLangs = new Set<string>();

async function getHighlighter(): Promise<HighlighterCore> {
  if (!highlighterPromise) {
    highlighterPromise = (async () => {
      const [{ createHighlighterCore }, { createOnigurumaEngine }] = await Promise.all([
        import('shiki/core'),
        import('shiki/engine/oniguruma'),
      ]);
      return createHighlighterCore({
        themes: [import('shiki/themes/github-dark.mjs'), import('shiki/themes/github-light.mjs')],
        langs: [],
        engine: createOnigurumaEngine(import('shiki/wasm')),
      });
    })();
  }
  return highlighterPromise;
}

/** 语言命中才按需加载；没有对应语法就返回 null，由调用方回退纯文本。 */
async function resolveLang(hl: HighlighterCore, lang: string): Promise<string | null> {
  const key = (ALIAS[lang] ?? lang) as keyof typeof LANG_LOADERS;
  const loader = LANG_LOADERS[key];
  if (!loader) return null;
  if (!loadedLangs.has(key)) {
    const mod = await loader();
    await hl.loadLanguage(mod.default ?? mod);
    loadedLangs.add(key);
  }
  return key;
}

export const Markdown = memo(function Markdown({ text, className }: { text: string; className?: string }) {
  return (
    <div className={cn('mds', className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          // 外链一律新窗口打开，且不传 referrer
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noreferrer noopener">
              {children}
            </a>
          ),
          code({ className, children, ...props }) {
            const raw = String(children ?? '');
            const match = /language-(\w+)/.exec(className ?? '');
            const isBlock = raw.includes('\n') || Boolean(match);
            if (!isBlock) {
              return (
                <code className="mds-inline" {...props}>
                  {children}
                </code>
              );
            }
            return <CodeBlock code={raw.replace(/\n$/, '')} lang={match?.[1] ?? ''} />;
          },
          pre: ({ children }) => <>{children}</>,
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
});