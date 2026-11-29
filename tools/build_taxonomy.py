#!/usr/bin/env python3
"""Build a kingdom -> family taxonomy backbone from iNaturalist.

Enumerates every taxon at the main ranks (kingdom, phylum, class, order,
family), keeps only descendants of Animalia / Plantae, and drops families that
are essentially unobserved. Writes:

    data/taxonomy.json  ->  { "nodes": { id: {name, rank, parent, obs} } }

Pages are cached in data/taxonomy_cache.json after every request, so a rate
limit (HTTP 403/429) only pauses the run instead of losing progress: just run
the script again and it resumes from the last cached page.

Genera are intentionally NOT crawled here (143k of them); they are attached by
build_tree.py for the species that are actually in the question pool.

    python tools/build_taxonomy.py --min-obs 100
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://api.inaturalist.org/v1"
USER_AGENT = "bioguessr-taxonomy-builder/0.1"

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RANKS = ["kingdom", "phylum", "class", "order", "family", "genus"]
RANK_ZH = {"kingdom": "界", "phylum": "门", "class": "纲", "order": "目", "family": "科", "genus": "属"}
KEEP_KINGDOMS = {"Animalia", "Plantae"}
MAX_RESULT_WINDOW = 10000  # iNaturalist stops serving pages past this offset


def _abs(path):
    path = os.path.expanduser(path)
    return path if os.path.isabs(path) else os.path.join(REPO_ROOT, path)


def log(msg):
    print(msg, flush=True)


def fetch_json(url, timeout=40, retries=6):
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
                wait = min(120, 8 * (2 ** attempt))
                log(f"  HTTP {exc.code}, retry in {wait}s ...")
                time.sleep(wait)
                continue
            raise
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(3 * (attempt + 1))
    raise last


def slim(taxon):
    return {
        "id": taxon["id"],
        "sci": taxon.get("name"),
        "name": taxon.get("preferred_common_name") or taxon.get("name") or str(taxon["id"]),
        "rank": taxon.get("rank"),
        "obs": taxon.get("observations_count") or 0,
        "ancestors": taxon.get("ancestor_ids") or [],
    }


def load_cache(path):
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:  # noqa: BLE001
            return {}
    return {}


def save_cache(path, cache):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False)
    os.replace(tmp, path)


def fetch_rank(rank, cache, cache_path, per_page=200, delay=1.5):
    entry = cache.setdefault(rank, {"total": None, "pages": {}})
    out, page = [], 1
    while True:
        key = str(page)
        if key in entry["pages"]:
            rows = entry["pages"][key]
        else:
            url = f"{API}/taxa?rank={rank}&per_page={per_page}&page={page}&locale=zh-CN"
            data = fetch_json(url)
            entry["total"] = data.get("total_results", entry["total"])
            rows = [slim(t) for t in data.get("results", [])]
            entry["pages"][key] = rows
            save_cache(cache_path, cache)
            time.sleep(delay)
        if not rows:
            break
        out.extend(rows)
        total = entry["total"] or 0
        if page % 10 == 0:
            log(f"    {rank}: page {page}  ({len(out)}/{total})")
        if len(out) >= total:
            break
        if page * per_page >= MAX_RESULT_WINDOW:
            log(f"    {rank}: reached API window ({MAX_RESULT_WINDOW}), stopped")
            break
        page += 1
    return out


def build(out_path, cache_path, min_obs=100, delay=1.5):
    cache = load_cache(cache_path)

    records = {}
    for rank in RANKS:
        rows = fetch_rank(rank, cache, cache_path, delay=delay)
        log(f"  {rank}: {len(rows)}")
        for r in rows:
            records[r["id"]] = r

    kingdom_ids = {
        r["id"] for r in records.values()
        if r["rank"] == "kingdom" and r.get("sci") in KEEP_KINGDOMS
    }

    def belongs(r):
        return any(a in kingdom_ids for a in r["ancestors"])

    def keep(r):
        if r["rank"] == "kingdom":
            return r["id"] in kingdom_ids
        if not belongs(r):
            return False
        if r["rank"] in ("phylum", "class", "order"):
            return True
        if r["rank"] == "family":
            return r["obs"] >= min_obs
        if r["rank"] == "genus":
            # already capped to the most-observed 10k genera
            return True
        return False

    kept_ids = {r["id"] for r in records.values() if keep(r)}

    nodes = {}
    for rid in kept_ids:
        r = records[rid]
        parent = None
        for aid in reversed(r["ancestors"]):
            if aid == rid:
                continue
            if aid in kept_ids:
                parent = str(aid)
                break
        nodes[str(rid)] = {
            "name": r["name"],
            "rank": RANK_ZH.get(r["rank"], r["rank"]),
            "parent": parent,
            "obs": r["obs"],
        }

    stats = {}
    for node in nodes.values():
        stats[node["rank"]] = stats.get(node["rank"], 0) + 1

    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "min_obs": min_obs,
        "nodes": nodes,
    }
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)

    log(f"backbone -> {out_path}")
    log(f"  nodes: {len(nodes)}  {stats}")
    return data


def main():
    ap = argparse.ArgumentParser(description="Build kingdom -> family taxonomy backbone.")
    ap.add_argument("--out", default=os.path.join(REPO_ROOT, "data", "taxonomy.json"))
    ap.add_argument("--cache", default=os.path.join(REPO_ROOT, "data", "taxonomy_cache.json"))
    ap.add_argument("--min-obs", type=int, default=100, help="drop families with fewer observations")
    ap.add_argument("--delay", type=float, default=1.5)
    args = ap.parse_args()
    build(_abs(args.out), _abs(args.cache), args.min_obs, args.delay)
    return 0


if __name__ == "__main__":
    sys.exit(main())
