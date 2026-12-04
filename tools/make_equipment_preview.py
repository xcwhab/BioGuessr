from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H = 1400, 820
ROOT = Path(r"D:/bioguessr")
OUT = ROOT / "assets" / "preview-equipment-sort.png"
FB = r"C:/Windows/Fonts/msyhbd.ttc"
F = r"C:/Windows/Fonts/msyh.ttc"


def font(size, bold=False):
    return ImageFont.truetype(FB if bold else F, size)


def card(img_path, x, y, w, h, color, title, sub, tier):
    img = Image.new("RGB", (W, H), (244, 242, 236))
    return img


def rounded_panel(size, radius, color):
    p = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(p)
    d.rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=color)
    return p


def main():
    img = Image.new("RGB", (W, H), (244, 242, 236))
    d = ImageDraw.Draw(img)
    d.text((W // 2, 58), "卡牌仓库 · 按稀有度排序", font=font(36, True), fill=(22, 22, 15), anchor="mm")
    d.text((W // 2, 102), "灭绝  >  一级保护  >  二级保护", font=font(20), fill=(111, 109, 99), anchor="mm")

    cards = [
        ("ex_raphus_cucullatus__pool1.jpg", "渡渡鸟", "灭绝 · Lv.5", (205, 214, 220), "灭绝"),
        ("tiger__cand1.jpg", "虎", "一级保护 · Lv.3", (63, 111, 181), "一级"),
        ("lynx_lynx__codex1.jpg", "猞猁", "二级保护 · Lv.2", (58, 125, 92), "二级"),
        ("p1_davidia_involucrata__pool1.jpg", "珙桐", "一级保护 · Lv.1", (63, 111, 181), "一级"),
    ]
    cw, ch = 270, 360
    gap = 34
    total = len(cards) * cw + (len(cards) - 1) * gap
    x = (W - total) // 2
    y = 180

    for fn, name, sub, color, tier in cards:
        # shadow
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        sd.rounded_rectangle([x + 8, y + 12, x + cw + 8, y + ch + 18], radius=18,
                             fill=(20, 20, 15, 35))
        shadow = shadow.filter(ImageFilter.GaussianBlur(16))
        img = Image.alpha_composite(img.convert("RGBA"), shadow).convert("RGB")

        panel = rounded_panel((cw, ch), 16, (255, 255, 255, 255))
        im = Image.open(ROOT / "assets/images" / fn).convert("RGB")
        im = ImageOps.fit(im, (cw, ch - 54), Image.LANCZOS)
        panel.paste(im, (0, 0))
        pd = ImageDraw.Draw(panel)
        pd.rectangle([0, ch - 54, cw, ch], fill=(255, 255, 255))
        pd.text((cw // 2, ch - 34), name, font=font(21, True), fill=(22, 22, 15), anchor="mm")
        pd.text((cw // 2, ch - 13), sub, font=font(12), fill=(111, 109, 99), anchor="mm")
        # tier border
        bd = ImageDraw.Draw(panel)
        bd.rounded_rectangle([1, 1, cw - 2, ch - 2], radius=16, outline=color, width=4)
        # tier pill
        pill = rounded_panel((68, 24), 12, (255, 255, 255, 235))
        panel.alpha_composite(pill, (10, 10))
        pd = ImageDraw.Draw(panel)
        pd.text((44, 22), tier, font=font(11, True), fill=(50, 52, 55), anchor="mm")
        img.paste(panel, (x, y), panel)
        x += cw + gap

    d = ImageDraw.Draw(img)
    d.text((W // 2, 690), "稀有度排序效果预览", font=font(17), fill=(140, 136, 124), anchor="mm")
    d.text((W // 2, 730), "装备选择器会先按稀有度降序，再按等级降序排列", font=font(15), fill=(160, 155, 142), anchor="mm")
    img.save(OUT, quality=92)
    print(OUT)


if __name__ == "__main__":
    main()
