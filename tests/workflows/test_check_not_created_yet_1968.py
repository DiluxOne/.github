"""#1968: a required check with no check run at the head waits while another
workflow run of the head may still create it (a job with `needs`), and is a
person's otherwise. What tests/repro/test_issue_1968.py does not cover: which
runs count (every one not finished; never the decision's own or another
event's), each way G7 names a check that has no run, what the board says of the
wait, a mix with a failed check, and that the decide step of auto-merge.yml
writes the fields the decision reads."""
import importlib.util
import json
import shlex
import sys
from pathlib import Path

import pytest
import yaml

from steps import run, step

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
PIPELINE, LINT = "pipeline", "lint"
WAIT = "waits for a required check: "
OWN = "100"  # steps.run's GITHUB_RUN_ID


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1968_runs", "autopilot.py")
mm = load("merge_method_1968_runs", "merge-method.py")
wt = load("waiting_1968_runs", "waiting.py")
PRODUCT = f"{ap.org.ORG}/plugin"
# Two criteria: `pipeline` runs the test of C1, `lint` the test of C2.
BODY = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text(encoding="utf-8"))["bodies"]["bug-by-person-merges"].replace(
    "\n### Criticality", "- C2: Given the footer, when the linter reads it, then it passes.\n\n### Criticality") + (
    "\n### Spec: approach\n\nFix the word.\n\n### Spec: files\n\n- footer.md\n\n### Spec: tests\n\n"
    "- C1 → tests/test_footer.py\n- C2 → checks/test_lint.py\n")
FILES = ["footer.md", "tests/test_footer.py", "checks/test_lint.py"]


def a_run(**over):
    return {"id": 4242, "path": ".github/workflows/pipeline.yml", "check_suite_id": 8, "status": "in_progress", "event": "pull_request", **over}


def lines(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def evidence(tmp_path, runs_file, lint="success", test_first=True):
    """check_evidence as the decide step calls it: `pipeline` has no check
    run at the head, "Test first" passed, `lint` concluded LINT (None: it
    is still running). With TEST_FIRST False, "Test first" has no check run
    either, and it is the check that runs the test of C1."""
    row = lambda name, n, conclusion: {"name": name, "status": "completed" if conclusion else "in_progress", "conclusion": conclusion,  # noqa: E731
                                       "id": n, "started_at": "2026-12-30T15:40:00Z", "check_suite": {"id": 7}}
    env = {"HEAD_CHECKS": lines(tmp_path / "checks", [row(ap.TEST_FIRST_CHECK, 1, "success")] * test_first + [row(LINT, 2, lint)]),
           "REQUIRED_CHECKS": lines(tmp_path / "required", [{"type": "required_status_checks", "parameters": {"required_status_checks": [
               {"context": c} for c in (PIPELINE, LINT, ap.TEST_FIRST_CHECK)]}}]),
           "HEAD_RUNS": str(runs_file), "TITLE": "fix: the word", "HEAD": SHA, "GITHUB_RUN_ID": OWN}
    got = ap.check_evidence(env, PRODUCT)
    got["decl"] = {"tests": [{"paths": ["tests/test_*.py"], "check": PIPELINE if test_first else ap.TEST_FIRST_CHECK}, {"paths": ["checks/test_*.py"], "check": LINT}]}
    return got


def decide(ev):
    policy = ap.autonomy.merge(ap.autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, PRODUCT)
    return ap.decide(policy, BODY, "low", "low", "false", "true", FILES, FILES, "", ap.BOT, ap.LANE, issue_type="Bug",
                     criteria_verdict={"C1": True, "C2": True}, widening=[], **ev)


def why_of(tmp_path, runs, **kw):
    merges, why = decide(evidence(tmp_path, lines(tmp_path / "runs", runs), **kw))
    assert merges is False, "a check that has not run never merges"
    return why


@pytest.mark.parametrize("status", ["queued", "waiting", "requested", "pending", "in_progress"])
def test_another_run_of_the_head_not_finished_is_a_wait(tmp_path, status):
    assert why_of(tmp_path, [a_run(id=int(OWN)), a_run(status=status)]) == f"{WAIT}`{PIPELINE}` at {SHA}"


def test_test_first_itself_with_no_run_is_the_check_it_waits_for(tmp_path):
    assert why_of(tmp_path, [a_run()], test_first=False) == f"{WAIT}`{ap.TEST_FIRST_CHECK}` at {SHA}"


def test_pending_names_reads_test_first_s_own_sentence_only_when_it_did_not_run():
    said = f"C1: `tests/test_footer.py` did not pass in `{ap.TEST_FIRST_CHECK}` (%s at {SHA}) (G6)"
    assert mm.pending_names(said % "did not run", not_run=True) == [ap.TEST_FIRST_CHECK]
    assert mm.pending_names(said % "did not run") is None
    assert mm.pending_names(said % "concluded failure", not_run=True) is None


def on_the_board(monkeypatch, why):
    """The board `merge-method.py wait` writes for WHY, over one where an
    earlier decision asked a person."""
    board = {"person_merges": "C1: x", "person_merges_head": SHA}

    def write(repo, pr, *pairs):
        for key, _, value in (p.partition("=") for p in pairs):
            board.pop(key, None)
            if value:
                board[key] = json.loads(value)
        return True, ""
    monkeypatch.setattr(mm, "board", write)
    assert mm.wait(PRODUCT, 9, SHA, why) == 0
    return board


def shown(monkeypatch, board, nodes, more=False):
    """(what, whom) the waiting view shows for that board and those check
    runs of the head; MORE: not every one of them was read."""
    monkeypatch.setattr(wt, "board_of", lambda item, read_all=None: (board, True))
    state = "PENDING" if any(n["status"] != "COMPLETED" for n in nodes) else "SUCCESS"
    return wt.blocker_of({"labels": {"nodes": [{"name": "autopilot"}]}, "author": {"login": ap.BOT}, "isDraft": False,
                          "closingIssuesReferences": {"nodes": []}, "reviewThreads": {"nodes": []},
                          "commits": {"nodes": [{"commit": {"oid": SHA, "statusCheckRollup": {"state": state, "contexts": {
                              "pageInfo": {"hasNextPage": more}, "nodes": nodes}}}}]}})


def check_run(name, status="COMPLETED"):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": "SUCCESS" if status == "COMPLETED" else None}


def test_the_board_names_the_check_it_waits_for_and_no_person(tmp_path, monkeypatch, capsys):
    board = on_the_board(monkeypatch, why_of(tmp_path, [a_run()]))
    said = capsys.readouterr().out
    assert f"`{PIPELINE}`" in said and "A human merges" not in said and "@" not in said
    assert board["check_wait"] == [PIPELINE] and board["check_wait_head"] == SHA and board["decision"] == "wait"
    assert "person_merges" not in board
    names_it = (wt.CHECK_WAIT.format(names=f"`{PIPELINE}`"), wt.CHECKS)
    # Every check that exists is green, and the awaited one does not exist yet.
    assert shown(monkeypatch, board, [check_run(LINT)]) == names_it
    assert shown(monkeypatch, board, []) == names_it
    assert shown(monkeypatch, board, [check_run(LINT), check_run(PIPELINE, "QUEUED")]) == names_it
    # It finished: the next sweep's. Not every check read: nothing is said to be missing.
    finished = (wt.CHECK_WAIT_SWEEP, wt.AUTOPILOT)
    assert shown(monkeypatch, board, [check_run(LINT), check_run(PIPELINE)]) == finished
    assert shown(monkeypatch, board, [check_run(LINT)], more=True) == finished


@pytest.mark.parametrize("runs", [
    pytest.param([], id="no run read"),
    pytest.param([a_run(id=int(OWN))], id="the decision's own run"),
    pytest.param([a_run(event="push"), a_run(event="workflow_dispatch")], id="another event"),
    pytest.param([a_run(status="completed")], id="finished"),
    pytest.param([{"path": "p", "check_suite_id": 8}], id="a row without the new fields"),
    pytest.param([a_run(id=None)], id="a row without its id"),
    pytest.param([a_run(status=None)], id="a row without its status"),
    pytest.param([a_run(event=None)], id="a row without its event"),
])
def test_no_other_run_going_is_a_person_s_as_before(tmp_path, runs):
    assert why_of(tmp_path, runs) == f"C1: `{PIPELINE}` did not run at {SHA} (G6)"


@pytest.mark.parametrize("conclusion", ["failure", "skipped"])
def test_a_check_that_failed_or_was_skipped_beside_it_is_refused_whatever_runs(tmp_path, conclusion):
    assert why_of(tmp_path, [a_run()], lint=conclusion) == (
        f"C1: `{PIPELINE}` did not run at {SHA}; C2: `{LINT}` concluded {conclusion} at {SHA} (G6)")


@pytest.mark.parametrize("conclusion", ["failure", "skipped"])
def test_a_failed_check_beside_test_first_with_no_run_is_refused_whatever_runs(tmp_path, conclusion):
    why = why_of(tmp_path, [a_run()], lint=conclusion, test_first=False)
    assert why == (f"C1: `tests/test_footer.py` did not pass in `{ap.TEST_FIRST_CHECK}` (did not run at {SHA}); "
                   f"C2: `{LINT}` concluded {conclusion} at {SHA} (G6)")
    # The round of the autopilot it goes to, as before: a test that is red.
    assert ap.fixable_refusal(why) == "test-red"


def test_test_first_with_no_run_and_no_other_run_going_is_refused_as_before(tmp_path):
    ended = [a_run(id=int(OWN)), a_run(status="completed")]
    assert why_of(tmp_path, ended, test_first=False) == (
        f"C1: `tests/test_footer.py` did not pass in `{ap.TEST_FIRST_CHECK}` (did not run at {SHA}) (G6)")


def test_with_no_other_run_going_a_person_is_asked_and_the_board_says_why(tmp_path, monkeypatch, capsys):
    why = why_of(tmp_path, [a_run(id=int(OWN)), a_run(status="completed")])
    # No round of the autopilot takes it, so the decide step asks a person.
    assert ap.fixable_refusal(why) == ""
    said = {}
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (said.update(p.split("=", 1) for p in pairs), (True, ""))[1])
    monkeypatch.setattr(mm, "read_board", lambda repo, pr: ({}, True))
    assert mm.person(PRODUCT, 9, SHA, why) == 0
    assert "A human merges this one: " in capsys.readouterr().out
    assert json.loads(said["person_merges"]) == why and said["decision"] == '"person"'


def test_a_pending_check_beside_it_waits_for_both_and_only_while_a_run_is_going(tmp_path):
    assert why_of(tmp_path, [a_run()], lint=None) == f"{WAIT}`{PIPELINE}`, `{LINT}` at {SHA}"
    assert why_of(tmp_path, [a_run(status="completed")], lint=None) == (
        f"C1: `{PIPELINE}` did not run at {SHA}; C2: `{LINT}` is pending at {SHA} (G6)")


def test_decide_without_runs_going_is_as_before(tmp_path):
    ev = evidence(tmp_path, lines(tmp_path / "runs", [a_run()]))
    ev.pop("runs_going", None)
    assert decide(ev) == (False, f"C1: `{PIPELINE}` did not run at {SHA} (G6)")


# The decide step of auto-merge.yml, run as written, with the organisation's
# scripts stood in: its own `jq` on the API's answer writes HEAD_RUNS.
FAKE = """import os, sys
sub = sys.argv[1] if len(sys.argv) > 1 else ""
if sub == "closing-issue":
    print("7")
elif sub == "decide":
    print("waits for a required check: `pipeline` at " + os.environ["HEAD"])
    sys.exit(1)
elif sub == "lane":
    print("x")
"""
PR_VIEW = {"closingIssuesReferences": [{"number": 7}], "author": {"login": "app/dilux-bot"}, "labels": [{"name": "autopilot"}],
           "body": "## What changes\n\nCloses #7.\n", "headRefName": "fix/7-the-word", "isCrossRepository": False}


def decide_step(tmp_path, runs_answer):
    """The decide step run with gh stood in; RUNS_ANSWER, in shell, is what
    it does when asked for the workflow runs of the head."""
    scripts = tmp_path / "temp" / "central" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("autopilot.py", "receipts.py", "merge-method.py", "credits.py", "repro-lane.py"):
        (scripts / name).write_text(FAKE, encoding="utf-8")
    view = shlex.quote(json.dumps(PR_VIEW))
    gh = ('q=""; prev=""; for a in "$@"; do [ "$prev" = --jq ] && q=$a; prev=$a; done\n'
          'case "$*" in\n'
          f"  'pr view '*'--json closingIssuesReferences --jq'*) printf '%s' {view} | jq -r \"$q\" ;;\n"
          "  'pr view '*'--json state'*) echo OPEN ;;\n"
          f"  'pr view '*closingIssuesReferences*) printf '%s' {view} ;;\n"
          f"  *'/actions/runs?head_sha='*) {runs_answer} ;;\n"
          "esac")
    ran = run(step("auto-merge.yml", "autopilot", job="decide"), tmp_path, central=False, stubs={"gh": gh, "git": ":", "sleep": ":"},
              env={"LABELS": "autopilot", "AUTHOR": ap.BOT, "DX_BOT_LOGIN": ap.BOT, "DX_BOT_APP": "dilux-bot", "PR": "9", "HEAD": SHA,
                   "BASE": "b" * 40, "BASE_REF": "main", "TITLE": "fix: x", "GH_TOKEN": "t", "CHECKS_TOKEN": "t", "ROUND_TOKEN": "t",
                   "DESCRIPTION_MISMATCH": "false", "REPRO_RUN": "", "REPRO_RUN_ISSUE": ""})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran.temp / "head-runs"


def test_the_decide_step_keeps_what_the_decision_reads_of_a_run(tmp_path):
    api = {"total_count": 2, "workflow_runs": [
        a_run(id=int(OWN), path=".github/workflows/pull-request.yml", head_sha=SHA, name="own", conclusion=None),
        a_run(head_sha=SHA, name="pipeline", conclusion=None)]}
    written = decide_step(tmp_path, f"printf '%s' {shlex.quote(json.dumps(api))}")
    assert ap.read_json_lines(written) == [a_run(id=int(OWN), path=".github/workflows/pull-request.yml"), a_run()]
    merges, why = decide(evidence(tmp_path, written))
    assert merges is False and why == f"{WAIT}`{PIPELINE}` at {SHA}"


@pytest.mark.parametrize("answer", [
    pytest.param("echo 'HTTP 502: Bad Gateway' >&2; exit 1", id="the call fails"),
    pytest.param("printf '%s' '{\"message\": \"Not Found\"}'", id="an answer with no runs"),
    pytest.param("printf '%s' '<html>'", id="an answer that is no JSON"),
])
def test_runs_of_the_head_that_cannot_be_read_are_none_going_and_a_person_s(tmp_path, answer):
    merges, why = decide(evidence(tmp_path, decide_step(tmp_path, answer)))
    assert merges is False and why == f"C1: `{PIPELINE}` did not run at {SHA} (G6)"


def test_a_file_of_runs_missing_or_broken_is_none_going(tmp_path):
    cut = tmp_path / "cut"
    cut.write_text(json.dumps(a_run()) + "\n" + '{"id": 1, "status', encoding="utf-8")
    for unread in (tmp_path / "missing", cut):
        assert decide(evidence(tmp_path, unread)) == (False, f"C1: `{PIPELINE}` did not run at {SHA} (G6)")
