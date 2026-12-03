from pathlib import Path
import math

from PIL import Image, ImageDraw

S = 4
W = 512 * S
ROOT = (256 * S, 432 * S)


def pt(x, y):
    return (x * S, y * S)


def rot(points, deg, origin=ROOT):
    a = math.radians(deg)
    ox, oy = origin
    out = []
    for x, y in points:
        x, y = x * S, y * S
        dx, dy = x - ox, y - oy
        out.append((ox + dx * math.cos(a) - dy * math.sin(a),
                    oy + dx * math.sin(a) + dy * math.cos(a)))
    return out


def main():
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([16 * S, 16 * S, 496 * S, 496 * S], radius=108 * S, fill=(31, 61, 43, 255))
    d.rounded_rectangle([28 * S, 28 * S, 484 * S, 484 * S], radius=98 * S, outline=(245, 239, 220, 60), width=2 * S)

    # roots
    for a, b, width in [
        ((256, 432), (116, 470), 7), ((256, 432), (396, 470), 7),
        ((256, 432), (224, 496), 4), ((256, 432), (288, 496), 4),
    ]:
        d.line([pt(*a), pt(*b)], fill=(217, 201, 155, 210), width=width * S)

    # leaf
    leaf = [(256, 432), (220, 380), (202, 310), (202, 216), (220, 150), (250, 110),
            (282, 86), (310, 124), (320, 190), (302, 266), (280, 350), (256, 432)]
    d.polygon(rot(leaf, -29), fill=(143, 191, 106, 255), outline=(232, 241, 216, 255), width=3 * S)
    for a, b in [((258, 418), (278, 178)), ((256, 356), (211, 266)), ((265, 298), (309, 216)), ((272, 246), (307, 186))]:
        d.line(rot([a, b], -29), fill=(62, 98, 54, 255), width=4 * S)

    # trilobite
    tri = [(256, 432), (219, 386), (204, 318), (209, 238), (213, 186), (232, 150),
           (256, 132), (280, 150), (299, 186), (303, 238), (308, 318), (293, 386), (256, 432)]
    d.polygon(rot(tri, 29), fill=(111, 159, 176, 255), outline=(225, 235, 230, 255), width=3 * S)
    for y in (208, 260, 312, 362):
        d.line(rot([(219, y), (293, y - 2)], 29), fill=(234, 243, 239, 255), width=3 * S)
    for x1, x2 in [(211, 190), (211, 184), (214, 188), (221, 200)]:
        d.line(rot([(x1, 260), (x2, 260)], 29), fill=(201, 222, 217, 255), width=3 * S)
    for x1, x2 in [(301, 322), (301, 328), (298, 324), (291, 312)]:
        d.line(rot([(x1, 260), (x2, 260)], 29), fill=(201, 222, 217, 255), width=3 * S)
    d.ellipse([pt(236, 164)[0], pt(236, 164)[1], pt(244, 172)[0], pt(244, 172)[1]], fill=(242, 247, 241, 255))
    d.ellipse([pt(268, 164)[0], pt(268, 164)[1], pt(276, 172)[0], pt(276, 172)[1]], fill=(242, 247, 241, 255))

    # pin
    pin = [(256, 96), (201, 96), (160, 138), (160, 191), (210, 300), (256, 424),
           (302, 300), (352, 191), (352, 138), (311, 96)]
    d.polygon([pt(*p) for p in pin], fill=(240, 211, 126, 255), outline=(248, 241, 221, 255), width=4 * S)
    d.ellipse([pt(223, 157)[0], pt(223, 157)[1], pt(289, 223)[0], pt(289, 223)[1]],
              fill=(29, 66, 46, 255), outline=(248, 241, 221, 255), width=3 * S)
    d.ellipse([pt(244, 178)[0], pt(244, 178)[1], pt(268, 202)[0], pt(268, 202)[1]], fill=(245, 239, 220, 255))

    out = img.resize((512, 512), Image.LANCZOS)
    out.save(Path(r'D:/bioguessr/assets/icon-512.png'))
    out.resize((192, 192), Image.LANCZOS).save(Path(r'D:/bioguessr/assets/icon-192.png'))
    out.resize((64, 64), Image.LANCZOS).save(Path(r'D:/bioguessr/assets/favicon.ico'), sizes=[(64, 64)])
    print('icon png/ico written')


if __name__ == '__main__':
    main()
