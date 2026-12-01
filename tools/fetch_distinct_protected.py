#!/usr/bin/env python3
"""Top up protected species with distinct CC-licensed iNaturalist photos.

Removes synthetic rotation crops and downloads separate observations instead.

    python tools/fetch_distinct_protected.py
    python tools/sync_tree_images.py
"""

import io
import json
import os
import re
import time
import urllib.parse
import urllib.request

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.inaturalist.org/v1"
LICENSES = {"cc0", "cc-by", "cc-by-sa"}
TARGET = 5
UA = {"User-Agent": "bioguessr-distinct-fetch/0.1"}
Image.MAX_IMAGE_PIXELS = None


def proxy_env():
    if os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"):
        return
    for port in (7890, 7891, 1080, 10809):
        # Windows system proxy is usually 127.0.0.1:7890.
        os.environ["HTTP_PROXY"] = f"http://127.0.0.1:{port}"
        os.environ["HTTPS_PROXY"] = f"http://127.0.0.1:{port}"
        return


def get(url):
    req = urllib.request.Request(url, headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=60))


def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=120).read()


def sized(url, size="large"):
    if not url:
        return None
    return re.sub(r"/(square|small|medium|large)\.(jpg|jpeg|png)$", f"/{size}.\\2", url)


def parse_tree():
    raw = open(os.path.join(ROOT, "data", "tree.js"), encoding="utf-8").read().strip()
    body = raw[len("window.BIOGUESSR_DATA ="):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def parse_codex():
    raw = open(os.path.join(ROOT, "data", "codex.js"), encoding="utf-8").read().strip()
    body = raw[len("window.CODEX_DATA ="):].strip()
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def main():
    proxy_env()
    data = parse_tree()
    codex = parse_codex()
    protected = {}
    for cat in codex.get("categories", []):
        for slot in cat.get("slots", []) or []:
            if slot.get("sci"):
                protected[slot["sci"].strip().lower()] = cat.get("key", "")

    manifest_path = os.path.join(ROOT, "assets", "images", "manifest.json")
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    species_manifest = manifest.setdefault("species", {})
    img_dir = os.path.join(ROOT, "assets", "images")

    removed = 0
    for sid, entry in species_manifest.items():
        imgs = entry.get("images") or []
        keep = []
        for im in imgs:
            fn = im.get("file") or ""
            if im.get("derived_from") or "__rot" in fn:
                path = os.path.join(img_dir, fn)
                if os.path.exists(path):
                    os.remove(path)
                removed += 1
            else:
                keep.append(im)
        entry["images"] = keep

    added = 0
    failed = []
    for sp in data.get("species", []):
        sci = (sp.get("sci") or "").strip()
        if sci.lower() not in protected:
            continue

        sid = sp["id"]
        entry = species_manifest.setdefault(sid, {})
        images = entry.get("images") or []
        if len(images) >= TARGET:
            continue

        tid = entry.get("taxon_id")
        if not tid:
            try:
                q = get(f"{API}/taxa?q={urllib.parse.quote(sci)}&rank=species&per_page=10")
                exact = [t for t in q.get("results", []) if (t.get("name") or "").lower() == sci.lower()]
                pick = exact or q.get("results", [])
                if pick:
                    tid = pick[0]["id"]
                    entry["taxon_id"] = tid
            except Exception:
                tid = None

        if not tid:
            failed.append(sp.get("name") or sci)
            continue

        try:
            obs = get(
                f"{API}/observations?taxon_id={tid}"
                "&photo_license=cc0,cc-by,cc-by-sa&per_page=50&order_by=votes"
            )
        except Exception:
            failed.append(sp.get("name") or sci)
            continue

        used = {im.get("photo_id") for im in images}
        chosen = []
        for o in obs.get("results", []):
            for ph in o.get("photos", []):
                if ph.get("license_code") not in LICENSES or ph.get("id") in used:
                    continue
                chosen.append((o.get("id"), ph))
                if len(chosen) >= TARGET - len(images):
                    break
            if len(chosen) >= TARGET - len(images):
                break

        n = len(images)
        for obs_id, ph in chosen:
            src = sized(ph.get("url"), "large")
            if not src:
                continue
            try:
                raw = download(src)
                im = Image.open(io.BytesIO(raw)).convert("RGB")
                im.thumbnail((1280, 1280), Image.LANCZOS)
                n += 1
                fn = f"{sid}__real{n}.jpg"
                im.save(os.path.join(img_dir, fn), "JPEG", quality=88, optimize=True)
                images.append({
                    "file": fn,
                    "license": ph.get("license_code"),
                    "attribution": ph.get("attribution"),
                    "url": f"https://www.inaturalist.org/observations/{obs_id}",
                    "photo_id": ph.get("id"),
                    "source": "iNaturalist",
                    "size": "large",
                    "bytes": os.path.getsize(os.path.join(img_dir, fn)),
                })
                added += 1
                time.sleep(0.2)
            except Exception as exc:
                print(f"  ! {sp.get('name')} {src}: {exc}")

        entry["images"] = images
        entry.setdefault("name", sp.get("name"))
        entry.setdefault("sci", sci)
        print(f"{sp.get('name')}: {len(images)} images")

    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    print(f"removed crops: {removed} | added distinct photos: {added}")
    if failed:
        print("no taxon id: " + ", ".join(failed))


if __name__ == "__main__":
    main()
