#!/usr/bin/env python3
"""Remove bad questions: python3 scripts/retire.py medmcqa mcqa-radiology-01629 [more ids]"""
import json, pathlib, subprocess, sys

if len(sys.argv) < 3: sys.exit(__doc__)
root = pathlib.Path(__file__).resolve().parent.parent
folder, ids = root / "datasets" / sys.argv[1], set(sys.argv[2:])
info = json.loads((folder / "dataset.json").read_text("utf-8")); found = set()
for p in info["packs"]:
    path = folder / "packs" / f"{p['id']}.json"; qs = json.loads(path.read_text("utf-8"))
    hit = {q["id"] for q in qs} & ids
    if not hit: continue
    found |= hit; p["version"] += 1
    keep = [q for q in qs if q["id"] not in hit]
    path.write_text("[\n" + ",\n".join(json.dumps(q, ensure_ascii=False, separators=(",", ":")) for q in keep) + "\n]\n", "utf-8")
r = folder / "retired.json"
r.write_text(json.dumps(sorted(set(json.loads(r.read_text("utf-8"))) | found), indent=1) + "\n", "utf-8")
(folder / "dataset.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", "utf-8")
print("Removed:", ", ".join(sorted(found)) or "none", "| Not found:", ", ".join(sorted(ids - found)) or "none")
sys.exit(subprocess.call([sys.executable, str(root / "scripts" / "build.py")]))
