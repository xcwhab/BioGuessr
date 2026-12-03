#!/usr/bin/env python3
"""Add the 10 IUCN extinct species to the tree, quiz bank, manifest and codex."""

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def path(*parts):
    return os.path.join(ROOT, *parts)


def load_js(prefix, filename):
    raw = open(path("data", filename), encoding="utf-8").read().strip()
    assert raw.startswith(prefix)
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def save_js(prefix, filename, data):
    with open(path("data", filename), "w", encoding="utf-8") as fh:
        fh.write(prefix + " ")
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write(";\n")


def slug(sci):
    return re.sub(r"[^a-z0-9]+", "_", sci.lower()).strip("_")


def main():
    records = json.load(open(path("data", "extinct.json"), encoding="utf-8"))
    tree_data = load_js("window.BIOGUESSR_DATA =", "tree.js")
    tree = tree_data["tree"]
    species = tree_data["species"]
    by_sci = {(s.get("sci") or "").lower(): s for s in species}
    manifest = json.load(open(path("assets", "images", "manifest.json"), encoding="utf-8"))
    mspecies = manifest.setdefault("species", {})

    codex = load_js("window.CODEX_DATA =", "codex.js")
    codex["categories"] = [c for c in codex["categories"] if c.get("key") != "extinct"]
    slots = []
    added = 0

    for rec in records:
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

        img = rec["image"]["file"]
        credit = rec["image"]["credit"]
        sci = rec["sci"]
        entry = by_sci.get(sci.lower())
        if entry:
            entry["name"] = rec["name"]
            entry["genus"] = str(rec["genus_id"])
            entry["img"] = img
            entry["credit"] = credit
            entry["imgs"] = [img]
        else:
            entry = {
                "id": slug(sci), "name": rec["name"], "sci": sci,
                "genus": str(rec["genus_id"]), "img": img, "credit": credit, "imgs": [img],
            }
            species.append(entry)
            by_sci[sci.lower()] = entry
            added += 1

        sid = slug(sci)
        me = mspecies.get(sid) or {"name": rec["name"], "sci": sci, "images": []}
        me["name"] = rec["name"]
        me["sci"] = sci
        fn = os.path.basename(img)
        if fn not in {im.get("file") for im in me.get("images", [])}:
            me["images"].insert(0, {
                "file": fn,
                "license": rec["image"].get("license") or "",
                "attribution": rec["image"].get("credit") or "",
                "url": "",
                "source": rec["image"].get("source") or "",
                "size": "large",
            })
        mspecies[sid] = me
        slots.append({"name": rec["name"], "sci": sci, "img": img, "credit": credit})

    tree_data["tree"] = tree
    tree_data["species"] = species
    save_js("window.BIOGUESSR_DATA =", "tree.js", tree_data)
    json.dump(manifest, open(path("assets", "images", "manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    source = [{"id": s["id"], "name": s["name"], "sci": s["sci"], "genus": s.get("genus") or ""}
              for s in species]
    json.dump(source, open(path("data", "species.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    codex["categories"].append({
        "key": "extinct",
        "label": "IUCN-灭绝",
        "slots": slots,
    })
    save_js("window.CODEX_DATA =", "codex.js", codex)

    print(json.dumps({
        "species": len(species),
        "new_species": added,
        "codex_total": sum(len([s for s in c.get("slots", []) if s]) for c in codex["categories"]),
        "extinct_slots": len(slots),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
