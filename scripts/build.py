#!/usr/bin/env python3
"""Check every dataset and rebuild catalog.json. Run after any change: python3 scripts/build.py"""
import hashlib, json, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
errors, seen, datasets = [], set(), []
# A sparse clone leaves question images out, so also accept images that git tracks, with sizes from image-sizes.json.
tracked = set(subprocess.run(["git", "-C", str(ROOT), "ls-files", "datasets"], capture_output=True, text=True).stdout.split("\n"))

def check(q, where):
    qid = q.get("id", "")
    if not re.fullmatch(r"[a-z0-9-]+", str(qid)): errors.append(f"{where}: bad id {qid!r}")
    if qid in seen: errors.append(f"{where}: duplicate id {qid}")
    seen.add(qid)
    for key in ("subject", "question", "explanation"):
        if not str(q.get(key, "")).strip(): errors.append(f"{where}/{qid}: empty {key}")
    opts = q.get("options", [])
    if not 2 <= len(opts) <= 10 or any(not str(o).strip() for o in opts) or len({str(o).lower() for o in opts}) != len(opts):
        errors.append(f"{where}/{qid}: options must be 2-10, unique and non-empty")
    ci = q.get("correctIndex")
    if type(ci) is not int or not 0 <= ci < len(opts): errors.append(f"{where}/{qid}: bad correctIndex")
    if q.get("imageName") and not q.get("imageCredit"): errors.append(f"{where}/{qid}: image without imageCredit")

for info in sorted((ROOT / "datasets").glob("*/dataset.json")):
    d, folder = json.loads(info.read_text("utf-8")), info.parent
    sizes = json.loads((folder / "image-sizes.json").read_text("utf-8")) if (folder / "image-sizes.json").exists() else {}
    if d["id"] != folder.name: errors.append(f"{folder.name}: dataset id must match its folder name")
    retired, packs = set(json.loads((folder / "retired.json").read_text("utf-8"))), []
    listed = {p["id"] for p in d["packs"]}
    for f in (folder / "packs").glob("*.json"):
        if f.stem not in listed: errors.append(f"{folder.name}: {f.name} is not listed in dataset.json")
    for p in d["packs"]:
        path = folder / "packs" / f"{p['id']}.json"
        if not path.exists(): errors.append(f"{folder.name}: missing {path.name}"); continue
        raw = path.read_bytes(); questions = json.loads(raw)
        for q in questions:
            check(q, f"{d['id']}/{p['id']}")
            if q.get("id") in retired: errors.append(f"{q['id']} is retired but still in {path.name}")
            if q.get("imageName") and not (folder / "images" / f"{q['imageName']}.jpg").exists() and f"datasets/{folder.name}/images/{q['imageName']}.jpg" not in tracked:
                errors.append(f"{q['id']}: missing image")
        images = [folder / "images" / f"{q['imageName']}.jpg" for q in questions if q.get("imageName")]
        packs.append({**p, "path": path.relative_to(ROOT).as_posix(), "questionCount": len(questions),
                      "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "imageCount": len(images),
                      "imageBytes": sum(i.stat().st_size if i.exists() else sizes.get(i.stem, 0) for i in images),
                      "imagesPath": f"datasets/{d['id']}/images/" if images else None})
    datasets.append({**{k: v for k, v in d.items() if k != "packs"},
                     "questionCount": sum(p["questionCount"] for p in packs), "packs": packs})

if errors:
    print(f"{len(errors)} problem(s):", *errors[:50], sep="\n  "); sys.exit(1)
(ROOT / "catalog.json").write_text(json.dumps({"schemaVersion": 1, "datasets": datasets}, ensure_ascii=False, indent=2) + "\n", "utf-8")
print(f"OK: {len(datasets)} dataset(s), {sum(len(d['packs']) for d in datasets)} packs, {len(seen):,} questions. catalog.json updated.")
