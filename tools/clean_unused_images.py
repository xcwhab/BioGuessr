#!/usr/bin/env python3
"""Remove images no longer referenced by tree.js or codex.js and prune manifest."""

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, "assets", "images")


def load_js(prefix, filename):
    raw = open(os.path.join(ROOT, "data", filename), encoding="utf-8").read().strip()
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def main():
    tree = load_js("window.BIOGUESSR_DATA =", "tree.js")
    codex = load_js("window.CODEX_DATA =", "codex.js")
    used = set()
    for sp in tree.get("species", []):
        if sp.get("img"):
            used.add(os.path.basename(sp["img"]))
        for p in sp.get("imgs") or []:
            if p:
                used.add(os.path.basename(p))
    for cat in codex.get("categories", []):
        for slot in cat.get("slots", []):
            if slot and slot.get("img"):
                used.add(os.path.basename(slot["img"]))

    files = [f for f in os.listdir(IMG) if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
    removed = []
    bytes_removed = 0
    for f in files:
        if f not in used:
            p = os.path.join(IMG, f)
            bytes_removed += os.path.getsize(p)
            os.remove(p)
            removed.append(f)

    manifest_path = os.path.join(IMG, "manifest.json")
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    mspecies = manifest.get("species", {})
    kept = {}
    for sid, entry in mspecies.items():
        images = [im for im in entry.get("images", []) if im.get("file") in used]
        if images:
            entry["images"] = images
            kept[sid] = entry
    manifest["species"] = kept
    json.dump(manifest, open(manifest_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    print(json.dumps({
        "used": len(used),
        "removed": len(removed),
        "removed_mb": round(bytes_removed / 1048576, 1),
        "manifest_species": len(kept),
        "remaining_files": len([f for f in os.listdir(IMG) if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
