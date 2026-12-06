# -*- coding: utf-8 -*-
"""打包可安装的插件 zip 到 dist/。

只装运行必需的：插件代码 + 已构建的 web/ + 配置与元数据。
不装：前端源码、原稿、脚本、文档、缓存。

用法：
    python scripts/pack.py            # 版本号取自 metadata.yaml
"""
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
PLUGIN_NAME = "astrbot_plugin_webchat_bind"

# 进包的顶层条目
INCLUDE_FILES = ["main.py", "metadata.yaml", "_conf_schema.json", "requirements.txt", "README.md", "logo.png"]
INCLUDE_DIRS = ["core", "web"]
# 不允许出现的内容。
# 注意：这里必须是「相对插件根目录的路径」，不能用裸目录名——
# 曾经写成 {"assets"} 按任意一段匹配，结果把 web/assets/（前端产物）也排除了，装上去就是白屏。
EXCLUDE_DIRS = {"__pycache__", "node_modules", "assets", "frontend", "scripts", ".agents", ".git", "dist"}
# 只作用于插件根目录下一级的目录
EXCLUDE_TOP_DIRS = {"assets", "frontend", "scripts", ".agents", ".git", "dist"}
EXCLUDE_ANY_DIRS = {"__pycache__", "node_modules"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo"}


def plugin_version() -> str:
    meta = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
    m = re.search(r"^version:\s*(\S+)", meta, re.MULTILINE)
    return m.group(1) if m else "0.0.0"


def iter_files(base: Path):
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        parts = rel.parts[:-1]
        # 顶层目录白名单：web/assets 属于 web，不在这一层
        if parts and parts[0] in EXCLUDE_TOP_DIRS:
            continue
        if any(part in EXCLUDE_ANY_DIRS for part in parts):
            continue
        if p.suffix in EXCLUDE_SUFFIXES or p.name == ".DS_Store":
            continue
        yield p, rel


def verify_web_assets() -> None:
    """入口 JS/CSS 缺失会让浏览器白屏。打包前必须确认 index.html 引用的每个文件都在。"""
    web = ROOT / "web"
    html = (web / "index.html").read_text(encoding="utf-8")
    refs = set(re.findall(r'/assets/[^"\'\s]+', html))
    if not refs:
        raise SystemExit("web/index.html 里没有 /assets/ 引用，产物可能不对")
    missing = [r for r in sorted(refs) if not (web / r.lstrip("/")).exists()]
    if missing:
        raise SystemExit(f"web/ 缺少 index.html 引用的文件：{missing}\n请先 cd frontend && npm run build")


def check_schema() -> None:
    """类型写错会让插件直接加载失败，打包前必须先过一遍。"""
    supported = {"int", "float", "bool", "string", "text", "list", "file", "object", "template_list", "dict"}
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    bad = [(k, v.get("type")) for k, v in schema.items() if v.get("type") not in supported]
    if bad:
        raise SystemExit(f"_conf_schema.json 含 AstrBot 不支持的类型：{bad}")


def main() -> None:
    check_schema()
    version = plugin_version()
    DIST.mkdir(exist_ok=True)
    zip_path = DIST / f"{PLUGIN_NAME}-v{version}.zip"

    # web/index.html 必须在，否则装上去只有一个空壳
    if not (ROOT / "web" / "index.html").exists():
        raise SystemExit("web/index.html 不存在，请先运行 cd frontend && npm run build")
    verify_web_assets()

    entries: list[tuple[Path, Path]] = []
    for name in INCLUDE_FILES:
        p = ROOT / name
        if p.exists():
            entries.append((p, Path(PLUGIN_NAME) / name))
    for name in INCLUDE_DIRS:
        base = ROOT / name
        if not base.exists():
            continue
        for p, rel in iter_files(base):
            entries.append((p, Path(PLUGIN_NAME) / rel))

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for src, arc in entries:
            zf.write(src, arc.as_posix())

    # 打完再验一遍：入口 JS/CSS 必须在包里
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    lost = [
        r
        for r in sorted(set(re.findall(r'/assets/[^"\'\s]+', html)))
        if f"{PLUGIN_NAME}/web{r}" not in names
    ]
    if lost:
        zip_path.unlink(missing_ok=True)
        raise SystemExit(f"打包结果缺少入口资源，已删除该包：{lost}")

    size_kb = zip_path.stat().st_size / 1024
    print(f"{zip_path.relative_to(ROOT)}  {len(entries)} 个文件  {size_kb:.0f}KB")


if __name__ == "__main__":
    main()