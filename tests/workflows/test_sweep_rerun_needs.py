"""#1448: a red job re-run alone (`jobs/<id>/rerun`) re-runs the jobs that
need it, never the jobs it needs: an aggregating `test` that needs `unit`
and `e2e`, re-run alone, reads the old cancelled `e2e` again and fails for
nothing. Now the sweep reads the job's `needs:` from the workflow at the
head, and a red job one of whose needed jobs did not succeed goes through
its run's `rerun-failed-jobs`."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1448", "autopilot.py")

WORKFLOW = """
name: CI
on: pull_request
jobs:
  unit:
    runs-on: ubuntu-latest
    steps: [{run: "true"}]
  e2e:
    name: e2e
    runs-on: ubuntu-latest
    steps: [{run: "true"}]
  lint:
    runs-on: ubuntu-latest
    steps: [{run: "true"}]
  test:
    if: always()
    needs: [unit, e2e]
    runs-on: ubuntu-latest
    steps: [{run: "true"}]
"""

CANCELLED_LOG = "Run npm run e2e\n##[error]The operation was canceled."


def check(name, id, conclusion, run=77, log="##[error]Process completed with exit code 1.", **kw):
    got = {"id": id, "name": name, "status": "completed", "conclusion": conclusion, "app": ap.ACTIONS_APP, "run_id": run,
           "url": f"https://github.com/o/r/actions/runs/{run}/job/{id}", "started_at": None, "completed_at": None,
           "log": log, "limit": None}
    got.update(kw)
    return got


def apply(steps, refuse=None):
    """The paths head_checks_apply posts for STEPS, what it says failed and
    what it writes on the boards."""
    posted, boards = [], []

    def call(*args):
        path = args[-1]
        posted.append(path.removeprefix("repos/o/r/actions/"))
        for end, error in (refuse or {}).items():
            if path.endswith(end):
                raise RuntimeError(error)
        return ""

    failed = ap.head_checks_apply("o/r", 5, 7, "a" * 40, steps, call=call,
                                  board=lambda repo, n, *a, **k: boards.append((n, a, k)))
    return posted, failed, boards


def test_c1_job_needs_reads_the_needed_jobs():
    job_needs = getattr(ap, "job_needs", None)
    assert job_needs is not None, "autopilot.py has no job_needs"
    assert job_needs(WORKFLOW, "test") == ["unit", "e2e"]
    assert job_needs(WORKFLOW, "lint") == []


def test_c1_a_red_job_whose_needed_job_was_cancelled_reruns_the_runs_failed_jobs():
    # `e2e` re-runnable (its own step) or past its tries (a fix step): either
    # way `test` goes through the run, never alone.
    runs = [check("test", 1, "failure", needs=["unit", "e2e"]), check("unit", 2, "success", needs=[]),
            check("e2e", 3, "cancelled", log=CANCELLED_LOG)]
    steps = ap.head_check_steps([], runs, [])
    test = next(s for s in steps if s["check"] == "test")
    assert test["step"] == "rerun" and test.get("target") == "failed" and test["id"] == 77, steps
    assert test["run_url"] == "https://github.com/o/r/actions/runs/77"
    assert "did not succeed" in test["why"]
    posted, failed, _ = apply(steps)
    assert posted == ["runs/77/rerun-failed-jobs"] and failed == [], posted
    spent = [check("e2e", 3 + i, "cancelled", log=CANCELLED_LOG) for i in range(ap.CANCELLED_TRIES)]
    runs = [check("test", 1, "failure", needs=["unit", "e2e"]), check("unit", 2, "success", needs=[]), *spent]
    steps = ap.head_check_steps([], runs, [])
    posted, _, _ = apply(steps)
    assert posted == ["runs/77/rerun-failed-jobs"] and "jobs/1/rerun" not in posted, (posted, steps)


def test_c1_a_matrix_leg_of_a_needed_job_counts():
    runs = [check("test", 1, "failure", needs=["e2e"]), check("e2e (chromium)", 2, "cancelled", log=CANCELLED_LOG),
            check("e2e (firefox)", 3, "success")]
    test = next(s for s in ap.head_check_steps([], runs, []) if s["check"] == "test")
    assert test.get("target") == "failed" and test["id"] == 77


def test_c1_read_head_checks_reads_the_needs_from_the_workflow_at_the_head():
    pages = {
        "check-runs": {"total_count": 3, "check_runs": [
            {"id": i, "name": n, "status": "completed", "conclusion": c, "app": {"slug": "github-actions"},
             "details_url": f"https://github.com/o/r/actions/runs/77/job/{i}", "html_url": f"https://github.com/o/r/runs/{i}"}
            for i, n, c in ((1, "test", "failure"), (2, "unit", "success"), (3, "e2e", "cancelled"))]},
        "actions/runs": {"total_count": 1, "workflow_runs": [
            {"id": 77, "status": "completed", "conclusion": "failure", "run_attempt": 1, "html_url": "https://github.com/o/r/actions/runs/77",
             "path": ".github/workflows/ci.yml"}]},
    }
    reads = []

    def read(*args):
        path = args[1]
        reads.append(path)
        if "/contents/" in path:
            return WORKFLOW
        if path.endswith("/logs"):
            return CANCELLED_LOG
        for key, page in pages.items():
            if key in path:
                return json.dumps(page)
        return "[]" if "rules" in path else "{}"

    _, runs, _ = ap.read_head_checks("o/r", "a" * 40, "main", read=read)
    by = {r["name"]: r for r in runs}
    assert by["test"].get("needs") == ["unit", "e2e"]
    # One read of the file however many of its jobs are red.
    assert sum("/contents/" in p for p in reads) == 1, reads


def fake_read(checks, workflow=WORKFLOW, reads=None):
    """gh's stand-in for read_head_checks: CHECKS (name, id, conclusion) of
    run 77, its workflow file WORKFLOW (a RuntimeError when an exception)."""
    pages = {
        "check-runs": {"total_count": len(checks), "check_runs": [
            {"id": i, "name": n, "status": "completed", "conclusion": c, "app": {"slug": "github-actions"},
             "details_url": f"https://github.com/o/r/actions/runs/77/job/{i}", "html_url": f"https://github.com/o/r/runs/{i}"}
            for n, i, c in checks]},
        "actions/runs": {"total_count": 1, "workflow_runs": [
            {"id": 77, "status": "completed", "conclusion": "failure", "run_attempt": 1, "html_url": "https://github.com/o/r/actions/runs/77",
             "path": ".github/workflows/ci.yml"}]},
    }

    def read(*args):
        path = args[1]
        if reads is not None:
            reads.append(path)
        if "/contents/" in path:
            if isinstance(workflow, Exception):
                raise workflow
            return workflow
        if path.endswith("/logs"):
            return "##[error]Process completed with exit code 1."
        for key, page in pages.items():
            if key in path:
                return json.dumps(page)
        return "[]" if "rules" in path else "{}"

    return read


def test_c2_a_lone_red_job_is_not_read_and_needs_nothing():
    reads = []
    _, runs, _ = ap.read_head_checks("o/r", "a" * 40, "main", read=fake_read([("lint", 1, "failure"), ("unit", 2, "success")], reads=reads))
    by = {r["name"]: r for r in runs}
    assert by["lint"].get("needs") == [], by["lint"]
    assert not any("/contents/" in p for p in reads), reads
    steps = ap.head_check_steps([], runs, [])
    assert [(s["step"], s["target"], s["id"]) for s in steps] == [("rerun", "job", 1)]
    posted, failed, _ = apply(steps)
    assert posted == ["jobs/1/rerun"] and failed == []


def test_c2_a_red_job_whose_needs_all_succeeded_is_re_run_alone():
    # `deploy` was skipped: not a success, so `test`'s needs are read; they
    # all succeeded, so `test` runs again alone.
    checks = [("test", 1, "failure"), ("unit", 2, "success"), ("e2e", 3, "success"), ("deploy", 4, "skipped")]
    _, runs, _ = ap.read_head_checks("o/r", "a" * 40, "main", read=fake_read(checks))
    assert {r["name"]: r for r in runs}["test"].get("needs") == ["unit", "e2e"]
    steps = ap.head_check_steps([], runs, [])
    assert [(s["step"], s["target"], s["id"]) for s in steps] == [("rerun", "job", 1)]
    posted, failed, _ = apply(steps)
    assert posted == ["jobs/1/rerun"] and failed == []


def test_c2_two_independent_red_jobs_keep_their_own_steps():
    runs = [check("lint", 1, "failure", needs=[]), check("unit", 2, "failure", needs=[])]
    steps = ap.head_check_steps([], runs, [])
    assert [(s["target"], s["id"]) for s in steps] == [("job", 1), ("job", 2)]


def c3_steps(workflow):
    checks = [("test", 1, "failure"), ("unit", 2, "success"), ("e2e", 3, "cancelled")]
    _, runs, _ = ap.read_head_checks("o/r", "a" * 40, "main", read=fake_read(checks, workflow=workflow))
    test = {r["name"]: r for r in runs}["test"]
    assert "needs" in test and test["needs"] is None, test
    return ap.head_check_steps([], runs, [])


def test_c3_a_workflow_that_cannot_be_read_reruns_the_runs_failed_jobs():
    for workflow in (RuntimeError("gh: Not Found (HTTP 404)"), "jobs: [unclosed", "jobs:\n  other: {}\n"):
        steps = c3_steps(workflow)
        test = next(s for s in steps if s["check"] == "test")
        assert (test.get("target"), test["id"]) == ("failed", 77), (workflow, steps)
        posted, failed, _ = apply(steps)
        assert posted == ["runs/77/rerun-failed-jobs"] and failed == [], posted


def test_c3_a_templated_needed_name_reads_as_unread():
    text = "jobs:\n  e2e:\n    name: e2e ${{ matrix.browser }}\n    runs-on: x\n  test:\n    needs: e2e\n    runs-on: x\n"
    assert getattr(ap, "job_needs", lambda *a: [])(text, "test") is None
    assert getattr(ap, "job_needs", lambda *a: [])("jobs:\n  test:\n    needs: unit\n", "caller / test") is None


def test_c3_absent_needs_with_a_red_job_beside_it_go_through_the_run():
    runs = [check("test", 1, "failure"), check("e2e", 2, "cancelled", log=CANCELLED_LOG)]
    steps = ap.head_check_steps([], runs, [])
    assert {s["check"]: s.get("target") for s in steps} == {"test": "failed", "e2e": "failed"}, steps
    posted, failed, _ = apply(steps)
    assert posted == ["runs/77/rerun-failed-jobs"] and failed == []


def test_c4_the_board_names_the_run_its_red_jobs_and_the_whole_runs_failed_jobs(capsys, monkeypatch):
    runs = [check("test", 1, "failure", needs=["unit", "e2e"]), check("unit", 2, "success", needs=[]),
            check("e2e", 3, "cancelled", log=CANCELLED_LOG, needs=[])]
    posted, failed, boards = apply(ap.head_check_steps([], runs, []))
    assert posted == ["runs/77/rerun-failed-jobs"] and failed == []
    said = capsys.readouterr().out
    assert "https://github.com/o/r/actions/runs/77" in said and "`test`" in said and "the whole run's failed jobs re-run" in said, said
    url = "https://github.com/o/r/actions/runs/77"
    assert boards == [(5, ("pr",), {"reran_runs": [{"run": 77, "url": url, "jobs": ["test", "e2e"]}], "reran_runs_head": "a" * 40})], boards
    w = load("waiting_1448", "waiting.py")
    board = {"reran_runs": [{"run": 77, "url": url, "jobs": ["te`st", "e2e"]},
                            {"run": 78, "url": "https://evil.example/x", "jobs": ["x"]}], "reran_runs_head": "abc"}
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: (board, True))
    item = {"number": 5, "url": "https://github.com/o/r/pull/5", "isDraft": False, "author": {"login": "dilux-bot"},
            "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []},
            "commits": {"nodes": [{"commit": {"oid": "abc", "statusCheckRollup": {"state": "PENDING"}}}]}}
    note = w.waits_of(item, ["boss"])["what"]
    assert f"the sweep re-ran the failed jobs of the whole run {url} (red: `test`, `e2e`), as a job they need did not succeed" in note, note
    assert "evil.example" not in note
    # At a later head, the note goes.
    item["commits"]["nodes"][0]["commit"]["oid"] = "def"
    assert "whole run" not in w.waits_of(item, ["boss"])["what"]


def test_c4_a_board_that_cannot_be_written_is_a_warning(capsys):
    runs = [check("test", 1, "failure", needs=["e2e"]), check("e2e", 3, "cancelled", log=CANCELLED_LOG, needs=[])]

    def board(*a, **k):
        raise RuntimeError("HTTP 502")

    failed = ap.head_checks_apply("o/r", 5, 7, "abc", ap.head_check_steps([], runs, []), call=lambda *a: "", board=board)
    assert failed == []
    assert "::warning::" in capsys.readouterr().out
