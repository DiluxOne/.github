"""#1304 C5: a continue that starts no round says why on the board.

On users-pro#80 `autopilot:continue` was set three times and the "may it
run" job (`prep`) started nothing and wrote nothing. Now every `go=false`
exit of `prep` goes through one shell function, `no_round "<why>" "<next
step>"`, which calls `autopilot.py no-round`: the item's board (the pull
request's when there is one, the issue's otherwise) says why no round
started and what the next step is, once per reason. A board that cannot be
written is a warning, never a failure of the job. Run with the fixture
boards (RECEIPTS_FIXTURE)."""
import importlib.util
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_no_round", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def prep_runs():
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    return [(s.get("name"), s["run"]) for s in jobs["prep"]["steps"] if "run" in s]


def function(run):
    m = re.search(r"^\s*no_round\(\) \{\n(.*?)^\s*\}\n", run, re.S | re.M)
    return m.group(0) if m else ""


def test_c5_every_go_false_exit_of_prep_goes_through_no_round():
    exits = 0
    for name, run in prep_runs():
        if "go=false" not in run:
            continue
        fn = function(run)
        assert fn, f"{name}: has go=false exits but no no_round function"
        assert "autopilot.py no-round" in fn and 'echo "go=false"' in fn and "exit 0" in fn, name
        rest = run.replace(fn, "")
        assert "go=false" not in rest, f"{name}: a go=false exit outside no_round"
        calls = re.findall(r'no_round "[^\n]+', rest)
        exits += len(calls)
        # Each call names why and the next step.
        for c in calls:
            assert c.count('"') >= 4, c
    assert exits >= 20, exits


def test_c5_a_failed_board_write_never_fails_the_job():
    for name, run in prep_runs():
        fn = function(run)
        if fn:
            assert "|| echo \"::warning::" in fn, name


def board(fx, number):
    path = fx / "comments" / str(number) / "board.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = re.search(r"<!-- dx-state v1 (.*?) -->", text, re.S)
    data = json.loads(m.group(1)) if m else {}
    return data, text


def setup(tmp_path, monkeypatch, pr="8"):
    fx = tmp_path / "fx"
    fx.mkdir()
    for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                 ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("NUMBER", "7"), ("PR", pr)):
        monkeypatch.setenv(k, v)
    ap = autopilot()
    monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None, raising=False)
    return ap, fx


def test_c5_no_round_writes_why_and_the_next_step_on_the_pull_requests_board(tmp_path, monkeypatch):
    ap, fx = setup(tmp_path, monkeypatch)
    monkeypatch.setenv("NO_ROUND_WHY", "#8 is a person's now (needs-human)")
    monkeypatch.setenv("NO_ROUND_NEXT", "a maintainer answers on the pull request, or takes it over")
    assert ap.main(["no-round"]) == 0
    st, text = board(fx, 8)
    assert "needs-human" in st["waits"]["what"] and "a maintainer answers" in st["waits"]["what"]
    assert "a maintainer answers on the pull request" in text and "needs-human" in text
    assert st["waits"]["step"].startswith("no-round@")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", st["waits"]["at"])
    # The same reason again: the same waits, with its time (which resets
    # the sweep's idle time, #1304 C6), and still nobody mentioned.
    assert ap.main(["no-round"]) == 0
    again, _ = board(fx, 8)
    assert {k: v for k, v in again["waits"].items() if k != "at"} == {k: v for k, v in st["waits"].items() if k != "at"}
    assert "who" not in again["waits"]


def test_c5_with_no_pull_request_it_is_the_issues_board(tmp_path, monkeypatch):
    ap, fx = setup(tmp_path, monkeypatch, pr="")
    monkeypatch.setenv("NO_ROUND_WHY", "#7 carries no `accepted`: it is held")
    monkeypatch.setenv("NO_ROUND_NEXT", "a maintainer adds `accepted` again to resume it")
    assert ap.main(["no-round"]) == 0
    st, _ = board(fx, 7)
    assert "held" in st["waits"]["what"] and "adds `accepted` again" in st["waits"]["what"]


def test_c5_the_waits_keep_whom_it_waited_on_and_mention_nobody():
    ap = autopilot()
    before = {"who": ["boss"], "role": "a maintainer", "what": "answer", "step": "answer@x"}
    w = ap.no_round_waits("its fix rounds are spent", "a person takes it", before)
    assert "who" not in w and "boss" in w["role"]
    assert w["what"].startswith("a person takes it") and "its fix rounds are spent" in w["what"]
    assert ap.no_round_waits("x", "y", None)["role"] == "the next step"
