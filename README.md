<div align="center">
  <img src="https://cdn.jsdelivr.net/gh/YlovexLN/astrbot_plugin_webchat_bind@main/assets/logo.png" alt="astrbot_plugin_webchat_bind" width="380" />
</div>

<h1 align="center">astrbot_plugin_webchat_bind</h1>

<p align="center">
  <a href="https://github.com/YlovexLN/astrbot_plugin_webchat_bind/blob/main/metadata.yaml"><img alt="version" src="https://cdn.jsdelivr.net/gh/YlovexLN/astrbot_plugin_webchat_bind@main/assets/badges/version.svg" /></a>
  <a href="https://github.com/YlovexLN/astrbot_plugin_webchat_bind/blob/main/metadata.yaml"><img alt="astrbot" src="https://cdn.jsdelivr.net/gh/YlovexLN/astrbot_plugin_webchat_bind@main/assets/badges/astrbot.svg" /></a>
  <img alt="React 19" src="https://cdn.jsdelivr.net/gh/YlovexLN/astrbot_plugin_webchat_bind@main/assets/badges/react.svg" />
  <img alt="Tailwind v4" src="https://cdn.jsdelivr.net/gh/YlovexLN/astrbot_plugin_webchat_bind@main/assets/badges/tailwind.svg" />
  <a href="https://github.com/YlovexLN/astrbot_plugin_webchat_bind/blob/main/LICENSE"><img alt="license" src="https://cdn.jsdelivr.net/gh/YlovexLN/astrbot_plugin_webchat_bind@main/assets/badges/license.svg" /></a>
  <a href="https://github.com/YlovexLN/astrbot_plugin_webchat_bind"><img alt="GitHub" src="https://cdn.jsdelivr.net/gh/YlovexLN/astrbot_plugin_webchat_bind@main/assets/badges/github.svg" /></a>
</p>

给 AstrBot 一个独立的 Web 聊天界面：账号密码登录、身份绑定真实 QQ 号，和 QQ 端共用同一份人设、长期记忆与技能。

---

## 特性

- **独立前端**：跑在插件自己的端口（默认 6200），不经过 AstrBot 自带的 WebUI，不开 dashboard 也能用
- **单进程**：HTTP 服务就在 AstrBot 进程里（aiohttp），前端是构建好的静态文件，运行时不需要 Node
- **流式与实时**：SSE 推送，逐段输出；断线重连按 `last_seq` 回放，不丢不重
- **回复分层**：上方「耗时」可展开看思考过程、工具调用与参数结果；思考面板默认收起，点击才展开；回复底部单独显示总 token（默认英文 K/M/B，设置里可切中文 万/亿），token 明细（缓存/其他/输出/首字耗时）
- **配置切换**：聊天页顶部按会话切换 AstrBot 配置文件（写入内核 umo 路由，与 dashboard 的「会话配置」一致）
- **QQ 私聊同步**：把绑定 QQ 与机器人的私聊镜像到 Web 的「QQ 私聊」会话；Web 回复只留在 Web，不会发到 QQ（默认关闭）
- **日常操作**：图片/语音收发、引用回复、分支追问、会话重命名与删除、复制回复
- **PC 输入**：Ctrl+V 粘贴图片、右键使用浏览器原生菜单选「粘贴」、拖拽图片到输入区
- **插话**：回复进行中也能发消息，消息立刻进对话，按队列处理
- **三档主题**：跟随系统 / 亮色 / 暗色；手机端抽屉、安全区与输入法适配
- **PWA**：多尺寸图标，可添加到主屏

## 环境

- AstrBot **>= 4.30**
- 运行时依赖只有 AstrBot 自带的 `aiohttp`；`frontend/` 只是源码，部署不需要 Node

## 安装

1. 把本目录放到 `data/plugins/astrbot_plugin_webchat_bind/`
2. 重载插件（或重启 AstrBot）
3. 在插件配置里填 `accounts`，每行一个：

   ```
   alice:一个足够长的随机密码:123456789:爱丽丝
   ```

   格式：`账号:密码:QQ号:昵称`。QQ 号决定这段对话在记忆插件里算谁。
4. 浏览器打开 `http://<主机>:6200`，用上面的账号密码登录

> 也可以直接在 AstrBot 的「插件管理 → 从 GitHub 安装」里填本仓库地址
> （`https://github.com/YlovexLN/astrbot_plugin_webchat_bind`），**无需下载 Release**；
> 安装时拉取默认分支的最新代码，因此「更新」即得到最新版。

> 密码只在首次启动时从配置读取，之后以 `pbkdf2_hmac('sha256')` 哈希存进
> `data/plugin_data/astrbot_plugin_webchat_bind/accounts.json`，配置里不再需要保留明文。

## 配置

| 键 | 说明 | 默认 |
| --- | --- | --- |
| `listen_host` | 监听地址 | `0.0.0.0` |
| `listen_port` | Web 界面端口（AstrBot 面板的 6185 不必对外开放） | `6200` |
| `public_origin` | 页面访问地址，用于 Origin 校验；反向代理改过 Host 时必须填，如 `https://chat.example.lan:6200` | 空 |
| `static_cdn_base` | 静态资源 CDN 域名，如 `https://cdn.example.com/wcb`；仅 JS/CSS/图标/manifest 图标走 CDN | 空 |
| `cookie_secure` | 只有套了 HTTPS 才开；纯 HTTP 内网开了会登录不上 | `false` |
| `session_days` | 登录有效期（天） | `30` |
| `accounts` | 账号表，每行 `账号:密码:QQ号:昵称` | 空 |
| `qq_sync` | 把绑定 QQ 的私聊镜像到 Web「QQ 私聊」；Web 回复不会发到 QQ。开启后需先在 QQ 发一条消息建立会话 | `false` |
| `max_upload_mb` | 单个图片/语音上限（MB） | `16` |
| `login_rate_limit` | 单 IP 每分钟登录尝试上限 | `5` |

登录 cookie 为 `HttpOnly` + `SameSite=Strict`，内容是 HMAC 签名的 `{uid, exp}`。

### 用 CDN 托管静态资源

把 `web/` 目录原样上传到 CDN 的根目录（保留 `assets/` 与图标文件），然后在插件配置里填
`static_cdn_base`。入口 JS/CSS、图标和 PWA 图标会从该域名加载；`/api/*`、`/api/events` 与
`/media/*` 始终使用页面同源地址，所以登录、SSE 与媒体读取不受影响。

构建时也可预置 CDN 前缀：`VITE_STATIC_CDN_BASE=https://cdn.example.com/wcb npm run build`。
运行时配置的 `static_cdn_base` 优先级更高，会覆盖 `index.html` 与 PWA manifest 里的资源前缀。
`public_origin` 仍然是浏览器访问页面的 origin，不是 CDN 域名。

### 静态缓存策略

- JS/CSS/chunk 与图标/favicon 都带内容 hash 文件名，可设置 `public, max-age=31536000, immutable`。
- `index.html` 与 `manifest.webmanifest` 保持 `no-cache`，版本更新后浏览器能立刻拿到新入口。
- `/api/*` 与 SSE 始终 `no-store`；`/media/*` 是 `private, max-age=86400`。
- CDN 若按扩展名配置缓存，务必让 HTML/manifest 不缓存，只给 `assets/*` 与带 hash 的图标长缓存。
- 是否配置 `static_cdn_base` 不影响缓存策略；缓存命中来自内容 hash 文件名。

## 账号与密码

- 配置里的条目**发生变化**时以配置为准（改密码、改 QQ、改昵称都会同步）
- 在 WebUI 设置页改过的账号会被标记为「已接管」，之后不再被配置里的旧值覆盖
- 改密码需要输入当前密码；配置里改密码会重新生成哈希

## QQ 私聊同步

开启 `qq_sync` 后，绑定 QQ 与机器人的**私聊**会镜像到 Web 的「QQ 私聊」会话：

- 需要先在 QQ 里发一条消息来建立会话映射；不会回填开启前的历史。
- Web 与 QQ 共用同一段内核会话：在 Web 里接着聊，模型知道 QQ 前文；但 **Web 发出的回复只留在 Web，不会投递到 QQ**。
- 模型上下文里 Web/QQ 用户消息分别带 `【Web】`/`【QQ】` 前缀，方便模型区分来源；Web/QQ 气泡仍显示原话，不显示标记。
- 只同步已绑定账号的 QQ 私聊；群聊、陌生 QQ 不处理。图片/语音尽力镜像，失败时显示 `[图片]`/`[语音]`。
- 在「QQ 私聊」里切换配置文件，改的是这条 QQ 会话的配置（真实 QQ 也会生效）；关闭开关后不再同步新消息，已建立的会话仍与 QQ 共用上下文。

### QQ 出口安全

共享会话意味着 QQ 侧模型能看到 Web 内容，但 **QQ 发出的聊天消息不能带 Web 内容**（敏感内容可能导致封号）：

- 存在 Web 内容时，QQ 侧回复会自动改为**非流式**；插件在发送前检查整条回复，出现任一 Web 片段里的连续 8 字原文就整条替换为安全提示。
- 模型内部总结/压缩仍可包含 Web（用户确认允许）；被拦截的只是发到 QQ 的消息。
- 这是**原文/复述**级检查，模型改写后的内容不保证被拦；要绝对隔离只能改成“独立上下文 + 脱敏主题”，不在当前实现。

## 开发

```bash
cd frontend
npm install
npm run dev      # 5173，/api 与 /media 代理到 127.0.0.1:6200
npm run build    # 类型检查 + 构建到 ../web（由插件直接 serve）
```

```bash
python -m py_compile main.py core/*.py
python -c "import json;json.load(open('_conf_schema.json',encoding='utf-8'))"
```

> 维护脚本（schema 校验、打包、图标生成）不随仓库发布，只在维护者本地使用。

前端技术栈：React 19 + TypeScript + Vite + Tailwind CSS v4 + shadcn/ui + lucide-react。
主题为中性灰阶（亮/暗两套 token），响应式用 `clamp()` 控制侧栏与内容列宽度。

## 目录

```
main.py             插件生命周期、事件注入、回复 worker、SSE 收尾
core/events.py      事件构造与 ReplyMerger（流式/合并）
core/store.py       SQLite（WAL）+ 媒体文件
core/auth.py        账号、PBKDF2、cookie、限流
core/http_api.py    aiohttp 路由、SSE、静态资源
core/sse.py         广播与回放环
frontend/           React 源码
web/                前端构建产物（随仓库提交，运行时直接 serve）
assets/            logo 与 README 徽章
.agents/            规则、记忆与工作流（面向维护者）
```

## 排障

- **登录一直失败但不报错**：多半是开了 `cookie_secure` 却在用 HTTP，关掉它。
- **点发送没反应**：看日志里的 Origin 校验；配了 `public_origin` 就必须和地址栏完全一致（scheme、host、端口，结尾不要斜杠）。
- **登录提示 429**：触发了 `login_rate_limit`，等一分钟。
- **QQ 消息没同步**：确认 `qq_sync` 已开启、发送者 QQ 与账号绑定一致，并先在 QQ 里发一条消息建立会话映射。
- **端口被占用**：日志会写「端口监听失败」，插件不启动 HTTP 服务，但 AstrBot 其余功能照常。

## 许可

本项目以 [GNU Affero General Public License v3.0](LICENSE)（AGPL-3.0）发布。

AGPL 的要求：如果你修改了本项目并把它作为网络服务提供给他人使用，需要向这些使用者提供修改后的完整源码。
