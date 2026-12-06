<div align="center">
  <img src="assets/logo.png" alt="astrbot_plugin_webchat_bind" width="380" />
</div>

<h1 align="center">astrbot_plugin_webchat_bind</h1>

<p align="center">
  <a href="metadata.yaml"><img alt="version" src="https://img.shields.io/badge/version-0.0.1" /></a>
  <a href="metadata.yaml"><img alt="astrbot" src="https://img.shields.io/badge/AstrBot-%3E%3D4.30" /></a>
  <img alt="React 19" src="https://img.shields.io/badge/React-19" />
  <img alt="Tailwind v4" src="https://img.shields.io/badge/Tailwind-v4" />
  <a href="LICENSE"><img alt="license" src="https://img.shields.io/badge/license-AGPL--3.0" /></a>
  <a href="https://github.com/YlovexLN/astrbot_plugin_webchat_bind"><img alt="GitHub" src="https://img.shields.io/badge/GitHub-repo" /></a>
</p>

<p align="center">给 AstrBot 一个独立的 Web 聊天界面：账号密码登录、身份绑定真实 QQ 号，和 QQ 端共用同一份人设、长期记忆与技能。</p>

---

## 特性

- **独立前端**：跑在插件自己的端口（默认 6200），不经过 AstrBot 自带的 WebUI，不开 dashboard 也能用
- **单进程**：HTTP 服务就在 AstrBot 进程里（aiohttp），前端是构建好的静态文件，运行时不需要 Node
- **流式与实时**：SSE 推送，逐段输出；断线重连按 `last_seq` 回放，不丢不重
- **回复分层**：上方「耗时」可展开看思考过程、工具调用与参数结果；token 明细（缓存/其他/输出/首字耗时）
- **日常操作**：图片/语音收发、引用回复、分支追问、会话重命名与删除、复制回复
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

> 密码只在首次启动时从配置读取，之后以 `pbkdf2_hmac('sha256')` 哈希存进
> `data/plugin_data/astrbot_plugin_webchat_bind/accounts.json`，配置里不再需要保留明文。

## 配置

| 键 | 说明 | 默认 |
| --- | --- | --- |
| `listen_host` | 监听地址 | `0.0.0.0` |
| `listen_port` | Web 界面端口（AstrBot 面板的 6185 不必对外开放） | `6200` |
| `public_origin` | 对外访问地址，用于 Origin 校验；反向代理改过 Host 时必须填，如 `https://chat.example.lan:6200` | 空 |
| `cookie_secure` | 只有套了 HTTPS 才开；纯 HTTP 内网开了会登录不上 | `false` |
| `session_days` | 登录有效期（天） | `30` |
| `accounts` | 账号表，每行 `账号:密码:QQ号:昵称` | 空 |
| `max_upload_mb` | 单个图片/语音上限（MB） | `16` |
| `login_rate_limit` | 单 IP 每分钟登录尝试上限 | `5` |

登录 cookie 为 `HttpOnly` + `SameSite=Strict`，内容是 HMAC 签名的 `{uid, exp}`。

## 账号与密码

- 配置里的条目**发生变化**时以配置为准（改密码、改 QQ、改昵称都会同步）
- 在 WebUI 设置页改过的账号会被标记为「已接管」，之后不再被配置里的旧值覆盖
- 改密码需要输入当前密码；配置里改密码会重新生成哈希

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
python scripts/check_schema.py   # 打包前必跑：type 写错插件会加载失败
python scripts/pack.py           # 生成 dist/astrbot_plugin_webchat_bind-v<版本>.zip
```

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
scripts/            图标生成、schema 校验、打包
assets/             logo 与图标原稿
.agents/            规则、记忆与工作流（面向维护者）
```

## 排障

- **登录一直失败但不报错**：多半是开了 `cookie_secure` 却在用 HTTP，关掉它。
- **点发送没反应**：看日志里的 Origin 校验；配了 `public_origin` 就必须和地址栏完全一致（scheme、host、端口，结尾不要斜杠）。
- **登录提示 429**：触发了 `login_rate_limit`，等一分钟。
- **端口被占用**：日志会写「端口监听失败」，插件不启动 HTTP 服务，但 AstrBot 其余功能照常。

## 许可

本项目以 [GNU Affero General Public License v3.0](LICENSE)（AGPL-3.0）发布。

AGPL 的要求：如果你修改了本项目并把它作为网络服务提供给他人使用，需要向这些使用者提供修改后的完整源码。
