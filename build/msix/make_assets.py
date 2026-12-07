"""从 app/assets/icon.png 生成 MSIX / 商店所需的图标素材。

用法：python build/msix/make_assets.py
输出：build/msix/Assets/*.png
"""
import os

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "app", "assets", "icon.png")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Assets")

# MSIX 资源命名与尺寸（含高 DPI 缩放后缀可选，这里先给 100% 版本）
SQUARE = {
    "StoreLogo.png": 50,
    "Square44x44Logo.png": 44,
    "Square150x150Logo.png": 150,
    "Square310x310Logo.png": 310,
}
WIDE = {"Wide310x150Logo.png": (310, 150)}
SPLASH = {"SplashScreen.png": (620, 300)}


def fit(icon: Image.Image, w: int, h: int) -> Image.Image:
    """按比例缩放到画布内并居中（透明背景）。"""
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    scale = min(w / icon.width, h / icon.height)
    # 方形图标留一点边距，宽图/启动图按高度铺满
    if abs(w - h) < 2:
        scale *= 0.86
    nw, nh = max(1, int(icon.width * scale)), max(1, int(icon.height * scale))
    resized = icon.resize((nw, nh), Image.LANCZOS)
    canvas.paste(resized, ((w - nw) // 2, (h - nh) // 2), resized)
    return canvas


def main():
    os.makedirs(OUT, exist_ok=True)
    icon = Image.open(SRC).convert("RGBA")
    for name, size in SQUARE.items():
        fit(icon, size, size).save(os.path.join(OUT, name))
        print("写入", name, f"{size}x{size}")
    for name, (w, h) in WIDE.items():
        fit(icon, w, h).save(os.path.join(OUT, name))
        print("写入", name, f"{w}x{h}")
    for name, (w, h) in SPLASH.items():
        fit(icon, w, h).save(os.path.join(OUT, name))
        print("写入", name, f"{w}x{h}")
    print("\n完成，输出目录：", OUT)


if __name__ == "__main__":
    main()
