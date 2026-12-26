#!/usr/bin/env python3
"""Pick unused images for one run and make contact sheets to look at.
  python3 automation/pick.py --out WORK --n 160            (all packs, balanced)
  python3 automation/pick.py --out WORK --n 16 --pack chest-xray
Writes WORK/candidates.json, WORK/images/<id>.jpg and WORK/sheets/<pack>-NN.jpg. Needs pillow."""
import argparse, collections, csv, datetime, json, os, pathlib, random, re, urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIB = ROOT / "image-library" / "rocov2"
RAW = "https://raw.githubusercontent.com/rohitveligeti/slate-focus-questions/main/image-library/rocov2/"
PACKS = json.loads((ROOT / "automation" / "packs.json").read_text("utf-8"))
SKIP = re.compile(r"post-?op|\bafter\b|follow-?up|resol|status post|segmentation|stent|improv|suspic|possib|probabl|dog|canine|\bcat\b|feline|mouse|\brat\b|equine|bovine|phantom|cadaver|screw|\bnail|prosthe|arthroplast|implant|fixation|algorithm|neural|heatmap|predicted|landmark|measurement|radiopaedia|\bcase courtesy|schematic|protocol", re.I)
NORMAL = re.compile(r"^(?:a )?normal (?:[\w-]+ ){0,4}(?:x-?ray|radiograph|ct|mri|scan|ultraso\w+|film)", re.I)

def main():
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("--out", required=True); ap.add_argument("--n", type=int, default=160); ap.add_argument("--pack")
    a = ap.parse_args(); out = pathlib.Path(a.out); (out / "images").mkdir(parents=True, exist_ok=True); (out / "sheets").mkdir(exist_ok=True)
    used = json.loads((ROOT / "automation" / "used.json").read_text("utf-8"))
    for f in (ROOT / "automation" / "ledger").glob("*.json"): used.update(json.loads(f.read_text("utf-8"))["images"])
    run = datetime.datetime.now(datetime.timezone.utc).strftime("%y%m%d%H"); rnd = random.Random(run)
    arts = {v.get("article") for v in used.values() if v.get("status") == "used"}
    names = [a.pack] if a.pack else list(PACKS); total = sum(PACKS[p]["weight"] for p in names); picked = []
    for p in names:
        rows = []
        for sec in PACKS[p]["sections"]:
            for r in csv.DictReader(open(LIB / f"{sec}.csv", encoding="utf-8")):
                art = r["source_url"].rstrip("/").split("/")[-1]; c = r["caption"]
                if not r["image_path"] or r["id"] in used or art in arts or r["mentions_marks"] == "True" or not 25 <= len(c) <= 260: continue
                normal = bool(NORMAL.search(c))
                if SKIP.search(c) or (not normal and re.search(r"\bnormal\b|unremarkable", c, re.I)): continue
                rows.append(dict(id=r["id"], pack=p, normal=normal, caption=c, credit=r["credit"], source_url=r["source_url"], article=art, path=r["image_path"]))
        rnd.shuffle(rows); want = max(4, round(a.n * PACKS[p]["weight"] / total)); got = []; seen = set()
        for r in [x for x in rows if x["normal"]][:max(1, want // 15)] + [x for x in rows if not x["normal"]]:
            if len(got) == want: break
            if r["article"] not in seen: seen.add(r["article"]); got.append(r)
        picked += got; arts |= seen; print(f"{p}: {len(got)} picked, {len(rows)} available")
    def get(r):
        f = out / "images" / (r["id"] + ".jpg"); local = LIB / r["path"]
        for _ in range(4):
            try:
                f.write_bytes(local.read_bytes() if local.exists() else urllib.request.urlopen(RAW + r["path"], timeout=60).read()); Image.open(f).load(); return True
            except Exception: pass
        return False
    with ThreadPoolExecutor(8) as ex: ok = list(ex.map(get, picked))
    picked = [r for r, o in zip(picked, ok) if o]; font = ImageFont.load_default(20); by = collections.defaultdict(list)
    for r in picked: r["file"] = r["id"] + ".jpg"; by[r["pack"]].append(r)
    for p, L in by.items():
        for k in range(0, len(L), 6):
            S = Image.new("RGB", (1560, 1120), "white"); D = ImageDraw.Draw(S)
            for j, r in enumerate(L[k:k + 6]):
                im = Image.open(out / "images" / r["file"]).convert("RGB"); im.thumbnail((510, 520)); x, y = j % 3 * 520, j // 3 * 560
                S.paste(im, (x, y + 28)); D.text((x + 4, y + 2), r["id"], fill="red", font=font)
            S.save(out / "sheets" / f"{p}-{k // 6:02d}.jpg", quality=85)
    (out / "candidates.json").write_text(json.dumps(dict(run=run, images=picked), ensure_ascii=False, indent=1), "utf-8")
    print(f"run {run}: {len(picked)} images, {len(list((out / 'sheets').glob('*.jpg')))} sheets")
main()
