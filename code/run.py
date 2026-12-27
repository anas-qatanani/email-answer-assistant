"""Run every sample email through the full assistant in phases, save results/latest.json and a row per email in SQL, print a score card.
One model in memory at a time (decide all -> find all -> write all -> check all), so a 16 GB Mac with
other apps open stays responsive. Usage: python3 run.py [emails-100.json]"""
import json, re, subprocess, sys, time, urllib.request
from collections import Counter
from pathlib import Path
import assistant as a, store

HERE = Path(__file__).parent
BARS = (0.6, 0.7, 0.8)  # thresholds in the score card; the run uses the lowest, so every draft a card needs exists
SRC = sys.argv[1] if len(sys.argv) > 1 else "emails-100.json"


def sh(*cmd):  # macOS tools; missing in Docker or on Linux, then the guard just passes
    try: return subprocess.run(cmd, capture_output=True, text=True).stdout
    except FileNotFoundError: return ""


def pressure():  # macOS memory pressure: 1 normal, 2 warning, 4 critical
    return int(sh("sysctl", "-n", "kern.memorystatus_vm_pressure_level") or 1)


def free_pct():  # macOS "System-wide memory free percentage"
    m = re.search(r"free percentage: (\d+)", sh("memory_pressure"))
    return int(m.group(1)) if m else 100


def guard(where):  # level 2 is sticky on this Mac with one model loaded; stop on critical or low free memory
    p, f = pressure(), free_pct()
    if p >= 4 or f < 12:
        unload_all(); sys.exit(f"stop: memory pressure {p}, free {f}% at {where}")


def drop(model):  # over HTTP, so it also works from Docker; other servers than Ollama manage their own memory
    try: urllib.request.urlopen(urllib.request.Request(a.OLLAMA + "/api/generate", json.dumps({"model": model, "keep_alive": 0}).encode(), {"Content-Type": "application/json"}), timeout=30).close()
    except OSError: pass


def unload(model):
    drop(model)
    for _ in range(30):  # wait until macOS has the memory back
        if pressure() == 1: return
        time.sleep(2)


def unload_all():
    for m in (a.DECIDER, a.WRITER, a.EMBEDDER): drop(m)


def expected_action(e):
    return {"order": "order", "complaint": "person", "other": "skip"}.get(e["kind"], "draft" if e["expect"] else "person")


def text(e): return f"From: {e['frm']}\nSubject: {e['subj']}\n\n{e['body']}"


if SRC == "--rescore":  # re-route the saved answers after a rule change; no model is loaded
    old = json.loads((HERE / "results" / "latest.json").read_text()); saved = old["runs"]
    emails = [x["email"] for x in saved]; R = {x["email"]["id"]: x["result"] for x in saved}
else:
    emails = json.loads((HERE / SRC).read_text()); R = {e["id"]: {"seconds": {}} for e in emails}
    a.SURE = min(BARS); guard("start")
    for e in emails:                                     # phase 1: decider only
        guard(f"decide {e['id']}"); t = time.time()
        R[e["id"]]["sort"] = a.sort_email(text(e)) | {"lang": a.language(e["subj"] + " " + e["body"])}
        R[e["id"]]["seconds"]["sort_s"] = round(time.time() - t, 2)
    unload(a.DECIDER); print("decided", flush=True)
    index = a.Index.build()                               # phase 2: librarian only
    for e in emails:
        guard(f"find {e['id']}"); t = time.time()
        q = a.embed(["Instruct: Given a customer email, find the policy text that answers it\nQuery: " + text(e)])[0]
        r = R[e["id"]]; r["hits"] = index.search(q); r["seconds"]["find_s"] = round(time.time() - t, 2)
        r["action"], r["why"] = a.route(r["sort"], r["hits"][0]["score"])
    unload(a.EMBEDDER); print("found", flush=True)
    for e in emails:                                     # phase 3: writer only
        r = R[e["id"]]; r["draft"] = None
        if r["action"] != "draft": continue
        guard(f"write {e['id']}"); t = time.time()
        r["src"] = "\n\n".join(f"[{h['id']}]\n{h['text']}" for h in r["hits"])
        r["draft"] = a.write(text(e), r["src"], r["sort"]["lang"])
        r["seconds"]["write_s"] = round(time.time() - t, 2)
        if not r["draft"].get("found", False): r["action"], r["why"] = "person", "documents do not answer it"
    unload(a.WRITER); print("written", flush=True)
    for e in emails:                                     # phase 4: decider checks each draft
        r = R[e["id"]]
        if r["action"] != "draft": continue
        guard(f"check {e['id']}"); t = time.time()
        r["draft"]["grounded"] = a.grounded(r["draft"].get("draft", ""), r.pop("src")); r["seconds"]["check_s"] = round(time.time() - t, 2)
        if r["draft"]["grounded"] < 0.5: r["action"], r["why"] = "person", f"draft check failed ({r['draft']['grounded']:.2f})"
    unload_all()


def final(r, bar):  # route at any bar from the stored answers; the run itself used the lowest bar, so every possible draft exists
    a.SURE = bar; act, why = a.route(r["sort"], r["hits"][0]["score"])
    d = r["draft"]
    if act == "draft" and not d.get("found", False): return "person", "documents do not answer it"
    if act == "draft" and d.get("grounded", 0) < 0.5: return "person", f"draft check failed ({d.get('grounded', 0):.2f})"
    return act, why


def card(bar):
    c = Counter()
    for e in emails:
        r = R[e["id"]]; act, _ = final(r, bar); want = expected_action(e)
        c["action_right"] += act == want; c["machine_wrong"] += act != "person" and act != want  # machine acted and was wrong
        c["action_" + act] += 1
    return dict(c)


out, c = [], Counter()
for e in emails:
    r = R[e["id"]]; r.pop("src", None); want = expected_action(e)
    c["kind_right"] += r["sort"]["kind"] == e["kind"]
    if e["expect"]: c["source_n"] += 1; c["source_right"] += r["hits"][0]["doc"] in e["expect"]
    r["action"], r["why"] = final(r, 0.7)
    if (r["draft"] or {}).get("found"): r["draft"]["draft"] = a.frame(r["draft"]["draft"], e["frm"], r["sort"]["lang"])
    out.append({"email": e, "result": r | {"want": want}})
    print(f"{e['id']:>3} {e['kind']:>9}->{r['sort']['kind']:<9} {r['sort']['confidence']:.2f} {r['action']:>6} (want {want:>6}) {r['why']}")
score = dict(c, emails=len(emails), bars={str(b): card(b) for b in BARS},
             **{k: old["score"][k] if SRC == "--rescore" else m for k, m in (("decider", a.DECIDER), ("writer", a.WRITER), ("embedder", a.EMBEDDER))},
             seconds={k: round(sum(R[i]["seconds"].get(k, 0) for i in R), 1) for k in ("sort_s", "find_s", "write_s", "check_s")})
data = {"finished_at": old["finished_at"] if SRC == "--rescore" else time.time(), "score": score, "runs": out}
(HERE / "results").mkdir(exist_ok=True)
(HERE / "results" / "latest.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
if SRC != "--rescore": store.save(store.connect(), data)
print(json.dumps(score))
