"""Generate the Windows and preview icons from the WenVeil brand geometry."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parent
CANVAS = 1024
SCALE = CANVAS // 256


def px(value: int) -> int:
    return value * SCALE


def build_icon() -> Image.Image:
    image = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (px(8), px(8), px(248), px(248)),
        radius=px(58),
        fill="#10233F",
    )
    draw.rounded_rectangle(
        (px(61), px(35), px(182), px(220)),
        radius=px(20),
        fill="#F8FAFC",
    )
    draw.polygon(
        [(px(142), px(35)), (px(182), px(77)), (px(142), px(77))],
        fill="#BFDBFE",
    )
    draw.line(
        (px(86), px(108), px(156), px(108)),
        fill="#2563EB",
        width=px(12),
    )
    draw.line(
        (px(86), px(137), px(139), px(137)),
        fill="#60A5FA",
        width=px(12),
    )
    draw.polygon(
        [
            (px(25), px(191)),
            (px(220), px(79)),
            (px(242), px(122)),
            (px(47), px(232)),
        ],
        fill="#14B8A6",
    )
    draw.line(
        (px(73), px(191), px(103), px(207), px(170), px(151)),
        fill="white",
        width=px(17),
        joint="curve",
    )
    return image


def main() -> None:
    source = build_icon()
    preview = source.resize((256, 256), Image.Resampling.LANCZOS)
    preview.save(ROOT / "wenveil_logo.png", optimize=True)
    preview.save(
        ROOT / "wenveil.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )


if __name__ == "__main__":
    main()
