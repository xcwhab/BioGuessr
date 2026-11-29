#!/usr/bin/env python3
"""Codex image fetcher for Class I protected species.

Licenses are still restricted to commercially usable ones (CC0 / CC BY /
CC BY-SA). Quality grade is NOT restricted: taxon photos are tried first
(fast), then observations of any quality grade are used as a fallback.

    python tools/fetch_codex.py --count 3
"""

import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

API = "https://api.inaturalist.org/v1"
USER_AGENT = "bioguessr-codex-fetcher/0.2"
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LICENSES = {"cc0", "cc-by", "cc-by-sa"}
IMG_HOST_SIZES = ("square", "small", "medium", "large")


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


def download(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def base_url(photo):
    u = photo.get("square_url") or photo.get("url")
    return u


def sized(url, size):
    if not url:
        return None
    return re.sub(r"/(square|small|medium|large)\.(jpg|jpeg|png)$", f"/{size}.\\2", url)


def collect_photos(tid, detail, want):
    photos, seen = [], set()

    def add(ph):
        pid = ph.get("id")
        u = base_url(ph)
        if ph.get("license_code") in LICENSES and u and pid not in seen:
            seen.add(pid)
            photos.append(ph)

    for item in detail.get("taxon_photos") or []:
        add(item.get("photo", item))

    if len(photos) < want:
        try:
            obs = get(f"{API}/observations?taxon_id={tid}"
                      f"&photo_license=cc0,cc-by,cc-by-sa&per_page=1&order_by=votes")
            for o in obs.get("results", []):
                for ph in o.get("photos", []):
                    add(ph)
        except Exception as e:  # noqa: BLE001
            log(f"  obs fallback failed: {e}")
    return photos[:want]


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=3, help="images per species")
    ap.add_argument("--min-bytes", type=int, default=3000)
    args = ap.parse_args()

    species = json.load(open(_abs("data/codex_species.json"), encoding="utf-8"))
    out_dir = _abs("assets/codex")
    os.makedirs(out_dir, exist_ok=True)
    manifest_path = os.path.join(out_dir, "manifest.json")
    manifest = {"species": {}}
    if os.path.exists(manifest_path):
        try:
            manifest = json.load(open(manifest_path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    manifest.setdefault("species", {})

    for sp in species:
        sid = sp["id"]
        existing = manifest["species"].get(sid) or {}
        have = [im for im in (existing.get("images") or []) if os.path.exists(os.path.join(out_dir, im["file"]))]
        if len(have) >= args.count:
            log(f"[{sid}] skip ({len(have)} imgs)")
            continue

        log(f"[{sid}] {sp['name']} ({sp['sci']})")
        try:
            res = get(f"{API}/taxa?q={urllib.parse.quote(sp['sci'])}&rank=species&per_page=1&locale=zh-CN").get("results") or []
            if not res:
                log("  !! not found")
                continue
            tid = res[0]["id"]
            detail = get(f"{API}/taxa/{tid}?locale=zh-CN")
            detail = detail.get("results", [detail])[0] if isinstance(detail, dict) and "results" in detail else detail
            photos = collect_photos(tid, detail, args.count)
            if not photos:
                log("  !! no commercial photo")
                continue

            images = []
            for i, ph in enumerate(photos, 1):
                data = None
                for size in ("small", "square"):
                    u = sized(base_url(ph), size)
                    if not u:
                        continue
                    try:
                        data = download(u)
                    except Exception:  # noqa: BLE001
                        data = None
                    if data and len(data) >= args.min_bytes:
                        break
                if not data or len(data) < args.min_bytes:
                    continue
                fn = f"{sid}__cand{i}.jpg"
                with open(os.path.join(out_dir, fn), "wb") as fh:
                    fh.write(data)
                images.append({
                    "file": fn,
                    "license": ph.get("license_code"),
                    "attribution": ph.get("attribution"),
                    "url": base_url(ph),
                })
                log(f"  img{i}: {fn} {len(data)/1024:.0f}KB {ph.get('license_code')}")
                time.sleep(0.2)

            if images:
                manifest["species"][sid] = {
                    "name": sp["name"], "sci": sp["sci"], "taxon_id": tid, "images": images,
                }
        except Exception as e:  # noqa: BLE001
            log(f"  !! {type(e).__name__}: {e}")

    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    log(f"manifest -> {manifest_path}: {len(manifest['species'])} species")
    return 0


if __name__ == "__main__":
    sys.exit(main())
