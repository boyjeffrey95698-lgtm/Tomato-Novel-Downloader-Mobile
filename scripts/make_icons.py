#!/usr/bin/env python3
"""Generate the app icon set for both Android and iOS from one vector-style design.

Pure Pillow (no cairo / no network) so it also runs inside GitHub Actions.

Outputs:
  ios/App/Assets.xcassets/AppIcon.appiconset/*.png + Contents.json
  android/app/src/main/res/mipmap-<dpi>/ic_launcher.png
  android/app/src/main/res/mipmap-<dpi>/ic_launcher_round.png
  android/app/src/main/res/mipmap-<dpi>/ic_launcher_foreground.png  (adaptive foreground)
"""

import json
import math
import pathlib

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

ROOT = pathlib.Path(__file__).resolve().parent.parent
IOS_ICONSET = ROOT / "ios" / "App" / "Assets.xcassets" / "AppIcon.appiconset"
ANDROID_RES = ROOT / "android" / "app" / "src" / "main" / "res"

MASTER = 1024
SS = 2  # supersample factor for crisp edges


def lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def make_background(size: int) -> Image.Image:
    """Warm cream diagonal gradient #FFF8F3 -> #FFEADD -> #FFD3C2."""
    n = 256
    stops = [(0.0, (255, 248, 243)), (0.55, (255, 234, 221)), (1.0, (255, 211, 194))]
    grid = Image.new("RGB", (n, n))
    px = []
    for y in range(n):
        for x in range(n):
            t = (x + y) / (2 * (n - 1))
            if t <= stops[1][0]:
                tt = t / stops[1][0]
                px.append(lerp(stops[0][1], stops[1][1], tt))
            else:
                tt = (t - stops[1][0]) / (1 - stops[1][0])
                px.append(lerp(stops[1][1], stops[2][1], tt))
    grid.putdata(px)
    return grid.resize((size, size), Image.BICUBIC).convert("RGBA")


def radial_glow(size: int, center, radius: int, strength: float) -> Image.Image:
    """White radial glow layer (RGBA)."""
    g = Image.radial_gradient("L")  # black center -> white edge (256x256)
    g = ImageOps.invert(g)  # white center -> black edge
    g = g.resize((radius * 2, radius * 2), Image.BICUBIC)
    alpha = g.point(lambda v: int(v * strength))
    layer = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    mask = Image.new("L", (size, size), 0)
    mask.paste(alpha, (center[0] - radius, center[1] - radius))
    layer.putalpha(mask)
    return layer


def ellipse_mask(size, center, rx, ry, angle=0.0, blur=0.0) -> Image.Image:
    pad = int(max(rx, ry) * 0.6 + blur * 3 + 8)
    w = int(rx * 2 + pad * 2)
    h = int(ry * 2 + pad * 2)
    tmp = Image.new("L", (w, h), 0)
    ImageDraw.Draw(tmp).ellipse([pad, pad, pad + 2 * rx, pad + 2 * ry], fill=255)
    if angle:
        tmp = tmp.rotate(angle, resample=Image.BICUBIC, expand=True)
    if blur:
        tmp = tmp.filter(ImageFilter.GaussianBlur(blur))
    mask = Image.new("L", (size, size), 0)
    mask.paste(tmp, (int(center[0] - tmp.width / 2), int(center[1] - tmp.height / 2)))
    return mask


def superellipse_points(cx, cy, rx, ry, exponent=2.3, steps=360):
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c, s = math.cos(t), math.sin(t)
        x = cx + rx * (abs(c) ** (2 / exponent)) * (1 if c >= 0 else -1)
        y = cy + ry * (abs(s) ** (2 / exponent)) * (1 if s >= 0 else -1)
        pts.append((x, y))
    return pts


def cubic_points(p0, p1, p2, p3, steps=36):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def blend(base: Image.Image, mask: Image.Image, color, opacity=1.0) -> Image.Image:
    if opacity < 1.0:
        mask = mask.point(lambda v: int(v * opacity))
    layer = Image.new("RGBA", base.size, color + (0,))
    layer.putalpha(mask)
    return Image.alpha_composite(base, layer)


def make_glyph(size=MASTER) -> Image.Image:
    """Transparent canvas with the tomato + leaf crown + download arrow."""
    s = size / MASTER
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    def sc(v):
        return v * s

    # soft ground shadow
    shadow = ellipse_mask(size, (sc(512), sc(806)), sc(218), sc(34), blur=sc(22))
    canvas = blend(canvas, shadow, (150, 40, 45), 0.20)

    # tomato body mask
    body_mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(body_mask).polygon(superellipse_points(sc(512), sc(606), sc(256), sc(226), 2.35), fill=255)
    body = Image.new("RGBA", (size, size), (238, 75, 69, 0))
    body.putalpha(body_mask)
    canvas = Image.alpha_composite(canvas, body)

    # volume shading inside the tomato
    hi = ImageChops.multiply(
        body_mask, ellipse_mask(size, (sc(392), sc(468)), sc(212), sc(176), angle=28, blur=sc(105))
    )
    canvas = blend(canvas, hi, (255, 133, 108), 0.72)
    lo = ImageChops.multiply(
        body_mask, ellipse_mask(size, (sc(668), sc(772)), sc(236), sc(150), angle=-28, blur=sc(95))
    )
    canvas = blend(canvas, lo, (176, 38, 46), 0.62)

    # subtle rim shading for definition
    rim_outer = body_mask
    rim_inner = body_mask.filter(ImageFilter.MinFilter(int(18 * s) | 1))
    rim = ImageChops.subtract(rim_outer, rim_inner).filter(ImageFilter.GaussianBlur(sc(2)))
    canvas = blend(canvas, rim, (168, 32, 40), 0.35)

    # glossy highlight
    gloss = ellipse_mask(size, (sc(398), sc(492)), sc(92), sc(42), angle=33, blur=sc(5))
    gloss = ImageChops.multiply(gloss, body_mask)
    canvas = blend(canvas, gloss, (255, 255, 255), 0.30)
    # faint reflected light bottom-right
    refl = ellipse_mask(size, (sc(628), sc(724)), sc(58), sc(24), angle=24, blur=sc(7))
    refl = ImageChops.multiply(refl, body_mask)
    canvas = blend(canvas, refl, (143, 31, 39), 0.18)

    # leaf crown (paint into a mask, then apply a vertical green gradient)
    leaves_mask = Image.new("L", (size, size), 0)
    ld = ImageDraw.Draw(leaves_mask)
    leaves = [
        cubic_points((sc(512), sc(392)), (sc(458), sc(384)), (sc(402), sc(360)), (sc(360), sc(318)))
        + cubic_points((sc(360), sc(318)), (sc(420), sc(312)), (sc(480), sc(336)), (sc(512), sc(378)))[1:],
        cubic_points((sc(512), sc(392)), (sc(566), sc(384)), (sc(622), sc(360)), (sc(664), sc(318)))
        + cubic_points((sc(664), sc(318)), (sc(604), sc(312)), (sc(544), sc(336)), (sc(512), sc(378)))[1:],
        cubic_points((sc(512), sc(382)), (sc(488), sc(346)), (sc(466), sc(312)), (sc(448), sc(276)))
        + cubic_points((sc(448), sc(276)), (sc(490), sc(288)), (sc(514), sc(326)), (sc(522), sc(370)))[1:],
        cubic_points((sc(512), sc(382)), (sc(536), sc(346)), (sc(558), sc(312)), (sc(576), sc(276)))
        + cubic_points((sc(576), sc(276)), (sc(534), sc(288)), (sc(510), sc(326)), (sc(502), sc(370)))[1:],
        cubic_points((sc(510), sc(386)), (sc(532), sc(412)), (sc(540), sc(444)), (sc(530), sc(470)))
        + cubic_points((sc(530), sc(470)), (sc(504), sc(448)), (sc(494), sc(416)), (sc(500), sc(386)))[1:],
    ]
    for leaf in leaves:
        ld.polygon(leaf, fill=255)
    # stem
    ld.polygon(
        cubic_points((sc(500), sc(384)), (sc(504), sc(320)), (sc(508), sc(282)), (sc(508), sc(244)))
        + cubic_points((sc(508), sc(244)), (sc(518), sc(276)), (sc(524), sc(326)), (sc(522), sc(384)))[1:]
        + [(sc(500), sc(384))],
        fill=255,
    )
    leaves_mask = leaves_mask.filter(ImageFilter.GaussianBlur(sc(0.6)))
    grad = ImageOps.colorize(
        Image.linear_gradient("L").resize((size, size), Image.BILINEAR),
        black=(98, 201, 106),
        white=(46, 142, 60),
    )
    leaf_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    leaf_layer = Image.composite(grad.convert("RGBA"), leaf_layer, leaves_mask)
    leaf_layer = blend(leaf_layer, leaves_mask, (30, 110, 48), 0.18)
    leaf_layer.putalpha(leaves_mask)
    canvas = Image.alpha_composite(canvas, leaf_layer)

    # download arrow (white, rounded)
    arrow = Image.new("L", (size, size), 0)
    ad = ImageDraw.Draw(arrow)
    ad.rounded_rectangle(
        [sc(479), sc(512), sc(545), sc(670)], radius=sc(33), fill=255
    )
    w = int(sc(64))
    ad.line([(sc(426), sc(614)), (sc(512), sc(700)), (sc(598), sc(614))], fill=255, width=w, joint="curve")
    r = int(sc(32))
    for cx, cy in [(sc(426), sc(614)), (sc(598), sc(614))]:
        ad.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    canvas = blend(canvas, arrow, (255, 253, 251), 1.0)

    return canvas


def full_icon(shape: str) -> Image.Image:
    """Full-bleed icon. shape: square | rounded | round"""
    size = MASTER
    bg = make_background(size)
    bg = Image.alpha_composite(bg, radial_glow(size, (512, 500), 360, 0.85))
    glyph = make_glyph(size)
    if shape == "round":
        # circular legacy icon: scale the glyph up so it fills the badge nicely
        f = 1.2
        big = glyph.resize((round(size * f), round(size * f)), Image.LANCZOS)
        ox = round(512 * f - 512)
        oy = round(540 * f - 512)
        glyph = big.crop((ox, oy, ox + size, oy + size))
    icon = Image.alpha_composite(bg, glyph)

    if shape == "square":
        return icon

    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    if shape == "round":
        md.ellipse([0, 0, size - 1, size - 1], fill=255)
    else:
        md.rounded_rectangle([0, 0, size - 1, size - 1], radius=224, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(icon, (0, 0), mask)
    return out


def adaptive_foreground() -> Image.Image:
    """108dp foreground layer (432x432 at xxxhdpi), glyph kept inside the safe zone."""
    size = 432
    glyph = make_glyph(MASTER)
    scale = 0.43
    scaled = glyph.resize((round(MASTER * scale), round(MASTER * scale)), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cx, cy = 216, 214
    canvas.alpha_composite(scaled, (round(cx - 512 * scale), round(cy - 556 * scale)))
    return canvas


def resize(img: Image.Image, size: int) -> Image.Image:
    return img.resize((size, size), Image.LANCZOS)


def save_png(img: Image.Image, path: pathlib.Path, opaque: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if opaque:
        if img.mode != "RGB":
            bg = Image.new("RGB", img.size, (255, 248, 243))
            bg.paste(img, mask=img.split()[-1] if img.mode == "RGBA" else None)
            img = bg
        img.save(path, "PNG", optimize=True)
    else:
        img.save(path, "PNG", optimize=True)


def build_ios() -> None:
    IOS_ICONSET.mkdir(parents=True, exist_ok=True)
    entries = [
        ("iphone", "20x20", "2x", 40),
        ("iphone", "20x20", "3x", 60),
        ("iphone", "29x29", "2x", 58),
        ("iphone", "29x29", "3x", 87),
        ("iphone", "40x40", "2x", 80),
        ("iphone", "40x40", "3x", 120),
        ("iphone", "60x60", "2x", 120),
        ("iphone", "60x60", "3x", 180),
        ("ipad", "20x20", "1x", 20),
        ("ipad", "20x20", "2x", 40),
        ("ipad", "29x29", "1x", 29),
        ("ipad", "29x29", "2x", 58),
        ("ipad", "40x40", "1x", 40),
        ("ipad", "40x40", "2x", 80),
        ("ipad", "76x76", "1x", 76),
        ("ipad", "76x76", "2x", 152),
        ("ipad", "83.5x83.5", "2x", 167),
        ("ios-marketing", "1024x1024", "1x", 1024),
    ]
    master = full_icon("square")
    cache = {}
    images = []
    for idiom, size_pt, scale, px in entries:
        filename = f"Icon-{px}.png"
        if px not in cache:
            cache[px] = resize(master, px)
        save_png(cache[px], IOS_ICONSET / filename, opaque=True)
        images.append({"idiom": idiom, "scale": scale, "size": size_pt, "filename": filename})
    contents = {"images": images, "info": {"author": "xcode", "version": 1}}
    (IOS_ICONSET / "Contents.json").write_text(json.dumps(contents, indent=2) + "\n", encoding="utf-8")
    (IOS_ICONSET.parent / "Contents.json").write_text(
        json.dumps({"info": {"author": "xcode", "version": 1}}, indent=2) + "\n", encoding="utf-8"
    )
    print("iOS AppIcon generated:", IOS_ICONSET)


def build_android() -> None:
    densities = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
    rounded = full_icon("rounded")
    round_icon = full_icon("round")
    fg = adaptive_foreground()
    for dpi, size in densities.items():
        folder = ANDROID_RES / f"mipmap-{dpi}"
        save_png(resize(rounded, size), folder / "ic_launcher.png")
        save_png(resize(round_icon, size), folder / "ic_launcher_round.png")
        save_png(resize(fg, round(size * 2.25)), folder / "ic_launcher_foreground.png")
    print("Android mipmaps generated:", ANDROID_RES)


if __name__ == "__main__":
    build_ios()
    build_android()
