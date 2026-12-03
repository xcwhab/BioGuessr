#!/usr/bin/env python3
"""Build the game taxonomy tree from iNaturalist ancestor chains.

Reads a species list (data/species.json), asks iNaturalist for each species'
ancestor chain, keeps the six main ranks (kingdom -> genus), and writes a
browser-ready data file:

    data/tree.js  ->  window.BIOGUESSR_DATA = { tree: {...}, species: [...] }

Images and credits are merged in from assets/images/manifest.json
(written by tools/download_plus.py or tools/fetch_pool.py).

    python tools/build_tree.py --species data/species.json \
        --images assets/images --out data/tree.js
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass

API = "https://api.inaturalist.org/v1"
USER_AGENT = "bioguessr-tree-builder/0.1"

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _abs(path):
    path = os.path.expanduser(path)
    return path if os.path.isabs(path) else os.path.join(REPO_ROOT, path)

MAIN_RANKS = ["kingdom", "phylum", "class", "order", "family", "genus"]
CJK = re.compile(r"[\u3400-\u9fff]")


def has_chinese_name(item):
    return bool(CJK.search((item.get("name") or "").strip()))

RANK_ZH = {
    "kingdom": "界",
    "phylum": "门",
    "class": "纲",
    "order": "目",
    "family": "科",
    "genus": "属",
    "species": "种",
}

# Strict main-rank chain: 界 0 -> 门 1 -> 纲 2 -> 目 3 -> 科 4 -> 属 5
RANK_ORDER = {"界": 0, "门": 1, "纲": 2, "目": 3, "科": 4, "属": 5, "种": 6}
RANK_BY_INDEX = {0: "界", 1: "门", 2: "纲", 3: "目", 4: "科", 5: "属", 6: "种"}
SYN_NAME = {"纲": "（未定纲）", "目": "（未定目）", "科": "（未定科）"}


def normalize_tree(tree):
    """Insert synthetic intermediate ranks so every edge goes exactly one main
    rank down. iNaturalist has families without an order (e.g. many gastropods),
    which would otherwise render 目 and 科 at the same level."""
    added = 0
    additions = {}
    for nid, node in list(tree.items()):
        r = RANK_ORDER.get(node.get("rank"))
        pid = node.get("parent")
        if r is None or not pid or pid not in tree:
            continue
        pr = RANK_ORDER.get(tree[pid].get("rank"))
        if pr is None or pr >= r - 1:
            continue
        cur = pid
        for k in range(pr + 1, r):
            syn_id = f"syn:{k}:{cur}"
            if syn_id not in tree and syn_id not in additions:
                additions[syn_id] = {
                    "name": SYN_NAME.get(RANK_BY_INDEX[k], "（未定）"),
                    "rank": RANK_BY_INDEX[k],
                    "parent": cur,
                }
                added += 1
            cur = syn_id
        node["parent"] = cur
    tree.update(additions)
    return added


def log(msg):
    print(msg, flush=True)


def fetch_json(url, timeout=30, retries=5):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (403, 429, 500, 502, 503):
                wait = min(90, 6 * (2 ** attempt))
                log(f"  HTTP {exc.code}, retry in {wait}s ...")
                time.sleep(wait)
                continue
            raise
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(2 * (attempt + 1))
    raise last


def resolve_taxon_id(sci):
    url = f"{API}/taxa?q={urllib.parse.quote(sci)}&rank=species&per_page=5"
    results = fetch_json(url).get("results", [])
    exact = [t for t in results if (t.get("name") or "").lower() == sci.lower()]
    return (exact or results or [None])[0]


def fetch_taxon(tid):
    data = fetch_json(f"{API}/taxa/{tid}?locale=zh-CN")
    if isinstance(data, dict) and "results" in data:
        data = data["results"][0]
    return data


def display_name(taxon):
    return taxon.get("preferred_common_name") or taxon.get("name") or str(taxon.get("id"))


def load_manifest(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except Exception:  # noqa: BLE001
        return {}
    if isinstance(raw.get("species"), dict):
        return raw["species"]
    return {k: v for k, v in raw.items() if isinstance(v, dict)}


def images_of(entry):
    return entry.get("images") or entry.get("photos") or []


def credit_for(attribution, license_code):
    lic = (license_code or "").lower()
    label = {"cc0": "CC0", "cc-by": "CC BY", "cc-by-sa": "CC BY-SA"}.get(lic, "").strip()
    if not attribution or "no rights reserved" in attribution.lower():
        return label
    m = re.match(r"\(c\)\s*(.+?),\s*some rights reserved", attribution)
    author = m.group(1).strip() if m else attribution
    return f"{author} · {label}" if label else author


def load_tree_data(path):
    if not os.path.exists(path):
        return None
    raw = open(path, encoding="utf-8").read().strip()
    prefix = "window.BIOGUESSR_DATA ="
    if not raw.startswith(prefix):
        return None
    body = raw[len(prefix):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def add_chain(tree, chain):
    """Add a main-rank chain, keeping existing nodes and their parents intact."""
    parent = None
    genus = None
    for node in chain:
        nid = str(node["id"])
        if nid not in tree:
            tree[nid] = {
                "name": display_name(node),
                "rank": RANK_ZH.get(node.get("rank"), node.get("rank")),
                "parent": parent,
            }
        parent = nid
        if node.get("rank") == "genus":
            genus = node
    return genus


def fetch_species_chain(item, delay):
    taxon = None
    if item.get("taxon_id"):
        taxon = fetch_taxon(item["taxon_id"])
    if not taxon:
        found = resolve_taxon_id(item["sci"])
        if not found:
            return None
        taxon = fetch_taxon(found["id"])
    time.sleep(delay)
    chain = [a for a in (taxon.get("ancestors") or []) if a.get("rank") in MAIN_RANKS]
    if taxon.get("rank") in MAIN_RANKS:
        chain.append(taxon)
    return chain


def entry_images(item, entry, img_prefix):
    images = images_of(entry)
    pick = item.get("pick") or entry.get("pick") or 1
    chosen = images[pick - 1] if 1 <= pick <= len(images) else (images[0] if images else None)
    img = img_prefix + chosen["file"] if chosen and chosen.get("file") else ""
    credit = credit_for(chosen.get("attribution"), chosen.get("license")) if chosen else ""
    paths = [img_prefix + im["file"] for im in images if im.get("file")]
    return img, credit, paths


def make_entry(item, genus_id, manifest, img_prefix):
    entry = manifest.get(item["id"]) or {}
    img, credit, paths = entry_images(item, entry, img_prefix)
    return {
        "id": item["id"],
        "name": item.get("name") or entry.get("name") or item["sci"],
        "sci": item["sci"],
        "genus": str(genus_id),
        "img": img,
        "credit": credit,
        "imgs": paths,
    }


def build(species_path, images_dir, out_js, img_prefix="assets/images/", delay=1.2,
          backbone_path=None, incremental=True, chinese_only=True):
    """Build tree.js.

    incremental=True loads the existing tree.js and only processes species that
    are not in it yet. New species whose genus is already in the tree cost zero
    API calls; otherwise the genus chain is fetched once and reused.
    """
    with open(species_path, encoding="utf-8") as fh:
        species = json.load(fh)
    if isinstance(species, dict):
        species = species.get("species", [])

    manifest = load_manifest(os.path.join(images_dir, "manifest.json"))

    existing = load_tree_data(out_js) if incremental else None
    tree = {}
    old_entries = {}
    if existing and existing.get("tree"):
        tree = existing["tree"]
        for sp in existing.get("species", []):
            if sp.get("id"):
                old_entries[sp["id"]] = sp
            if sp.get("sci"):
                old_entries["sci:" + sp["sci"].lower()] = sp
        log(f"incremental: {len(tree)} nodes, {len(existing.get('species', []))} species")
    else:
        if backbone_path is None:
            backbone_path = os.path.join(REPO_ROOT, "data", "taxonomy.json")
        if os.path.exists(backbone_path):
            with open(backbone_path, encoding="utf-8") as fh:
                backbone = json.load(fh)
            tree.update(backbone.get("nodes") or {})
            log(f"backbone -> {len(tree)} nodes from {backbone_path}")
        else:
            log(f"! no backbone at {backbone_path}, using species chains only")

    entries = []
    added = 0
    kept = 0
    skipped = 0
    genus_done = {}

    # Incremental builds keep the old tree, which may have been created before
    # observation counts were merged. Refresh them from the backbone so the
    # "观察量" sort stays meaningful.
    if backbone_path is None or backbone_path == "":
        backbone_path = os.path.join(REPO_ROOT, "data", "taxonomy.json")
    if os.path.exists(backbone_path):
        with open(backbone_path, encoding="utf-8") as fh:
            backbone = json.load(fh)
        refreshed = 0
        for nid, node in (backbone.get("nodes") or {}).items():
            if nid in tree and node.get("obs") is not None:
                tree[nid]["obs"] = node["obs"]
                refreshed += 1
        log(f"obs refreshed for {refreshed} existing nodes")

    for item in species:
        sid = item["id"]
        sci = item["sci"]
        if chinese_only and not has_chinese_name(item):
            skipped += 1
            continue
        old = old_entries.get(sid) or old_entries.get("sci:" + sci.lower())
        if old and (not old.get("genus") or str(old["genus"]) in tree):
            if not old.get("imgs"):
                img, credit, paths = entry_images(item, manifest.get(sid) or {}, img_prefix)
                old["imgs"] = paths
                if not old.get("img") and img:
                    old["img"] = img
                    old["credit"] = credit
            entries.append(old)
            kept += 1
            continue

        log(f"[{sid}] {sci} (new)")
        genus_id = str(item.get("genus") or "")
        genus = None

        if genus_id and genus_id in tree:
            genus = {"id": genus_id}
        elif genus_id:
            if genus_id not in genus_done:
                try:
                    gtax = fetch_taxon(genus_id)
                    chain = [a for a in (gtax.get("ancestors") or []) if a.get("rank") in MAIN_RANKS]
                    if gtax.get("rank") in MAIN_RANKS:
                        chain.append(gtax)
                    add_chain(tree, chain)
                    genus_done[genus_id] = True
                    time.sleep(delay)
                except Exception as exc:  # noqa: BLE001
                    log(f"  ! genus {genus_id} fetch failed: {exc}")
                    genus_done[genus_id] = False
            if genus_done.get(genus_id) and genus_id in tree:
                genus = {"id": genus_id}

        if not genus:
            chain = fetch_species_chain(item, delay)
            if not chain:
                log("  !! taxon not found, skipped")
                continue
            genus = add_chain(tree, chain)
            if not genus:
                log("  !! no genus in ancestor chain, skipped")
                continue

        entry = make_entry(item, genus["id"], manifest, img_prefix)
        entries.append(entry)
        added += 1
        log(f"  -> genus={genus.get('name') or genus['id']} ({genus['id']})")

    syn = normalize_tree(tree)
    log(f"normalized: inserted {syn} synthetic rank nodes")

    data = {
        "tree": tree,
        "species": entries,
    }
    os.makedirs(os.path.dirname(out_js) or ".", exist_ok=True)
    with open(out_js, "w", encoding="utf-8") as fh:
        fh.write("window.BIOGUESSR_DATA = ")
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write(";\n")

    log(f"tree -> {out_js}: {len(tree)} nodes, {len(entries)} species (+{added} new, {kept} kept, {skipped} skipped without Chinese name)")
    return data


def main():
    ap = argparse.ArgumentParser(description="Build taxonomy tree data from iNaturalist.")
    ap.add_argument("--species", default=os.path.join(REPO_ROOT, "data", "species.json"))
    ap.add_argument("--images", default=os.path.join(REPO_ROOT, "assets", "images"))
    ap.add_argument("--out", default=os.path.join(REPO_ROOT, "data", "tree.js"))
    ap.add_argument("--img-prefix", default="assets/images/")
    ap.add_argument("--backbone", default="", help="taxonomy.json (default: data/taxonomy.json)")
    ap.add_argument("--delay", type=float, default=1.2)
    ap.add_argument("--full", action="store_true", help="rebuild from the backbone instead of updating the existing tree")
    ap.add_argument("--allow-latin", action="store_true", help="keep species without a Chinese name")
    args = ap.parse_args()

    backbone = _abs(args.backbone) if args.backbone else None
    data = build(_abs(args.species), _abs(args.images), _abs(args.out),
                 args.img_prefix, args.delay, backbone, incremental=not args.full,
                 chinese_only=not args.allow_latin)
    if not data["species"]:
        log("!! no species were built")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
