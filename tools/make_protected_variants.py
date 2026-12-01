#!/usr/bin/env python3
"""Create extra rotation crops for protected species from existing CC images.

The network is not always able to reach iNaturalist. This keeps the protected
species rotation pool varied by generating licensed derivatives (center crops)
of the photos already in the repo.

    python tools/make_protected_variants.py
    python tools/sync_tree_images.py
"""

import json
import os
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TREE = os.path.join(ROOT, "data", "tree.js")
CODEX = os.path.join(ROOT, "data", "codex.js")
MANIFEST = os.path.join(ROOT, "assets", "images", "manifest.json")
TARGET = 5


def load_tree():
    raw = open(TREE, encoding="utf-8").read().strip()
    prefix = "window.BIOGUESSR_DATA ="
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def load_codex():
    raw = open(CODEX, encoding="utf-8").read().strip()
    prefix = "window.CODEX_DATA ="
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def crop_box(w, h, mode):
    if mode == 0:
        sx, sy = 0.84, 0.84
        cx, cy = 0.5, 0.5
    elif mode == 1:
        sx, sy = 0.68, 0.68
        cx, cy = 0.5, 0.48
    else:
        sx, sy = 0.78, 0.78
        cx, cy = 0.5, 0.42
    cw, ch = int(w * sx), int(h * sy)
    left = max(0, min(w - cw, int(w * cx - cw / 2)))
    top = max(0, min(h - ch, int(h * cy - ch / 2)))
    return left, top, left + cw, top + ch


def main():
    data = load_tree()
    codex = load_codex()
    manifest = json.load(open(MANIFEST, encoding="utf-8"))
    species_manifest = manifest.setdefault("species", {})

    protected = {}
    for cat in codex.get("categories", []):
        for slot in cat.get("slots", []) or []:
            if slot.get("sci"):
                protected[slot["sci"].strip().lower()] = slot

    added = 0
    missing = []
    for sp in data.get("species", []):
        sci = (sp.get("sci") or "").strip().lower()
        if sci not in protected:
            continue
        entry = species_manifest.get(sp["id"]) or {}
        images = entry.get("images") or []
        if not images:
            missing.append(sp.get("name") or sci)
            continue
        if len(images) >= TARGET:
            continue

        sid = sp["id"]
        n = len(images)
        while len(images) < TARGET:
            base = images[n % len(images)]
            fn = base.get("file")
            path = os.path.join(ROOT, "assets", "images", fn)
            if not fn or not os.path.exists(path):
                break
            im = Image.open(path).convert("RGB")
            w, h = im.size
            box = crop_box(w, h, n % 3)
            out = im.crop(box)
            new_fn = f"{sid}__rot{n + 1}.jpg"
            out.save(os.path.join(ROOT, "assets", "images", new_fn), "JPEG", quality=88, optimize=True)
            images.append({
                "file": new_fn,
                "license": base.get("license"),
                "attribution": base.get("attribution"),
                "url": base.get("url"),
                "photo_id": base.get("photo_id"),
                "derived_from": fn,
                "size": "crop",
                "bytes": os.path.getsize(os.path.join(ROOT, "assets", "images", new_fn)),
            })
            added += 1
            n += 1

        entry.update({"name": sp.get("name"), "sci": sp.get("sci"), "images": images})
        species_manifest[sid] = entry

    with open(MANIFEST, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)

    print(f"added {added} rotation crops")
    if missing:
        print("still missing base images: " + ", ".join(missing))


if __name__ == "__main__":
    main()
