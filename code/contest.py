"""Decider contest: same emails, one decision model in memory at a time, with a memory guard."""
import json, re, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
EMAILS = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--emails=")), "emails-100.json")
MODELS = [a for a in sys.argv[1:] if not a.startswith("--")] or ["strands-decider:2b", "tev1:0.8b", "qwen3.5:2b"]
CRIT = {"question": "asks for information (price, discount, delivery time, pickup, returns, damaged goods, payment, opening hours, technical advice), even if it names items or amounts",
        "order": "clearly tells us to send or deliver specific items now",
        "complaint": "angry, repeated mistakes, or demands to talk to a person",
        "other": "ads, spam, newsletters, not a customer"}
QS = {"kind": {"type": "choice", "instructions": "What kind of email is this for a parts supplier's order desk?", "criteria": CRIT},
      "person": {"type": "noul", "instructions": "Does the sender ask to talk to a person?"}}


def free_pct():  # macOS: share of memory still free
    out = subprocess.run(["memory_pressure"], capture_output=True, text=True).stdout
    return int(re.search(r"free percentage: (\d+)%", out).group(1))


TEXT_PROMPT = ("Sort this email for a parts supplier's order desk. Kinds: " + "; ".join(f"{k} = {v}" for k, v in CRIT.items()) +
               '. Reply JSON only: {"kind": "...", "p": 0.0-1.0 how sure, "person": 0.0-1.0 does the sender ask to talk to a person}')


def ask_text(model, state):
    """Normal chat model (not a decision model): same question, answered as JSON text."""
    body = {"model": model, "temperature": 0, "format": "json", "think": False, "stream": False,
            "messages": [{"role": "system", "content": TEXT_PROMPT}, {"role": "user", "content": state}]}
    req = urllib.request.Request("http://localhost:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        j = json.loads(json.loads(r.read())["message"]["content"])
    k = j.get("kind", "other"); p = float(j.get("p", 0))
    return {"kind": {"choice": k, "probabilities": {k: p}, "confidence": p}, "person": {"noul": float(j.get("person", 0))}}


def ask(model, state):
    if model.startswith("qwen"):
        return ask_text(model, state)
    req = urllib.request.Request("http://localhost:11434/v1/systemone",
                                 json.dumps({"model": model, "state": state, "questions": QS}).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())["answers"]


def results_file(emails):
    """emails-100.json -> contest-100.json; never the input itself."""
    return HERE / f"contest-{Path(emails).stem.removeprefix('emails-')}.json"


def main():
    emails = json.loads((HERE / EMAILS).read_text())
    results = {}
    for m in MODELS:
        for _ in range(30):  # macOS frees an unloaded model over a few seconds
            if free_pct() >= 40: break
            time.sleep(2)
        if free_pct() < 40:
            sys.exit(f"stop: only {free_pct()}% memory free before {m}")
        rows, ok, ok_p = [], 0, 0
        ask(m, "warm up")  # load once, not counted
        for e in emails:
            if free_pct() < 20:
                subprocess.run(["ollama", "stop", m]); sys.exit(f"stop: memory under 20% during {m}")
            t = time.time(); a = ask(m, f"From: {e['frm']}\nSubject: {e['subj']}\n\n{e['body']}"); ms = round((time.time() - t) * 1000)
            k = a["kind"]; want_p = e.get("person", e["id"] == 7)
            ok += k["choice"] == e["kind"]; ok_p += (a["person"]["noul"] >= 0.5) == want_p
            rows.append({"id": e["id"], "want": e["kind"], "got": k["choice"], "p": round(k["probabilities"][k["choice"]], 2),
                         "conf": round(k["confidence"], 2), "person": round(a["person"]["noul"], 2), "ms": ms})
        subprocess.run(["ollama", "stop", m], capture_output=True)
        ms = sorted(r["ms"] for r in rows)
        results[m] = {"kind_right": ok, "person_right": ok_p, "median_ms": ms[len(ms) // 2], "rows": rows}
        print(f"{m:30} kind {ok}/{len(emails)}  person {ok_p}/{len(emails)}  median {ms[len(ms)//2]} ms  free {free_pct()}%", flush=True)
        out = results_file(EMAILS)
        old = json.loads(out.read_text()) if out.exists() else {}
        out.write_text(json.dumps(old | {m: results[m]}, indent=1))


if __name__ == "__main__":
    main()
