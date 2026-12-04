from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
import math
import random

W, H = 1400, 900
ROOT = Path(r"D:/bioguessr")
OUT = ROOT / "assets" / "preview-extinct-gacha.png"
FONT = r"C:/Windows/Fonts/msyh.ttc"
FONT_B = r"C:/Windows/Fonts/msyhbd.ttc"


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def rounded_mask(size, radius):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return m


def main():
    random.seed(21)
    # warm-gray wash, matching the 8 second full-screen effect
    img = Image.new("RGB", (W, H), (224, 231, 235))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        c = int(242 - 58 * t)
        d.line([(0, y), (W, y)], fill=(c + 3, c + 6, c + 9))
    # soft radial light
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([W * .15, -H * .25, W * .85, H * .9], fill=(245, 249, 252))
    glow = glow.filter(ImageFilter.GaussianBlur(150))
    img = Image.blend(img, glow, 0.38)

    # card shadow
    card_w, card_h = 380, 507
    cx, cy = (W - card_w) // 2, 190
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([cx - 22, cy + 10, cx + card_w + 22, cy + card_h + 34],
                         radius=34, fill=(20, 25, 29, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(28))
    img = Image.alpha_composite(img.convert("RGBA"), shadow)

    # rough gray-white frame behind the card
    d = ImageDraw.Draw(img)
    frame = [
        (cx - 15, cy - 10), (cx + 70, cy - 17), (cx + 155, cy - 8), (cx + 245, cy - 14),
        (cx + 335, cy - 6), (cx + 415, cy - 12), (cx + 424, cy + 72), (cx + 416, cy + 160),
        (cx + 426, cy + 260), (cx + 417, cy + 355), (cx + 425, cy + 455), (cx + 414, cy + 520),
        (cx + 324, cy + 512), (cx + 230, cy + 523), (cx + 132, cy + 514), (cx + 34, cy + 522),
        (cx - 14, cy + 508), (cx - 8, cy + 412), (cx - 18, cy + 310), (cx - 9, cy + 204),
        (cx - 17, cy + 100),
    ]
    d.polygon(frame, fill=(232, 238, 243))
    # inner dark card
    card = Image.new("RGBA", (card_w, card_h), (32, 38, 42, 255))
    im = Image.open(ROOT / "assets/images/ex_raphus_cucullatus__pool1.jpg").convert("RGB")
    im = ImageOps.fit(im, (card_w, card_h - 58), Image.LANCZOS)
    card.paste(im, (0, 0))
    cd = ImageDraw.Draw(card)
    cd.rectangle([0, card_h - 58, card_w, card_h], fill=(32, 38, 42))
    cd.text((card_w // 2, card_h - 35), "渡渡鸟", font=font(24, True), fill=(242, 247, 250), anchor="mm")
    card.putalpha(rounded_mask((card_w, card_h), 16))
    img.alpha_composite(card, (cx, cy))

    # text
    d = ImageDraw.Draw(img)
    d.text((W // 2, 70), "IUCN-灭绝 · 整卡获得", font=font(42, True), fill=(43, 50, 55), anchor="mm")
    d.text((W // 2, 122), "全屏黑白滤镜 · 大型方块粒子 · 持续 8 秒", font=font(21), fill=(83, 92, 99), anchor="mm")
    d.text((W // 2, 775), "抽卡效果预览", font=font(18), fill=(113, 123, 130), anchor="mm")

    # large square particles around the edges
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    seeds = [
        (30, 95, 7, 70), (95, 40, 4, 55), (160, 30, 10, 45), (250, 18, 5, 80),
        (355, 20, 8, 65), (455, 35, 4, 60), (560, 16, 7, 75), (700, 25, 5, 55),
        (820, 18, 10, 50), (930, 40, 5, 85), (1040, 30, 8, 70), (1160, 60, 5, 60),
        (1270, 120, 11, 55), (1330, 235, 6, 75), (1360, 360, 9, 65), (1340, 500, 5, 80),
        (1315, 650, 12, 60), (1245, 770, 6, 75), (1120, 820, 9, 55), (960, 845, 5, 80),
        (800, 835, 11, 70), (650, 860, 6, 60), (500, 830, 9, 75), (350, 850, 5, 55),
        (210, 810, 12, 70), (80, 735, 6, 60), (45, 600, 9, 85), (30, 455, 5, 65),
        (55, 310, 11, 70), (110, 190, 6, 55),
    ]
    for x, y, s, a in seeds:
        ld.rectangle([x, y, x + s, y + s], fill=(250, 253, 255, a * 2))
    layer = layer.filter(ImageFilter.GaussianBlur(3))
    img = Image.alpha_composite(img.convert("RGBA"), layer)
    # crisp cores on top
    d = ImageDraw.Draw(img)
    for x, y, s, a in seeds:
        d.rectangle([x, y, x + s, y + s], fill=(251, 254, 255, min(235, a * 3)))

    vignette = Image.radial_gradient("L").resize((W, H))
    dark = Image.new("RGBA", (W, H), (7, 9, 11, 255))
    dark.putalpha(vignette.point(lambda v: int(v * 0.78)))
    img = Image.alpha_composite(img.convert("RGBA"), dark).convert("RGB")

    img = ImageOps.grayscale(img).convert("RGB")
    img.save(OUT, quality=90)
    print(OUT)


if __name__ == "__main__":
    main()
