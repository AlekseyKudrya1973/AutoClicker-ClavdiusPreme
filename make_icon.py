# -*- coding: utf-8 -*-
"""Иконка Clavdius preme — вариант C: тёмный квадрат ED + оранжевый бюст.

Собирает claudius.png (256) и claudius.ico (10 размеров) из исходного бюста
`claudius_source.png`. Запускать из папки проекта:

    python make_icon.py

Файлы `claudius.png` / `claudius.ico` нужны и для значка окна, и для сборки exe
(в spec: `icon=claudius.ico`, `datas`). Без них PyInstaller падает.
"""
from pathlib import Path

from PIL import Image, ImageDraw

PROJECT = Path(__file__).resolve().parent
SRC = PROJECT / "claudius_source.png"

BG = (19, 19, 19, 255)          # #131313 — фон тёмной темы
ACCENT = (255, 157, 0, 255)     # #ff9d00 — акцент ED
RADIUS = 46
BORDER = 6
INNER = 178                     # размер бюста (вариант C)
VIGNETTE = 0.8
SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]


def build_lut():
    """Светло-серый мрамор → оранжевый, тени → тёмно-коричневый."""
    lut = []
    for value in range(256):
        t = value / 255.0
        if t < 0.5:
            r, g, b = int(40 + 110 * (t / 0.5)), int(18 + 52 * (t / 0.5)), 0
        else:
            k = (t - 0.5) / 0.5
            r, g, b = int(150 + 105 * k), int(70 + 120 * k), int(70 * k)
        lut.append((r, g, b))
    return lut


def tinted_face():
    face = Image.open(SRC).convert("RGBA")
    gray = face.convert("L")
    lut = build_lut()
    tinted = Image.new("RGBA", face.size)
    tinted.putdata([lut[gray.getpixel((x, y))] + (face.getpixel((x, y))[3],)
                    for y in range(face.height) for x in range(face.width)])
    return tinted


def vignette(image, strength):
    """Плавно погасить края круга, чтобы бюст растворялся в фоне."""
    w, h = image.size
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    steps = 60
    for i in range(steps + 1):
        k = i / steps
        r = (w / 2) * k
        v = int(255 * (1.0 - (1.0 - k) ** 2 * strength))
        d.ellipse((w / 2 - r, h / 2 - r, w / 2 + r, h / 2 + r), fill=v)
    out = image.copy()
    out.putalpha(mask)
    return out


def render(size, tinted):
    scale = size / 256.0
    radius = max(2, int(round(RADIUS * scale)))
    border = max(1, int(round(BORDER * scale)))
    inner = max(8, int(round(INNER * scale)))

    icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(icon)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=BG)
    if border * 2 < size:
        d.rounded_rectangle((border // 2, border // 2,
                             size - 1 - border // 2, size - 1 - border // 2),
                            radius=max(1, radius - 2), outline=ACCENT, width=border)

    bust = vignette(tinted.resize((inner, inner), Image.LANCZOS), VIGNETTE)
    icon.alpha_composite(bust, ((size - inner) // 2, (size - inner) // 2))
    return icon


def main():
    if not SRC.exists():
        raise SystemExit("нет исходника: %s" % SRC)
    tinted = tinted_face()
    frames = [render(size, tinted) for size in SIZES]
    frames[-1].save(PROJECT / "claudius.png")
    frames[-1].save(PROJECT / "claudius.ico", format="ICO",
                    sizes=[(s, s) for s in SIZES])
    print("готово: claudius.png (256) и claudius.ico (%d размеров)"
          % len(SIZES))


if __name__ == "__main__":
    main()
