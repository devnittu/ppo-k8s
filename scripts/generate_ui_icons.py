"""Generate crisp, supersampled transparent PNG icons for the operations UI.

Draws geometric enterprise icons at 512x512 (8x supersampling) and downsamples
via LANCZOS to 64x64 RGBA PNGs (and 128x128 for the brand logo) so every control
uses consistent, emoji-free PNG assets.
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "web" / "static" / "icons"
BRAND_OUT = ROOT / "web" / "static" / "brand-logo.png"

SIZE = 512
FINAL_ICON_SIZE = 64
STROKE = 36
COLOR = (0, 0, 0, 255)


def _new_canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def _line_pts(draw: ImageDraw.ImageDraw, pts: list[tuple[float, float]], width: int = STROKE, fill=COLOR) -> None:
    if len(pts) >= 2:
        draw.line(pts, fill=fill, width=width, joint="curve")
    r = width // 2
    for x, y in (pts[0], pts[-1]):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _save_icon(img: Image.Image, name: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    resized = img.resize((FINAL_ICON_SIZE, FINAL_ICON_SIZE), Image.Resampling.LANCZOS)
    resized.save(OUT_DIR / f"{name}.png", format="PNG")


def draw_brand_logo() -> None:
    img, draw = _new_canvas()
    # Hexagonal outer badge in enterprise cobalt blue -> teal accent
    cx, cy, radius = 256, 256, 224
    hex_pts = [
        (cx + radius * math.cos(math.radians(60 * i - 30)),
         cy + radius * math.sin(math.radians(60 * i - 30)))
        for i in range(6)
    ]
    draw.polygon(hex_pts, fill=(37, 99, 235, 255))
    # Inner subtle ring highlight
    inner_r = 196
    inner_pts = [
        (cx + inner_r * math.cos(math.radians(60 * i - 30)),
         cy + inner_r * math.sin(math.radians(60 * i - 30)))
        for i in range(6)
    ]
    draw.polygon(inner_pts, outline=(147, 197, 253, 180), width=10)
    # Predictive waveform inside hexagon
    wave = [(118, 298), (176, 298), (214, 192), (258, 326), (306, 168), (356, 212), (394, 152)]
    _line_pts(draw, wave, width=28, fill=(255, 255, 255, 255))
    # Forecast dot
    draw.ellipse((372, 130, 416, 174), fill=(34, 211, 238, 255))
    BRAND_OUT.parent.mkdir(parents=True, exist_ok=True)
    img.resize((128, 128), Image.Resampling.LANCZOS).save(BRAND_OUT, format="PNG")


def icon_telemetry() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(56, 280), (140, 280), (195, 112), (288, 404), (352, 224), (404, 280), (456, 280)])
    return img


def icon_workload() -> Image.Image:
    img, draw = _new_canvas()
    for y, knob_x in ((136, 172), (256, 336), (376, 216)):
        _line_pts(draw, [(68, y), (444, y)], width=32)
        draw.ellipse((knob_x - 42, y - 42, knob_x + 42, y + 42), fill=COLOR)
    return img


def icon_benchmarks() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(64, 432), (448, 432)], width=32)
    bars = [(96, 272, 176, 432), (216, 160, 296, 432), (336, 80, 416, 432)]
    for box in bars:
        draw.rounded_rectangle(box, radius=20, fill=COLOR)
    return img


def icon_health() -> Image.Image:
    img, draw = _new_canvas()
    for y0 in (84, 276):
        draw.rounded_rectangle((72, y0, 440, y0 + 148), radius=32, outline=COLOR, width=STROKE)
        draw.ellipse((128, y0 + 54, 168, y0 + 94), fill=COLOR)
        _line_pts(draw, [(220, y0 + 74), (384, y0 + 74)], width=30)
    return img


def icon_security() -> Image.Image:
    img, draw = _new_canvas()
    pts = [(256, 60), (420, 124), (420, 256), (256, 452), (92, 256), (92, 124), (256, 60)]
    for i in range(len(pts) - 1):
        _line_pts(draw, [pts[i], pts[i + 1]], width=STROKE)
    _line_pts(draw, [(188, 254), (238, 308), (336, 192)], width=34)
    return img


def icon_theme_dark() -> Image.Image:
    img, draw = _new_canvas()
    draw.ellipse((88, 88, 424, 424), fill=COLOR)
    # Cut inner circle to form crisp crescent
    cut = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cut)
    cd.ellipse((180, 48, 480, 348), fill=(0, 0, 0, 255))
    img_px = img.load()
    cut_px = cut.load()
    for y in range(SIZE):
        for x in range(SIZE):
            if cut_px[x, y][3] > 0:
                img_px[x, y] = (0, 0, 0, 0)
    return img


def icon_theme_light() -> Image.Image:
    img, draw = _new_canvas()
    draw.ellipse((168, 168, 344, 344), outline=COLOR, width=STROKE)
    for deg in range(0, 360, 45):
        rad = math.radians(deg)
        x1 = 256 + 128 * math.cos(rad)
        y1 = 256 + 128 * math.sin(rad)
        x2 = 256 + 188 * math.cos(rad)
        y2 = 256 + 188 * math.sin(rad)
        _line_pts(draw, [(x1, y1), (x2, y2)], width=32)
    return img


def icon_theme_horizon() -> Image.Image:
    img, draw = _new_canvas()
    top = [(256, 72), (440, 176), (256, 280), (72, 176), (256, 72)]
    draw.line(top, fill=COLOR, width=32, joint="curve")
    _line_pts(draw, [(72, 260), (256, 364), (440, 260)], width=32)
    _line_pts(draw, [(72, 344), (256, 448), (440, 344)], width=32)
    return img


def icon_theme_terminal() -> Image.Image:
    img, draw = _new_canvas()
    draw.rounded_rectangle((64, 96, 448, 416), radius=40, outline=COLOR, width=STROKE)
    _line_pts(draw, [(136, 196), (208, 256), (136, 316)], width=34)
    _line_pts(draw, [(244, 316), (364, 316)], width=34)
    return img


def icon_user() -> Image.Image:
    img, draw = _new_canvas()
    draw.ellipse((176, 76, 336, 236), outline=COLOR, width=STROKE)
    draw.arc((96, 276, 416, 520), start=190, end=350, fill=COLOR, width=STROKE)
    return img


def icon_users() -> Image.Image:
    img, draw = _new_canvas()
    draw.ellipse((116, 92, 248, 224), outline=COLOR, width=32)
    draw.arc((56, 260, 308, 470), start=190, end=350, fill=COLOR, width=32)
    draw.ellipse((288, 112, 404, 228), outline=COLOR, width=32)
    draw.arc((272, 268, 464, 456), start=220, end=348, fill=COLOR, width=32)
    return img


def icon_logout() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(240, 80), (96, 80), (96, 432), (240, 432)], width=STROKE)
    _line_pts(draw, [(200, 256), (424, 256)], width=STROKE)
    _line_pts(draw, [(344, 176), (424, 256), (344, 336)], width=STROKE)
    return img


def icon_lock() -> Image.Image:
    img, draw = _new_canvas()
    draw.rounded_rectangle((104, 224, 408, 444), radius=36, outline=COLOR, width=STROKE)
    draw.arc((166, 76, 346, 286), start=180, end=360, fill=COLOR, width=STROKE)
    _line_pts(draw, [(184, 181), (184, 232)], width=STROKE)
    _line_pts(draw, [(328, 181), (328, 232)], width=STROKE)
    draw.ellipse((232, 300, 280, 348), fill=COLOR)
    _line_pts(draw, [(256, 336), (256, 384)], width=28)
    return img


def icon_key() -> Image.Image:
    img, draw = _new_canvas()
    draw.ellipse((72, 168, 232, 328), outline=COLOR, width=STROKE)
    _line_pts(draw, [(232, 248), (440, 248)], width=STROKE)
    _line_pts(draw, [(360, 248), (360, 320)], width=STROKE)
    _line_pts(draw, [(424, 248), (424, 328)], width=STROKE)
    return img


def icon_play() -> Image.Image:
    img, draw = _new_canvas()
    draw.polygon([(128, 88), (416, 256), (128, 424)], fill=COLOR)
    return img


def icon_stop() -> Image.Image:
    img, draw = _new_canvas()
    draw.rounded_rectangle((112, 112, 400, 400), radius=40, fill=COLOR)
    return img


def icon_refresh() -> Image.Image:
    img, draw = _new_canvas()
    draw.arc((88, 88, 424, 424), start=35, end=325, fill=COLOR, width=STROKE)
    _line_pts(draw, [(344, 108), (422, 148), (394, 228)], width=32)
    return img


def icon_warning() -> Image.Image:
    img, draw = _new_canvas()
    pts = [(256, 72), (452, 428), (60, 428), (256, 72)]
    draw.line(pts, fill=COLOR, width=STROKE, joint="curve")
    _line_pts(draw, [(256, 196), (256, 304)], width=34)
    draw.ellipse((236, 346, 276, 386), fill=COLOR)
    return img


def icon_check() -> Image.Image:
    img, draw = _new_canvas()
    draw.ellipse((68, 68, 444, 444), outline=COLOR, width=STROKE)
    _line_pts(draw, [(164, 260), (228, 328), (356, 184)], width=36)
    return img


def icon_pod() -> Image.Image:
    img, draw = _new_canvas()
    outer = [(256, 64), (424, 160), (424, 352), (256, 448), (88, 352), (88, 160), (256, 64)]
    draw.line(outer, fill=COLOR, width=32, joint="curve")
    _line_pts(draw, [(88, 160), (256, 256), (424, 160)], width=30)
    _line_pts(draw, [(256, 256), (256, 448)], width=30)
    return img


def icon_clock() -> Image.Image:
    img, draw = _new_canvas()
    draw.ellipse((68, 68, 444, 444), outline=COLOR, width=STROKE)
    _line_pts(draw, [(256, 144), (256, 264), (344, 316)], width=34)
    return img


def icon_forecast() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(64, 380), (188, 256), (276, 316), (436, 140)], width=STROKE)
    _line_pts(draw, [(332, 136), (440, 136), (440, 244)], width=STROKE)
    return img


def icon_cpu() -> Image.Image:
    img, draw = _new_canvas()
    draw.rounded_rectangle((128, 128, 384, 384), radius=32, outline=COLOR, width=STROKE)
    draw.rounded_rectangle((200, 200, 312, 312), radius=12, fill=COLOR)
    for pos in (188, 256, 324):
        _line_pts(draw, [(pos, 64), (pos, 128)], width=28)
        _line_pts(draw, [(pos, 384), (pos, 448)], width=28)
        _line_pts(draw, [(64, pos), (128, pos)], width=28)
        _line_pts(draw, [(384, pos), (448, pos)], width=28)
    return img


def icon_external() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(256, 96), (96, 96), (96, 416), (416, 416), (416, 256)], width=32)
    _line_pts(draw, [(240, 272), (424, 88)], width=32)
    _line_pts(draw, [(316, 88), (424, 88), (424, 196)], width=32)
    return img


def icon_eye() -> Image.Image:
    img, draw = _new_canvas()
    draw.arc((44, 112, 468, 400), start=200, end=340, fill=COLOR, width=STROKE)
    draw.arc((44, 112, 468, 400), start=20, end=160, fill=COLOR, width=STROKE)
    draw.ellipse((196, 196, 316, 316), outline=COLOR, width=STROKE)
    return img


def icon_eye_off() -> Image.Image:
    img = icon_eye()
    draw = ImageDraw.Draw(img)
    _line_pts(draw, [(92, 420), (420, 92)], width=34)
    return img


def icon_audit() -> Image.Image:
    img, draw = _new_canvas()
    draw.rounded_rectangle((96, 64, 416, 448), radius=32, outline=COLOR, width=STROKE)
    for y in (160, 240, 320):
        _line_pts(draw, [(164, y), (348, y)], width=30)
    return img


def icon_steady() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(64, 256), (144, 232), (224, 272), (304, 240), (384, 264), (448, 252)], width=STROKE)
    return img


def icon_spike() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(56, 344), (168, 344), (236, 92), (308, 344), (456, 344)], width=STROKE)
    return img


def icon_ramp() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(68, 384), (188, 320), (308, 212), (436, 116)], width=STROKE)
    return img


def icon_periodic() -> Image.Image:
    img, draw = _new_canvas()
    pts = []
    for i in range(0, 41):
        x = 56 + i * 10
        y = 256 - 120 * math.sin((i / 40.0) * 2.0 * math.pi)
        pts.append((x, y))
    _line_pts(draw, pts, width=STROKE)
    return img


def icon_plus() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(256, 96), (256, 416)], width=STROKE)
    _line_pts(draw, [(96, 256), (416, 256)], width=STROKE)
    return img


def icon_arrow_up() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(256, 408), (256, 108)], width=STROKE)
    _line_pts(draw, [(136, 224), (256, 104), (376, 224)], width=STROKE)
    return img


def icon_arrow_down() -> Image.Image:
    img, draw = _new_canvas()
    _line_pts(draw, [(256, 104), (256, 404)], width=STROKE)
    _line_pts(draw, [(136, 288), (256, 408), (376, 288)], width=STROKE)
    return img


def main() -> None:
    draw_brand_logo()
    builders = {
        "telemetry": icon_telemetry,
        "workload": icon_workload,
        "benchmarks": icon_benchmarks,
        "health": icon_health,
        "security": icon_security,
        "theme-dark": icon_theme_dark,
        "theme-light": icon_theme_light,
        "theme-horizon": icon_theme_horizon,
        "theme-terminal": icon_theme_terminal,
        "user": icon_user,
        "users": icon_users,
        "logout": icon_logout,
        "lock": icon_lock,
        "key": icon_key,
        "play": icon_play,
        "stop": icon_stop,
        "refresh": icon_refresh,
        "warning": icon_warning,
        "check": icon_check,
        "pod": icon_pod,
        "clock": icon_clock,
        "forecast": icon_forecast,
        "cpu": icon_cpu,
        "external": icon_external,
        "eye": icon_eye,
        "eye-off": icon_eye_off,
        "audit": icon_audit,
        "steady": icon_steady,
        "spike": icon_spike,
        "ramp": icon_ramp,
        "periodic": icon_periodic,
        "plus": icon_plus,
        "arrow-up": icon_arrow_up,
        "arrow-down": icon_arrow_down,
    }
    for name, fn in builders.items():
        _save_icon(fn(), name)
    print(f"Generated {len(builders)} PNG icons in {OUT_DIR} and logo at {BRAND_OUT}")


if __name__ == "__main__":
    main()
