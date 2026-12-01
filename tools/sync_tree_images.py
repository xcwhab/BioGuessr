#!/usr/bin/env python3
"""Sync data/tree.js species image paths from assets/images/manifest.json.

Useful after re-downloading images without rebuilding the whole tree.

    python tools/sync_tree_images.py
"""

import argparse
import json
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LICENSE_LABEL = {
    "cc0": "CC0",
    "cc-by": "CC BY",
    "cc-by-sa": "CC BY-SA",
    "public-domain": "Public Domain",
}


def short_credit(im):
    attr = (im.get("attribution") or "").strip()
    lic = LICENSE_LABEL.get((im.get("license") or "").lower(), im.get("license") or "")
    name = ""
    m = re.search(r"\(c\)\s*([^,]+)", attr)
    if m:
        name = m.group(1).strip()
    elif "uploaded by" in attr:
        name = attr.split("uploaded by", 1)[1].strip()
    elif "made by" in attr:
        name = attr.split("made by", 1)[1].split(".", 1)[0].strip()
    elif "·" in attr:
        name = attr.split("·", 1)[0].strip()
    else:
        name = re.sub(r"<[^>]+>", "", attr)[:40].strip()
    if "rights reserved" in name.lower():
        name = ""
    return (name + " · " + lic).strip(" ·")


def _abs(p):
    return p if os.path.isabs(p) else os.path.join(REPO_ROOT, p)


def parse_tree_js(path):
    raw = open(path, encoding="utf-8").read().strip()
    prefix = "window.BIOGUESSR_DATA ="
    if not raw.startswith(prefix):
        raise ValueError("unexpected tree.js format")
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default="data/tree.js")
    ap.add_argument("--manifest", default="assets/images/manifest.json")
    ap.add_argument("--prefix", default="assets/images/")
    args = ap.parse_args()

    tree_path = _abs(args.tree)
    data = parse_tree_js(tree_path)

    manifest = {}
    mpath = _abs(args.manifest)
    if os.path.exists(mpath):
        with open(mpath, encoding="utf-8") as fh:
            raw = json.load(fh)
        manifest = raw.get("species", raw)

    changed = 0
    missing = 0
    for sp in data.get("species", []):
        entry = manifest.get(sp.get("id")) or {}
        images = entry.get("images") or entry.get("photos") or []
        paths = []
        for im in images:
            fn = im.get("file")
            if fn and os.path.exists(os.path.join(os.path.dirname(mpath), fn)):
                paths.append(args.prefix + fn)
        if paths:
            if sp.get("imgs") != paths:
                sp["imgs"] = paths
                changed += 1
            if sp.get("img") != paths[0]:
                sp["img"] = paths[0]
            credits = []
            for im in images:
                c = short_credit(im)
                if c and c not in credits:
                    credits.append(c)
            if credits:
                sp["credit"] = "；".join(credits)
            elif not sp.get("credit") and images:
                first = images[0]
                credit = first.get("attribution") or first.get("credit") or first.get("license")
                if credit:
                    sp["credit"] = credit
        else:
            sp.pop("imgs", None)
            missing += 1

    with open(tree_path, "w", encoding="utf-8") as fh:
        fh.write("window.BIOGUESSR_DATA = ")
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write(";\n")

    print(f"tree.js: updated {changed} image paths, {missing} species still without image")
    return 0


if __name__ == "__main__":
    sys.exit(main())
