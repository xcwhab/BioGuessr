import io
import json
import os
import re
import urllib.parse
import urllib.request

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("HTTP_PROXY", "http://127.0.0.1:7890")
os.environ.setdefault("HTTPS_PROXY", "http://127.0.0.1:7890")
API = "https://api.inaturalist.org/v1"
MAIN = {"kingdom", "phylum", "class", "order", "family", "genus"}
RANK_ZH = {"kingdom": "界", "phylum": "门", "class": "纲", "order": "目", "family": "科", "genus": "属"}

ITEMS = [
    ("渡渡鸟", "Raphus cucullatus", 2713, None),
    ("旅鸽", "Ectopistes migratorius", 3665, None),
    ("大海雀", "Pinguinus impennis", 4540, None),
    ("袋狼", "Thylacinus cynocephalus", 40267, None),
    ("卡罗莱纳长尾鹦鹉", "Conuropsis carolinensis", 19204, None),
    ("斯特拉海牛", "Hydrodamalis gigas", 46309, None),
    ("平塔岛象龟", "Chelonoidis abingdonii", 1367404, None),
    ("比利牛斯山羊", "Capra pyrenaica", 42350, None),
    ("西部黑犀", "Diceros bicornis longipes", 147645, None),
    ("金蟾蜍", "Incilius periglenes", 65851, None),
]
DODO = "https://upload.wikimedia.org/wikipedia/commons/a/ae/Dronte_dodo_Raphus_cucullatus.jpg"


def slug(sci):
    return re.sub(r"[^a-z0-9]+", "_", sci.lower()).strip("_")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "BioGuessr-extinct/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_taxon(tid):
    data = get(f"{API}/taxa/{tid}?locale=zh-CN")
    if isinstance(data, dict) and "results" in data:
        return data["results"][0]
    return data


def chain_of(taxon):
    out = []
    for a in taxon.get("ancestors") or []:
        if a.get("rank") in MAIN:
            out.append({"id": str(a["id"]), "name": a.get("preferred_common_name") or a.get("name"),
                        "rank": RANK_ZH.get(a.get("rank"), a.get("rank")), "obs": a.get("observations_count") or 0})
    if taxon.get("rank") in MAIN:
        out.append({"id": str(taxon["id"]), "name": taxon.get("preferred_common_name") or taxon.get("name"),
                    "rank": RANK_ZH.get(taxon.get("rank"), taxon.get("rank")), "obs": taxon.get("observations_count") or 0})
    return out


def image_for(taxon):
    obs = get(f"{API}/observations?taxon_id={taxon['id']}&photo_license=cc0,cc-by,cc-by-sa&per_page=8&order_by=votes")
    for r in obs.get("results", []):
        for p in r.get("photos") or []:
            if p.get("license_code") and p.get("url"):
                return p
    p = taxon.get("default_photo")
    if p and (p.get("license_code") or "").lower() in ("cc0", "cc-by", "cc-by-sa", "pd"):
        return p
    return None


def save_photo(url, sci, prefix="ex"):
    url = url.replace("/square.", "/large.")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=120).read()
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    im.thumbnail((1280, 1280), Image.LANCZOS)
    fn = prefix + "_" + slug(sci) + "__pool1.jpg"
    im.save(os.path.join(ROOT, "assets", "images", fn), "JPEG", quality=88, optimize=True)
    return "assets/images/" + fn


def main():
    records = []
    for name, sci, tid, _ in ITEMS:
        print("==", name, sci, flush=True)
        taxon = fetch_taxon(tid)
        chain = chain_of(taxon)
        genus = next((x for x in reversed(chain) if x["rank"] == "属"), None)
        if not genus:
            raise RuntimeError("no genus for " + sci)
        img = None
        credit = ""
        lic = ""
        src = ""
        if sci == "Raphus cucullatus":
            img = save_photo(DODO, sci)
            credit = "Jebulon · CC0"
            lic = "cc0"
            src = "Wikimedia Commons"
        else:
            p = image_for(taxon)
            if not p:
                raise RuntimeError("no image for " + sci)
            img = save_photo(p["url"], sci)
            lic = p.get("license_code") or ""
            credit = (p.get("attribution") or "").split(", some rights")[0].replace("(c) ", "").strip()
            src = "iNaturalist"
        records.append({
            "name": name, "sci": sci, "genus_id": str(genus["id"]),
            "chain": chain, "image": {"file": img, "credit": credit, "license": lic, "source": src},
        })
        print("  ->", genus["name"], img, lic, flush=True)
    with open(os.path.join(ROOT, "data", "extinct.json"), "w", encoding="utf-8") as fh:
        json.dump(records, fh, ensure_ascii=False, indent=2)
    print("saved", len(records))


if __name__ == "__main__":
    main()
