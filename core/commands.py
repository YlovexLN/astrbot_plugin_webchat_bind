"""内置指令表。

只做「补全与展示」，不执行任何东西——指令照常作为消息文本进 AstrBot 的 pipeline，
由内核自己的命令处理器接管，这样插件永远不需要同步内核的指令实现。
"""

from __future__ import annotations

from typing import Any

BUILTIN_COMMANDS: list[dict[str, Any]] = [
    {"name": "help", "args": "", "desc": "查看可用指令", "group": "通用"},
    {"name": "reset", "args": "[会话]", "desc": "重置当前对话上下文", "group": "记忆"},
    {"name": "new", "args": "", "desc": "开一段新会话", "group": "记忆"},
    {"name": "history", "args": "", "desc": "查看当前会话历史", "group": "记忆"},
    {"name": "provider", "args": "[模型]", "desc": "查看或切换当前模型", "group": "模型"},
    {"name": "model", "args": "[模型]", "desc": "查看或切换当前模型", "group": "模型"},
    {"name": "persona", "args": "[名字]", "desc": "查看或切换人设", "group": "模型"},
    {"name": "tts", "args": "", "desc": "用语音朗读上一条回复", "group": "媒体"},
    {"name": "stop", "args": "", "desc": "中止当前正在生成的回复", "group": "通用"},
    {"name": "status", "args": "", "desc": "查看机器人与插件状态", "group": "通用"},
    {"name": "webchat", "args": "", "desc": "查看 Web 前端运行状态", "group": "本插件"},
]


def search(prefix: str = "", limit: int = 50) -> list[dict[str, Any]]:
    prefix = (prefix or "").lstrip("/").strip().lower()
    if not prefix:
        return BUILTIN_COMMANDS[:limit]
    hit = [c for c in BUILTIN_COMMANDS if c["name"].startswith(prefix)]
    # 子串命中的排在后面，方便 /model 也能搜到 provider
    if len(hit) < limit:
        rest = [c for c in BUILTIN_COMMANDS if c not in hit and prefix in c["name"]]
        hit.extend(rest)
    return hit[:limit]


def is_command(text: str) -> bool:
    return bool((text or "").strip().startswith("/"))
