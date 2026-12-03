#!/usr/bin/env python3
"""Merge the curated 40+40 national second-class species into the tree,
species source, image manifest and codex, and prune Latin-only quiz species."""

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CJK = re.compile(r"[\u3400-\u9fff]")


def path(*parts):
    return os.path.join(ROOT, *parts)


def load_tree():
    raw = open(path("data", "tree.js"), encoding="utf-8").read().strip()
    prefix = "window.BIOGUESSR_DATA ="
    assert raw.startswith(prefix)
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def save_tree(data):
    with open(path("data", "tree.js"), "w", encoding="utf-8") as fh:
        fh.write("window.BIOGUESSR_DATA = ")
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write(";\n")


def slug(sci):
    return re.sub(r"[^a-z0-9]+", "_", sci.lower()).strip("_")


def main():
    tree_data = load_tree()
    tree = tree_data["tree"]
    species = tree_data["species"]
    meta = json.load(open(path("data", "class2_meta.json"), encoding="utf-8"))
    items = json.load(open(path("data", "class2_full.json"), encoding="utf-8"))
    manifest = json.load(open(path("assets", "images", "manifest.json"), encoding="utf-8"))
    mspecies = manifest.setdefault("species", {})

    # Remove Latin-only names from the playable species bank.
    old_count = len(species)
    species = [s for s in species if CJK.search(s.get("name") or "")]
    removed = old_count - len(species)

    # Drop the two earlier NC-licensed placeholders (replaced with CC species).
    dropped = {"madhuca hainanensis", "ormosia henryi"}
    species = [s for s in species if (s.get("sci") or "").lower() not in dropped]
    by_sci = {(s.get("sci") or "").lower(): s for s in species}
    added = 0
    missing_meta = []
    missing_img = []

    for item in items:
        sci = item["sci"]
        rec = meta.get(sci.lower())
        if not rec:
            missing_meta.append(sci)
            continue

        # Add the main-rank ancestor chain. Existing nodes win on parent.
        parent = None
        for node in rec.get("chain") or []:
            nid = str(node["id"])
            if nid not in tree:
                tree[nid] = {
                    "name": node.get("name") or "",
                    "rank": node.get("rank") or "",
                    "parent": parent,
                    "obs": node.get("obs") or 0,
                }
            parent = nid

        img = (rec.get("image") or {}).get("file") or ""
        credit = (rec.get("image") or {}).get("credit") or ""
        if not img or not os.path.exists(path(img)):
            missing_img.append(sci)
            img = ""
            credit = ""

        existing = by_sci.get(sci.lower())
        if existing:
            existing["name"] = item["name"]
            existing["genus"] = str(rec["genus_id"])
            if img:
                existing["img"] = img
                existing["credit"] = credit
                existing["imgs"] = [img]
        else:
            entry = {
                "id": slug(sci),
                "name": item["name"],
                "sci": sci,
                "genus": str(rec["genus_id"]),
                "img": img,
                "credit": credit,
                "imgs": [img] if img else [],
            }
            species.append(entry)
            by_sci[sci.lower()] = entry
            added += 1

        # Keep the image manifest usable for future rebuilds.
        sid = slug(sci)
        entry = mspecies.get(sid)
        if not entry:
            entry = {"name": item["name"], "sci": sci, "images": []}
            mspecies[sid] = entry
        if img:
            fn = os.path.basename(img)
            files = {im.get("file") for im in entry.get("images", [])}
            if fn not in files:
                entry.setdefault("images", []).insert(0, {
                    "file": fn,
                    "license": (rec.get("image") or {}).get("license") or "",
                    "attribution": (rec.get("image") or {}).get("attribution") or credit,
                    "url": (rec.get("image") or {}).get("url") or "",
                    "size": "large",
                })

    tree_data["tree"] = tree
    tree_data["species"] = species
    save_tree(tree_data)
    json.dump(manifest, open(path("assets", "images", "manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    # Build the source list used by later incremental tree builds.
    source = []
    for s in species:
        if not CJK.search(s.get("name") or ""):
            continue
        source.append({
            "id": s["id"],
            "name": s["name"],
            "sci": s["sci"],
            "genus": s.get("genus") or "",
        })
    json.dump(source, open(path("data", "species.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    # Expand the two second-class codex categories to 40 each.
    raw = open(path("data", "codex.js"), encoding="utf-8").read().strip()
    prefix = "window.CODEX_DATA ="
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    codex = json.loads(body)
    for key in ("animal2", "plant2"):
        cat = next(c for c in codex["categories"] if c["key"] == key)
        cat["slots"] = []
        for item in [x for x in items if x["group"] == key]:
            rec = meta.get(item["sci"].lower()) or {}
            img = (rec.get("image") or {}).get("file") or ""
            credit = (rec.get("image") or {}).get("credit") or ""
            cat["slots"].append({
                "name": item["name"], "sci": item["sci"],
                "img": img, "credit": credit,
            })
        cat["slots"] = cat["slots"][:40]
    with open(path("data", "codex.js"), "w", encoding="utf-8") as fh:
        fh.write("window.CODEX_DATA = ")
        json.dump(codex, fh, ensure_ascii=False, indent=2)
        fh.write(";\n")

    codex_sci = set()
    for cat in codex["categories"]:
        for s in cat["slots"]:
            if s and s.get("sci"):
                codex_sci.add(s["sci"].lower())
    in_bank = {(s.get("sci") or "").lower() for s in species}
    missing_bank = sorted(codex_sci - in_bank)

    print(json.dumps({
        "old_species": old_count,
        "removed_latin": removed,
        "new_species": added,
        "final_species": len(species),
        "missing_meta": missing_meta,
        "missing_img": missing_img,
        "codex_total": len(codex_sci),
        "codex_missing_from_bank": missing_bank,
        "codex_slots": {c["key"]: len([s for s in c["slots"] if s]) for c in codex["categories"]},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
