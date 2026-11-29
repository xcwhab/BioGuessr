#!/usr/bin/env python3
"""Upgrade codex card images to the higher-resolution pool images.

The question bank manifest (assets/images/manifest.json) holds the larger
photos used in-game. For every codex slot whose species also exists there,
point the slot at the pool image instead of the small codex thumbnail.

    python tools/upgrade_codex_images.py
"""

import json
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _abs(p):
    return p if os.path.isabs(p) else os.path.join(REPO_ROOT, p)


def parse_codex(path):
    raw = open(path, encoding="utf-8").read().strip()
    prefix = "window.CODEX_DATA ="
    if not raw.startswith(prefix):
        raise ValueError("unexpected codex.js format")
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def main():
    codex_path = _abs("data/codex.js")
    manifest_path = _abs("assets/images/manifest.json")
    images_dir = _abs("assets/images")

    codex = parse_codex(codex_path)
    with open(manifest_path, encoding="utf-8") as fh:
        manifest = json.load(fh).get("species", {})

    updated = 0
    for cat in codex.get("categories", []):
        for slot in cat.get("slots") or []:
            if not slot or not slot.get("img"):
                continue
            base = os.path.basename(slot["img"])
            sid = re.sub(r"\.(jpg|jpeg|png|webp)$", "", base, flags=re.I)
            sid = re.sub(r"__(cand|pool)\d+$", "", sid)

            entry = manifest.get(sid) or {}
            for im in entry.get("images") or []:
                fn = im.get("file")
                if not fn:
                    continue
                if not os.path.exists(os.path.join(images_dir, fn)):
                    continue
                new_img = "assets/images/" + fn
                if slot.get("img") != new_img:
                    slot["img"] = new_img
                    slot["credit"] = im.get("license") or slot.get("credit") or ""
                    updated += 1
                break

    with open(codex_path, "w", encoding="utf-8") as fh:
        fh.write("window.CODEX_DATA = ")
        json.dump(codex, fh, ensure_ascii=False, indent=1)
        fh.write(";\n")

    print(f"codex.js: upgraded {updated} card images")


if __name__ == "__main__":
    sys.exit(main())
