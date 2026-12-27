import json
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
