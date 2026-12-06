# -*- coding: utf-8 -*-
"""从原稿生成 README logo 与全套站点图标。

原稿是**原生透明** PNG（1254×1254），放在 assets/source/，不需要再抠背景。
缩图策略：按 2 倍逐级降到目标尺寸，再用 LANCZOS 收尾并做一次轻锐化，
避免一次性大比例缩放导致发糊。

用法：
    python scripts/gen_brand.py
依赖：Pillow。只在改图时需要，运行插件不需要。
"""
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC_LOGO = ROOT / "assets" / "source" / "logo-source.png"   # 带 webchat-bind 字样的立绘
SRC_ICON = ROOT / "assets" / "source" / "avatar-source.png"  # 贴纸版，用做图标
ASSETS = ROOT / "assets"
PUB = ROOT / "frontend" / "public"
WEB = ROOT / "web"
ASSETS.mkdir(exist_ok=True)


def downscale(img: Image.Image, size: int | tuple[int, int], sharpen: bool = True) -> Image.Image:
    tw, th = (size, size) if isinstance(size, int) else size
    out = img
    w, h = out.size
    while w >= tw * 2 and h >= th * 2:
        w, h = max(w // 2, tw), max(h // 2, th)
        out = out.resize((w, h), Image.LANCZOS)
    out = out.resize((tw, th), Image.LANCZOS)
    if sharpen:
        out = out.filter(ImageFilter.UnsharpMask(radius=0.6, percent=60, threshold=2))
    return out


def save(img: Image.Image, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)


def on_white(img: Image.Image, size: int) -> Image.Image:
    """垫白底：iOS 主屏图标与 Android 蒙版不支持透明。"""
    small = downscale(img, size, sharpen=False)
    canvas = Image.new("RGB", (small.width, small.height), (255, 255, 255))
    canvas.paste(small, (0, 0), small)
    return canvas


logo_src = Image.open(SRC_LOGO).convert("RGBA")
icon_src = Image.open(SRC_ICON).convert("RGBA")

# ── README logo：640 宽，保留透明 ─────────────────────────────
w = 640
save(downscale(logo_src, (w, round(logo_src.height * w / logo_src.width))), ASSETS / "logo.png")

# ── 站点图标：透明 PNG ────────────────────────────────────────
for size in (192, 512):
    icon = downscale(icon_src, size)
    for d in (PUB, WEB):
        save(icon, d / f"icon-{size}.png")

# maskable：留 10% 安全边距，垫白（Android 蒙版会裁切，透明边不可靠）
safe = 512 * 8 // 10
inner = downscale(icon_src, safe, sharpen=False)
canvas = Image.new("RGB", (512, 512), (255, 255, 255))
off = (512 - safe) // 2
canvas.paste(inner, (off, off), inner)
for d in (PUB, WEB):
    save(canvas, d / "icon-maskable-512.png")

# apple-touch-icon：180，不透明
apple = on_white(icon_src, 180)
for d in (PUB, WEB):
    save(apple, d / "apple-touch-icon.png")

# favicon：小尺寸锐化保守一些
for size, pct in ((16, 25), (32, 30), (48, 40), (64, 40)):
    small = downscale(icon_src, size, sharpen=False).filter(
        ImageFilter.UnsharpMask(radius=0.4, percent=pct, threshold=3)
    )
    for d in (PUB, WEB):
        save(small, d / f"favicon-{size}.png")

ico_base = downscale(icon_src, 256, sharpen=False)
for d in (PUB, WEB):
    ico_base.save(ico_base_dummy := d / "favicon.ico",
                  sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

# ── 插件市场 logo.png（256）：带字样那版，透明 ────────────────
save(downscale(logo_src, 256), ROOT / "logo.png")

print("done")
for p in sorted([*ASSETS.glob("*.png"), *PUB.glob("*.png"), *PUB.glob("*.ico"), ROOT / "logo.png"]):
    print(f"{p.relative_to(ROOT)}  {p.stat().st_size // 1024}KB")
