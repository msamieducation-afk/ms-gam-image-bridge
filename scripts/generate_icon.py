"""Generate a crisp modern dark-themed app icon (PNG and multi-size ICO) using Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def generate_icons(assets_dir: Path) -> None:
    assets_dir.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark obsidian background with subtle indigo border
    draw.rounded_rectangle(
        [(8, 8), (248, 248)],
        radius=52,
        fill=(18, 22, 34, 255),
        outline=(99, 102, 241, 255),
        width=6,
    )

    # Accent bridge arc
    draw.arc(
        [(44, 62), (212, 210)],
        start=190,
        end=350,
        fill=(56, 189, 248, 255),
        width=14,
    )

    # Left & right node pillars (Agent <-> Provider bridge)
    draw.rounded_rectangle([(46, 118), (94, 198)], radius=14, fill=(99, 102, 241, 255))
    draw.rounded_rectangle([(162, 118), (210, 198)], radius=14, fill=(16, 185, 129, 255))

    # Central image frame + spark
    draw.rounded_rectangle(
        [(98, 92), (158, 152)],
        radius=12,
        fill=(30, 41, 59, 255),
        outline=(248, 250, 252, 230),
        width=4,
    )
    draw.polygon([(108, 140), (124, 118), (136, 132), (144, 122), (150, 140)], fill=(56, 189, 248, 255))
    draw.ellipse([(136, 102), (148, 114)], fill=(250, 204, 21, 255))

    png_path = assets_dir / "icon.png"
    ico_path = assets_dir / "icon.ico"
    img.save(png_path, format="PNG")
    img.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent / "assets"
    generate_icons(root)
    print("Generated icons in", root)
