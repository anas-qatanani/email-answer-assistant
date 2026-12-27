import io, json, tempfile, threading
from pathlib import Path
import metrics, store

RUNS = [json.loads(f.read_text()) for f in sorted((Path(__file__).parent / "results").glob("20*.json"))]
RUN = RUNS[0]  # 2026-10-19


def test_numbers():
    assert store.unknown_numbers("10% over 20,000 kr", "10% over 20 000 kr") == set()
    assert store.unknown_numbers("It costs 349 kr.", "It costs 89 kr.") == {"349"}
    assert store.unknown_numbers("Open 08:00-16:30.", "Open 08:00 to 16:30") == set()


def test_saved_runs_give_the_same_score():
    db = store.connect(":memory:")
    for run in RUNS:
        store.save(db, run)
    assert len(store.summary(db)) == len(RUNS) >= 2
    for s, want in zip(store.summary(db), (r["score"] for r in RUNS)):
        bar = want["bars"]["0.7"]
        assert (s["emails"], s["sorted_right"], s["source_n"], s["source_right"]) == (want["emails"], want["kind_right"], want["source_n"], want["source_right"])
        assert (s["action_right"], s["handled_wrong"], s["handled"], s["drafts"]) == (bar["action_right"], bar["machine_wrong"], want["emails"] - bar["action_person"], bar["action_draft"])
        assert s["drafts_with_unknown_numbers"] == 0


def test_every_draft_has_one_greeting_and_sign_off():
    drafts = [x["result"]["draft"]["draft"] for run in RUNS for x in run["runs"] if x["result"]["action"] == "draft"]
    assert all(d.startswith(("Hej ", "Hello ")) and d.count("Älvkant order desk") == 1 and d.endswith("Älvkant order desk") for d in drafts)


def test_a_bad_run_shows_in_the_metrics():
    db = store.connect(":memory:")
    assert "assistant_runs 0" in metrics.render(db)
    store.save(db, RUN)
    bad = json.loads(json.dumps(RUN))
    draft = next(x for x in bad["runs"] if x["result"]["action"] == "draft")
    draft["result"]["draft"]["draft"] += " It costs 987654 kr."
    draft["result"]["want"] = "person"
    store.save(db, bad)
    text = metrics.render(db)
    for line in ("assistant_runs 2", "assistant_handled_wrong 1", "assistant_drafts_with_unknown_numbers 1", 'assistant_emails{action="person"} 41'):
        assert line in text.splitlines(), line


def test_latest_is_the_newest_run_not_the_last_saved():
    db = store.connect(":memory:")
    for run in reversed(RUNS):
        store.save(db, run)
    text = metrics.render(db).splitlines()
    want = RUNS[-1]["score"]["bars"]["0.7"]
    assert f"assistant_last_run_timestamp_seconds {RUNS[-1]['finished_at']}" in text
    assert f'assistant_emails{{action="draft"}} {want["action_draft"]}' in text


def test_a_run_saved_during_a_scrape_does_not_mix_in():
    real, path = store.summary, Path(tempfile.mkdtemp()) / "runs.db"
    writer = store.connect(path)
    store.save(writer, RUNS[0])
    other = threading.Thread(target=lambda: store.save(store.connect(path), RUNS[-1]))

    def summary_then_save(db):
        out = real(db)
        other.start()
        other.join(0.3)
        return out

    class Fake(metrics.Handler):
        def __init__(self): self.path, self.wfile = "/metrics", io.BytesIO()
        def send_response(self, *a): pass
        send_header = end_headers = send_response

    old_db, store.DB, store.summary = store.DB, str(path), summary_then_save
    try:
        h = Fake()
        h.do_GET()
    finally:
        store.DB, store.summary = old_db, real
    other.join()
    text = h.wfile.getvalue().decode()
    assert f"assistant_last_run_timestamp_seconds {RUNS[0]['finished_at']}" in text
    assert f'assistant_emails{{action="draft"}} {RUNS[0]["score"]["bars"]["0.7"]["action_draft"]}' in text
    assert len(real(writer)) == 2


def test_an_empty_run_is_refused():
    db = store.connect(":memory:")
    store.save(db, RUN)
    before = metrics.render(db)
    try:
        store.save(db, {"score": RUN["score"], "runs": []})
        raise AssertionError("an empty run was saved")
    except ValueError:
        assert metrics.render(db) == before


def test_a_broken_run_is_not_half_saved():
    db = store.connect(":memory:")
    bad = json.loads(json.dumps(RUN))
    del bad["runs"][5]["result"]["sort"]
    try:
        store.save(db, bad)
        raise AssertionError("a broken run was saved")
    except KeyError:
        assert db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("ok")
