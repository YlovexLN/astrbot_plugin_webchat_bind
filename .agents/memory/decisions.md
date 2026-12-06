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
