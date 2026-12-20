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
