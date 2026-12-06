# -*- coding: utf-8 -*-
"""在打包前检查 _conf_schema.json 是否合法。

AstrBot 只接受固定几种 type，写错（例如用 "number"）会让插件直接加载失败：
    不受支持的配置类型 number。支持的类型有：dict_keys(['int', 'float', 'bool',
    'string', 'text', 'list', 'file', 'object', 'template_list', 'dict'])

用法：
    python scripts/check_schema.py

依赖：无（纯标准库）。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 来源：astrbot/core/config/default.py 的 DEFAULT_VALUE_MAP
# 与 astrbot/core/config/astrbot_config.py::_config_schema_to_default_config 的校验
SUPPORTED_TYPES = {"int", "float", "bool", "string", "text", "list", "file", "object", "template_list", "dict"}


def main() -> int:
    schema_path = ROOT / "_conf_schema.json"
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[失败] _conf_schema.json 不是合法 JSON：{exc}")
        return 1

    bad = []
    for key, value in schema.items():
        if not isinstance(value, dict):
            bad.append((key, "不是对象"))
            continue
        t = value.get("type")
        if t is None:
            bad.append((key, "缺少 type"))
        elif t not in SUPPORTED_TYPES:
            bad.append((key, t))

    if bad:
        print("[失败] 以下配置项的类型 AstrBot 不支持：")
        for key, t in bad:
            print(f"  {key}: {t}")
        print(f"支持的类型：{sorted(SUPPORTED_TYPES)}")
        return 1

    print(f"[通过] {len(schema)} 个配置项类型均合法：{sorted({v['type'] for v in schema.values()})}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
