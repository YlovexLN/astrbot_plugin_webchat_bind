# 前端源码

运行产物是仓库根目录的 `web/`，由 Python 侧静态 serve；这个目录只是源码，不参与运行。

```bash
npm install
npm run dev     # 127.0.0.1:5173，/api 与 /media 代理到插件端口 6200
npm run build   # 类型检查 + 直接写进 ../web（emptyOutDir）
```

技术栈：

| 层 | 选型 |
| --- | --- |
| 框架 | React 19 + TypeScript |
| 构建 | Vite 8 + @vitejs/plugin-react |
| 样式 | Tailwind CSS v4（@tailwindcss/vite，变量集中在 `src/index.css`） |
| 组件 | shadcn/ui（Radix 底座，源码在 `src/components/ui/`） |
| 图标 | lucide-react |
| 实时 | 浏览器原生 EventSource，带 last_seq 断线回放 |

结构：

- `src/App.tsx` — 登录 / 聊天 / 设置三态 + 侧栏与抽屉
- `src/hooks/useChat.ts` — 会话、消息、发送、分页
- `src/hooks/useConvStream.ts` — SSE 重连与回放
- `src/lib/api.ts` — fetch 封装与类型
- `src/components/` — LoginPage / Sidebar / Thread / MessageItem / Composer / SettingsPage
- `src/components/ui/` — shadcn/ui 组件（CLI 生成，可直接改）

新增 shadcn 组件：`npx shadcn@latest add <name>`。若 CLI 生成后 import 变成 `from "cn"`，
把它改回 `@/lib/utils` —— 那是 CLI 没读到 `@` 别名时的已知问题。
