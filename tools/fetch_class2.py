import io
import json
import os
import re
import time
import urllib.parse
import urllib.request

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("HTTP_PROXY", "http://127.0.0.1:7890")
os.environ.setdefault("HTTPS_PROXY", "http://127.0.0.1:7890")
API = "https://api.inaturalist.org/v1"
MAIN = {"kingdom", "phylum", "class", "order", "family", "genus"}
RANK_ZH = {"kingdom": "界", "phylum": "门", "class": "纲", "order": "目", "family": "科", "genus": "属"}
META = os.path.join(ROOT, "data", "class2_meta.json")
SRC = os.path.join(ROOT, "data", "class2_full.json")
IMG_DIR = os.path.join(ROOT, "assets", "images")


def slug(sci):
    return re.sub(r"[^a-z0-9]+", "_", sci.lower()).strip("_")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "BioGuessr-class2/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def resolve(sci):
    q = urllib.parse.quote(sci)
    data = get(f"{API}/taxa?q={q}&rank=species&per_page=20&locale=zh-CN")
    results = data.get("results") or []
    exact = [t for t in results if (t.get("name") or "").lower() == sci.lower()]
    return (exact or results or [None])[0]


def fetch_taxon(tid):
    data = get(f"{API}/taxa/{tid}?locale=zh-CN")
    if isinstance(data, dict) and "results" in data:
        return data["results"][0]
    return data


def main_chain(taxon):
    chain = []
    for a in taxon.get("ancestors") or []:
        if a.get("rank") in MAIN:
            chain.append({"id": str(a["id"]), "name": a.get("preferred_common_name") or a.get("name"),
                          "rank": RANK_ZH.get(a.get("rank"), a.get("rank")),
                          "obs": a.get("observations_count") or 0})
    if taxon.get("rank") in MAIN:
        chain.append({"id": str(taxon["id"]), "name": taxon.get("preferred_common_name") or taxon.get("name"),
                      "rank": RANK_ZH.get(taxon.get("rank"), taxon.get("rank")),
                      "obs": taxon.get("observations_count") or 0})
    return chain


def image_for(taxon):
    observers = get(f"{API}/observations?taxon_id={taxon['id']}&photo_license=cc0,cc-by,cc-by-sa&per_page=8&order_by=votes")
    for obs in observers.get("results", []):
        for p in obs.get("photos") or []:
            if p.get("license_code") and p.get("url"):
                return p, obs.get("id")
    p = taxon.get("default_photo")
    if p and p.get("license_code") and p.get("url"):
        return p, None
    return None, None


def save_photo(p, sci):
    url = p["url"].replace("/square.", "/large.")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=120).read()
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    im.thumbnail((1280, 1280), Image.LANCZOS)
    fn = slug(sci) + "__pool1.jpg"
    im.save(os.path.join(IMG_DIR, fn), "JPEG", quality=88, optimize=True)
    return fn


def main():
    items = json.load(open(SRC, encoding="utf-8"))
    meta = {}
    if os.path.exists(META):
        meta = json.load(open(META, encoding="utf-8"))
    for i, item in enumerate(items):
        sci = item["sci"]
        key = sci.lower()
        if key in meta and meta[key].get("genus_id"):
            print("cached", sci)
            continue
        print(f"[{i+1}/{len(items)}] {sci}", flush=True)
        try:
            t = resolve(sci)
            if not t:
                print("  ! not found", flush=True)
                continue
            t = fetch_taxon(t["id"])
            chain = main_chain(t)
            genus = next((a for a in reversed(chain) if a["rank"] == "属"), None)
            if not genus:
                print("  ! no genus", flush=True)
                continue
            rec = {
                "taxon_id": t["id"],
                "name": item["name"],
                "sci": sci,
                "genus_id": genus["id"],
                "genus_name": genus["name"],
                "chain": chain,
                "obs": t.get("observations_count") or 0,
                "image": None,
            }
            if item.get("img") and os.path.exists(os.path.join(ROOT, item["img"])):
                rec["image"] = {"file": item["img"], "credit": item.get("credit", ""), "existing": True}
            else:
                p, oid = image_for(t)
                if not p:
                    print("  ! no cc photo", flush=True)
                else:
                    fn = save_photo(p, sci)
                    rec["image"] = {
                        "file": "assets/images/" + fn,
                        "license": p.get("license_code"),
                        "attribution": p.get("attribution"),
                        "url": p.get("url"),
                        "observation": oid,
                        "credit": (p.get("attribution") or "").split(", some rights")[0].replace("(c) ", "").strip(),
                    }
            meta[key] = rec
            print("  ->", genus["name"], rec["image"]["file"] if rec["image"] else "NO IMG", flush=True)
            time.sleep(0.35)
        except Exception as exc:  # noqa: BLE001
            print("  !!", repr(exc), flush=True)
            time.sleep(0.8)
        if i % 5 == 0:
            json.dump(meta, open(META, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    json.dump(meta, open(META, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("saved", len(meta), "records", flush=True)


if __name__ == "__main__":
    main()
