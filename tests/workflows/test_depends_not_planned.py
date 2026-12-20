"""#1363 C3: a blocker closed as not planned. When the start is decided,
the issue does not start, and whoever decides there is asked once.

depends.py judges the blocker (`ask`), next-step waits with its key, and
`depends.py ask`, which autopilot.yml's "May it start" and the sweep's
start pass run on that step, posts one `dx-autopilot-stop` question while
the board's `dependency_asked` holds the same key. The answer flow applies
`go on` and `drop` (`depends.py answered`)."""
import json
import os
import subprocess
import sys

from steps import ROOT, step

AUTOPILOT = ROOT / "scripts" / "autopilot.py"
DEPENDS = ROOT / "scripts" / "depends.py"


def fixture(tmp_path, reason="not_planned"):
    blocker = {"number": 7, "id": 70007, "state": "closed", "state_reason": reason, "repository_url": "https://api.github.com/repos/o/r"}
    api = {"repos/o/r": {"private": False}, "repos/o/r/issues/7": blocker, "repos/o/r/issues/7/sub_issues?per_page=100": [],
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [blocker]}
    path = tmp_path / "api.json"
    path.write_text(json.dumps(api), encoding="utf-8")
    return path


def env(tmp_path, **more):
    fx = tmp_path / "deciders.json"
    fx.write_text(json.dumps({"roles": {"boss": "admin"}, "codeowners": None, "files": []}), encoding="utf-8")
    org = tmp_path / "org.yml"
    org.write_text("{}\n", encoding="utf-8")
    return dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", DX_API_FIXTURE=str(fixture(tmp_path)),
                DX_API_CALLS=str(tmp_path / "calls.jsonl"), RECEIPTS_FIXTURE=str(tmp_path / "receipts"),
                DECIDERS_FIXTURE=str(fx), DX_ORG_YML=str(org), DX_REPOS_YML=str(org), BODY=str(tmp_path / "body.md"), **more)


def calls(tmp_path):
    path = tmp_path / "calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_it_does_not_start_and_asks_once(tmp_path):
    (tmp_path / "body.md").write_text("### Problem\n\nx\n", encoding="utf-8")
    e = env(tmp_path)
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=e, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    blocked = json.loads(out.stdout)
    assert [(b["ref"], b["why"]) for b in blocked] == [("o/r#7", "not planned")]
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": blocked}, "repo": "o/r",
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    got = subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    step_ = json.loads(got.stdout)
    assert (step_["action"], step_["for"], step_["ask"]) == ("wait", "dependency", "o/r#7")
    assert "not planned" in step_["why"]
    for _ in range(3):
        ran = subprocess.run([sys.executable, str(DEPENDS), "ask"], env={**e, "STEP": json.dumps(step_)}, capture_output=True, text=True)
        assert ran.returncode == 0, ran.stderr
    asked = [c for c in calls(tmp_path) if c[:2] == ["POST", "repos/o/r/issues/5/comments"]]
    assert len(asked) == 1, calls(tmp_path)
    body = asked[0][2]
    assert body.startswith("body=<!-- dx-autopilot-stop -->")
    assert "`go on`" in body and "`drop`" in body and "https://github.com/o/r/issues/7" in body


def test_the_start_and_the_sweep_ask(tmp_path):
    may = step("autopilot.yml", "May it start", job="prep")["run"]
    sweep = step("autopilot-sweep.yml", "Start a missed one")["run"]
    for text in (may, sweep):
        assert "depends.py ask" in text and "STEP=" in text
    answer = step("issue-accepted.yml", "answer", job="answer")["run"]
    assert "depends.py answered" in answer


def test_the_answer_goes_on_without_it_or_drops_it(tmp_path):
    (tmp_path / "body.md").write_text("### Problem\n\nx\n", encoding="utf-8")
    e = env(tmp_path)
    subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "state", "set", 'dependency_asked="o/r#7"'], env=e, capture_output=True, text=True)
    ran = subprocess.run([sys.executable, str(DEPENDS), "answered"], env={**e, "ANSWER": "Go on without it."}, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert ["DELETE", "repos/o/r/issues/5/dependencies/blocked_by/70007"] in calls(tmp_path)
    seals = list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))
    assert len(seals) == 1 and json.loads(seals[0].read_text())["blocked_by"] == []
    subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "state", "set", 'dependency_asked="o/r#7"'], env=e, capture_output=True, text=True)
    ran = subprocess.run([sys.executable, str(DEPENDS), "answered"], env={**e, "ANSWER": "drop it"}, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert ["PATCH", "repos/o/r/issues/5", "state=closed", "state_reason=not_planned"] in calls(tmp_path)
