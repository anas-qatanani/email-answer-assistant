import json, shutil, subprocess, sys, tempfile
from pathlib import Path
import assistant as a

HERE = Path(__file__).parent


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
    want = json.loads(sorted((HERE / "results").glob("20*.json"))[-1].read_text())
    bare = json.loads(json.dumps(want))
    for x in bare["runs"]:  # as the writer model gave it: no greeting, no sign-off
        d = x["result"]["draft"]
        if d and d.get("found"):
            d["draft"] = d["draft"].split("\n\n", 1)[1].rsplit("\n\n", 1)[0]
    with tempfile.TemporaryDirectory() as t:
        for f in ("run.py", "assistant.py", "store.py"):
            shutil.copy(HERE / f, t)
        out = Path(t) / "results" / "latest.json"
        out.parent.mkdir()
        out.write_text(json.dumps(bare))
        subprocess.run([sys.executable, "run.py", "--rescore"], cwd=t, check=True, stdout=subprocess.DEVNULL)
        assert json.loads(out.read_text()) == want
        assert not (Path(t) / "runs.db").exists()  # the same run is not counted twice


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("ok")
