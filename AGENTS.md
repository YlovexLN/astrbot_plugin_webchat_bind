# AGENTS.md

面向 AI 编码助手与新维护者。**改代码前先读 [`.agents/rules/invariants.md`](./.agents/rules/invariants.md) 与 [`.agents/rules/design.md`](./.agents/rules/design.md)。**

## 是什么

AstrBot v4.30.2 插件 `astrbot_plugin_webchat_bind`：一个**独立的 Web 聊天界面**，跑在插件自己的端口（默认 6200），
不经过 AstrBot 自带 WebUI。用户用「账号 + 密码」登录，登录身份绑定到**真实 QQ 号**，因此和 QQ 端共享同一份
人设、长期记忆与技能。

与 AstrBot 的关系：插件与内核同进程，往 `context.get_event_queue()` 塞构造好的事件，再覆写 `send` 旁听回复。
不写 platform adapter，不碰内核。

## 目录

| 路径 | 作用 |
| --- | --- |
| `main.py` | `WebChatBind(Star)`：生命周期、事件注入、回复 worker、流式收尾 |
| `core/events.py` | 事件构造、`WebChatEvent`（覆写 `send` / `send_streaming`）、`ReplyMerger` |
| `core/store.py` | SQLite（WAL）+ 媒体文件，所有 sqlite 调用走 `asyncio.to_thread` |
| `core/auth.py` | 账号表 → PBKDF2、HMAC 签名 cookie、登录限速、Origin 校验 |
| `core/http_api.py` | aiohttp 路由、SSE、静态资源、SPA 兜底 |
| `core/sse.py` | 广播、回放环、ping |
| `core/commands.py` | 内置指令表（只做补全与展示） |
| `frontend/` | React 19 + Vite 8 + Tailwind v4 + shadcn/ui 源码 |
| `web/` | 前端构建产物，由 Python 直接 serve |
| `assets/logo.png` | README 顶部展示图（透明，640 宽） |
| `assets/badges/` | README 用的本地 SVG 徽章 |
| `.agents/` | 规则 / 记忆 / 工作流 |

> `scripts/`（schema 校验、打包、图标生成）与图片原稿属于维护者本地工具，不随仓库发布。

## 硬约束

1. **不改 AstrBot 内核**：不 monkey patch，不在 `astrbot/core` 下建文件，不注册 dashboard `views` / `web_api`。
2. **单进程**：HTTP 服务起在插件里（aiohttp），前端是静态产物，不引入 Node/Rust 后端或额外容器。
3. **持久化只写** `data/plugin_data/astrbot_plugin_webchat_bind/`，不写进插件目录。
4. **端口监听失败只记日志**，不向上抛，不能让 AstrBot 起不来。
5. **`on_reply` 里不 await 慢操作**：解析、落库、推 SSE 都交给独立 worker。
6. **`send` 一定要 `await super().send()`**：插件只旁听，不接管发送。
7. **UI 严格遵循 Pure Neutral**：纯中性黑白灰，禁止彩色品牌强调色，详见 [`.agents/rules/design.md`](./.agents/rules/design.md)。
8. **不在组件里硬编码颜色**：一律用 CSS 变量 / Tailwind 语义类。

## 命令

```bash
# 前端
cd frontend
npm install
npm run dev      # 5173，/api 与 /media 代理到 6200
npm run build    # 类型检查 + 产出到 ../web

# 后端检查
python -m py_compile main.py core/*.py
python -c "import json;json.load(open('_conf_schema.json',encoding='utf-8'))"
python -c "import yaml;yaml.safe_load(open('metadata.yaml',encoding='utf-8'))"
```

Windows 上读文件必须显式 `encoding='utf-8'`。

打包（维护者本地）：

```bash
python scripts/check_schema.py   # 必跑：类型写错插件会直接加载失败
python scripts/pack.py           # 产出 dist/astrbot_plugin_webchat_bind-v<版本>.zip
```

## 测试与临时文件（硬规则）

- 测试代码、脚本、fixture、截图、日志、浏览器 profile、下载物**只能生成在项目根目录内**；
  临时产物统一放 `tests/.tmp/`，禁止写到 `%TEMP%`、用户目录、其它项目或项目外。
- 每轮测试/任务结束必须清理 `tests/.tmp/`、一次性脚本与不再使用的产物；
  多次复用的测试放 `tests/` 保留，并在 `tests/README.md` 记录用法。
- 发现项目外遗留的测试产物要主动清理；只有可复用测试才迁入 `tests/`。

## 别踩的坑（摘要）

完整清单见 [`.agents/memory/pitfalls.md`](./.agents/memory/pitfalls.md)，下面是最容易踩的几条：

- **平台名伪装**只允许发生在单次调用内部，且必须在 `finally` 恢复；不要把 `platform_meta.name` 永久改成 `webchat`。
- `send` 必须 `await super().send()`；覆写 `send_streaming` 时调用基类前先做存在性判断。
- **流式与合并是两套逻辑**：流式增量只推 SSE 不落库，终态落一条；非流式按 <1200ms 合并；`reasoning` 单独收集。
- **聊天区跟随**用 `ResizeObserver` 同时观察内容与滚动容器，回复落库后无条件回底；不要按消息条数判断。
- **流式气泡渲染在正式消息之后**，否则未落库的回复会显示在提问上方。
- **回复卡片是三级结构**（耗时 → 思考/工具 → 详情）；token 明细用原生 `popover` + JS 坐标（Edge 尚不支持 CSS 锚点定位）。
- **侧栏底部是导航**，只放主题 / 设置 / 收起侧栏；退出登录在设置页。
- **平台能力优先**：字号用 rem、滚动条用 `scrollbar-color/width`、错峰用 `sibling-index()`、滚动区加 `scrollbar-gutter`。
- **打包**：`web/assets/` 必须随包；`_conf_schema.json` 的数字类型只有 `int`，没有 `number`。
- **CDN**：`static_cdn_base` 只接管 JS/CSS/图标/manifest 图标（运行时由 `index.html` 注入 `window.__WCB_STATIC_BASE__`）；`/api`、`/api/events`、`/media` 必须同源，不能改成 CDN 域名。
- **静态缓存**：JS/CSS/chunk 与图标/favicon 都带内容 hash，可 `immutable`；HTML/manifest 必须 `no-cache`，API/SSE 必须 `no-store`。
- **分支追问**完全存在插件自己的库里（`threads` / `thread_messages`），不碰内核接口。

## 改完必跑

1. `npm run build` 通过（含 `tsc --noEmit`）
2. `python -m py_compile` 通过
3. 亮色 / 暗色各看一眼截图，确认没有只在一种主题下可读的颜色
4. 375 / 768 / 1280 / 1920 四档宽度无横向溢出、输入框可见

细节见 [`.agents/rules/`](./.agents/rules/)、[`.agents/workflows/verify.md`](./.agents/workflows/verify.md)。