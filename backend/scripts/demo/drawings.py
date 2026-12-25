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
