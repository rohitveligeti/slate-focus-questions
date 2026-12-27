#!/usr/bin/env python3
"""USMLE Step 1 questions written from the published Level 1 questions. See STEP1.md. W is a work folder outside the clone.
  step1.py pick W [--n 14] [--area chest] [--match REGEX]   claim source questions, write source.json, source.txt, images/
  step1.py round DIR --plan chest=4,spine=2 [--n 15]   the same for many writers at once, in DIR/chest-01 and so on
  step1.py facts WORDS...           search the shared bank of checked facts (shows how often each was used)
  step1.py build W                  check questions.json and unusable.txt, save new facts to the shared bank
  step1.py screen OUT W [W...]      before the real test: folders for text-only screeners (OUT/screenN)
  step1.py feedback OUT             write W/guessed.txt: what the screener guessed and why, so the writer can fix it
  step1.py blind OUT W [W...]       make blind-test (OUT/testN), text-only (OUT/textN) and fact-review (OUT/reviewN) folders
  step1.py grade OUT                apply the bar, write graded.json in each W, print the pass rate
  step1.py publish W [W...]         add the passed questions, record every source question, push
  step1.py progress                 totals
  step1.py verify                   final check of ids, images and catalog.json
Environment: STEP1_CLONE=disposable (pick and publish reset the clone to origin/main), or STEP1_CLONE=local (a pilot:
nothing is fetched, reset or pushed, and publish refuses to run). STEP1_SHARED is a folder all writers on this machine share."""
import argparse, collections, contextlib, datetime, fcntl, hashlib, json, os, pathlib, random, re, shutil, subprocess, sys, time, urllib.parse, urllib.request, uuid, zipfile
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent; DS = ROOT / "datasets/radiology"; LED = ROOT / "automation/step1-ledger"; BANK = ROOT / "automation/step1_facts.jsonl"
SHARED = pathlib.Path(os.environ.get("STEP1_SHARED") or ROOT.parent / "step1-shared")
RAW = "https://raw.githubusercontent.com/rohitveligeti/slate-focus-questions/main/datasets/radiology/images/"
AREAS = {"chest": "Chest", "abdomen": "Abdomen", "kidney-urinary": "Kidney and Urinary", "brain-head": "Brain and Head", "spine": "Spine", "bones-joints": "Bones and Joints",
         "pelvis-pregnancy": "Pelvis and Pregnancy", "face-neck": "Face and Neck", "pediatrics": "Pediatrics", "heart-vessels": "Heart and Vessels"}
SUBJECT = {**{v: k for k, v in AREAS.items()}, "Pelvis": "pelvis-pregnancy", "Face": "face-neck"}
REASONS = {"vague-answer": "the answer is only a vague finding", "no-step1-angle": "no good Step 1 angle", "repeat-limit": "its good facts are already used 3 times", "caption-mismatch": "caption, answer and image do not agree",
           "not-visible": "the finding cannot be seen", "gives-away": "text on the image gives the answer", "patient-details": "a name or patient number shows"}
ANGLES = ["mechanism", "pathology", "histology", "anatomy", "embryology", "physiology", "microbiology", "biochemistry", "genetics", "immunology", "pharmacology", "association", "risk-factor"]
HOSTS = re.compile(r"(^|\.)(nih\.gov|medlineplus\.gov|statpearls\.com|cdc\.gov|fda\.gov|cancer\.gov|who\.int|heart\.org|ahajournals\.org|escardio\.org|acc\.org|idsociety\.org|thoracic\.org|atsjournals\.org|acog\.org|aap\.org|aappublications\.org|publications\.aap\.org|gastro\.org|gi\.org|aasld\.org|kdigo\.org|auanet\.org|uroweb\.org|nice\.org\.uk|cochranelibrary\.com|uspreventiveservicestaskforce\.org|endocrine\.org|rheumatology\.org|doi\.org)$")
VAGUE = re.compile(r"infiltrat|opacit|\bmass(?:es)?\b|enlarged|\blesions?\b|swelling|thickening|collection|density|shadow|calcification|nodules?$|consolidation|abnormal|dilat|\btumou?rs?$", re.I)
MANAGE = re.compile(r"next (?:best )?step|most appropriate (?:next|management|treatment|therapy|intervention)|best (?:initial|next) (?:test|treatment|management)|how should .{0,40}(?:managed|treated)", re.I)
COMMON = set("acute chronic large small right left upper lower both bilateral multiple diffuse severe with from into involving disease syndrome lobe wall within artery vein valve bone lung lungs liver heart brain kidney chest spine head neck body joint spinal cord aorta aortic pulmonary pleural renal hepatic cardiac cerebral femoral abdominal thoracic atrial ventricular bladder pancreas pancreatic splenic spleen uterine ovarian thyroid gland muscle region space duct sinus middle internal external common posterior anterior superior inferior proximal distal vertebral nerve node nodes lymph primary secondary congenital segment tissue pelvic pelvis vessel colon bowel stomach gastric rectal mitral tricuspid coronary carotid portal venous arterial".split())
SIZE = {"stem": 160, "option": 40}  # a question must fit in a phone notification
BAR = {"confidence": 75, "text_only": 60}; LIMIT = 3; LAPSE = 2700

def now(): return datetime.datetime.now(datetime.timezone.utc)
def load(p): return json.loads(pathlib.Path(p).read_text("utf-8"))
def dump(p, x): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(x, ensure_ascii=False, indent=1) + "\n", "utf-8")
def norm(s): return " ".join(re.findall(r"[a-z0-9]+", str(s).lower()))
def words(s): return {w for w in norm(s).split() if len(w) > 3}
def git(*a, check=True): return subprocess.run(["git", "-C", str(ROOT), "-c", "user.name=Claude", "-c", "user.email=noreply@anthropic.com", *a], check=check, capture_output=True, text=True)
MODE = os.environ.get("STEP1_CLONE")
@contextlib.contextmanager
def lock():
    """Writers on one machine share a clone, so only one may change it at a time."""
    with open(ROOT / ".git/step1.lock", "w") as f: fcntl.flock(f, fcntl.LOCK_EX); yield
def fresh():
    if MODE == "local": return
    if MODE != "disposable": sys.exit("Set STEP1_CLONE=disposable (discards local changes in the clone) or STEP1_CLONE=local (pilot).")
    git("fetch", "-q", "--depth", "1", "origin", "main"); git("reset", "-q", "--hard", "FETCH_HEAD")
def retry(step, msg):
    with lock():
        for k in range(12):
            fresh(); r = step()
            if git("diff", "--cached", "--quiet", check=False).returncode == 0: return r
            git("commit", "-qm", msg)
            if MODE == "local" or git("push", "-q", "origin", "HEAD:main", check=False).returncode == 0: return r
            time.sleep(random.uniform(2, 8 + 4 * k))
    sys.exit("Could not push after 12 tries.")

def ledger():
    """source question id -> record, from every run. Claims by runs that never finished lapse after 45 minutes."""
    out = {}
    for f in sorted(LED.glob("*.json"), key=lambda f: load(f)["state"] == "done"):
        d = load(f)
        if d["state"] == "working" and (now() - datetime.datetime.fromisoformat(d["started"])).total_seconds() > LAPSE: continue
        out.update(d["questions"])
    return out
def sources():
    """Every Level 1 question with its published caption."""
    import csv
    cap = {}; full = {}; LIB = ROOT / "image-library/rocov2"
    for f in LIB.glob("*/*.csv"):
        for r in csv.DictReader(open(f, encoding="utf-8")): full[r["id"]] = r["caption"]
    for f in (DS / "sources").glob("level-1-*.md"):
        for b in re.split(r"\n## ", f.read_text("utf-8"))[1:]:
            i, _, t = b.partition("\n"); m = re.search(r'Published caption: "(.*)"\s*$', t, re.S); k = re.search(r"rocov2-\w+-\d+", t); cap[i.strip()] = full.get(k.group(0) if k else "") or (m.group(1) if m else "")  # the sources file cuts long captions
    for f in sorted((DS / "packs").glob("level-1-*.json")):
        for q in load(f):
            a = f.stem[8:]; a = a if a in AREAS else SUBJECT[q["subject"].split(" – ")[1]]
            yield {"source": q["id"], "area": a, "answer": q["options"][q["correctIndex"]], "clue": q["explanation"], "view": q["question"], "caption": cap.get(q["id"], ""), "imageName": q["imageName"], "imageCredit": q["imageCredit"], "imageSourceURL": q["imageSourceURL"]}
def bank():
    out = {}
    for p in (BANK, SHARED / "facts.jsonl"):
        for l in p.read_text("utf-8").splitlines() if p.exists() else []:
            if l.strip(): x = json.loads(l); out.setdefault(x["id"], x)
    return out
def same(a, b):
    """Two facts test the same thing if they share the id, or have the same answer and mostly the same words."""
    if a["id"] == b["id"]: return True
    if norm(a["answer"]) != norm(b["answer"]): return False
    x, y = words(a["dx"] + " " + a["fact"]), words(b["dx"] + " " + b["fact"]); return norm(a["dx"]) == norm(b["dx"]) or len(x & y) >= .5 * min(len(x), len(y))
def uses(fact, B, led, skip=None):
    """How often a fact is used: published questions, plus questions other writers on this machine have built and not yet published."""
    n = sum(1 for v in led.values() if v["status"] == "used" and v["fact"] in B and same(B[v["fact"]], fact)); done = {f.stem for f in LED.glob("*.json") if load(f)["state"] == "done"} if skip else set()
    for f in (SHARED / "pending").glob("*.json") if skip else []:
        if f.stem != skip and f.stem not in done: n += sum(1 for i in load(f) if i in B and same(B[i], fact))
    return n

def pick(jobs, n, match=None):
    """jobs: list of (W, area or None). All folders are claimed in one commit. """
    for W, _ in jobs:
        if W.exists() and any(W.iterdir()): sys.exit(f"{W} is not empty. Use a new folder.")
    runs = [now().strftime("%y%m%d%H%M") + uuid.uuid4().hex[:6] for _ in jobs]; got = []
    def step():
        got.clear(); led = ledger(); rnd = random.Random(runs[0]); T = [collections.defaultdict(list), collections.defaultdict(list)]
        for q in sources():
            if q["source"] in led or not q["caption"] or (match and not re.search(match, q["answer"], re.I)): continue
            T[1 if VAGUE.search(q["answer"]) else 0][norm(q["answer"])].append(q)
        for t in T:
            for g in t.values(): rnd.shuffle(g)
        def scan(q):
            v = q["view"].lower(); return next((m for m, r in (("ultrasound", "ultrasound|echo|sonogr|doppler"), ("angiogram", "angiogra|venogra"), ("mri", "mri|mr "), ("nuclear", r"\bpet|scintigra|bone scan"), ("ct", r"\bct\b"), ("xray", "x-ray|radiograph|swallow|barium|contrast study|urogra")) if re.search(r, v)), "other")
        for (W, area), run in zip(jobs, runs):
            # A folder holds one kind of scan of one area and different diagnoses, so its questions can form matched sets.
            C = []
            for t in T:
                kinds = collections.Counter(scan(q) for g in t.values() for q in g if not area or q["area"] == area)
                while kinds and len(C) < n:
                    kind = C and scan(C[0]) in kinds and scan(C[0]) or rnd.choices(list(kinds), list(kinds.values()))[0]; keys = list(t); rnd.shuffle(keys)
                    for k in keys:
                        if len(C) >= n: break
                        q = next((q for q in t[k] if scan(q) == kind and (not area or q["area"] == area)), None)
                        if q and not any(norm(q["answer"]) == norm(x["answer"]) for x in C): t[k].remove(q); C.append(q)
                    kinds.pop(kind)
            got.append(C)
            if C: dump(LED / f"{run}.json", {"run": run, "state": "working", "started": now().isoformat(timespec="seconds"), "questions": {q["source"]: {"status": "claimed"} for q in C}})
        if not any(got): sys.exit("NO SOURCE QUESTIONS LEFT for this choice.")
        git("add", "automation/step1-ledger")
    retry(step, f"Claim source questions for {len(jobs)} Step 1 batches")
    def get(t):
        for _ in range(4):
            try: t[0].write_bytes(urllib.request.urlopen(RAW + t[1]["imageName"] + ".jpg", timeout=60).read()); return True
            except Exception: time.sleep(1)
    todo = []
    for (W, _), C in zip(jobs, got): (W / "images").mkdir(parents=True); todo += [(W / "images" / f"{i}.jpg", q) for i, q in enumerate(C)]
    with ThreadPoolExecutor(16) as ex: ok = dict(zip([str(t[0]) for t in todo], ex.map(get, todo)))
    for (W, _), C, run in zip(jobs, got, runs):
        dump(W / "source.json", {"run": run, "questions": C})
        (W / "source.txt").write_text("\n".join(f"{i} [{q['area']}] {q['answer']}\n   caption: {q['caption'][:1500]}\n   clue: {q['clue']}\n   {q['view']}" + ("" if ok[str(W / "images" / f"{i}.jpg")] else "\n   IMAGE MISSING, leave out") for i, q in enumerate(C)) + "\n", "utf-8")
        print(f"{W}: run {run}, {len(C)} source questions")

def build(W):
    from PIL import Image
    S = load(W / "source.json"); C = S["questions"]; E = []; N = []; Q = []; bad = {}; seen = set(); B = bank(); led = ledger(); new = {}; mine = []
    for l in (W / "unusable.txt").read_text("utf-8").splitlines() if (W / "unusable.txt").exists() else []:
        if l.strip():
            p = [x.strip() for x in l.split("|")] + [""]; bad[int(p[0])] = {"reason": p[1], "note": p[2]}
            if p[1] not in REASONS: E.append(f"unusable.txt {p[0]}: reason must be one of {', '.join(REASONS)}")
    rnd = random.Random(S["run"])
    for q in load(W / "questions.json"):
        i = q.get("i"); e = lambda m: E.append(f"{i}: {m}"); w = lambda m: N.append(f"{i}: {m}")
        if i in seen or i in bad or i not in range(len(C)): e("listed twice, also unusable, or no such source question"); continue
        seen.add(i); c = C[i]; miss = [k for k in ("dx", "question", "answer", "why", "shows", "distractors") if not q.get(k)]
        if miss: e(f"missing {miss}"); continue
        if q.get("fact_id"):
            F = B.get(q["fact_id"]) or new.get(q["fact_id"])
            if not F: e(f"no fact {q['fact_id']} in the bank"); continue
        else:
            F = dict(q.get("fact") or {}); miss = [k for k in ("dx", "angle", "fact", "answer", "url", "source") if not F.get(k)]
            if miss: e(f"fact is missing {miss}"); continue
            F["id"] = re.sub(r"-+", "-", norm(F["dx"]).replace(" ", "-"))[:40].strip("-") + "-" + hashlib.sha256((norm(F["dx"]) + norm(F["fact"])).encode()).hexdigest()[:6]
            if F["angle"] not in ANGLES: e(f"angle must be one of {ANGLES}")
            for u in [F["url"]] + [x["url"] for x in F.get("more", [])]:
                h = urllib.parse.urlparse(u)
                if h.scheme != "https" or not HOSTS.search(h.hostname or ""): e(f"source not accepted: {u}")
            F = {k: F[k] for k in ("id", "dx", "angle", "fact", "answer", "url", "source", "more") if F.get(k)}; new[F["id"]] = F
        k = uses(F, {**B, **new}, led, S["run"]) + sum(same(F, x) for x in mine); mine.append(F)
        if k >= LIMIT: e(f"this fact with this answer is already used {k} times. Test another fact")
        D = q["distractors"]; o = [q["answer"]] + [d.get("text", "") for d in D]; stem = q["question"]
        if len(D) != 4 or len({norm(x) for x in o}) != 5: e("needs 4 different distractors")
        if any(len(d.get("why", "")) < 25 for d in D): e("each distractor needs a one-sentence why")
        if max(map(len, o)) > SIZE["option"]: e(f"options over {SIZE['option']} characters: {[x for x in o if len(x) > SIZE['option']]}")
        if len(o[0]) > 1.35 * max(map(len, o[1:])) and len(o[0]) > 20: e("the right answer is much the longest option")
        if not 50 <= len(stem) <= SIZE["stem"]: e(f"stem is {len(stem)} characters, needs 50 to {SIZE['stem']}")
        if not stem.rstrip().endswith("?"): e("stem must end with the question")
        if MANAGE.search(stem): e("this is a Step 2 management question")
        if not re.search(r"shown|image|scan|radiograph|x-ray|\bCT\b|\bMRI?\b|ultraso|angiogra|echocardio", stem, re.I): e("stem does not mention the image")
        if re.search(r"\boption [A-E]\b|\((?:A|B|C|D|E)\)", q["why"] + q["shows"] + "".join(d.get("why", "") for d in D)): e("never refer to option letters")
        give = [x for x in (words(q["dx"]) | words(c["answer"])) - COMMON if x in norm(stem).split()]
        if norm(q["dx"]) in norm(stem) or norm(c["answer"]) in norm(stem): e("stem names the diagnosis")
        elif give: w(f"stem uses words from the diagnosis: {give}")
        if any(x in words(o[0]) for x in words(stem) - COMMON if len(x) > 6 and not any(x in words(y) for y in o[1:])): w("a word of the stem appears only in the right answer")
        if norm(q["dx"]).split()[0] not in norm(q["why"] + q["shows"]): w("the explanation does not seem to name the diagnosis")
        rnd.shuffle(o); Q.append(dict(q, area=c["area"], fact_id=F["id"], options=o, correctIndex=o.index(q["answer"]),
            explanation=f"{q['answer'].rstrip('.')}. {q['why'].strip()}\n\nOn the image: {q['shows'].strip()}\n\nWhy not the others:\n" + "\n".join(f"• {d['text']}: {d['why']}" for d in D)))
        Image.open(W / "images" / f"{i}.jpg").load()
    sets = collections.defaultdict(list); last = lambda q: re.split(r"(?<=[.!?])\s+", q["question"].strip())[-1]
    for q in Q: sets[q.get("set") or ""].append(q)
    if len(sets.get("", [])) > 2: E.append(f"{len(sets[''])} questions have no set. At most 2 per folder")
    for k, L in sets.items():
        if not k: continue
        if len(L) < 3: E.append(f"set {k} has {len(L)} questions, needs at least 3")
        if len({frozenset(q["options"]) for q in L}) != 1: E.append(f"set {k}: the five options must be word for word the same")
        if len({q["answer"] for q in L}) != len(L): E.append(f"set {k}: every question needs a different right answer")
        if len({last(q) for q in L}) != 1: E.append(f"set {k}: the question sentence must be word for word the same")
    left = [i for i in range(len(C)) if i not in seen and i not in bad]
    if left: N.append(f"source questions in neither file go back to the pool: {left}")
    if N: print("CHECK\n  " + "\n  ".join(N))
    if E: print("FIX\n  " + "\n  ".join(E)); sys.exit(f"{len(E)} errors")
    with lock():
        have = bank(); SHARED.mkdir(exist_ok=True)
        with open(SHARED / "facts.jsonl", "a", encoding="utf-8") as f:
            for x in new.values():
                if x["id"] not in have: f.write(json.dumps(x, ensure_ascii=False) + "\n")
    dump(SHARED / "pending" / f"{S['run']}.json", [q["fact_id"] for q in Q]); dump(W / "built.json", {"questions": Q, "bad": bad}); print(f"BUILT {len(Q)} questions, {len(bad)} unusable, {len(new)} new facts")

def screen(OUT, Ws, size=90):
    if OUT.exists(): sys.exit(f"{OUT} exists. Use a new folder.")
    L = [(str(W), q) for W in Ws for q in load(W / "built.json")["questions"]]; random.Random(str(OUT)).shuffle(L); n = max(1, round(len(L) / size)); M = {}
    task = [" ".join(l.lstrip("> ") for l in b.splitlines()) for b in re.findall(r"(?:^>.*\n?)+", (ROOT / "automation/STEP1.md").read_text("utf-8"), re.M)][0]
    for g in range(n):
        B = []
        for j, (W, q) in enumerate(L[g::n]): k = f"s{g}-{j:02d}"; M[k] = [W, q["i"]]; B.append({"id": k, "question": q["question"], "options": q["options"]})
        d = OUT / f"screen{g}"; dump(d / "blind.json", B); (d / "TASK.txt").write_text(task.replace("FOLDER", str(d)) + "\n", "utf-8")
    dump(OUT / ".key/map.json", M); print(f"{len(L)} questions, {n} screen folders in {OUT}")
def feedback(OUT):
    M = load(OUT / ".key/map.json"); A = {a["id"]: a for f in OUT.glob("screen*/text_answers.json") for a in load(f)}; by = collections.defaultdict(list); bad = 0
    for k, (W, i) in M.items():
        q = next(q for q in load(pathlib.Path(W) / "built.json")["questions"] if q["i"] == i); a = A.get(k); by[W]
        if a and a["answer"] == q["correctIndex"]: bad += 1; by[W].append(f"{i} | guessed at {a['confidence']}% | {a.get('hint', '')}")
    for W, L in by.items(): (pathlib.Path(W) / "guessed.txt").write_text("\n".join(L) + "\n", "utf-8")
    print(f"{bad} of {len(A)} guessed from the text ({len(M) - len(A)} unanswered)")

UNLOCK = '''#!/usr/bin/env python3
"""python3 unlock.py testN   Freezes the text-only answers, then unpacks the images."""
import json, pathlib, sys, zipfile
d = pathlib.Path(__file__).resolve().parent / sys.argv[1]; z = d / "images.zip"; t = d / "text_answers.json"
ids = {q["id"] for q in json.loads((d / "blind.json").read_text())}
A = json.loads(t.read_text()) if t.exists() else sys.exit("Write text_answers.json first.")
if (d / "text_answers.locked.json").exists(): sys.exit("Already unlocked.")
if {a.get("id") for a in A} != ids or any(type(a.get("answer")) is not int or not isinstance(a.get("confidence"), (int, float)) for a in A): sys.exit("text_answers.json needs id, answer and confidence for every question.")
(d / "text_answers.locked.json").write_text(json.dumps(A)); zipfile.ZipFile(z).extractall(d); z.unlink(); print("Images unlocked:", len(ids))
'''
def blind(OUT, Ws, size=40):
    from PIL import Image
    if OUT.exists(): sys.exit(f"{OUT} exists. Use a new folder.")
    L = [(str(W), load(W / "source.json")["questions"][q["i"]], q) for W in Ws for q in load(W / "built.json")["questions"]]; random.Random(str(OUT)).shuffle(L); n = max(1, round(len(L) / size)); M = {}; OUT.mkdir(parents=True)
    for g in range(n):
        d = OUT / f"test{g}"; d.mkdir(); r = OUT / f"review{g}"; B = []; R = []
        with zipfile.ZipFile(d / "images.zip", "w") as z:
            for j, (W, c, q) in enumerate(L[g::n]):
                k = f"q{g}{j:02d}"; M[k] = [W, q["i"]]; im = Image.open(pathlib.Path(W) / "images" / f"{q['i']}.jpg").convert("RGB"); im.thumbnail((1000, 1000)); p = d / "x.jpg"; im.save(p, quality=90); z.write(p, f"{k}.jpg"); p.unlink()
                B.append({"id": k, "question": q["question"], "options": q["options"]}); F = bank()[q["fact_id"]]
                R.append({"id": k, "published_caption": c["caption"], "question": q["question"], "options": q["options"], "key": q["answer"], "explanation": q["explanation"], "tested_fact": F["fact"], "source": f"{F['source']} <{F['url']}>"})
        dump(d / "blind.json", B); dump(OUT / f"text{g}" / "blind.json", B); dump(r / "review.json", R)
    P = [" ".join(l.lstrip("> ") for l in b.splitlines()) for b in re.findall(r"(?:^>.*\n?)+", (ROOT / "automation/STEP1.md").read_text("utf-8"), re.M)][1:]  # tester, text-only tester, reviewer
    for t, x in zip(("test", "text", "review"), P):
        for g in range(n): (OUT / f"{t}{g}" / "TASK.txt").write_text(x.replace("FOLDER", str(OUT / f"{t}{g}")).replace("OUT/unlock.py testN", f"{OUT}/unlock.py test{g}") + "\n", "utf-8")
    (OUT / "unlock.py").write_text(UNLOCK); dump(OUT / ".key/map.json", M); print(f"{len(L)} questions, {n} test and {n} review folders in {OUT}")

def grade(OUT):
    M = load(OUT / ".key/map.json"); built = {W: load(pathlib.Path(W) / "built.json") for W, _ in M.values()}; res = {W: {"passed": [], "failed": {}} for W in built}; why = collections.Counter(); done = 0
    text = {a["id"]: a for f in OUT.glob("test*/text_answers.locked.json") for a in load(f)}; ans = {a["id"]: a for f in OUT.glob("test*/answers.json") for a in load(f)}; two = {a["id"]: a for f in OUT.glob("text*/text_answers.json") for a in load(f)}; rev = {a["id"]: a for f in OUT.glob("review*/verdicts.json") for a in load(f)}
    for k, (W, i) in M.items():
        if k not in text or k not in ans or k not in rev or k not in two: continue
        q = next(q for q in built[W]["questions"] if q["i"] == i); a = ans[k]; t = text[k]; t2 = two[k]; v = rev[k]; key = q["correctIndex"]; y = []; done += 1
        opt = lambda x: q["options"][x] if x in range(5) else "nothing"
        if a.get("answer") != key: y.append(("wrong answer", f"tester chose {opt(a.get('answer'))}"))
        elif (a.get("confidence") or 0) < BAR["confidence"]: y.append(("low confidence", f"confidence {a.get('confidence')}"))
        for x in a.get("also_defensible") or []:
            if x != key: y.append(("second defensible option", f"also defensible: {opt(x)}"))
        if not a.get("finding_visible"): y.append(("finding not visible", "finding not visible"))
        if a.get("problem"): y.append(("problem found by tester", str(a["problem"])[:300]))
        sure = [x["confidence"] for x in (t, t2) if x["answer"] == key]
        if len(sure) == 2 or any(x >= BAR["text_only"] for x in sure): y.append(("answerable from text", f"text alone: right at {' and '.join(f'{x}%' for x in sure)}"))
        elif a.get("answerable_without_image"): y.append(("answerable from text", "tester says the image is not needed"))
        if v.get("error"): y.append(("error found by reviewer", str(v["error"])[:300]))
        if (pathlib.Path(W) / "veto.txt").exists() and str(i) in (pathlib.Path(W) / "veto.txt").read_text("utf-8").split(): y.append(("withdrawn", "withdrawn by the main chat after a writer's warning"))  # can only drop a question
        if a.get("patient_details"): y.append(("patient details", "patient details visible"))
        if y: res[W]["failed"][i] = "; ".join(m for _, m in y); why.update({r for r, _ in y}); print("OUT", k, q["dx"], "|", res[W]["failed"][i])
        else: res[W]["passed"].append(dict(q, confidence=a["confidence"], text_only=[[x["answer"] == key, x["confidence"]] for x in (t, t2)]))
    for W, r in res.items(): dump(pathlib.Path(W) / "graded.json", r)
    p = sum(len(r["passed"]) for r in res.values()); print(f"{p} of {done} passed ({100 * p // max(done, 1)}%), {len(M) - done} untested. Text alone: {sum(text[k]['answer'] == next(q for q in built[W]['questions'] if q['i'] == i)['correctIndex'] for k, (W, i) in M.items() if k in text)} right of {len(text)} (second tester {sum(two[k]['answer'] == next(q for q in built[W]['questions'] if q['i'] == i)['correctIndex'] for k, (W, i) in M.items() if k in two)} of {len(two)})\nReasons (a question can have several): {dict(why.most_common())}")

def totals():
    led = ledger(); c = collections.Counter(v["status"] for v in led.values()); n = {a: len(load(f)) for a in AREAS for f in [DS / "packs" / f"step-1-{a}.json"] if f.exists()}; src = sum(1 for _ in sources())
    return {"updated": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "published": sum(n.values()), "byPack": {f"step-1-{a}": k for a, k in n.items()}, "sourceQuestions": src, "used": c["used"], "unusable": c["unusable"], "failedTest": c["failed"], "left": src - c["used"] - c["unusable"] - c["failed"],
            "unusableReasons": dict(collections.Counter(v["reason"] for v in led.values() if v["status"] == "unusable")), "facts": len(BANK.read_text("utf-8").splitlines()) if BANK.exists() else 0}
def publish(Ws):
    if MODE != "disposable": sys.exit("Pilot mode: nothing is published. Set STEP1_CLONE=disposable to publish.")
    out = collections.Counter(); local = bank()
    def step():
        out.clear(); led = ledger(); B = {**local, **bank()}; info = load(DS / "dataset.json"); by = collections.defaultdict(list); facts = {}
        for W in Ws:
            S = load(W / "source.json"); C = S["questions"]; run = S["run"]; G = load(W / "graded.json"); bad = load(W / "built.json")["bad"]; rec = {}
            taken = lambda s: led.get(s, {}).get("status") in ("used", "unusable", "failed")
            for i, v in bad.items():
                if not taken(C[int(i)]["source"]): rec[C[int(i)]["source"]] = {"status": "unusable", **v}; out["unusable"] += 1
            for i, v in G["failed"].items():
                if not taken(C[int(i)]["source"]): rec[C[int(i)]["source"]] = {"status": "failed", "note": v[:400]}; out["failed"] += 1
            for q in sorted(G["passed"], key=lambda q: -q["confidence"]):
                c = C[q["i"]]; F = B[q["fact_id"]]; qid = f"step1-{run}-{q['i']:02d}"
                if taken(c["source"]): out["source already done"] += 1; continue
                if uses(F, B, led) >= LIMIT: out["over the repeat limit"] += 1; continue
                rec[c["source"]] = {"status": "used", "question": qid, "fact": F["id"]}; led[c["source"]] = rec[c["source"]]; facts[F["id"]] = F; out["published"] += 1
                by[c["area"]].append((dict(id=qid, subject="USMLE Step 1 – " + AREAS[c["area"]], question=q["question"], options=q["options"], correctIndex=q["correctIndex"], explanation=q["explanation"], imageName=c["imageName"], imageCredit=c["imageCredit"], imageSourceURL=c["imageSourceURL"]), c, F))
            led.update(rec); dump(LED / f"{run}.json", {"run": run, "state": "done", "finished": now().isoformat(timespec="seconds"), "questions": rec})
        for a, L in by.items():
            pid = f"step-1-{a}"; f = DS / "packs" / f"{pid}.json"; qs = (load(f) if f.exists() else []) + [x for x, _, _ in L]; f.write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in qs) + "\n]\n", "utf-8")
            p = next((p for p in info["packs"] if p["id"] == pid), None)
            if p: p["version"] += 1
            else: info["packs"].append({"id": pid, "name": f"Step 1: {AREAS[a]}", "version": 1, "recommended": True, "level": 2})
            s = DS / "sources" / f"{pid}.md"; t = s.read_text("utf-8") if s.exists() else f"# Sources: Step 1, {AREAS[a]}\n\nThe diagnosis comes from the published caption of the figure. The tested fact comes from the linked source, in our own words. No clinician has reviewed these.\n"
            s.write_text(t + "".join(f"\n## {x['id']}\n- {F['fact']} {F['source']} <{F['url']}>\n" + "".join(f"- {m['fact']} <{m['url']}>\n" for m in F.get("more", [])) + f"- Image from {c['source']}: {c['imageCredit']} <{c['imageSourceURL']}>. Published caption: \"{c['caption']}\"\n" for x, c, F in L), "utf-8")
        old = {json.loads(l)["id"] for l in BANK.read_text("utf-8").splitlines()} if BANK.exists() else set()
        with open(BANK, "a", encoding="utf-8") as f: f.writelines(json.dumps(F, ensure_ascii=False) + "\n" for i, F in facts.items() if i not in old)
        (DS / "dataset.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", "utf-8"); dump(ROOT / "automation/step1_progress.json", totals())
        r = subprocess.run([sys.executable, str(ROOT / "scripts/build.py")], capture_output=True, text=True)
        if r.returncode or not r.stdout.startswith("OK"): sys.exit(r.stdout + r.stderr)
        git("add", "datasets/radiology/packs", "datasets/radiology/sources", "datasets/radiology/dataset.json", "automation/step1-ledger", "automation/step1_facts.jsonl", "automation/step1_progress.json", "catalog.json")
        if git("diff", "--cached", "--name-only", "--diff-filter=D").stdout.strip(): sys.exit("Refusing to push: unexpected deletions.")
    retry(step, f"Add Step 1 questions ({len(Ws)} batches)"); print("PUBLISHED", dict(out)); print(json.dumps(totals()))
def verify():
    cat = json.loads(urllib.request.urlopen("https://raw.githubusercontent.com/rohitveligeti/slate-focus-questions/main/catalog.json", timeout=60).read()); live = {p["id"]: p for d in cat["datasets"] for p in d["packs"]}
    tracked = set(git("ls-files", "datasets/radiology/images").stdout.split("\n")); E = []; seen = collections.Counter(q["id"] for f in (ROOT / "datasets").glob("*/packs/*.json") for q in load(f)); n = 0
    E += [f"duplicate id {k}" for k, v in seen.items() if v > 1]
    for f in sorted((DS / "packs").glob("step-1-*.json")):
        Q = load(f); n += len(Q); E += [f"{q['id']}: image missing" for q in Q if f"datasets/radiology/images/{q['imageName']}.jpg" not in tracked]; E += [f"{q['id']}: bad id" for q in Q if not q["id"].startswith("step1-")]
        if live.get(f.stem, {}).get("questionCount") != len(Q): E.append(f"{f.stem}: live catalog says {live.get(f.stem, {}).get('questionCount')}, pack has {len(Q)}")
    print("\n".join(E[:40]) or f"VERIFIED FILES: {n} Step 1 questions, ids unique, images present, live catalog matches")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("cmd", choices=["pick", "round", "facts", "build", "screen", "feedback", "blind", "grade", "publish", "progress", "verify"]); ap.add_argument("args", nargs="*"); ap.add_argument("--n", type=int, default=14); ap.add_argument("--area", choices=AREAS); ap.add_argument("--match"); ap.add_argument("--plan"); a = ap.parse_args(); P = [pathlib.Path(x).resolve() for x in a.args]
    if a.cmd == "pick": pick([(P[0], a.area)], a.n, a.match)
    elif a.cmd == "round": pick([(P[0] / f"{x}-{k:02d}", x) for x, c in (t.split("=") for t in a.plan.split(",")) for k in range(1, int(c) + 1) if x in AREAS], a.n, a.match)
    elif a.cmd == "facts":
        B = bank(); led = ledger(); T = [norm(x) for x in a.args]
        for x in B.values():
            if all(t in norm(x["dx"] + " " + x["fact"] + " " + x["answer"]) for t in T): print(f"{x['id']} [{x['angle']}, used {uses(x, B, led, "-")}] {x['fact']} ANSWER: {x['answer']} <{x['url']}>")
    elif a.cmd == "build": build(P[0])
    elif a.cmd == "screen": screen(P[0], P[1:])
    elif a.cmd == "feedback": feedback(P[0])
    elif a.cmd == "blind": blind(P[0], P[1:])
    elif a.cmd == "grade": grade(P[0])
    elif a.cmd == "publish": publish(P)
    elif a.cmd == "progress": print(json.dumps(totals(), indent=1))
    else: verify()
