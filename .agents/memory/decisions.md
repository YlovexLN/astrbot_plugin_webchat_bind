# 决策记录

## 2026-12-03 前端 Svelte → React

原提示词限制依赖只能是 svelte 系列，用户改为 React + shadcn/ui + lucide-react。
后果：前端整体重写；`web/` 产物体积从 81KB 涨到约 358KB（gzip 112KB），可接受。

## 2026-12-03 主题：三档 system / light / dark

用户明确要求跟随系统为默认。首次渲染前在 `main.tsx` 同步加 `.dark` 类，避免闪白。

## 2026-12-03 配色：换为 Pure Neutral

早期用过紫灰、琥珀两套配色，用户判定「丑」。最终按用户给定的 Pure Neutral 规范落地：
纯中性黑白灰，主按钮黑白反转，AI 消息透明。**不再自行引入彩色强调色。**

## 2026-12-03 平台名伪装取 token

内核只在平台名 `== "webchat"` 时下发 `agent_stats`。用户要求保持 `webchat_bind` 同时拿到 token。
方案：单次调用内临时改名，`finally` 恢复。风险：依赖内核实现细节，升级可能静默失效（不影响收发）。

## 2026-12-03 不做 Tauri

评估过：本机无 Rust + MSVC，且 Tauri 只是 WebView 外壳，不改变界面观感；还引入跨域与鉴权改造。
用户确认「只做前端，不做 app」。

## 2026-12-08 斜杠指令失效修复 + /new 会话同步

Web 端所有指令失效的根因是 `build_event()` 预置了 `is_wake=True`，让内核跳过唤醒前缀剥离，
`/new` 匹配不到 `new`。改为不预置，交给内核私聊唤醒分支（平台名恒为 `webchat`，两条链路都命中）。

`/new` 只改内核 cid，Web 的 conv 由插件维护，所以发送后比对 cid，真变了才新建 Web 会话
（并写一条消息，否则侧栏看不到），再通过 `publish_global('conv_switch')` 通知前端切换。
QQ 侧 /new 走同一 umo，同样同步。

## 2026-12-07 共享会话来源标记 + 思考面板默认收起

用户要求模型能区分共享历史里的 Web/QQ 消息。做法：Web 消息只在注入用的 `pipeline_text` 前加 `【Web】`，
QQ 消息只在 `event.message_str` 前加 `【QQ】`；`message_obj`/`display` 不动，所以 Web/QQ 气泡保持原话。
命令（`/` 开头）跳过，避免破坏指令匹配。思考面板 `thinkOpen` 默认 false，生成中也不自动展开，
用户点击「思考了 N 次」才展开。

## 2026-12-07 QQ 出口安全：共享会话 + 发送前拦截

用户确认允许共享同一段内核会话，模型内部总结可含 Web；只要求 QQ 发出去的消息不含 Web。
做法：QQ 事件入口查 `recent_web`（source=web 的共享会话消息），存在 Web 时
`event.set_extra("enable_streaming", False)`；`on_llm_request` 给 QQ 请求加“禁止输出 Web”规则；
`on_decorating_result` 用 8-gram 原文命中检查，命中整条替换为 SAFE_TEXT。
`messages` 增加 source=web|qq 并迁移老库。限制：只挡原文/复述，改写不保证；流式必须关。

## 2026-12-07 QQ 私聊同步：共用 QQ 的 umo，但回复只留 Web

用户要求 Web 能看到 QQ 里聊了什么、回复不发到 QQ。做法：插件旁听绑定 QQ 的私聊入站
（@filter.event_message_type）与 bot 出站（@filter.after_message_sent，流式用 on_llm_response 文本兜底），
写 qq_links(uid -> conv/platform_id/session_id/umo) 并镜像到 Web 的「QQ 私聊」会话。
Web 在该会话发消息时用真实 QQ 的 umo 注入（platform id = QQ 适配器，name 仍保持 webchat），
因此模型与 QQ 共用上下文；回复由 WebChatEvent 覆写的 send 只推 Web，基类 send 是空实现，不会到 QQ。
只处理绑定 QQ 的私聊，默认关闭，不做历史回填。

## 2026-12-07 配置切换按会话走内核 umo 路由

参考官方 webchat 的 `ConfigSelector`：它把当前会话的 umo 写进内核 `UmopConfigRouter`。
插件采用同一机制（`context.astrbot_config_mgr` 的 `get_conf_list/get_conf_info` 读，
`ucr.update_route/delete_route` 写），**不复制配置、不改内核、不新增插件配置项**。
切换粒度是单个会话（用户确认）；选「默认配置」等于删除该 umo 的路由。
内核没有这些对象时入口隐藏。切换只对之后的 pipeline 执行生效，正在生成的回复不受影响。
