"""Serve the saved runs as Prometheus metrics on http://localhost:9105/metrics (plain Python, SQL does the counting)."""
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import store

LATEST = "run_id = (SELECT id FROM runs ORDER BY finished_at DESC, id DESC LIMIT 1)"  # same order as store.SUMMARY
HELP = {
    "assistant_runs": "Test runs saved",
    "assistant_last_run_timestamp_seconds": "When the latest run finished",
    "assistant_emails": "Emails in the latest run, by what the assistant did",
    "assistant_handled_wrong": "Emails the assistant handled where the label says something else",
    "assistant_sorted_right_ratio": "Share of emails sorted into the right kind",
    "assistant_source_right_ratio": "Share of questions where the right document came first",
    "assistant_drafts_with_unknown_numbers": "Drafts with a number that is not in the sources",
    "assistant_step_seconds": "Seconds per email and step in the latest run",
}


def render(db):
    rows, last = [], (store.summary(db) or [None])[-1]
    add = lambda name, value, **labels: rows.append((name, labels, value))
    add("assistant_runs", db.execute("SELECT COUNT(*) FROM runs").fetchone()[0])
    if last:
        add("assistant_last_run_timestamp_seconds", last["finished_at"])
        seen = dict(db.execute(f"SELECT action, COUNT(*) FROM results WHERE {LATEST} GROUP BY action").fetchall())
        for action in ("draft", "order", "skip", "person"):
            add("assistant_emails", seen.get(action, 0), action=action)
        add("assistant_handled_wrong", last["handled_wrong"])
        add("assistant_sorted_right_ratio", last["sorted_right"] / last["emails"])
        if last["source_n"]:
            add("assistant_source_right_ratio", last["source_right"] / last["source_n"])
        add("assistant_drafts_with_unknown_numbers", last["drafts_with_unknown_numbers"])
        for col in store.STEPS:  # fixed names from the code, never user input
            avg, top = db.execute(f"SELECT AVG({col}), MAX({col}) FROM results WHERE {LATEST}").fetchone()
            if avg is not None:
                add("assistant_step_seconds", round(avg, 3), step=col[:-2], stat="mean")
                add("assistant_step_seconds", top, step=col[:-2], stat="max")
    out, done = [], set()
    for name, labels, value in rows:
        if name not in done:
            out += [f"# HELP {name} {HELP[name]}", f"# TYPE {name} gauge"]
            done.add(name)
        tag = ",".join(f'{k}="{v}"' for k, v in labels.items())
        out.append(f"{name}{{{tag}}} {value}" if tag else f"{name} {value}")
    return "\n".join(out) + "\n"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            return self.send_error(404)
        db = store.connect()
        try:
            db.execute("BEGIN")  # all numbers from the same moment, also when a run is saved meanwhile
            body = render(db).encode()
        finally:
            db.close()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # a scrape every few seconds is not worth a line
        pass


if __name__ == "__main__":
    db = store.connect()
    if not store.summary(db):  # first start: show the recorded runs, oldest first
        runs = [json.loads(f.read_text()) for f in (Path(__file__).parent / "results").glob("20*.json")]
        for run in sorted(runs, key=lambda r: r["finished_at"]):
            store.save(db, run)
    db.close()
    ThreadingHTTPServer((os.environ.get("HOST", "127.0.0.1"), 9105), Handler).serve_forever()
