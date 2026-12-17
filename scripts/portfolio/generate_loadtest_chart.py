"""根据已验收的压测报告绘制作品集静态图。"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs" / "images" / "09-loadtest-results.png"
WIDTH, HEIGHT = 1440, 780
BACKGROUND = "#f7f9fa"
INK = "#172b3a"
MUTED = "#526575"
GRID = "#d6e0e5"
GREEN = "#23866b"
AMBER = "#d27832"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        (r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def main() -> None:
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    title = font(42, True)
    heading = font(20, True)
    body = font(22)
    small = font(18)

    draw.text((96, 58), "Load-test pass points", fill=INK, font=title)
    draw.text(
        (98, 120),
        "Windows single host  |  Mock LLM  |  First-content P95 threshold: 1,800 ms",
        fill=MUTED,
        font=body,
    )

    left, right = 540, 1310
    top = 260
    chart_width = right - left
    max_ms = 2100
    scale = chart_width / max_ms
    for tick in (0, 600, 1200, 1800):
        x = left + int(tick * scale)
        draw.line((x, top - 28, x, 595), fill=GRID, width=2)
        draw.text((x - 18, top - 68), str(tick), fill=MUTED, font=small)

    target_x = left + int(1800 * scale)
    draw.line((target_x, top - 36, target_x, 600), fill=AMBER, width=3)
    draw.text((target_x + 10, top - 34), "PASS LIMIT", fill=AMBER, font=small)

    rows = (
        (
            "Text only | 4 workers | 200 concurrent",
            1214.3,
            "682/682 successful | 100%",
            GREEN,
        ),
        (
            "One tool call | 1 worker | 10 concurrent",
            1769.1,
            "33/33 successful | 100%",
            GREEN,
        ),
    )
    for index, (label, value, success, color) in enumerate(rows):
        y = top + index * 172
        draw.text((96, y - 4), label, fill=INK, font=heading)
        draw.text((96, y + 40), success, fill=MUTED, font=small)
        end = left + int(value * scale)
        draw.rounded_rectangle((left, y, end, y + 62), radius=7, fill=color)
        draw.text((end + 14, y + 12), f"{value:,.1f} ms", fill=INK, font=body)

    draw.text((left, 625), "First-content P95 (ms)", fill=MUTED, font=small)
    draw.text(
        (96, 700),
        "Finite-duration measurements; not a production capacity claim. Source: repository benchmark report.",
        fill=MUTED,
        font=small,
    )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT, format="PNG", optimize=True)
    print(f"Generated {OUTPUT.relative_to(ROOT)} ({WIDTH}x{HEIGHT})")


if __name__ == "__main__":
    main()
