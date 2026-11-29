#!/usr/bin/env python3
"""Download normal-size, multi-image assets for the question pool.

Reads a species list (default: the Class I protected species in
data/codex_species.json), makes sure each species exists in data/species.json
(the question bank), and tops each species up to --count images in
assets/images using only CC0 / CC BY / CC BY-SA photos.

    # 3 normal-size (1024px) images per Class I species
    python tools/fetch_pool.py --count 3 --size large

    # smaller / faster
    python tools/fetch_pool.py --count 3 --size medium

After it finishes, run tools/build_tree.py (or build.bat) so the new species
become playable.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

API = "https://api.inaturalist.org/v1"
USER_AGENT = "bioguessr-pool-fetcher/0.1"
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LICENSES = {"cc0", "cc-by", "cc-by-sa"}


def _abs(p):
    return p if os.path.isabs(p) else os.path.join(REPO_ROOT, p)


def log(m):
    print(m, flush=True)


def get(url, timeout=45, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise last


def download(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def sized(url, size):
    if not url:
        return None
    return re.sub(r"/(square|small|medium|large)\.(jpg|jpeg|png)$", f"/{size}.\\2", url)


def base_url(photo):
    return photo.get("square_url") or photo.get("url")


def collect_photos(tid, detail, need, quality):
    photos, seen = [], set()

    def add(ph):
        pid = ph.get("id") or base_url(ph)
        if ph.get("license_code") in LICENSES and pid and pid not in seen and base_url(ph):
            seen.add(pid)
            photos.append(ph)

    for item in detail.get("taxon_photos") or []:
        add(item.get("photo", item))

    if len(photos) < need:
        q = "&quality_grade=research" if quality == "research" else ""
        obs = get(f"{API}/observations?taxon_id={tid}&photo_license=cc0,cc-by,cc-by-sa"
                  f"{q}&per_page=1&order_by=votes")
        for o in obs.get("results", []):
            for ph in o.get("photos", []):
                add(ph)
    return photos


def fetch_image(photo, size, min_bytes=8000):
    for s in (size, "medium", "small"):
        u = sized(base_url(photo), s)
        if not u:
            continue
        try:
            data = download(u)
        except Exception:  # noqa: BLE001
            continue
        if len(data) >= min_bytes:
            return u, data, s
    return None, None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--species", default="data/codex_species.json", help="source species list")
    ap.add_argument("--pool", default="data/species.json", help="question bank list")
    ap.add_argument("--out", default="assets/images", help="image directory")
    ap.add_argument("--count", type=int, default=3, help="images per species")
    ap.add_argument("--size", default="large", choices=["large", "medium", "small"])
    ap.add_argument("--quality", default="research", choices=["research", "any"])
    args = ap.parse_args()

    source = json.load(open(_abs(args.species), encoding="utf-8"))
    pool_path = _abs(args.pool)
    pool = json.load(open(pool_path, encoding="utf-8"))
    if isinstance(pool, dict):
        pool = pool.get("species", [])

    out_dir = _abs(args.out)
    os.makedirs(out_dir, exist_ok=True)
    manifest_path = os.path.join(out_dir, "manifest.json")
    manifest = {"species": {}}
    if os.path.exists(manifest_path):
        try:
            manifest = json.load(open(manifest_path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    manifest.setdefault("species", {})

    by_sci = {x.get("sci", "").lower(): x for x in pool}
    added = 0
    total_new = 0

    for sp in source:
        sci = sp["sci"]
        key = sci.lower()
        target = by_sci.get(key)
        if not target:
            target = {"id": sp["id"], "name": sp["name"], "sci": sci}
            pool.append(target)
            by_sci[key] = target
            added += 1

        sid = target["id"]
        entry = manifest["species"].get(sid) or {}
        images = entry.get("images") or []
        if len(images) >= args.count:
            continue

        log(f"[{sid}] {sp['name']} ({sci})  have {len(images)}")
        try:
            res = get(f"{API}/taxa?q={urllib.parse.quote(sci)}&rank=species&per_page=1&locale=zh-CN").get("results") or []
            if not res:
                log("  !! not found")
                continue
            tid = res[0]["id"]
            detail = get(f"{API}/taxa/{tid}?locale=zh-CN")
            detail = detail.get("results", [detail])[0] if isinstance(detail, dict) and "results" in detail else detail
            photos = collect_photos(tid, detail, args.count, args.quality)

            used = {im.get("photo_id") for im in images}
            need = args.count - len(images)
            new = [ph for ph in photos if ph.get("id") not in used][:need]
            start = len(images) + 1
            for i, ph in enumerate(new, start):
                url, data, size = fetch_image(ph, args.size)
                if not data:
                    continue
                fn = f"{sid}__pool{i}.jpg"
                with open(os.path.join(out_dir, fn), "wb") as fh:
                    fh.write(data)
                images.append({
                    "file": fn,
                    "license": ph.get("license_code"),
                    "attribution": ph.get("attribution"),
                    "url": url,
                    "photo_id": ph.get("id"),
                    "size": size,
                })
                total_new += 1
                log(f"  + {fn} {len(data)/1024:.0f}KB {ph.get('license_code')} ({size})")
                time.sleep(0.2)

            entry.update({"name": sp["name"], "sci": sci, "taxon_id": tid, "images": images})
            manifest["species"][sid] = entry
        except Exception as e:  # noqa: BLE001
            log(f"  !! {type(e).__name__}: {e}")

    with open(pool_path, "w", encoding="utf-8") as fh:
        json.dump(pool, fh, ensure_ascii=False, indent=2)
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)

    log(f"\nadded species: {added} | new images: {total_new}")
    log("next: run tools/build_tree.py (or build.bat)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
