import json, os, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import assistant as a, contest, store

HERE = Path(__file__).parent
RECORDED = json.loads(sorted((HERE / "results").glob("20*.json"))[-1].read_text())


def bare(draft):  # as the writer model gave it: no greeting, no sign-off
    return draft.split("\n\n", 1)[1].rsplit("\n\n", 1)[0]


def replay(change=lambda email_id, draft: draft):
    """Run run.py for real, in an empty folder, against a server that gives the recorded model answers."""
    mails = {f"From: {x['email']['frm']}\nSubject: {x['email']['subj']}\n\n{x['email']['body']}": x for x in RECORDED["runs"]}
    ids = [c["id"] for c in a.chunks()]
    checks = {}

    class Models(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200); self.end_headers()
            self.wfile.write(json.dumps(self.reply(body)).encode())

        def reply(self, b):
            if self.path == "/v1/systemone" and "kind" in b["questions"]:
                s = mails[b["state"]]["result"]["sort"]
                return {"answers": {"kind": {"choice": s["kind"], "probabilities": {s["kind"]: s["confidence"]}}, "person": {"noul": s["wants_person"]}}}
            if self.path == "/v1/systemone":
                return {"answers": {"ok": {"noul": checks[b["state"].split("REPLY:\n", 1)[1]]}}}
            if self.path == "/v1/embeddings" and len(b["input"]) > 1:  # the documents: one direction each
                return {"data": [{"embedding": [float(i == j) for j in range(len(ids) + 1)]} for i in range(len(ids))]}
            if self.path == "/v1/embeddings":
                hits = {h["id"]: h["score"] for h in mails[b["input"][0].split("Query: ", 1)[1]]["result"]["hits"]}
                rest = max(0, 1 - sum(s * s for s in hits.values())) ** 0.5  # makes the length 1, so weak matches stay weak
                return {"data": [{"embedding": [hits.get(i, 0) for i in ids] + [rest]}]}
            if self.path == "/v1/chat/completions":
                x = mails[b["messages"][1]["content"][len("EMAIL:\n"):].split("\n\nSOURCES:\n")[0]]
                d = dict(x["result"]["draft"])
                if d.get("found"):
                    d["draft"] = bare(d["draft"])
                    checks[d["draft"]] = d.pop("grounded")
                return {"choices": [{"message": {"content": json.dumps(change(x["email"]["id"], d))}}]}
            return {}

        def log_message(self, *args): pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Models)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as t:
            for f in ("run.py", "assistant.py", "store.py", "emails-100.json"):
                shutil.copy(HERE / f, t)
            shutil.copytree(HERE / "docs", Path(t) / "docs")
            env = {k: v for k, v in os.environ.items() if k not in ("SURE", "RUNS_DB")} | {"LLM_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1"}
            subprocess.run([sys.executable, "run.py"], cwd=t, env=env, check=True, stdout=subprocess.DEVNULL)
            db = store.connect(Path(t) / "runs.db")
            return json.loads((Path(t) / "results" / "latest.json").read_text()), store.summary(db)
    finally:
        server.shutdown()


def test_a_full_run_gives_the_recorded_score_card():
    got, saved = replay()
    want = RECORDED["score"]
    assert {k: got["score"][k] for k in ("kind_right", "source_right", "bars")} == {k: want[k] for k in ("kind_right", "source_right", "bars")}
    assert [x["result"]["action"] for x in got["runs"]] == [x["result"]["action"] for x in RECORDED["runs"]]
    assert len(saved) == 1 and saved[0]["emails"] == 100


def test_a_writer_without_a_draft_sends_that_email_to_a_person():
    first = next(x["email"]["id"] for x in RECORDED["runs"] if x["result"]["action"] == "draft")
    for answer in ({"found": True}, {"found": "false", "draft": "It costs 9 kr."}, {"found": True, "draft": ""}, {"found": True, "draft": 7}):
        got, _ = replay(lambda i, d: answer if i == first else d)
        actions = {x["email"]["id"]: x["result"]["action"] for x in got["runs"]}
        assert actions[first] == "person"
        assert sum(v == "draft" for v in actions.values()) == RECORDED["score"]["bars"]["0.7"]["action_draft"] - 1


def test_the_contest_never_writes_over_its_input():
    assert contest.results_file("emails-100.json").name == "contest-100.json"
    for name in ("batch.json", "contest-100.json", "emails.json"):
        assert contest.results_file(name).name not in (name, "contest-100.json")


def test_model_answer_is_read_as_json():
    real = a._post
    try:
        a._post = lambda path, body: {"choices": [{"message": {"content": 'Sure! {"found": true}'}}]}
        assert a.chat_json("m", "s", "u") == {"found": True}
        a._post = lambda path, body: {"choices": [{"message": {"content": "no idea"}}]}
        try:
            a.chat_json("m", "s", "u")
            raise AssertionError("text without JSON was accepted")
        except ValueError:
            pass
    finally:
        a._post = real


def test_rescore_gives_the_recorded_result_without_a_model():
    want, saved = RECORDED, json.loads(json.dumps(RECORDED))
    for x in saved["runs"]:
        d = x["result"]["draft"]
        if d and d.get("found"):
            d["draft"] = bare(d["draft"])
    with tempfile.TemporaryDirectory() as t:
        for f in ("run.py", "assistant.py", "store.py"):
            shutil.copy(HERE / f, t)
        out = Path(t) / "results" / "latest.json"
        out.parent.mkdir()
        out.write_text(json.dumps(saved))
        subprocess.run([sys.executable, "run.py", "--rescore"], cwd=t, env=os.environ | {"WRITER_MODEL": "never-used"}, check=True, stdout=subprocess.DEVNULL)
        assert json.loads(out.read_text()) == want
        assert not (Path(t) / "runs.db").exists()  # the same run is not counted twice


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("ok")
