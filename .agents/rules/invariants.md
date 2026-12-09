# 不变量

违反其中任何一条，都会让插件在真机上以「静默失效」的方式坏掉——不报错，但功能没了。

## 1. 不碰内核

- 不修改 `astrbot/` 下任何文件，不 monkey patch。
- 不使用 `context.register_web_api` / `views`（那套挂在 dashboard 下，本项目刻意绕开）。
- 不写 platform adapter。插件只是**往 event queue 塞一个构造好的事件**。

## 2. 消息收发

- 注入：`abm.sender` 的 uid **必须是真实 QQ 号**，否则记忆插件认不出是同一个人。
- `abm.session_id = f"{PLATFORM_NAME}!{uid}!{conv}"`，这是 umo 的来源。
- 覆写 `send` 后**必须** `await super().send(message)`——插件只旁听，不接管。
- 覆写 `send_streaming` 后调用基类要**先做存在性判断**：基类实现可能变化。

## 3. 平台名伪装

内核用 `event.get_platform_name() == "webchat"` 决定是否下发 `agent_stats`（token 用量）与结构化
`tool_call`。本插件平台名是 `webchat_bind`，因此：

- 伪装只允许发生在**单次调用内部**，并且必须在 `finally` 恢复。
- **严禁**把 `platform_meta.name` 永久改成 `webchat`：umo 会与其他适配器撞名，记忆与会话隔离都会乱。

## 4. 性能

- `on_reply` / `on_stream_end` 里只做入队，**不 await 任何慢操作**。
- 解析、媒体落盘、SQLite 写入、推 SSE 全部在独立 worker 里做。
- SQLite 调用一律 `asyncio.to_thread`。

## 5. 生命周期

- 端口监听失败：记 `logger.error`，直接 return，**不抛出**。
- `terminate` 必须：取消 worker → 停 aiohttp（释放端口）→ 关 store。
- 停用/重载后端口必须能被重新监听。

## 6. 数据

- 持久化只写 `data/plugin_data/astrbot_plugin_webchat_bind/`。
- 不把 base64 塞进 SQLite，媒体落文件、库里只记 `media_id`。
- 密码不落明文，只存 PBKDF2 哈希。

## 7. 安全

- Cookie：`HttpOnly` + `SameSite=Strict`，内容为 HMAC 签名后的 `{uid, exp}`。
- 写接口校验 `Origin`。
- 登录失败一律返回「账号或密码错误」，不区分账号是否存在。
- 不把密码或 token 写进日志。

## 8. 流式与合并

- 流式增量**只推 SSE 不落库**；终态**只落一条**。
- 非流式路径仍按「同一 turn 间隔 <1200ms 合并」处理。
- `reasoning` 段单独收集，不并进正文气泡。

## 9. 视觉

- 严格遵循 [`design.md`](./design.md)：纯中性黑白灰，禁止彩色品牌强调色。
- 组件里不硬编码颜色，只用 CSS 变量 / Tailwind 语义类。

## 10. 测试与临时文件

- 测试代码、脚本、fixture、截图、日志、浏览器 profile、下载物只能生成在项目根目录内；
  临时产物统一放 `tests/.tmp/`，禁止写到 `%TEMP%`、用户目录、其它项目或项目外。
- 每轮测试/任务结束清理 `tests/.tmp/`、一次性脚本与不再使用的产物；
  多次复用的测试放 `tests/` 保留，并在 `tests/README.md` 记录。
- 发现项目外遗留的测试产物主动清理；只有可复用测试才迁入 `tests/`。
