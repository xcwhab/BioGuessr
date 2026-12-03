#!/usr/bin/env python3
"""Build data/codex.js for the codex page.

Reads the curated species list (data/codex_species.json) plus the downloaded
image manifest (assets/codex/manifest.json) and writes a browser-ready file:

    data/codex.js  ->  window.CODEX_DATA = { categories: [...] }

    python tools/build_codex.py
"""

import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _abs(path):
    return path if os.path.isabs(path) else os.path.join(REPO_ROOT, path)


CATEGORIES = [
    ("animal1", "国家一级保护动物"),
    ("animal2", "国家二级保护动物"),
    ("plant1", "国家一级保护植物"),
    ("plant2", "国家二级保护植物"),
]
SLOTS = 40
IMG_URL_PREFIX = "assets/codex/"


def load_manifest(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    return raw.get("species", raw)


def credit_for(attribution, license_code):
    lic = (license_code or "").lower()
    label = {"cc0": "CC0", "cc-by": "CC BY", "cc-by-sa": "CC BY-SA"}.get(lic, "").strip()
    if not attribution or "no rights reserved" in attribution.lower():
        return label
    import re
    m = re.match(r"\(c\)\s*(.+?),\s*some rights reserved", attribution)
    author = m.group(1).strip() if m else attribution
    return f"{author} · {label}" if label else author


def build(species_path, manifest_path, out_js):
    with open(species_path, encoding="utf-8") as fh:
        species = json.load(fh)
    manifest = load_manifest(manifest_path)
    img_dir = os.path.dirname(manifest_path)

    groups = {}
    for sp in species:
        groups.setdefault(sp.get("group"), []).append(sp)

    categories = []
    filled = 0
    for key, label in CATEGORIES:
        entries = groups.get(key, [])
        slots = []
        for i in range(SLOTS):
            if i >= len(entries):
                slots.append(None)
                continue
            sp = entries[i]
            entry = manifest.get(sp["id"]) or {}
            images = entry.get("images") or entry.get("photos") or []
            img, credit = "", ""
            for im in images:
                fn = im.get("file")
                if fn and os.path.exists(os.path.join(img_dir, fn)):
                    img = IMG_URL_PREFIX + fn
                    credit = credit_for(im.get("attribution"), im.get("license"))
                    break
            if img:
                filled += 1
            slots.append({"name": sp["name"], "sci": sp["sci"], "img": img, "credit": credit})
        categories.append({"key": key, "label": label, "slots": slots})

    data = {"categories": categories}
    os.makedirs(os.path.dirname(out_js) or ".", exist_ok=True)
    with open(out_js, "w", encoding="utf-8") as fh:
        fh.write("window.CODEX_DATA = ")
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write(";\n")
    print(f"codex -> {out_js}: {filled} filled cards")
    return data


def main():
    species = _abs("data/codex_species.json")
    manifest = _abs("assets/codex/manifest.json")
    out = _abs("data/codex.js")
    build(species, manifest, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
