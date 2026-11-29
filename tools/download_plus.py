#!/usr/bin/env python3
"""Batch question-bank builder (the fast path).

Instead of resolving one species at a time, this script works genus by genus:

  1. one /taxa call lists every species in the genus (with observation counts)
  2. the top-N species by observations are selected
  3. photos are filtered to CC0 / CC BY / CC BY-SA before any download
  4. images are downloaded in parallel (bounded workers)
  5. species, manifest and progress are flushed atomically after each species

Progress is kept in data/species_candidates.json, so an interrupted run can
resume without re-querying or re-downloading anything.

Examples
--------
    # pick 3 genera at random and add up to 2 species from each
    python tools/download_plus.py --random-genera 3 --per-genus 2

    # explicit genera
    python tools/download_plus.py --genera "Lutra,Martes,Meles"

    # preview without writing / downloading anything
    python tools/download_plus.py --genera "Lutra" --dry-run

    # larger images, 6 download workers
    python tools/download_plus.py --genera "Lutra" --size large --workers 6

After a run, data/tree.js is rebuilt incrementally (only new species are
processed). Pass --no-build to skip that step.
"""

import argparse
import json
import os
import random
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_tree  # noqa: E402

try:
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass

API = "https://api.inaturalist.org/v1"
USER_AGENT = "bioguessr-batch-builder/1.0"
LICENSES = {"cc0", "cc-by", "cc-by-sa"}

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_PATH = "data/species_candidates.json"


def _abs(p):
    return p if os.path.isabs(p) else os.path.join(REPO_ROOT, p)


def log(msg):
    print(msg, flush=True)


def atomic_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


class RateLimiter:
    """Global minimum interval between API calls."""

    def __init__(self, per_second):
        self.min_interval = 1.0 / max(0.1, per_second)
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self):
        with self.lock:
            now = time.time()
            slot = max(now, self.next_at)
            self.next_at = slot + self.min_interval
        delay = slot - now
        if delay > 0:
            time.sleep(delay)


def api_get(url, limiter, timeout=45, retries=3):
    last = None
    for attempt in range(retries):
        limiter.wait()
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(2 * (attempt + 1))
    raise last


def download(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def sized(url, size):
    if not url:
        return None
    return re.sub(r"/(square|small|medium|large)\.(jpg|jpeg|png)$", rf"/{size}.\2", url)


def base_url(photo):
    return photo.get("square_url") or photo.get("url")


def fetch_image(photo, size, min_bytes=8000):
    for candidate in (size, "medium", "small"):
        url = sized(base_url(photo), candidate)
        if not url:
            continue
        try:
            data = download(url)
        except Exception:  # noqa: BLE001
            continue
        if len(data) >= min_bytes:
            return url, data, candidate
    return None, None, None


def collect_photos(taxon_id, detail, need, limiter):
    """Licensed photos for a species, taxon_photos first, observations second."""
    photos, seen = [], set()

    def add(photo):
        pid = photo.get("id") or base_url(photo)
        if (
            photo.get("license_code") in LICENSES
            and pid
            and pid not in seen
            and base_url(photo)
        ):
            seen.add(pid)
            photos.append(photo)

    for item in detail.get("taxon_photos") or []:
        add(item.get("photo", item))

    if len(photos) < need:
        obs = api_get(
            f"{API}/observations?taxon_id={taxon_id}"
            "&photo_license=cc0,cc-by,cc-by-sa&quality_grade=research"
            "&per_page=3&order_by=votes",
            limiter,
        )
        for observation in obs.get("results", []):
            for photo in observation.get("photos", []):
                add(photo)
    return photos


def slugify(sci):
    return re.sub(r"[^a-z0-9]+", "_", sci.lower()).strip("_")


def load_taxonomy_genera():
    path = _abs("data/taxonomy.json")
    if not os.path.exists(path):
        return {}, []
    with open(path, encoding="utf-8") as fh:
        nodes = json.load(fh).get("nodes", {})
    by_name = {}
    every = []
    for nid, node in nodes.items():
        if node.get("rank") != "属":
            continue
        name = node.get("name") or ""
        by_name.setdefault(name.lower(), nid)
        every.append((nid, name, node.get("obs") or 0))
    return by_name, every


def resolve_genus(name, by_name, limiter):
    gid = by_name.get(name.lower())
    if gid:
        return gid
    res = api_get(
        f"{API}/taxa?q={urllib.parse.quote(name)}&rank=genus&per_page=1&locale=zh-CN",
        limiter,
    ).get("results") or []
    if not res:
        return None
    gid = str(res[0]["id"])
    by_name[name.lower()] = gid
    return gid


def list_species(genus_id, limiter):
    res = api_get(
        f"{API}/taxa?parent_id={genus_id}&rank=species&per_page=200&locale=zh-CN",
        limiter,
    )
    return res.get("results") or []


def unique_id(base, used):
    sid = base
    n = 2
    while sid in used:
        sid = f"{base}_{n}"
        n += 1
    used.add(sid)
    return sid


def main():
    ap = argparse.ArgumentParser(description="Batch-build the question bank by genus")
    ap.add_argument("--genera", default="", help="comma-separated genus names")
    ap.add_argument("--genera-file", default="", help="file with one genus per line")
    ap.add_argument("--random-genera", type=int, default=0, help="pick N random genera")
    ap.add_argument("--per-genus", type=int, default=2, help="species per genus")
    ap.add_argument("--min-obs", type=int, default=30, help="minimum observations")
    ap.add_argument("--count", type=int, default=2, help="images per species")
    ap.add_argument("--size", default="medium", choices=["large", "medium", "small"])
    ap.add_argument("--workers", type=int, default=4, help="parallel image downloads")
    ap.add_argument("--rate", type=float, default=1.5, help="API requests per second")
    ap.add_argument("--limit", type=int, default=0, help="max species to add this run")
    ap.add_argument("--dry-run", action="store_true", help="preview only")
    ap.add_argument("--retry-failed", action="store_true", help="retry previously failed species")
    ap.add_argument("--no-build", action="store_true", help="skip the incremental tree rebuild")
    args = ap.parse_args()

    limiter = RateLimiter(args.rate)

    pool_path = _abs("data/species.json")
    manifest_path = _abs("assets/images/manifest.json")
    state_path = _abs(STATE_PATH)

    with open(pool_path, encoding="utf-8") as fh:
        pool = json.load(fh)
    if isinstance(pool, dict):
        pool = pool.get("species", [])

    manifest = {"species": {}}
    if os.path.exists(manifest_path):
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
    manifest.setdefault("species", {})

    state = {"done": {}, "failed": {}}
    if os.path.exists(state_path):
        try:
            with open(state_path, encoding="utf-8") as fh:
                state = json.load(fh)
        except Exception:  # noqa: BLE001
            pass
    state.setdefault("done", {})
    state.setdefault("failed", {})

    by_sci = {x.get("sci", "").lower(): x for x in pool}
    used_ids = {x.get("id", "") for x in pool}
    out_dir = _abs("assets/images")
    os.makedirs(out_dir, exist_ok=True)

    by_name, every_genera = load_taxonomy_genera()

    names = []
    if args.genera:
        names += [x.strip() for x in args.genera.split(",") if x.strip()]
    if args.genera_file:
        with open(_abs(args.genera_file), encoding="utf-8") as fh:
            names += [line.strip() for line in fh if line.strip()]
    if args.random_genera:
        candidates = [name for _, name, obs in every_genera if obs >= args.min_obs]
        random.shuffle(candidates)
        names += candidates[: args.random_genera]

    # de-duplicate genus names while keeping order
    seen_names = set()
    names = [n for n in names if not (n.lower() in seen_names or seen_names.add(n.lower()))]

    if not names:
        log("no genera selected; use --genera / --genera-file / --random-genera")
        return 1

    added_species = 0
    added_images = 0
    skipped = 0

    for genus_name in names:
        if args.limit and added_species >= args.limit:
            break
        gid = resolve_genus(genus_name, by_name, limiter)
        if not gid:
            log(f"[{genus_name}] genus not found")
            continue

        species = list_species(gid, limiter)
        candidates = []
        for taxon in species:
            sci = (taxon.get("name") or "").strip()
            if not sci or taxon.get("rank") != "species":
                continue
            key = sci.lower()
            if key in by_sci or key in state["done"]:
                skipped += 1
                continue
            if key in state["failed"] and not args.retry_failed:
                skipped += 1
                continue
            if (taxon.get("observations_count") or 0) < args.min_obs:
                continue
            candidates.append(taxon)

        candidates.sort(key=lambda t: t.get("observations_count") or 0, reverse=True)
        candidates = candidates[: args.per_genus]
        log(f"[{genus_name}] {len(species)} species, picked {len(candidates)}")

        for taxon in candidates:
            if args.limit and added_species >= args.limit:
                break

            sci = taxon["name"].strip()
            key = sci.lower()
            name = (taxon.get("preferred_common_name") or sci).strip()
            sid = unique_id(slugify(sci), used_ids)
            log(f"  - {name} ({sci})  obs={taxon.get('observations_count')}")

            if args.dry_run:
                continue

            try:
                detail = api_get(
                    f"{API}/taxa/{taxon['id']}?locale=zh-CN", limiter
                )
                detail = (
                    detail.get("results", [detail])[0]
                    if isinstance(detail, dict) and "results" in detail
                    else detail
                )
                photos = collect_photos(taxon["id"], detail, args.count, limiter)
                if not photos:
                    state["failed"][key] = {"reason": "no-licensed-photo", "ts": int(time.time())}
                    log("    ! no licensed photo, marked failed")
                    continue

                chosen = photos[: args.count]
                downloaded = []
                with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool_exec:
                    futures = {
                        pool_exec.submit(fetch_image, photo, args.size): photo
                        for photo in chosen
                    }
                    for future in as_completed(futures):
                        photo = futures[future]
                        url, data, actual_size = future.result()
                        if data:
                            downloaded.append((photo, url, data, actual_size))

                if not downloaded:
                    state["failed"][key] = {"reason": "download-failed", "ts": int(time.time())}
                    log("    ! image download failed, marked failed")
                    continue

                entry = manifest["species"].get(sid) or {}
                images = entry.get("images") or []
                start = len(images) + 1
                for i, (photo, url, data, actual_size) in enumerate(downloaded, start):
                    fn = f"{sid}__pool{i}.jpg"
                    with open(os.path.join(out_dir, fn), "wb") as fh:
                        fh.write(data)
                    images.append(
                        {
                            "file": fn,
                            "license": photo.get("license_code"),
                            "attribution": photo.get("attribution"),
                            "url": url,
                            "photo_id": photo.get("id"),
                            "size": actual_size,
                        }
                    )
                    added_images += 1
                    log(f"    + {fn} {len(data) / 1024:.0f}KB {photo.get('license_code')} ({actual_size})")

                entry.update(
                    {"name": name, "sci": sci, "taxon_id": taxon["id"], "images": images}
                )
                manifest["species"][sid] = entry

                pool.append({"id": sid, "name": name, "sci": sci, "genus": gid, "taxon_id": taxon["id"]})
                by_sci[key] = pool[-1]
                state["done"][key] = {
                    "id": sid,
                    "images": len(images),
                    "ts": int(time.time()),
                }
                added_species += 1

                # flush after every species so an interruption loses nothing
                atomic_json(pool_path, pool)
                atomic_json(manifest_path, manifest)
                atomic_json(state_path, state)

            except Exception as exc:  # noqa: BLE001
                state["failed"][key] = {"reason": str(exc), "ts": int(time.time())}
                log(f"    ! {type(exc).__name__}: {exc}")

    if not args.dry_run:
        atomic_json(pool_path, pool)
        atomic_json(manifest_path, manifest)
        atomic_json(state_path, state)

    if added_species and not args.dry_run and not args.no_build:
        log("")
        log("rebuilding tree (incremental) ...")
        try:
            build_tree.build(pool_path, out_dir, _abs("data/tree.js"), incremental=True)
        except Exception as exc:  # noqa: BLE001
            log(f"tree build failed: {exc}")
            return 1

    log("")
    log(f"added species: {added_species} | new images: {added_images} | skipped: {skipped}")
    log(f"progress: {_abs(STATE_PATH)}")
    if added_species and not args.dry_run and not args.no_build:
        log("tree: rebuilt automatically")
    else:
        log("tree: unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
