#!/usr/bin/env python3
"""Merge exported lazy-loaded genera into the permanent tree.

Workflow:
  1. In the browser open export.html and download tree_ext.json
  2. Put it at data/tree_ext.json
  3. Run: python tools/merge_tree_ext.py

The script adds every new genus under its family in data/tree.js, and also
writes it into data/taxonomy.json so future rebuilds keep it.
"""

import argparse
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


def write_tree_js(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("window.BIOGUESSR_DATA = ")
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write(";\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ext", default="data/tree_ext.json")
    ap.add_argument("--tree", default="data/tree.js")
    ap.add_argument("--taxonomy", default="data/taxonomy.json")
    ap.add_argument("--skip-taxonomy", action="store_true")
    args = ap.parse_args()

    ext_path = _abs(args.ext)
    if not os.path.exists(ext_path):
        print(f"missing export file: {ext_path}")
        return 1

    with open(ext_path, encoding="utf-8") as fh:
        ext = json.load(fh)

    tree_path = _abs(args.tree)
    data = parse_tree_js(tree_path)
    tree = data["tree"]

    added_tree = 0
    for family_id, nodes in ext.items():
        for node in nodes or []:
            nid = str(node.get("id"))
            if not nid or nid in tree:
                continue
            tree[nid] = {
                "name": node.get("name") or nid,
                "rank": "属",
                "parent": str(family_id),
            }
            added_tree += 1

    write_tree_js(tree_path, data)
    print(f"tree.js: added {added_tree} genera")

    added_tax = 0
    if not args.skip_taxonomy:
        tax_path = _abs(args.taxonomy)
        if os.path.exists(tax_path):
            with open(tax_path, encoding="utf-8") as fh:
                tax = json.load(fh)
            nodes = tax.setdefault("nodes", {})
            for family_id, items in ext.items():
                for node in items or []:
                    nid = str(node.get("id"))
                    if not nid or nid in nodes:
                        continue
                    nodes[nid] = {
                        "name": node.get("name") or nid,
                        "rank": "属",
                        "parent": str(family_id),
                        "obs": 0,
                    }
                    added_tax += 1
            with open(tax_path, "w", encoding="utf-8") as fh:
                json.dump(tax, fh, ensure_ascii=False, indent=1)
            print(f"taxonomy.json: added {added_tax} genera")
        else:
            print("taxonomy.json not found, skipped")

    print("done. Refresh the game to load the merged tree.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
