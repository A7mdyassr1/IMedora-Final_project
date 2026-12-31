"""Simple original drawings for the demo data: company marks. Made here with plain shapes, taken from nowhere."""
import io

from PIL import Image, ImageDraw

SCALE = 4  # drawn large, then reduced: smooth edges


def company_logo(kind: str) -> bytes:
    colours = {"horizon": ("#0f766e", "#f59e0b"), "pulse": ("#1d4ed8", "#ef4444"), "gauge": ("#6d28d9", "#14b8a6")}
    main, accent = colours[kind]
    image = Image.new("RGBA", (640 * SCALE // 2, 320 * SCALE // 2), (255, 255, 255, 0))
    draw = ImageDraw.Draw(image)

    def at(*points):
        return [p * SCALE // 2 for p in points]
    if kind == "horizon":        # a sun over two hills
        draw.ellipse(at(255, 40, 385, 170), fill=accent)
        draw.polygon(at(90, 280, 250, 110, 410, 280), fill=main)
        draw.polygon(at(270, 280, 420, 150, 560, 280), fill="#115e59")
    elif kind == "pulse":        # a ring with a heartbeat line
        draw.ellipse(at(190, 30, 450, 290), outline=main, width=22 * SCALE // 2)
        draw.line(at(110, 165, 250, 165, 285, 90, 330, 235, 365, 165, 530, 165), fill=accent, width=18 * SCALE // 2, joint="curve")
    else:                        # a dial with a pointer
        draw.pieslice(at(170, 40, 470, 340), 180, 360, fill=main)
        draw.pieslice(at(230, 100, 410, 280), 180, 360, fill="white")
        draw.polygon(at(312, 190, 328, 190, 410, 75), fill=accent)
        draw.rounded_rectangle(at(150, 205, 490, 245), 12 * SCALE // 2, fill=main)
    out = io.BytesIO()
    image.resize((640, 320), Image.Resampling.LANCZOS).save(out, "PNG")
    return out.getvalue()


def part_photo(category: str, tint: str = "#0f766e") -> bytes:
    """A simple picture of a kind of spare part on a soft background."""
    k = 2
    image = Image.new("RGB", (480 * k, 480 * k), "#eef5f4")
    draw = ImageDraw.Draw(image)
    dark, light, metal = "#1f3a40", "#ffffff", "#94a3b8"

    def at(*points):
        return [p * k for p in points]

    def box(a, b, c, d, fill, r=18, outline=None):
        draw.rounded_rectangle(at(a, b, c, d), r * k, fill=fill, outline=outline, width=6 * k)

    def line(*points, fill=dark, width=14):
        draw.line(at(*points), fill=fill, width=width * k, joint="curve")
    draw.ellipse(at(70, 380, 410, 430), fill="#d5e3e1")
    if category == "battery":
        box(90, 160, 390, 400, tint)
        box(130, 125, 190, 165, dark, 8), box(290, 125, 350, 165, dark, 8)
        box(90, 250, 390, 330, light, 0)
        line(140, 290, 180, 290, fill=tint), line(300, 290, 340, 290, fill=tint), line(320, 270, 320, 310, fill=tint)
    elif category == "cable":
        for i in range(3):
            draw.arc(at(110 + 22 * i, 100 + 22 * i, 370 - 22 * i, 360 - 22 * i), 20, 380, fill=tint, width=14 * k)
        line(330, 330, 390, 390, fill=tint), box(365, 370, 425, 410, dark, 8)
    elif category == "consumable":
        box(100, 170, 380, 400, light, 14, tint)
        draw.polygon(at(100, 180, 240, 90, 380, 180), fill=tint)
        line(200, 285, 280, 285, fill=tint, width=22), line(240, 245, 240, 325, fill=tint, width=22)
    elif category == "display":
        box(70, 100, 410, 340, dark, 20), box(95, 125, 385, 315, "#0b2529", 8)
        line(110, 225, 190, 225, 215, 165, 245, 280, 270, 225, 370, 225, fill="#5eead4", width=9)
        box(200, 340, 280, 390, metal, 0), box(150, 385, 330, 405, metal, 8)
    elif category == "electronic":
        box(80, 110, 400, 380, tint, 14)
        box(190, 190, 290, 290, dark, 6)
        for i in range(4):
            y = 202 + 24 * i
            line(150, y, 190, y, fill="#fcd34d", width=8), line(290, y, 330, y, fill="#fcd34d", width=8)
        for x in (115, 345):
            draw.ellipse(at(x, 130, x + 24, 154), fill="#eef5f4"), draw.ellipse(at(x, 336, x + 24, 360), fill="#eef5f4")
    elif category == "filter":
        box(110, 110, 370, 390, tint, 16), box(135, 135, 345, 365, light, 4)
        for x in range(150, 345, 26):
            line(x, 140, x, 360, fill="#b6cfcc", width=8)
    elif category == "mechanical":
        cx, cy = 240, 245
        import math
        for i in range(10):
            a = i * math.pi / 5
            x, y = cx + 125 * math.cos(a), cy + 125 * math.sin(a)
            draw.ellipse(at(x - 26, y - 26, x + 26, y + 26), fill=tint)
        draw.ellipse(at(cx - 118, cy - 118, cx + 118, cy + 118), fill=tint), draw.ellipse(at(cx - 48, cy - 48, cx + 48, cy + 48), fill="#eef5f4")
    elif category == "power":
        box(80, 150, 400, 390, metal, 14), box(105, 180, 250, 360, "#cbd5e1", 8)
        for y in range(200, 350, 28):
            line(120, y, 235, y, fill="#64748b", width=8)
        draw.polygon(at(335, 190, 285, 285, 325, 285, 305, 360, 370, 255, 328, 255), fill="#f59e0b")
    elif category == "sensor":
        line(250, 250, 330, 330, 300, 390, 410, 410, fill=dark, width=12)
        box(110, 110, 270, 270, tint, 40), draw.ellipse(at(150, 150, 230, 230), fill="#fca5a5")
    elif category == "tubing":
        for i, r in enumerate((150, 118, 86)):
            draw.ellipse(at(240 - r, 235 - r, 240 + r, 235 + r), outline=tint if i % 2 == 0 else "#7dd3c0", width=18 * k)
        line(360, 330, 415, 385, fill=tint, width=18)
    else:
        draw.polygon(at(240, 90, 390, 170, 240, 250, 90, 170), fill="#7dd3c0")
        draw.polygon(at(90, 170, 240, 250, 240, 410, 90, 330), fill=tint), draw.polygon(at(390, 170, 240, 250, 240, 410, 390, 330), fill="#115e59")
    out = io.BytesIO()
    image.resize((480, 480), Image.Resampling.LANCZOS).save(out, "PNG", optimize=True)
    return out.getvalue()
