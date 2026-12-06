# .agents

给 AI 助手与维护者的工作笔记。`AGENTS.md` 是入口，这里是细节。

| 路径 | 内容 |
| --- | --- |
| `rules/invariants.md` | 不能违反的硬约束（违反会静默失效） |
| `rules/design.md` | **Pure Neutral 设计规范 v1.0**：颜色 token、字号、圆角、动效、自检 |
| `rules/workspace.md` | 目录边界、编码、依赖、不自行做的事 |
| `memory/architecture.md` | 一条消息从浏览器到落库的完整路径 |
| `memory/pitfalls.md` | 踩坑清单（收发、滚动、打包、界面） |
| `memory/decisions.md` | 关键取舍与原因 |
| `workflows/verify.md` | 改完怎么验：静态检查、视觉、响应式、功能、真机 |

改界面之前先读 `rules/design.md`；改收发链路之前先读 `rules/invariants.md` 与 `memory/architecture.md`。
