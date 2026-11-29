#!/usr/bin/env python3
"""Codex card image pipeline.

Two modes:

  1. Fix Class I cards that still use the old small thumbnails, using the pool
     image when available, then iNat (any quality) and finally GBIF media.

        python tools/codex_media.py --fix-class1

  2. Build a Class II category from a candidate list. Candidates are ranked by
     observations + favourites (sum of faves_count on their top observations),
     the top N are downloaded at medium size, and codex.js is pointed directly
     at assets/images (no small thumbnails).

        python tools/codex_media.py --category animal2 \
            --candidates data/class2_animals.json --pick 20
        python tools/codex_media.py --category plant2 \
            --candidates data/class2_plants.json --pick 20
"""

import argparse
import io
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_tree  # noqa: E402

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass

API = "https://api.inaturalist.org/v1"
GBIF = "https://api.gbif.org/v1"
UA = "bioguessr-codex-media/1.0"
LICENSES = {"cc0", "cc-by", "cc-by-sa"}
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_SIDE = 900


def _abs(p):
    return p if os.path.isabs(p) else os.path.join(REPO, p)


def log(msg):
    print(msg, flush=True)


class Limiter:
    def __init__(self, per_sec):
        self.gap = 1.0 / max(0.2, per_sec)
        self.lock = threading.Lock()
        self.next = 0.0

    def wait(self):
        with self.lock:
            now = time.time()
            slot = max(now, self.next)
            self.next = slot + self.gap
        if slot > now:
            time.sleep(slot - now)


def get(url, limiter, timeout=40, retries=3):
    last = None
    for attempt in range(retries):
        limiter.wait()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(2 * (attempt + 1))
    raise last


def download(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def sized(url, size):
    if not url:
        return None
    return re.sub(r"/(square|small|medium|large|original)\.(jpg|jpeg|png)$", rf"/{size}.\2", url)


def base_url(photo):
    return photo.get("square_url") or photo.get("url")


def to_jpeg(data):
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=84)
    return buf.getvalue()


def slugify(sci):
    return re.sub(r"[^a-z0-9]+", "_", sci.lower()).strip("_")


def inat_match(sci, limiter):
    res = get(f"{API}/taxa?q={urllib.parse.quote(sci)}&rank=species&per_page=5&locale=zh-CN", limiter).get("results", [])
    exact = [t for t in res if (t.get("name") or "").lower() == sci.lower()]
    return (exact or res or [None])[0]


def inat_detail(tid, limiter):
    data = get(f"{API}/taxa/{tid}?locale=zh-CN", limiter)
    if isinstance(data, dict) and "results" in data:
        data = data["results"][0]
    return data


def species_stats(taxon, limiter):
    obs = taxon.get("observations_count") or 0
    faves = 0
    try:
        data = get(f"{API}/observations?taxon_id={taxon['id']}&per_page=3&order_by=votes", limiter)
        for record in data.get("results", []):
            faves += record.get("faves_count") or 0
    except Exception:  # noqa: BLE001
        pass
    return obs, faves


def inat_photos(detail, limiter):
    photos, seen = [], set()

    def add(photo):
        pid = photo.get("id") or base_url(photo)
        if photo.get("license_code") in LICENSES and pid and pid not in seen and base_url(photo):
            seen.add(pid)
            photos.append(photo)

    for item in detail.get("taxon_photos") or []:
        add(item.get("photo", item))

    tid = detail.get("id")
    if tid:
        try:
            data = get(
                f"{API}/observations?taxon_id={tid}&photo_license=cc0,cc-by,cc-by-sa"
                "&per_page=2&order_by=votes",
                limiter,
            )
            for record in data.get("results", []):
                for photo in record.get("photos", []):
                    add(photo)
        except Exception:  # noqa: BLE001
            pass
    return photos


def gbif_photos(sci, limiter):
    try:
        match = get(f"{GBIF}/species/match?name={urllib.parse.quote(sci)}", limiter)
        key = match.get("usageKey")
        if not key:
            return []
        data = get(
            f"{GBIF}/occurrence/search?taxonKey={key}&mediaType=StillImage&limit=20",
            limiter,
        )
    except Exception:  # noqa: BLE001
        return []

    out = []
    for record in data.get("results", []):
        for media in record.get("media", []):
            url = media.get("identifier")
            lic = (media.get("license") or "").lower()
            if not url or "nc" in lic or "nd" in lic:
                continue
            if "cc0" in lic or "publicdomain" in lic:
                code = "cc0"
            elif "by-sa" in lic:
                code = "cc-by-sa"
            elif "by" in lic:
                code = "cc-by"
            else:
                continue
            out.append({
                "url": url,
                "license": code,
                "attribution": media.get("creator") or media.get("rightsHolder") or "",
            })
    return out


def save_manifest_image(manifest, sid, sci, name, taxon_id, jpg, license_code, attribution, url):
    images_dir = _abs("assets/images")
    os.makedirs(images_dir, exist_ok=True)
    fn = f"{sid}__codex1.jpg"
    with open(os.path.join(images_dir, fn), "wb") as fh:
        fh.write(jpg)

    entry = manifest["species"].get(sid) or {}
    images = [im for im in (entry.get("images") or []) if im.get("file") != fn]
    images.insert(0, {
        "file": fn,
        "license": license_code,
        "attribution": attribution,
        "url": url,
        "photo_id": None,
        "size": "medium",
    })
    entry.update({"name": name or sci, "sci": sci, "taxon_id": taxon_id, "images": images})
    manifest["species"][sid] = entry
    return "assets/images/" + fn, build_tree.credit_for(attribution, license_code)


def fetch_card_image(taxon, sid, name, args, manifest):
    detail = inat_detail(taxon["id"], args.limiter)
    for photo in inat_photos(detail, args.limiter)[: args.count]:
        url = sized(base_url(photo), args.size) or base_url(photo)
        try:
            data = download(url)
            jpg = to_jpeg(data)
        except Exception:  # noqa: BLE001
            continue
        return save_manifest_image(
            manifest, sid, taxon.get("name") or "", name, taxon["id"],
            jpg, photo.get("license_code"), photo.get("attribution"), url,
        )

    for photo in gbif_photos(taxon.get("name") or name, args.limiter)[: args.count]:
        try:
            data = download(photo["url"])
            jpg = to_jpeg(data)
        except Exception:  # noqa: BLE001
            continue
        return save_manifest_image(
            manifest, sid, taxon.get("name") or "", name, taxon["id"],
            jpg, photo["license"], photo["attribution"], photo["url"],
        )
    return None


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_codex():
    raw = open(_abs("data/codex.js"), encoding="utf-8").read().strip()
    body = raw[len("window.CODEX_DATA ="):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def save_codex(data):
    with open(_abs("data/codex.js"), "w", encoding="utf-8") as fh:
        fh.write("window.CODEX_DATA = ")
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write(";\n")


def fix_class1(args):
    codex = load_codex()
    manifest = {"species": {}}
    if os.path.exists(_abs("assets/images/manifest.json")):
        manifest = load_json(_abs("assets/images/manifest.json"))
    manifest.setdefault("species", {})

    pool = load_json(_abs("data/species.json"))
    by_sci = {(sp.get("sci") or "").lower(): sp for sp in pool}

    fixed = 0
    for cat in codex["categories"]:
        if cat.get("key") not in ("animal1", "plant1"):
            continue
        for slot in cat.get("slots") or []:
            if not slot or not slot.get("img"):
                continue
            if slot["img"].startswith("assets/images/"):
                continue
            sci = slot.get("sci") or ""
            pool_sp = by_sci.get(sci.lower())
            sid = pool_sp["id"] if pool_sp else slugify(sci)

            entry = manifest["species"].get(sid) or {}
            images = entry.get("images") or []
            if images:
                slot["img"] = "assets/images/" + images[0]["file"]
                slot["credit"] = build_tree.credit_for(images[0].get("attribution"), images[0].get("license"))
                fixed += 1
                log(f"  [pool] {slot.get('name')} -> {slot['img']}")
                continue

            taxon = inat_match(sci, args.limiter)
            if not taxon:
                log(f"  !! not found: {sci}")
                continue
            got = fetch_card_image(taxon, sid, slot.get("name") or sci, args, manifest)
            if got:
                slot["img"], slot["credit"] = got
                fixed += 1
                log(f"  [new ] {slot.get('name')} -> {slot['img']}")
            else:
                log(f"  !! no licensed image: {sci}")

    save_codex(codex)
    with open(_abs("assets/images/manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    log(f"fixed {fixed} Class I cards")


def build_class2(args):
    codex = load_codex()
    target = next((c for c in codex["categories"] if c.get("key") == args.category), None)
    if not target:
        log(f"category not found: {args.category}")
        return 1

    manifest = {"species": {}}
    if os.path.exists(_abs("assets/images/manifest.json")):
        manifest = load_json(_abs("assets/images/manifest.json"))
    manifest.setdefault("species", {})

    pool = load_json(_abs("data/species.json"))
    by_sci = {(sp.get("sci") or "").lower(): sp for sp in pool}

    candidates = load_json(_abs(args.candidates))
    scored = []
    for item in candidates:
        taxon = inat_match(item["sci"], args.limiter)
        if not taxon:
            log(f"  !! not found: {item['sci']}")
            continue
        obs, faves = species_stats(taxon, args.limiter)
        score = obs + args.fave_weight * faves
        scored.append((score, obs, faves, item, taxon))
        log(f"  {item['name']:<8} obs={obs:<6} faves={faves:<4} score={score}")

    scored.sort(key=lambda row: row[0], reverse=True)
    log("")
    log("ranked:")
    for score, obs, faves, item, taxon in scored:
        log(f"  {score:>8}  {item['name']} ({item['sci']})")

    slots = []
    for score, obs, faves, item, taxon in scored:
        if len(slots) >= args.pick:
            break
        sci = item["sci"]
        sid = (by_sci.get(sci.lower()) or {}).get("id") or slugify(sci)
        name = item.get("name") or taxon.get("preferred_common_name") or sci

        entry = manifest["species"].get(sid) or {}
        images = entry.get("images") or []
        if images:
            img = "assets/images/" + images[0]["file"]
            credit = build_tree.credit_for(images[0].get("attribution"), images[0].get("license"))
            slots.append({"name": name, "sci": sci, "img": img, "credit": credit})
            log(f"  + {name} (reuse pool image)")
            continue

        got = fetch_card_image(taxon, sid, name, args, manifest)
        if not got:
            log(f"  ! {name}: no licensed image, skipped")
            continue
        img, credit = got
        slots.append({"name": name, "sci": sci, "img": img, "credit": credit})
        log(f"  + {name} -> {img}")

    while len(slots) < args.pick:
        slots.append(None)
    target["slots"] = slots

    save_codex(codex)
    with open(_abs("assets/images/manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2, )
    log(f"\n{args.category}: {sum(1 for s in slots if s)} cards written")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fix-class1", action="store_true")
    ap.add_argument("--category", default="")
    ap.add_argument("--candidates", default="")
    ap.add_argument("--pick", type=int, default=20)
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--size", default="medium", choices=["large", "medium", "small"])
    ap.add_argument("--fave-weight", type=float, default=20)
    ap.add_argument("--rate", type=float, default=1.5)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    args.limiter = Limiter(args.rate)

    if args.fix_class1:
        fix_class1(args)
        return 0
    if args.category and args.candidates:
        return build_class2(args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
