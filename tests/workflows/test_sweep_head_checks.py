"""#1392: the hourly sweep reads the checks at the head of each open
autopilot pull request, every attempt, and gives each red, cancelled or
absent one a next step, from GitHub's history at that head alone: a re-run,
a fix round, a note that it passed the second time, or nothing when it
cannot be read. Pure `head_check_steps` and `head_steps_step`, and the
sweep's wiring in autopilot-sweep.yml."""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_head_checks", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(i, name="unit", conclusion="cancelled", log="Run npm test\n##[error]The operation was canceled.", **kw):
    got = {"id": i, "name": name, "status": "completed", "conclusion": conclusion, "app": "github-actions", "run_id": 900 + i,
           "url": f"https://github.com/o/r/actions/runs/{900 + i}/job/{i}", "started_at": "2026-12-20T10:00:00Z",
           "completed_at": "2026-12-20T10:30:00Z", "log": log}
    got.update(kw)
    return got


PR = {"number": 7, "isDraft": False, "mergeStateStatus": "BLOCKED", "labels": [{"name": "autopilot"}], "author": {"login": "dilux-bot"},
      "headRefOid": "abc"}


def test_c1_a_cancelled_required_check_runs_again():
    ap = autopilot()
    steps = ap.head_check_steps(["unit"], [run(1)], [])
    assert [(s["step"], s["target"], s["id"], s["check"]) for s in steps] == [("rerun", "job", 1, "unit")]
    # Twice more at the same head: the first run and two more.
    assert ap.head_check_steps(["unit"], [run(1), run(2)], [])[0]["step"] == "rerun"
    # A cancelled one whose log shows a test that failed is a failed one.
    failed = ap.head_check_steps(["unit"], [run(1, log="FAILED tests/test_x.py::test_y - AssertionError")], [])
    assert failed[0]["step"] == "rerun" and "failed" in failed[0]["why"]
    # A green check, or one still running, asks for nothing.
    assert ap.head_check_steps(["unit"], [run(1, conclusion="success")], []) == []
    assert ap.head_check_steps(["unit"], [run(1, status="in_progress", conclusion=None)], []) == []


def test_c1_the_sweep_answers_rerun_with_no_person():
    ap = autopilot()
    steps = ap.head_check_steps(["unit"], [run(1)], [])
    what, why = ap.sweep_step(PR, [], head_steps=steps)
    assert what == "rerun" and "unit" in why
    # Never in the merge queue, which retries on its own, nor under a person's stop.
    assert ap.sweep_step(dict(PR, isInMergeQueue=True), [], head_steps=steps)[0] == ""
    assert ap.sweep_step(dict(PR, labels=[{"name": "autopilot"}, {"name": "needs-human"}]), [], head_steps=steps)[0] == ""


def test_c1_the_rerun_is_posted_once_per_job():
    ap = autopilot()
    calls = []
    steps = ap.head_check_steps(["unit", "e2e"], [run(1), run(2, name="e2e")], [])
    assert ap.head_checks_apply("o/r", 7, 3, "abc", steps + steps, call=lambda *a: calls.append(a) or "", board=lambda *a, **k: None) == []
    assert calls == [("api", "-X", "POST", "repos/o/r/actions/jobs/1/rerun"), ("api", "-X", "POST", "repos/o/r/actions/jobs/2/rerun")]


def test_c1_the_sweep_reads_the_head_and_reruns():
    run = step("autopilot-sweep.yml", "Bring each one in step")["run"]
    assert "autopilot.py head-checks" in run and "head_steps: $head_steps" in run
    case = re.search(r"^ +rerun\)\n(.*?);;", run, re.S | re.M)
    assert case, "the sweep acts on `rerun`"
    # Never under the issue's autopilot run (rule 13), then posted.
    assert re.search(r"runs-busy.*head-checks .*--apply", case.group(1), re.S)


def test_the_reads_go_to_github_with_every_attempt():
    ap = autopilot()
    seen = []

    def read(*args):
        seen.append(args[1])
        if "rules/branches" in args[1]:
            return json.dumps([[{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "unit"}]}}]])
        if args[1].endswith("branches/main"):
            return json.dumps({"protection": {"required_status_checks": {"contexts": ["e2e"]}}})
        if "check-runs" in args[1]:
            return json.dumps([{"check_runs": [{"id": 5, "name": "unit", "status": "completed", "conclusion": "cancelled", "app": {"slug": "github-actions"},
                                                "details_url": "https://github.com/o/r/actions/runs/77/job/5", "html_url": "u"}]}])
        if "actions/runs?" in args[1]:
            return json.dumps([{"workflow_runs": []}])
        if args[1].endswith("/logs"):
            return "##[error]The operation was canceled."
        raise RuntimeError("unexpected")

    required, runs, busy = ap.read_head_checks("o/r", "abc", "main", read=read)
    assert required == ["e2e", "unit"] and runs[0]["run_id"] == 77 and runs[0]["log"] and busy == []
    assert any("filter=all" in s for s in seen)


TIMED_OUT = "Run npm run e2e\n##[error]The job running on runner r1 has exceeded the maximum execution time of 30 minutes."
WORKFLOW = """on: pull_request
jobs:
  e2e:
    name: e2e
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps: []
  unit:
    runs-on: ubuntu-latest
    steps: []
"""


def test_c2_three_times_out_of_time_is_a_fix_round_with_its_limit_and_time():
    ap = autopilot()
    tries = [run(i, name="e2e", conclusion="timed_out", log=TIMED_OUT, limit=30) for i in (1, 2, 3)]
    assert ap.head_check_steps(["e2e"], tries[:2], [])[0]["step"] == "rerun"
    steps = ap.head_check_steps(["e2e"], tries, [])
    fix = steps[0]
    assert (fix["step"], fix["check"], fix["limit"], fix["minutes"], fix["conclusion"]) == ("fix", "e2e", 30, 30, "timed_out")
    assert "e2e" in fix["why"] and "30 min" in fix["why"]
    # The sweep asks for the round, whatever main did, and writes the red
    # checks on the issue's board for it to read.
    what, why = ap.sweep_step(PR, [], head_steps=steps)
    assert what == "continue" and why.startswith("red at its head after its re-runs")
    written = {}
    ap.head_checks_apply("o/r", 7, 3, "abc", steps, call=lambda *a: "", board=lambda repo, n, *a, **k: written.update({n: k}))
    assert written[3]["red_checks"] == [{"check": "e2e", "url": tries[2]["url"], "conclusion": "timed_out", "limit": 30, "minutes": 30}]
    assert written[3]["red_checks_head"] == "abc" and "exceeded the maximum execution time" in written[3]["red_checks_log"]
    # A continue already asked for is not asked again.
    assert ap.sweep_step(PR, ["autopilot:continue"], head_steps=steps)[0] == ""


def test_c2_the_limit_is_read_from_the_workflow():
    ap = autopilot()
    assert ap.job_limit(WORKFLOW, "e2e") == 30
    assert ap.job_limit(WORKFLOW, "ci / e2e") == 30
    assert ap.job_limit(WORKFLOW, "unit") == 360
    assert ap.job_limit(WORKFLOW, "lint") is None and ap.job_limit(": not yaml [", "e2e") is None


def test_c2_the_sweep_writes_the_red_checks_before_the_continue():
    run_ = step("autopilot-sweep.yml", "Bring each one in step")["run"]
    assert re.search(r'"red at its head after its re-runs"\*\) free=false; heads=true', run_)
    assert re.search(r'heads" = true.*head-checks .*--apply.*--add-label "autopilot:continue"', run_, re.S)


def test_c3_a_failed_check_runs_once_more_and_passing_goes_on_named_on_the_board(monkeypatch):
    ap = autopilot()
    failed = run(1, conclusion="failure", log="FAILED tests/test_x.py::test_y")
    steps = ap.head_check_steps(["unit"], [failed], [])
    assert [(s["step"], s["id"]) for s in steps] == [("rerun", 1)]
    passed = run(2, conclusion="success", log=None)
    steps = ap.head_check_steps(["unit"], [failed, passed], [])
    assert [(s["step"], s["failed_url"], s["url"]) for s in steps] == [("passed-second", failed["url"], passed["url"])]
    # It goes on: the sweep starts nothing for it.
    what, _ = ap.sweep_step(PR, [], head_steps=steps)
    assert what != "continue" and what != "rerun"
    written = {}
    ap.head_checks_apply("o/r", 7, 3, "abc", steps, call=lambda *a: "", board=lambda repo, n, *a, **k: written.update({n: (a, k)}))
    assert written[7] == (("pr",), {"passed_second": [{"check": "unit", "failed_url": failed["url"], "url": passed["url"]}],
                                    "passed_second_head": "abc"})
    w = load_waiting()
    board = {"passed_second": [{"check": "unit", "failed_url": failed["url"], "url": passed["url"]}], "passed_second_head": "abc"}
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: (board, True))
    item = {"number": 7, "url": "https://github.com/o/r/pull/7", "isDraft": False, "author": {"login": "dilux-bot"},
            "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []},
            "commits": {"nodes": [{"commit": {"oid": "abc", "statusCheckRollup": {"state": "SUCCESS"}}}]}}
    note = w.waits_of(item, ["boss"])["what"]
    assert "`unit` passed only the second time" in note and failed["url"] in note and passed["url"] in note
    # At a later head, the note goes.
    item["commits"]["nodes"][0]["commit"]["oid"] = "def"
    assert "second time" not in w.waits_of(item, ["boss"])["what"]


def load_waiting():
    spec = importlib.util.spec_from_file_location("waiting_head_checks", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c4_a_check_that_failed_twice_starts_a_fix_round_with_its_output():
    ap = autopilot()
    out = "FAILED tests/test_x.py::test_y - AssertionError: expected 3, got 2"
    tries = [run(1, conclusion="failure", log=out), run(2, conclusion="failure", log=out)]
    steps = ap.head_check_steps(["unit"], tries, [])
    assert [(s["step"], s["check"], s["output"]) for s in steps] == [("fix", "unit", out)]
    assert ap.sweep_step(PR, [], head_steps=steps)[0] == "continue"
    # A draft too: its red check is no longer left to a run that does not come.
    assert ap.sweep_step(dict(PR, isDraft=True), [], head_steps=steps)[0] == "continue"
    written = {}
    ap.head_checks_apply("o/r", 7, 3, "abc", steps, call=lambda *a: "", board=lambda repo, n, *a, **k: written.update({n: k}))
    assert out in written[3]["red_checks_log"] and tries[1]["url"] in written[3]["red_checks_log"]
    # A log that cannot be read cannot tell whether a test failed: a
    # cancelled check with no log is a failed one, never re-run past two.
    unread = [run(1, log=None), run(2, log=None)]
    assert ap.head_check_steps(["unit"], unread, [])[0]["step"] == "fix"


def test_c10_checks_that_cannot_be_read_start_nothing_and_the_log_says_why():
    ap = autopilot()
    for required, runs, busy, what in ((None, [run(1)], [], "required checks"), (["unit"], None, [], "check runs"),
                                       (["unit"], [run(1)], None, "workflow runs")):
        steps = ap.head_check_steps(required, runs, busy)
        assert [s["step"] for s in steps] == ["unreadable"] and what in steps[0]["why"]
        got, why = ap.sweep_step(PR, [], head_steps=steps)
        assert got == "" and "could not be read" in why and "nothing starts" in why
        # Not even what main's move or an idle draft would have started.
        assert ap.sweep_step(dict(PR, mergeStateStatus="BEHIND", isDraft=True), [], head_steps=steps)[0] == ""
    # A check of another app (or a status) that bears a required name is
    # not counted: nothing starts for it.
    spoof = ap.head_check_steps(["unit"], [run(1, app="some-app", conclusion="success")], [])
    assert spoof[0]["step"] == "unreadable" and "`unit`" in spoof[0]["why"]
    # The reads that fail give None, never an empty list read as "none".
    def broken(*args):
        raise RuntimeError("HTTP 502")
    assert ap.read_head_checks("o/r", "abc", "main", read=broken) == (None, None, None)


def test_c10_the_sweep_reads_a_failed_head_checks_as_unreadable():
    run_ = step("autopilot-sweep.yml", "Bring each one in step")["run"]
    assert re.search(r"head-checks \"\$\(jq -r \.headRefOid <<<\"\$pr\"\)\"\) \\\s*\|\| head_steps='\[\{\"step\": \"unreadable\"", run_)


def wf(i, status="completed", conclusion="cancelled", attempt=1):
    return {"id": i, "status": status, "conclusion": conclusion, "run_attempt": attempt, "url": f"https://github.com/o/r/actions/runs/{i}"}


def test_c11_a_required_check_absent_at_the_head_runs_again_as_a_cancelled_one():
    ap = autopilot()
    # The whole run was cancelled before any job: no check run of `unit`.
    steps = ap.head_check_steps(["unit", "e2e"], [run(1, name="lint", conclusion="success")], [wf(77)])
    assert {(s["step"], s["target"], s["id"]) for s in steps} == {("rerun", "run", 77)}
    assert ap.sweep_step(PR, [], head_steps=steps)[0] == "rerun"
    calls = []
    ap.head_checks_apply("o/r", 7, 3, "abc", steps, call=lambda *a: calls.append(a) or "", board=lambda *a, **k: None)
    # Re-run as a run, once, not job by job.
    assert calls == [("api", "-X", "POST", "repos/o/r/actions/runs/77/rerun")]
    # Something queued or running may still bring it: nothing yet.
    assert ap.head_check_steps(["unit"], [], [wf(77), wf(78, status="in_progress", conclusion=None)]) == []
    # Its run's third attempt still brought nothing: a fix round, as a cancelled one.
    assert ap.head_check_steps(["unit"], [], [wf(77, attempt=3)])[0]["step"] == "fix"


def test_the_gates_and_a_model_limited_review_are_not_rerun_by_the_sweep():
    ap = autopilot()
    # The review refused for the model's usage limit: a failed check with
    # no test line. It waits for the reset (#1330), never a re-run here.
    review = run(1, name="review / Claude review", conclusion="failure", log="the model's usage limit\n##[error]Process completed with exit code 1.")
    assert ap.head_check_steps(["review / Claude review"], [review], []) == []
    assert ap.head_check_steps([], [run(2, name="conventions / Conventions"), run(3, name="test-first / Test first")], []) == []
    # A board that waits for the model's reset asks for nothing from the head's checks.
    steps = ap.head_check_steps(["unit"], [run(1)], [])
    assert ap.sweep_step(PR, [], head_steps=steps)[0] == "rerun"
    limited = {"model_limited": {"reset": 1, "job": "review", "run": 55}}
    assert ap.head_steps_step(steps, PR, ["autopilot"], [], limited) == ("", "")
    assert ap.sweep_step(PR, [], head_steps=steps, pr_board=limited)[0] != "rerun"
    fix = ap.head_check_steps(["unit"], [run(1, conclusion="failure", log="FAILED x"), run(2, conclusion="failure", log="FAILED x")], [])
    assert ap.sweep_step(PR, [], head_steps=fix, pr_board=limited)[0] != "continue"


# #1651: the engine's own verdict, which dilux-gate posts and the branch
# requires (org.yml `identities.gate`), is no check a re-run or a round of
# the pull request brings.
def verdict(i=90, conclusion="failure", app="dilux-gate"):
    return run(i, name="Merge verdict", conclusion=conclusion, app=app, run_id=None, log=None)


def test_1651_c1_the_engines_verdict_does_not_hide_a_red_check():
    ap = autopilot()
    red = run(1, conclusion="failure", log="FAILED tests/test_x.py::test_y - AssertionError")
    again = dict(red, id=2)
    required = ["Merge verdict", "unit"]
    for concl in ("failure", "success"):
        for runs, want in (([red], "rerun"), ([red, again], "fix")):
            alone = ap.head_check_steps(["unit"], runs, [])
            assert ap.head_check_steps(required, [verdict(conclusion=concl)] + runs, []) == alone
            assert [(s["step"], s["check"]) for s in alone] == [(want, "unit")]
            assert ap.sweep_step(PR, [], head_steps=alone)[0] == {"rerun": "rerun", "fix": "continue"}[want]


def test_1651_c2_the_engines_verdict_alone_starts_nothing():
    ap = autopilot()
    green = run(1, conclusion="success")
    dead = [{"id": 5, "status": "completed", "conclusion": "cancelled", "run_attempt": 1}]
    for runs in ([green, verdict()], [green]):
        for busy in ([], dead):
            assert ap.head_check_steps(["Merge verdict", "unit"], runs, busy) == []


def test_1651_c3_another_apps_required_check_is_still_unreadable():
    ap = autopilot()
    red = run(1, conclusion="failure")
    for other in (verdict(app="someone-else"), run(91, name="lint", app="someone-else")):
        steps = ap.head_check_steps(["Merge verdict", "lint", "unit"], [verdict(), other, red], [])
        assert [(s["step"], s["check"]) for s in steps] == [("unreadable", other["name"])]
        assert "nothing starts" in steps[0]["why"]
