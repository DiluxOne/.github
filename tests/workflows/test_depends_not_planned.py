"""#1363 C3: a blocker closed as not planned. When the start is decided,
the issue does not start, and whoever decides there is asked once.

depends.py judges the blocker (`ask`), next-step waits with its key, and
`depends.py ask`, which autopilot.yml's "May it start" and the sweep's
start pass run on that step, posts one `dx-autopilot-stop` question while
the board's `dependency_asked` holds the same key. The answer flow applies
`go on` and `drop` (`depends.py answered`)."""
import importlib.util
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
    # The question it answers goes with it: depends.py acts only on its own.
    assert 'QUESTION="$question"' in answer and "select(.id == $s)" in answer


def question():
    spec = importlib.util.spec_from_file_location("depends", DEPENDS)
    dep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dep)
    return dep.ask_text("it depends on #7, closed as not planned", "whoever decides here")


def test_the_answer_goes_on_without_it_or_drops_it(tmp_path):
    (tmp_path / "body.md").write_text("### Problem\n\nx\n", encoding="utf-8")
    e = env(tmp_path, QUESTION=question())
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


def asked(e):
    subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "state", "set", 'dependency_asked="o/r#7"'], env=e, capture_output=True, text=True)


def changes(tmp_path):
    return [c for c in calls(tmp_path) if c[0] in ("PATCH", "DELETE", "POST")]


def test_an_answer_to_another_question_changes_nothing(tmp_path):
    """The review of #1394: "drop the second column", a decider's answer to
    another question of the autopilot, closed the issue."""
    (tmp_path / "body.md").write_text("### Problem\n\nx\n", encoding="utf-8")
    other = "<!-- dx-autopilot-stop -->\n**The autopilot waits for a decision:** which column?\n"
    for q, answer in ((other, "drop"), (question(), "drop the second column"), (question(), "We go on with the plan, drop nothing")):
        e = env(tmp_path, QUESTION=q)
        asked(e)
        ran = subprocess.run([sys.executable, str(DEPENDS), "answered"], env={**e, "ANSWER": answer}, capture_output=True, text=True)
        assert ran.returncode == 0, ran.stderr
        assert not changes(tmp_path), (q, answer)


def test_a_stale_question_changes_nothing_and_is_cleared(tmp_path):
    """The blocker closed as completed after the question: `drop` is stale."""
    (tmp_path / "body.md").write_text("### Problem\n\nx\n", encoding="utf-8")
    e = env(tmp_path, QUESTION=question())
    api = json.loads(open(e["DX_API_FIXTURE"]).read())
    done = {**api["repos/o/r/issues/7"], "state_reason": "completed"}
    api.update({"repos/o/r/issues/7": done, "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [done]})
    open(e["DX_API_FIXTURE"], "w").write(json.dumps(api))
    asked(e)
    ran = subprocess.run([sys.executable, str(DEPENDS), "answered"], env={**e, "ANSWER": "drop"}, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert not changes(tmp_path)
    left = subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "state", "get", "dependency_asked"], env=e, capture_output=True, text=True)
    assert not json.loads(left.stdout or "null")


def test_a_question_that_cannot_be_posted_is_not_recorded(tmp_path):
    """The review of #1394: `ask` records the question on the board before
    it posts it, and clears it when the post fails, so the sweep asks
    again and never posts one the board does not hold."""
    e = env(tmp_path)
    api = json.loads(open(e["DX_API_FIXTURE"]).read())
    api["POST repos/o/r/issues/5/comments"] = None
    open(e["DX_API_FIXTURE"], "w").write(json.dumps(api))
    step_ = {"action": "wait", "for": "dependency", "ask": "o/r#7", "why": "#7 was closed as not planned"}
    ran = subprocess.run([sys.executable, str(DEPENDS), "ask"], env={**e, "STEP": json.dumps(step_)}, capture_output=True, text=True)
    assert ran.returncode == 2
    got = subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "state", "get", "dependency_asked"], env=e, capture_output=True, text=True)
    assert not json.loads(got.stdout or "null")


def kept(e):
    got = subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "state", "get", "dependency_asked"], env=e, capture_output=True, text=True)
    return json.loads(got.stdout or "null")


def test_an_unreadable_blocker_is_not_a_stale_question(tmp_path):
    """The review of #1394: the answer job read a private blocker of
    another repository with the issue's own token; it read as unreadable,
    `go on` was taken for a stale question, the key cleared, nothing done,
    and the sweep asked again every hour."""
    (tmp_path / "body.md").write_text("### Problem\n\nx\n", encoding="utf-8")
    e = env(tmp_path, QUESTION=question())
    api = json.loads(open(e["DX_API_FIXTURE"]).read())
    other = {"number": 9, "id": 90009, "state": "closed", "state_reason": "not_planned", "repository_url": "https://api.github.com/repos/o/x"}
    api["repos/o/r/issues/5/dependencies/blocked_by?per_page=100"] = [other]
    api["repos/o/x"] = {"private": True}  # o/x#9 itself cannot be read with this token
    open(e["DX_API_FIXTURE"], "w").write(json.dumps(api))
    asked(e)
    for answer in ("go on", "drop"):
        ran = subprocess.run([sys.executable, str(DEPENDS), "answered"], env={**e, "ANSWER": answer}, capture_output=True, text=True)
        assert ran.returncode == 2, (ran.stdout, ran.stderr)
        assert "no blocker asks" not in ran.stdout
        assert not changes(tmp_path)
        assert kept(e) == "o/r#7"


def test_the_answer_job_reads_the_blockers_with_their_token():
    """The same review: the answer step gets DEPS_TOKEN, minted read-only
    for the repositories its relation names, as the fit's is."""
    tok = step("issue-accepted.yml", "deptoken", job="answer")
    assert tok["with"]["repositories"] == "${{ steps.deprepos.outputs.names }}"
    assert tok["with"]["permission-issues"] == "read" and "permission-contents" not in tok["with"]
    assert "depends.py repos" in step("issue-accepted.yml", "deprepos", job="answer")["run"]
    assert step("issue-accepted.yml", "answer", job="answer")["env"]["DEPS_TOKEN"] == "${{ steps.deptoken.outputs.token }}"


def test_go_on_seals_before_it_removes(tmp_path):
    """The review of #1394: `go on` removed the blocker, then sealed; a seal
    that failed left a removal the guard put back, and the question was
    never asked again. Sealed first, a failed seal removes nothing."""
    if os.geteuid() == 0:
        import pytest
        pytest.skip("root writes into a read-only directory")
    (tmp_path / "body.md").write_text("### Problem\n\nx\n", encoding="utf-8")
    e = env(tmp_path, QUESTION=question())
    asked(e)
    seals = tmp_path / "receipts" / "issues" / "5"
    seals.mkdir(parents=True)
    seals.chmod(0o500)
    try:
        ran = subprocess.run([sys.executable, str(DEPENDS), "answered"], env={**e, "ANSWER": "go on"}, capture_output=True, text=True)
    finally:
        seals.chmod(0o700)
    assert ran.returncode == 2, (ran.stdout, ran.stderr)
    assert not [c for c in calls(tmp_path) if c[0] == "DELETE"]
    assert kept(e) == "o/r#7"
