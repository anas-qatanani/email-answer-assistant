"""Keep every test run in SQL (SQLite), so runs can be compared over time.
Usage: python3 store.py results/latest.json   -> add a saved run, print the summary"""
import json, os, re, sqlite3, sys, time
from pathlib import Path

HERE = Path(__file__).parent
DB = os.environ.get("RUNS_DB", str(HERE / "runs.db"))
STEPS = ("sort_s", "find_s", "write_s", "check_s")

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, finished_at REAL NOT NULL, decider TEXT, writer TEXT, embedder TEXT);
CREATE TABLE IF NOT EXISTS results (
  run_id INTEGER NOT NULL REFERENCES runs(id), email_id INTEGER NOT NULL, lang TEXT,
  want_kind TEXT NOT NULL, kind TEXT NOT NULL, confidence REAL NOT NULL,
  want_action TEXT NOT NULL, action TEXT NOT NULL, why TEXT,
  source_right INTEGER,   -- NULL: this email has no expected document
  numbers_ok INTEGER,     -- NULL: no draft was made
  sort_s REAL, find_s REAL, write_s REAL, check_s REAL,
  PRIMARY KEY (run_id, email_id));
"""

SUMMARY = """
SELECT r.id, r.finished_at, COUNT(*) AS emails,
  SUM(x.kind = x.want_kind) AS sorted_right,
  SUM(x.action = x.want_action) AS action_right,
  SUM(x.action <> 'person') AS handled,
  SUM(x.action <> 'person' AND x.action <> x.want_action) AS handled_wrong,
  COUNT(x.source_right) AS source_n, COALESCE(SUM(x.source_right), 0) AS source_right,
  COUNT(x.numbers_ok) AS drafts, COALESCE(SUM(x.numbers_ok = 0), 0) AS drafts_with_unknown_numbers
FROM runs r JOIN results x ON x.run_id = r.id GROUP BY r.id ORDER BY r.finished_at, r.id
"""


def numbers(text):
    """Every number in a text, with the thousands separators of Swedish (25 000) and English (25,000) removed."""
    text = re.sub(r"(?<=\d)[ \u00a0,](?=\d{3}\b)", "", text)
    return {n.rstrip(".,:") for n in re.findall(r"\d[\d.,:]*", text)}


def unknown_numbers(draft, *sources):
    """Numbers in the draft that no source has. Plain code, so it does not trust the model that wrote the draft."""
    return numbers(draft) - set().union(*map(numbers, sources))


def connect(path=None):
    db = sqlite3.connect(path or DB)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def save(db, data, finished_at=None):
    """Save one run (the content of results/latest.json) in one transaction. Returns the run id."""
    s = data["score"]
    if not data["runs"]:
        raise ValueError("a run without emails is not saved")
    with db:
        run = db.execute("INSERT INTO runs (finished_at, decider, writer, embedder) VALUES (?,?,?,?)",
                         (finished_at or data.get("finished_at") or time.time(), s["decider"], s["writer"], s["embedder"])).lastrowid
        for x in data["runs"]:
            e, r = x["email"], x["result"]
            ok = None
            if r["action"] == "draft":
                ok = not unknown_numbers(r["draft"]["draft"], e["subj"], e["body"], *(h["text"] for h in r["hits"]))
            db.execute(f"INSERT INTO results VALUES ({','.join('?' * 15)})",
                       (run, e["id"], r["sort"]["lang"], e["kind"], r["sort"]["kind"], r["sort"]["confidence"], r["want"], r["action"], r["why"],
                        r["hits"][0]["doc"] in e["expect"] if e["expect"] else None, ok, *(r["seconds"].get(k) for k in STEPS)))
    return run


def summary(db):
    return [dict(r) for r in db.execute(SUMMARY)]


if __name__ == "__main__":
    db = connect()
    for f in sys.argv[1:]:
        save(db, json.loads(Path(f).read_text()))
    for r in summary(db):
        print(json.dumps(r))
