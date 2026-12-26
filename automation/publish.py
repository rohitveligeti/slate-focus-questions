#!/usr/bin/env python3
"""Add blind-tested questions to datasets/radiology and rebuild catalog.json.
  python3 automation/publish.py --qpipe PATH/qpipe.py --work-dir WORK WORK/chest-xray-1.json [more.json]
Only items with status "passed" that have not changed since grading are added. Marks images used, and
images listed in WORK/rejected.txt (one id per line) as rejected, so neither is picked again."""
import argparse, importlib.util, json, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent; DS = ROOT / "datasets" / "radiology"
ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("--qpipe", required=True); ap.add_argument("--work-dir", required=True); ap.add_argument("works", nargs="+"); a = ap.parse_args()
spec = importlib.util.spec_from_file_location("qpipe", a.qpipe); qp = importlib.util.module_from_spec(spec); spec.loader.exec_module(qp)
W = pathlib.Path(a.work_dir); cand = {c["id"]: c for c in json.loads((W / "candidates.json").read_text("utf-8"))["images"]}
packs = json.loads((ROOT / "automation" / "packs.json").read_text("utf-8")); used = json.loads((ROOT / "automation" / "used.json").read_text("utf-8")); info = json.loads((DS / "dataset.json").read_text("utf-8"))
dump = lambda qs: "[\n" + ",\n".join(json.dumps(q, ensure_ascii=False, separators=(",", ":")) for q in qs) + "\n]\n"
have = {q["id"] for f in (DS / "packs").glob("*.json") for q in json.loads(f.read_text("utf-8"))}; added = {}; todo = []
for w in a.works:
    d = json.loads(pathlib.Path(w).read_text("utf-8")); pack = d["pack"]
    if pack not in packs: sys.exit(f"{w}: unknown pack {pack}")
    d["subject"] = "Radiology – " + packs[pack]["name"]; ok = {q["id"]: q for q in d["items"] if q.get("status") == "passed"}
    if not ok: print(f"{w}: nothing passed"); continue
    for q in ok.values():
        if not (q.get("image") or {}).get("file"): sys.exit(f"{q['id']}: no image")
        img = q["image"]["file"][:-4]
        if img not in cand or cand[img]["pack"] != pack: sys.exit(f"{q['id']}: {img} is not one of this run's {pack} images")
        if img in used or any(img == t[2] for t in todo): sys.exit(f"{q['id']}: image {img} was already used")
        if q["id"] in have: sys.exit(f"{q['id']}: id already exists")
    with tempfile.TemporaryDirectory() as t: rows = qp.export(d, t + "/x.zip", str(W / "images"))
    for r in rows:
        img = ok[r["id"]]["image"]["file"][:-4]; c = cand[img]
        r["imageCredit"] = "Image: " + c["credit"] + "."; r["imageSourceURL"] = c["source_url"]; have.add(r["id"]); todo.append((pack, r, img, ok[r["id"]]))
for pack in {t[0] for t in todo}:
    f = DS / "packs" / f"{pack}.json"; old = json.loads(f.read_text("utf-8")) if f.exists() else []; new = [t for t in todo if t[0] == pack]
    f.write_text(dump(old + [t[1] for t in new]), "utf-8"); p = next((x for x in info["packs"] if x["id"] == pack), None)
    if p: p["version"] += 1
    else: info["packs"].append({"id": pack, "name": packs[pack]["name"], "version": 1, "recommended": True, "level": 2})
    s = DS / "sources" / f"{pack}.md"; s.parent.mkdir(exist_ok=True); text = s.read_text("utf-8") if s.exists() else f"# Sources: {packs[pack]['name']}\n"
    for _, r, img, q in new:
        (DS / "images").mkdir(exist_ok=True); shutil.copy(W / "images" / f"{img}.jpg", DS / "images" / f"{r['id']}.jpg"); c = cand[img]
        used[img] = {"status": "used", "article": c["article"], "question": r["id"]}
        text += f"\n## {r['id']}\n" + "".join(f"- {x['fact']} <{x['url']}>\n" for x in q["sources"]) + f"- Image {img}: {c['credit']} <{c['source_url']}>. Published caption: \"{c['caption'][:260]}\"\n"
    s.write_text(text, "utf-8"); added[pack] = len(new)
rej = W / "rejected.txt"
for i in (rej.read_text("utf-8").split() if rej.exists() else []):
    if i in cand and i not in used: used[i] = {"status": "rejected", "article": cand[i]["article"]}
(ROOT / "automation" / "used.json").write_text("{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(used.items())) + "\n}\n", "utf-8")
(DS / "dataset.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", "utf-8")
(DS / "image-sizes.json").write_text(json.dumps({**json.loads((DS / "image-sizes.json").read_text("utf-8")), **{p.stem: p.stat().st_size for p in (DS / "images").glob("*.jpg")}}, indent=0, sort_keys=True) + "\n", "utf-8")
print("added", sum(added.values()), added); sys.exit(subprocess.call([sys.executable, str(ROOT / "scripts" / "build.py")]))
