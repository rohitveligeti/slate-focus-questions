#!/usr/bin/env python3
"""Level 1 questions ("What is the most likely diagnosis?"). Run in a disposable clone: pick and publish
reset it to origin/main. W is a work folder outside the clone. See LEVEL1.md.
  level1.py pick W [--n 260]    claim unused images, write captions.txt and sheets/
  level1.py build W             read questions.jsonl and unusable.txt, make blind-test folders test0, test1...
  level1.py grade W             read each testN/answers.json, write passed.json
  level1.py publish W           add up to 100 passed questions, record every image, push
  level1.py progress            how much of the library is done
  level1.py refresh             rewrite progress.json, PROGRESS.md and the README line"""
import argparse, collections, csv, datetime, io, json, os, pathlib, random, re, shutil, subprocess, sys, time, urllib.request, uuid
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent; LIB = ROOT / "image-library/rocov2"; DS = ROOT / "datasets/radiology"; LED = ROOT / "automation/ledger"
RAW = "https://raw.githubusercontent.com/rohitveligeti/slate-focus-questions/main/image-library/rocov2/"
AREAS = {"chest": "Chest", "abdomen": "Abdomen", "kidney-urinary": "Kidney and Urinary", "brain-head": "Brain and Head", "spine": "Spine", "bones-joints": "Bones and Joints",
         "pelvis-pregnancy": "Pelvis and Pregnancy", "face-neck": "Face and Neck", "pediatrics": "Pediatrics", "heart-vessels": "Heart and Vessels"}
REASONS = {"no-diagnosis": "caption names no clear diagnosis", "not-visible": "the finding cannot be seen", "gives-away": "text on the image gives the answer", "patient-details": "a name or patient number shows",
           "not-a-scan": "not a human scan", "multi-panel": "several panels", "ambiguous": "another diagnosis fits as well", "treated": "taken after treatment", "poor-quality": "poor image", "failed-test": "failed the blind test"}
DX = re.compile(r"\w+(?:oma|omas|itis|osis|iasis|ectasis|cele|thorax|plegia|megaly)\b|fracture|dislocat|h(?:a)?emorrhage|h(?:a)?ematoma|infarct|abscess|cyst|tumou?r|cancer|embol|aneurysm|dissection|effusion|edema|obstruction|volvulus|hernia|stone|calcul|tear|rupture|malformation|syndrome|disease|pneumonia|consolidation|perforat|intussuscep|atresia|agenesis|ectopic|polycystic|horseshoe|dysplasia|occlusion|thromb|tubercul|collapse|cardia\b|foreign body", re.I)
SKIP = re.compile(r"post-?op|\bafter\b|follow-?up|resol|status post|treat|stent|suspic|possib|probabl|\bno (?:evidence|sign)|without|rule[ds]? out|dog|canine|\bcat\b|feline|mouse|\brats?\b|equine|bovine|phantom|cadaver|screw|\bnail|prosthe|arthroplast|fixation|segmentation|predicted|schematic|landmark|algorithm|surgery|repair|normal", re.I)

def git(*a, check=True): return subprocess.run(["git", "-C", str(ROOT), "-c", "user.name=Claude", "-c", "user.email=noreply@anthropic.com", *a], check=check, capture_output=True, text=True)
def fresh():
    if os.environ.get("LEVEL1_CLONE") != "disposable": sys.exit("Set LEVEL1_CLONE=disposable. This command discards local changes in the clone.")
    git("fetch", "-q", "--depth", "1", "origin", "main"); git("reset", "-q", "--hard", "FETCH_HEAD")
def push(msg): git("commit", "-qm", msg); return git("push", "-q", "origin", "HEAD:main", check=False).returncode == 0
def retry(step, msg):
    for k in range(12):
        fresh(); r = step()
        if push(msg): return r
        time.sleep(random.uniform(2, 8 + 4 * k))
    sys.exit("Could not push after 12 tries.")
def now(): return datetime.datetime.now(datetime.timezone.utc)
def rows():
    for f in sorted(LIB.glob("*/*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            if r["image_path"]: r["section"] = f"{f.parent.name}/{f.stem}"; yield r
def ledger():
    """image id -> record, from every run. Claims by runs that never finished lapse after 45 minutes."""
    out = json.loads((ROOT / "automation/used.json").read_text("utf-8"))
    for f in LED.glob("*.json"):
        d = json.loads(f.read_text("utf-8"))
        if d["state"] == "working" and (now() - datetime.datetime.fromisoformat(d["started"])).total_seconds() > 2700: continue
        out.update(d["images"])
    return out
def dump(p, x): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(x, ensure_ascii=False, indent=0) + "\n", "utf-8")

def pick(W, n):
    from PIL import Image, ImageDraw, ImageFont
    run = now().strftime("%y%m%d%H%M") + uuid.uuid4().hex[:3]; got = []
    def step():
        if sum(1 for f in LED.glob("*.json") for d in [json.loads(f.read_text("utf-8"))] if d["state"] == "working" and (now() - datetime.datetime.fromisoformat(d["started"])).total_seconds() < 2700) >= 14: sys.exit("TOO MANY OPEN CLAIMS. Finish a claimed round before picking again, or stop.")
        got.clear(); led = ledger(); rnd = random.Random(run); tiers = [[], [], []]; arts = set()
        for r in rows():
            if r["id"] in led: continue
            c = r["caption"]; t = 0 if DX.search(c) and not SKIP.search(c) and 20 <= len(c) <= 220 else 1 if DX.search(c) else 2; tiers[t].append(r)
        for T in tiers:
            rnd.shuffle(T)
            for r in T:
                if len(got) == n: break
                if r["source_url"] in arts: continue
                arts.add(r["source_url"]); got.append(r)
        dump(LED / f"{run}.json", {"run": run, "state": "working", "started": now().isoformat(timespec="seconds"), "images": {r["id"]: {"status": "claimed"} for r in got}}); git("add", "--sparse", "automation/ledger")
    retry(step, f"Claim {n} images for run {run}")
    if not got: sys.exit("LIBRARY FINISHED: no unused images are left.")
    (W / "images").mkdir(parents=True); (W / "sheets").mkdir()
    def get(r):
        for _ in range(4):
            try: p = W / "images" / f"{r['id']}.jpg"; p.write_bytes(urllib.request.urlopen(RAW + r["image_path"], timeout=60).read()); Image.open(p).load(); return r
            except Exception: time.sleep(1)
    with ThreadPoolExecutor(8) as ex: C = [r for r in ex.map(get, got) if r]
    dump(W / "run.json", {"run": run, "images": C}); F = ImageFont.load_default(18)
    for s in range(0, len(C), 20):
        S = Image.new("RGB", (1500, 1240), "white"); d = ImageDraw.Draw(S)
        for j, r in enumerate(C[s:s + 20]):
            im = Image.open(W / "images" / f"{r['id']}.jpg").convert("RGB"); im.thumbnail((296, 284)); x, y = j % 5 * 300, j // 5 * 310; S.paste(im, (x, y + 22)); d.text((x + 3, y + 1), str(s + j), fill="red", font=F)
        S.save(W / "sheets" / f"{s:03d}.jpg", quality=84)
    (W / "captions.txt").write_text("\n".join(f"{i} [{r['section']}] {r['caption'][:300]}" for i, r in enumerate(C)) + "\n", "utf-8"); print(f"run {run}: {len(C)} images claimed, {len(list((W / 'sheets').iterdir()))} sheets")

def build(W):
    from PIL import Image
    P = json.loads((ROOT / "automation/level1_pools.json").read_text("utf-8")); R = json.loads((W / "run.json").read_text("utf-8")); C = R["images"]; rnd = random.Random(R["run"]); E = []; Q = []; seen = set(); bad = {}
    for l in (W / "unusable.txt").read_text("utf-8").splitlines():
        if l.strip():
            i, why = [x.strip() for x in l.split("|")[:2]]
            if why not in REASONS or why == "failed-test": E.append(f"unusable.txt {i}: reason must be one of {', '.join(REASONS)}")
            bad[int(i)] = why
    for l in (W / "questions.jsonl").read_text("utf-8").splitlines():
        if not l.strip(): continue
        q = json.loads(l); i = q["i"]; o = [x for x in P["pools"].get(q.get("pool"), []) if x not in q.get("leave_out", []) and x != q["answer"]]; add = [x for x in q.get("add", []) if x != q["answer"]]
        if q.get("pool") and q["pool"] not in P["pools"]: E.append(f"{i}: unknown pool")
        for x in q.get("leave_out", []):
            if x not in P["pools"].get(q.get("pool"), []): E.append(f"{i}: leave_out '{x}' is not in the pool")
        if i in seen or i in bad: E.append(f"{i}: listed twice or also unusable")
        seen.add(i)
        if not 0 <= i < len(C): E.append(f"{i}: no such image"); continue
        if q["area"] not in AREAS: E.append(f"{i}: area must be one of {', '.join(AREAS)}")
        if len(q["clue"]) < 25: E.append(f"{i}: clue too short")
        add = add[:6]; k = max(rnd.choice([5, 6]) - len(add), 0); w = list(add) + rnd.sample([x for x in o if x not in add], min(k, len([x for x in o if x not in add])))
        if len(w) < 5: E.append(f"{i}: only {len(w)} wrong options, needs 5 or 6"); continue
        w.append(q["answer"]); rnd.shuffle(w); Q.append(dict(q, options=w, correctIndex=w.index(q["answer"]), question=f"What is the most likely diagnosis on this {q.get('view') or P['views'].get(q.get('pool'), 'scan')}?"))
        if len(set(x.lower() for x in w)) != len(w): E.append(f"{i}: repeated option")
        if max(map(len, w)) > 60: E.append(f"{i}: an option is over 60 characters")
    left = [i for i in range(len(C)) if i not in seen and i not in bad]
    if left: print(f"note: {len(left)} images are in neither file and go back to the pool: {left[:30]}")
    if E: print("\n".join(E)); sys.exit(f"{len(E)} errors")
    dump(W / "built.json", {"questions": Q, "bad": bad}); T = list(Q); rnd.shuffle(T); n = -(-len(T) // 40); M = {}
    for g in range(n):
        d = W / f"test{g}"; shutil.rmtree(d, ignore_errors=True); d.mkdir(); B = []
        for j, q in enumerate(T[g::n]):
            k = f"q{g}{j:02d}"; M[k] = q["i"]; im = Image.open(W / "images" / f"{C[q['i']]['id']}.jpg").convert("RGB"); im.thumbnail((900, 900)); im.save(d / f"{k}.jpg", quality=90); B.append(dict(id=k, question=q["question"], options=q["options"]))
        dump(d / "blind.json", B)
    dump(W / "map.json", M); print(f"{len(Q)} questions, {len(bad)} unusable, {n} test folders. Read each answer against its caption once more:")
    for q in Q: print(f"{q['i']} {q['answer']} <= {C[q['i']]['caption'][:130]}")

def grade(W):
    B = json.loads((W / "built.json").read_text("utf-8")); Q = {q["i"]: q for q in B["questions"]}; M = json.loads((W / "map.json").read_text("utf-8")); P = []; F = {}; done = set()
    for f in sorted(W.glob("test*/answers.json")):
        for a in json.loads(f.read_text("utf-8")):
            q = Q[M[a["id"]]]; y = []; done.add(q["i"]); conf = a.get("confidence") or 0
            if a.get("answer") != q["correctIndex"]: y.append("tester chose " + (q["options"][a["answer"]] if a.get("answer") in range(len(q["options"])) else "nothing"))
            y += [f"also defensible: {q['options'][x]}" for x in a.get("also_defensible") or [] if x != q["correctIndex"]]
            if not a.get("finding_visible"): y.append("finding not visible")
            if conf < 75: y.append(f"confidence {conf}")
            if a.get("problem"): y.append(a["problem"][:200])
            if y: F[q["i"]] = {"why": "patient-details" if a.get("patient_details") else "failed-test", "note": "; ".join(y)}; print("OUT", q["i"], q["answer"], "|", "; ".join(y))
            elif a.get("patient_details"): F[q["i"]] = {"why": "patient-details", "note": "seen by tester"}
            else: P.append(dict(q, confidence=conf))
    dump(W / "passed.json", {"passed": P, "failed": F}); print(f"{len(P)} passed, {len(F)} failed, {len(Q) - len(done)} untested")

# Which library folders feed each deck. Pediatrics has no folder of its own: its images are spread over the others.
DECKS = {"chest": ["chest"], "abdomen": ["abdomen"], "kidney-urinary": ["kidney-and-urinary"], "brain-head": ["brain-and-head"], "spine": ["spine"], "bones-joints": ["bones-and-joints"],
         "pelvis-pregnancy": ["pregnancy-and-pelvis-female"], "face-neck": ["neck-and-face", "dental"], "heart-vessels": ["heart", "blood-vessels"], "pediatrics": []}
SCANS = {"x-ray": "X-ray", "ct": "CT", "mri": "MRI", "ultrasound": "Ultrasound", "angiography": "Angiography", "pet": "PET"}
def progress():
    """Percent done = images a run has judged (used or unusable) out of all images. Claimed images do not count yet."""
    led = ledger(); body = collections.defaultdict(collections.Counter); scan = collections.defaultdict(collections.Counter); every = collections.Counter()
    for f in sorted(LIB.glob("*/*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            st = {"rejected": "unusable", "used": "used", "unusable": "unusable", "claimed": "claimed"}.get(led.get(r["id"], {}).get("status"), "left")
            if not r["image_path"] and st not in ("used", "unusable"): continue
            for c in (body[f.stem], scan[f.parent.name], every): c[st] += 1; c["images"] += 1
    def line(c): d = c["used"] + c["unusable"]; return {"percentDone": round(100 * d / c["images"], 1) if c["images"] else None, "images": c["images"], "reviewed": d, "used": c["used"], "unusable": c["unusable"], "left": c["images"] - d}
    def questions(pid): f = DS / "packs" / f"{pid}.json"; return len(json.loads(f.read_text("utf-8"))) if f.exists() else 0
    decks = [{"packId": f"level-1-{a}", "name": AREAS[a], **line(sum((body[x] for x in b), collections.Counter())), "questions": questions(f"level-1-{a}")} for a, b in DECKS.items()]
    return {"dataset": "radiology", "updated": now().strftime("%Y-%m-%dT%H:%M:%SZ"), **line(every), "questions": sum(questions(f.stem) for f in (DS / "packs").glob("*.json")), "decks": decks,
            "unsorted": {"name": "Body area not sorted yet", **line(body["unclear-from-caption"])}, "scanTypes": [{"name": SCANS.get(k, k.capitalize()), **line(v)} for k, v in sorted(scan.items(), key=lambda t: -t[1]["images"])]}
def write_progress():
    p = progress(); dump(ROOT / "automation/progress.json", p); bar = lambda x: "`" + "█" * round(x / 5) + "░" * (20 - round(x / 5)) + "`"
    head = f"**{p['percentDone']}% done** {bar(p['percentDone'])} {p['reviewed']:,} of {p['images']:,} images reviewed, {p['questions']:,} questions made."
    def table(L, q): return "\n".join(["| | Done | | Reviewed | Used | Unusable | Left |" + (" Questions |" if q else ""), "|---|---:|---|---:|---:|---:|---:|" + ("---:|" if q else "")] + [f"| {x['name']} | {x['percentDone']}% | {bar(x['percentDone'])} | {x['reviewed']:,} of {x['images']:,} | {x['used']:,} | {x['unusable']:,} | {x['left']:,} |" + (f" {x.get('questions', '')} |" if q else "") for x in L if x["percentDone"] is not None])
    ped = next(d for d in p["decks"] if d["percentDone"] is None)
    (ROOT / "PROGRESS.md").write_text(f"# Radiology progress\n\n{head}\n\nUpdated {p['updated'].replace('T', ' ')[:16]} UTC. This page is rebuilt each time questions are added. An image counts as done once it has a question or is marked unusable ([list](image-library/rocov2/unusable.csv)).\n\n## By deck\n\n{table(p['decks'] + [p['unsorted']], True)}\n\nThe {ped['name']} deck has {ped['questions']} questions. Its images come from the other rows, so it has no percent of its own. Images in the unsorted row join a deck when a question is written. A question can land in a different deck than its image's row.\n\n## By scan type\n\n{table(p['scanTypes'], False)}\n", "utf-8")
    f = ROOT / "README.md"; t = f.read_text("utf-8"); m = "<!-- progress -->"; assert t.count(m) == 2; x, _, z = t.split(m); f.write_text(f"{x}{m}\n**Radiology images:** {head} [Details](PROGRESS.md)\n{m}{z}", "utf-8")

def publish(W, limit=100):
    R = json.loads((W / "run.json").read_text("utf-8")); C = R["images"]; bad = json.loads((W / "built.json").read_text("utf-8"))["bad"]; G = json.loads((W / "passed.json").read_text("utf-8")); run = R["run"]
    seen = collections.Counter(); order = []
    for q in sorted(G["passed"], key=lambda q: -q["confidence"]): order.append((seen[q["answer"]], q)); seen[q["answer"]] += 1
    take = [q for _, q in sorted(order, key=lambda t: t[0])][:limit]; out = {}
    def step():
        img = {}; info = json.loads((DS / "dataset.json").read_text("utf-8")); sizes = json.loads((DS / "image-sizes.json").read_text("utf-8")); by = collections.defaultdict(list); out.clear()
        (DS / "images").mkdir(exist_ok=True); taken = {k for k, v in ledger().items() if v["status"] == "used" and f"-{run}-" not in v.get("question", "")}
        for k, q in enumerate(take, 1):
            c = C[q["i"]]
            if c["id"] in taken: continue
            name = f"rad1-{run}-{k:03d}"; src = W / "images" / f"{c['id']}.jpg"; shutil.copy(src, DS / "images" / f"{name}.jpg"); sizes[name] = src.stat().st_size
            by[q["area"]].append((dict(id=name, subject="Radiology – " + AREAS[q["area"]], question=q["question"], options=q["options"], correctIndex=q["correctIndex"], explanation=f"{q['answer']}. {q['clue']}", imageName=name, imageCredit="Image: " + c["credit"] + ".", imageSourceURL=c["source_url"]), c))
            img[c["id"]] = {"status": "used", "question": name}
        for a, L in by.items():
            pid = f"level-1-{a}"; f = DS / "packs" / f"{pid}.json"; old = json.loads(f.read_text("utf-8")) if f.exists() else []; qs = old + [x for x, _ in L]; out[a] = len(L)
            f.write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in qs) + "\n]\n", "utf-8"); p = next((p for p in info["packs"] if p["id"] == pid), None)
            if p: p["version"] += 1
            else: info["packs"].append({"id": pid, "name": f"Level 1: {AREAS[a]}", "version": 1, "recommended": True, "level": 1})
            s = DS / "sources" / f"{pid}.md"; t = s.read_text("utf-8") if s.exists() else f"# Sources: Level 1, {AREAS[a]}\n\nEach answer comes from the published caption of the figure.\n"
            s.write_text(t + "".join(f"\n## {x['id']}\n- Image {c['id']}: {c['credit']} <{c['source_url']}>. Published caption: \"{c['caption'][:260]}\"\n" for x, c in L), "utf-8")
        for i, why in bad.items(): img[C[int(i)]["id"]] = {"status": "unusable", "reason": why}
        for i, v in G["failed"].items(): img[C[int(i)]["id"]] = {"status": "unusable", "reason": v["why"], "note": v["note"]}
        gone = {k for k, v in img.items() if v.get("reason") == "patient-details"}
        for f in LIB.glob("*/*.csv") if gone else []:
            t = open(f, encoding="utf-8", newline="").read()
            if not any(g in t for g in gone): continue
            rd = csv.DictReader(io.StringIO(t)); L = list(rd); o = io.StringIO(); w = csv.DictWriter(o, rd.fieldnames, lineterminator="\r\n" if "\r\n" in t else "\n"); w.writeheader()
            for r in L:
                if r["id"] in gone and r["image_path"]: git("rm", "-q", "--cached", "--sparse", "--ignore-unmatch", f"image-library/rocov2/{r['image_path']}"); r["image_path"] = ""
                w.writerow(r)
            open(f, "w", encoding="utf-8", newline="").write(o.getvalue())
        dump(LED / f"{run}.json", {"run": run, "state": "done", "finished": now().isoformat(timespec="seconds"), "images": img})
        (DS / "dataset.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", "utf-8"); (DS / "image-sizes.json").write_text("{\n" + ",\n".join(f"{json.dumps(k)}: {v}" for k, v in sorted(sizes.items())) + "\n}\n")
        with open(LIB / "unusable.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n"); w.writerow(["id", "reason", "meaning", "note"])
            for k, v in sorted(ledger().items()):
                if v["status"] in ("unusable", "rejected"): z = v.get("reason", "set aside earlier"); w.writerow([k, z, REASONS.get(z, ""), v.get("note", "")])
        write_progress(); names = [f"datasets/radiology/images/{v['question']}.jpg" for v in img.values() if v["status"] == "used"]
        git("add", "--sparse", *names); git("add", "datasets/radiology/packs", "datasets/radiology/sources", "datasets/radiology/dataset.json", "datasets/radiology/image-sizes.json", "automation/ledger", "automation/progress.json", "PROGRESS.md", "README.md", "image-library/rocov2/unusable.csv", *([str(p.relative_to(ROOT)) for p in LIB.glob("*/*.csv")] if gone else []))
        lost = git("diff", "--cached", "--name-only", "--diff-filter=D").stdout.split()
        if len(lost) > len(gone) or any(not x.startswith("image-library/rocov2/images/") for x in lost): sys.exit(f"Refusing to push: {len(lost)} unexpected deletions, such as {lost[:3]}")
        r = subprocess.run([sys.executable, str(ROOT / "scripts/build.py")], capture_output=True, text=True)
        if r.returncode: sys.exit(r.stdout + r.stderr)
        git("add", "catalog.json")
    retry(step, f"Add {len(take)} level 1 questions (run {run})"); p = json.loads((ROOT / "automation/progress.json").read_text("utf-8")); print("PUBLISHED", sum(out.values()), dict(out)); print(f"{p['percentDone']}% done, {p['left']:,} images left")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("cmd", choices=["pick", "build", "grade", "publish", "progress", "refresh"]); ap.add_argument("work", nargs="?"); ap.add_argument("--n", type=int, default=260); a = ap.parse_args()
    if a.cmd == "progress": print(json.dumps(progress(), indent=1))
    elif a.cmd == "refresh": write_progress()
    else: W = pathlib.Path(a.work).resolve(); pick(W, a.n) if a.cmd == "pick" else {"build": build, "grade": grade, "publish": publish}[a.cmd](W)
