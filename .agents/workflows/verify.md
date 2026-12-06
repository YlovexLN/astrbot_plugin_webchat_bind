# 改完怎么验

## 1. 静态检查

```bash
cd frontend && npm run build      # 含 tsc --noEmit，类型错误会让构建失败
cd .. && python -m py_compile main.py core/*.py
python -c "import json;json.load(open('_conf_schema.json',encoding='utf-8'))"
python -c "import yaml;yaml.safe_load(open('metadata.yaml',encoding='utf-8'))"
```

## 2. 视觉检查

- 亮色 / 暗色**各截一张图**，不要只看一种。
- 检查组件里有没有硬编码颜色：

```bash
grep -rn "#[0-9a-fA-F]\{3,6\}\|rgb(" frontend/src/components --include=*.tsx
```

命中 `src/components/ui/` 之外的都应当改掉。

## 3. 响应式

四个宽度：375 / 768 / 1280 / 1920。

| 宽度 | 期望 |
| --- | --- |
| 375 | 单栏，汉堡开抽屉，输入框贴底可见 |
| 768 | 单栏 + 抽屉，Esc 能关 |
| 1280 | 侧栏 256–288px + 主区 |
| 1920 | 同上，主区不出现大片空白断层 |

断言：`document.documentElement.scrollWidth <= window.innerWidth`。

## 4. 功能回归（改到收发链路时必做）

1. 登录 → 发消息 → 收到回复。
2. 分段回复合并成一条（非流式）；流式时文字逐步增长且最终只落一条。
3. 图片、语音收发。
4. 断网 10 秒后恢复，消息不丢不重（`last_seq` 回放）。
5. 设置页 umo 形如 `webchat_bind:FriendMessage:webchat_bind!<QQ>!<conv>`。
6. 停止插件后端口释放，重载能重新监听。

## 5. 真机验收（本地无法完成）

以下必须装进真实 AstrBot 才能验：

- 插件在 WebUI 里显示、配置能保存。
- 记忆插件认人：web 端与 QQ 端是同一个人。
- 关闭 dashboard 6185 后 6200 仍正常。
- `agent_stats`（token 用量）与 `tool_call` 的真实产出。
