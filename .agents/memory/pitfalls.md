# 踩坑清单

> 从 `AGENTS.md` 拆出，避免主文件过长。改收发链路、打包或界面之前先扫一遍。

- **绝不要预置 `event.is_wake` / `is_at_or_wake_command`**：内核 `WakingCheckStage` 用
  `for wake_prefix in [] if is_wake else wake_prefixes` 决定是否剥离唤醒前缀。预置 True 会让整个剥离循环跳过，
  `/new` 永远匹配不到 `new` 指令，被当成聊天交给模型（Web 端所有斜杠指令失效就是这么来的）。
  交给内核判定：私聊分支会置位两者并顺手剥掉前缀。
- **`/new` 只改内核 cid，插件 conv 不变**：发送后用 `conversation_manager.get_curr_conversation_id(umo)`
  比对 `_conv_cid`，真变了才新建 Web 会话。新会话必须写一条消息，否则 `_conversations_sync` 按 messages
  聚合，侧栏里看不到它。切换通知走 `broadcaster.publish_global('conv_switch')`（按 conv 订阅的 SSE 收不到）。
- **`AstrMessageEvent.send_streaming` 在基类里是空实现**，平台适配器要自己覆盖；覆盖后仍应调用基类（要做存在性判断，基类实现变化不该让插件崩）。
- **内核用 `event.get_platform_name() == "webchat"` 决定是否下发 `agent_stats` 与结构化 `tool_call`**。本插件平台名是 `webchat_bind`，所以在单次调用内部临时伪装平台名，`finally` 恢复。umo / sender 不受影响。
- **流式与合并是两套逻辑**：流式增量只推 SSE 不落库，终态落一条；非流式仍按 <1200ms 合并。
- **聊天区跟随滚动要按「内容高度」判断，不能按消息条数**：等待占位（+1）换成正式回复（+1）时条数不变，
  可回复比胶囊高得多；流式中同一条消息逐字变高，条数更是不变。一旦漏滚、间距又超过阈值，
  `atBottom` 会变成 false，之后所有回复都不再跟随。`Thread.tsx` 现在用 `ResizeObserver` 同时观察
  **内容容器与滚动容器**：高度一变且用户本来就在底部就贴底；流式过程中用户主动上翻时绝不抢滚动。
  手机端必须观察滚动容器本身——输入法弹起/收起、地址栏收放只改容器高度，内容高度不变，
  而且不触发滚动事件，只观察内容会让 `atBottom` 一直是过期值。发送时也要主动进入跟随模式。
  **回复落库后无条件回底**（`lastBotSeq` 变化时），因为用户可能在等待动画期间上翻过；
  否则「问了问题却看不到回复」比被拽一下更糟。
- **流式气泡要渲染在正式消息之后**：`Thread.tsx` 里 `chat.deltas` 的块一旦排在 `chat.messages` 前面，
  还没落库的回复就会显示在提问上方（旧的流式测试只数 `[data-role="bot"]`，会把增量气泡当成落库回复，
  所以没暴露）。判断「回复是否已落库」要排除 `data-seq="9007199254740991"` 的增量占位。
- **回复卡片是三级结构**（`MessageItem.tsx`）：最上面「运行了 X 秒」→ 展开是「思考了 N 次」与工具调用 →
  再点开才是思考正文 / 工具参数结果。流式时标题是「正在赶来…」并自动展开，落库后新组件默认折叠；
  没有思考或工具时标题只显示耗时、不可点。标题文案走可爱路线并按时长分三档（「咻！1.6 秒搞定」/「5.4 秒就答完啦」/
  「认认真真答了 21.5 秒」），**数字按实际值显示、保留一位小数、不四舍五入**。
  token 明细用原生 `popover` + JS 坐标（见下面的平台能力条目）。别写成内联块（会把消息列表顶开），
  也别用容器内 absolute（会被 `overflow-y-auto` 裁掉）。「花了 X 秒」优先用内核 `agent_stats.duration`，
  没有时后端用「注入 → 落库」墙钟兜底。
- **侧栏底部是导航，不是弹出菜单**：「主题 / 设置 / 收起侧栏 / 退出」是一串 Tab 可达的命令，按
  `<nav aria-label="应用操作">` 标注；不要加 `role="menu"` / `role="menuitem"` / focusgroup（那套是给
  方向键操作的复合控件用的，指南明确说短列表应保持 navigation 语义）。行高桌面 40px、手机抽屉 44px。
  这里只放「主题 / 设置 / 收起侧栏」——**退出登录在设置页里**，侧栏不重复列一行；
  主题行右侧显示当前模式而不是把状态塞进文案。
- **CSS 层与对比度**：token 在无层样式里，`@layer base` 内的 `@media (prefers-contrast / forced-colors)`
  覆盖会被无层规则压过——这类覆盖要写在 `@layer` 外。次级文字别用 `/70` 半透明（侧栏上会掉到 4.3:1），
  用调深后的 `--muted-foreground`；标题 `text-wrap: balance`、正文 `pretty`。
- **平台能力优先（modern-web-guidance）**：token 明细用原生 `popover`（顶级层 + 浏览器负责点外部/Esc 关闭），
  坐标仍用 JS 算——**CSS 锚点定位 Chrome/Edge 尚不支持**，别照搬 anchor positioning；滚动条用
  `scrollbar-color` / `scrollbar-width`，旧的 `::-webkit-scrollbar` 必须包在 `@supports not (scrollbar-color: auto)` 里；
  三点错峰用 `sibling-index()` 并保留 `nth-child` 兜底；字号用 rem（跟随系统字号），不要写 px；
  聊天滚动区加 `scrollbar-gutter: stable`，避免消息增减时横向抖动。
- **插话**：回复进行中发出的消息，前端在用户气泡上加「插话」标记，等这条消息之后的回复落地就撤掉；
  AstrBot 的 event queue 会把它排在当前回复之后处理，前端不做打断。
- **`reasoning` 段单独收集**，不并进正文气泡。
- **shadcn CLI 在别名解析失败时会生成字面量目录 `@/`**，并把 `@/lib/utils` 误写成 `from "cn"`。生成后务必检查 `src/components/ui/*.tsx` 的 import。
- **主题有三种模式**（system / light / dark），默认 system；首屏在 `main.tsx` 里同步定主题，避免闪白。
- **不要用 Radix 的 `ScrollAreaPrimitive`**：它内部包了一层 `display: table` 的 div，宽度会按内容的 min-content 撑开，侧栏遇到长串会话 id 时会把整列顶宽（卡片溢出、圆角被破坏）。`src/components/ui/scroll-area.tsx` 已换成本地原生 `overflow-y-auto` 实现。
- **长串文本要有硬约束**：会话 id 这类不含空格的连续串，`truncate` 之外的容器必须带 `min-w-0`，并且宽度由父级决定（不要用 `w-fit` / `display:table`）。
- **重启不要清数据目录**：`cookie_secret.bin` 是 cookie 的签名密钥，删了它等于让所有已登录浏览器失效。
  本地调试脚本重启时保留 `plugin_data/`，要清数据请显式写一个单独的 reset 命令。
- **缩图要分步降采样**：1254px 直接 `resize` 到 32/64 会明显发糊。用本地 `gen_brand.py` 里的
  `downscale()`（按 2 倍逐级 + LANCZOS + 轻微 UnsharpMask）。小尺寸锐化要更保守，否则出噪点。
- **favicon 要给足尺寸**：只挂一个 16/32 时，高分屏或书签栏会放大显示而模糊。`index.html` 里挂了
  16/32/48/64/192 与多尺寸 `.ico`，浏览器按 DPI 自选。
- **原稿必须是原生透明**：不要用白底图抠图。角色脸、眼、头发里都有纯白高光，按颜色或按连通区域
  去背景都可能误伤，而且边缘会有白边。直接用导出时带 alpha 的 PNG。
- **JPEG 不支持透明**：需要白底的地方（apple-touch-icon、maskable、任何 .jpg）要显式垫白，
  否则透明区会显示成黑块。
- **静态缓存只认内容 hash**：Vite 的 `hashPublicAssets` 把 `public/` 里的图标/favicon 改成 `<name>.<hash>.<ext>`，并同步替换 HTML/manifest/JS。不要给未版本化的 HTML/manifest/旧图标设 immutable；后端只给 `assets/*` 和带 hash 的文件长缓存。
- **CDN 只接管静态资源**：`static_cdn_base` 仅替换入口 JS/CSS、图标与 PWA manifest 图标；
  `/api`、`/api/events`、`/media` 保持相对路径同源。整站 CDN/独立 API 域名会破坏 `SameSite=Strict`
  cookie、`Origin` 校验与 SSE，不在支持范围。构建期 `VITE_STATIC_CDN_BASE` 与运行时
  `static_cdn_base` 同时存在时以后者为准。
- **打包时不要按目录名排除**：`pack.py` 曾经把 `assets` 当成"要排除的目录名"，结果连
  `web/assets/`（前端入口 JS/CSS）一起排除了，装上去就是白屏。现在只排除**插件根目录下的**
  `assets/`，并且 `pack.py` 在打包前后都会校验 `index.html` 引用的每个 `/assets/` 文件都在包里。
- **分支（Thread）完全存在插件自己的库里**：`threads` + `thread_messages` 两张表，不碰内核的
  `/api/v1/chat/threads`。追问时把「选中原文 + 分支历史 + 现在的问题」拼成上下文注入**同一条会话**，
  回复落库时按 `pending_thread_conv` 里的登记归到分支表，主会话不会多出这条。
- **`_SCHEMA` 是元组，每条单独 `execute`**：sqlite3 一次只能执行一条语句，把两条 CREATE TABLE 塞进
  同一个字符串会让整个插件初始化失败（服务直接起不来）。
- **账号有两种来源**：配置里的 `accounts`（账号:密码:QQ号:昵称）与 WebUI 的「账号设置」。
  WebUI 改过的账号会把 `cfg_fp` 置空，`sync_accounts` 见到空指纹就跳过——**配置不再覆盖它**，
  否则用户改完密码一重载就被配置里的旧值冲掉。
- **改密码/改绑定 QQ 必须带当前密码**：前端只带登录态是不够的，接口层会校验 `current_password`。
- **`web/assets/` 必须随包**：`_serve_index` 会在引用缺失时返回 **503 可读报错页**（列出缺哪些文件），
  而不是吐一个空壳 HTML 让用户对着白屏猜。
- **`_conf_schema.json` 的 type 只有 10 种**：`int / float / bool / string / text / list / file /
  object / template_list / dict`。**没有 `number`**——写 `"type": "number"` 会让插件直接加载失败
  （面板显示「加载失败插件」）。数字一律用 `int`。本地的 `check_schema.py` 与打包前检查都会拦这个。
- **原稿放 `assets/source/`、文件名用英文**：中文文件名在 CI、zip 打包和跨平台路径上容易出问题。
  打包发布时可用 `.gitattributes` 的 `export-ignore` 或打包脚本排除 `assets/source/`（约 4MB，运行不需要）。
- **来源标记只加在模型上下文**：Web 在 `h_post_message` 的 `pipeline_text` 前加 `【Web】`；
  QQ 在 `on_qq_private_message` 改 `event.message_str` 加 `【QQ】`。不要改 `message_obj`/`display`，
  否则 Web/QQ 气泡会看到标记。以 `/` 开头的命令跳过，否则指令匹配会被前缀破坏。
- **PC 粘贴/拖放图片**：`onPaste` 要同时读 `clipboardData.files` 和 `items`（截图工具常只给 items）；
  拖放要在输入区 preventDefault，并在 window 层阻止含 `Files` 的 drop 打开图片。
  右键**不要**自定义菜单/不要 preventDefault：只让 `onContextMenu` 把焦点放到 textarea，
  浏览器原生「粘贴」触发的 `paste` 会复用 `onPaste`。
- **Token 总消耗要单独显示**：取 `usage.total`，放在 meta 行时间之后，不要只塞进 info popover；
  单位偏好存 `localStorage` 的 `wcb.prefs.tokenUnit`（默认 `en`），格式化用 `formatTokenTotal`（英文始终 M、中文 万/亿）。
- **等待占位也要计时**：`PendingReply`（首 token 前的「正在赶来的路上」）与 `MessageItem` 的运行标题是两套组件，
  加计时必须两边都改，否则等待阶段看不到秒数。
- **运行标题的等待点与计时**：三个点放在 `runLabel` 之后；实时秒数用 `elapsed` 状态 +
  `setInterval` 每秒算，`running=false` 时清掉。不要用 `usage.duration` 做实时计时（它要落库后才有）。
- **运行标题与思考卡片必须同宽**：bot 消息列在非 mine 时用 `w-full`，运行标题也用 `w-full`；
  标题右侧用 `pr-3` 对齐卡片的 `px-3`。否则只有 reasoning 的流式消息列会缩到卡片宽度，
  标题溢出/换行、箭头错位（用户截图里的「小跑着来啦」折行就是这么来的）。
- **思考面板默认收起**：`MessageItem` 的 `thinkOpen` 不能再用 `useState(running)`，否则流式回复会自动展开；
  只有用户点「思考了 N 次」才展开。
- **QQ 出口检查依赖关闭流式**：共享会话里存在 Web 内容时，必须在 QQ 事件入口
  `set_extra("enable_streaming", False)`；否则回复逐字发到 QQ，`on_decorating_result` 来不及拦截。
  检查用 8-gram 原文命中，只挡原文/复述，模型改写后的内容不保证；`messages.source` 迁移默认 web，
  老 QQ 镜像消息会被当成 Web（保守）。
- **QQ 私聊同步共用 QQ 的 umo**：Web 在「QQ 私聊」里注入的事件 platform id 是 QQ 适配器的，
  name 仍是 `webchat`（否则拿不到 tool_call/agent_stats）。其他插件会把它当 QQ 事件处理（记忆/人设通常想要），
  这是共用上下文换来的代价；回复不外发靠 `WebChatEvent.send` + 基类空实现，**不要**换成适配器的事件类。
  旁听只处理绑定 uid 的私聊；开关关闭时不新增映射，群聊/陌生 QQ 一律忽略。
- **配置切换要写 umo 路由，不能改事件**：内核在 pipeline 开始时按 `event.unified_msg_origin` 取配置快照，
  所以切换动作必须写 `ucr.update_route(umo, conf_id)`（默认配置则删路由），且只对**之后**的消息生效。
  不要复制配置文件内容，也不要把 `platform_meta.id` 改掉来绕路由——那会破坏记忆与会话隔离。
  列表/生效项分别用 `astrbot_config_mgr.get_conf_list()` 与 `get_conf_info(umo)`；缺 `astrbot_config_mgr` / `ucr`
  时（老版本内核）隐藏入口，不要让接口报错。
