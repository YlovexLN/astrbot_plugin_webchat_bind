# 架构备忘

## 一条消息的完整路径

```
浏览器 POST /api/messages
  → store.append(user) 落库
  → broadcaster.publish 推 SSE
  → inject_parts：构造 AstrBotMessage + WebChatEvent
  → context.get_event_queue().put_nowait(event)
  ── AstrBot pipeline 处理 ──
  → event.send(chain) / event.send_streaming(generator)
  → plugin.on_reply(...) 只入队
  → worker 协程消费
      ├─ 流式：ReplyMerger._feed_streaming → 推 delta SSE（不落库）
      │        结束时 on_stream_end → flush → 落一条
      └─ 非流式：ReplyMerger._absorb → <1200ms 合并 → 落一条
  → broadcaster.publish(message) + publish_stream_end
```

## 分段类型（parts）

| type | 来源 | 前端展示 |
| --- | --- | --- |
| `text` | Plain | 气泡正文 |
| `image` | Image（base64 → 文件） | 图片 |
| `record` | Record（base64 → 文件） | 语音播放器 |
| `reasoning` | chain.type == "reasoning" | 折叠面板 |
| `tool` | chain.type == "tool_call" | 一行工具记录 |
| `usage` | chain.type == "agent_stats" | 回复下方 token 行 |

## 等待占位（前端）

- 位置：`hooks/useChat.ts` 的 `pendingReply` + `components/PendingReply.tsx` + `Thread.tsx` 末尾渲染。
- 置位：`send()` 里 `startPending()`，**不等 POST 返回、不等首个 token**，按下回车当帧就出现。
- 撤掉：① 有内容的流式增量（只有 `usage` 的增量不算）② seq 大于本次提问的 bot 消息 ③ 发送失败 ④ 切会话 / 退出 ⑤ 180s 兜底。
- 文案**不写「思考中」**：reasoning 可能被关掉，模型也可能直接吐正文，占位只表达「回复在路上」。
  现在是「马上就来～ / 正在赶来的路上 / 这就回你～ / 让文字先飞一会儿」每 2.4s 轮换一句，
  三点改成 `.wait-dots` 蹦跳；动画一律遵守 `prefers-reduced-motion`。

## 关键取舍

- **不自己实现指令**：指令照常进 pipeline，由内核命令处理器接管，插件只做补全。
- **平台名伪装**：只在单次调用内部，换 `agent_stats` / `tool_call`。
- **流式优先**：收到 `send_streaming` 时走流式通道；普通 `send` 走合并通道。
