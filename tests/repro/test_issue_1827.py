"""#1827: a pull request's own failed run, filed by GitHub under the default
branch's head (its pipeline runs on `workflow_run`), is not a failure of the
default branch: default_head_jobs must read only the runs whose event stands
for the default branch (MAIN_EVENTS)."""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("autopilot_1827", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

MAIN = "m" * 40


def job(id, conclusion):
    return {"id": id, "workflow_name": "Pull request", "name": "review", "status": "completed", "conclusion": conclusion}


def fake(monkeypatch, runs, jobs):
    """gh, answering for the default branch `main` whose head has RUNS."""
    def gh(*args, **_):
        path = next(a for a in args if a.startswith("repos/"))
        if path == "repos/o/r":
            return json.dumps({"default_branch": "main"})
        if path == "repos/o/r/commits/main":
            return json.dumps({"sha": MAIN})
        if path.startswith(f"repos/o/r/actions/runs?head_sha={MAIN}"):
            return json.dumps([{"total_count": len(runs), "workflow_runs": runs}])
        run = int(re.match(r"repos/o/r/actions/runs/(\d+)/jobs", path).group(1))
        return json.dumps([{"jobs": jobs[run]}])

    monkeypatch.setattr(ap, "gh", gh)


def run(id, event, created):
    return {"id": id, "name": "Pull request", "workflow_id": 1, "event": event, "status": "completed",
            "conclusion": "success", "head_sha": MAIN, "created_at": created}


def test_a_pull_requests_failed_workflow_run_at_the_head_is_not_the_default_branchs_failure(monkeypatch):
    # main's own push run passed; two workflow_run runs (this pull request's
    # and another's), filed under the same head, failed on the same job.
    runs = [run(1, "push", "2026-12-28T03:00:00Z"), run(2, "workflow_run", "2026-12-28T03:15:00Z"),
            run(3, "workflow_run", "2026-12-28T03:16:00Z")]
    fake(monkeypatch, runs, {1: [job(11, "success")], 2: [job(21, "failure")], 3: [job(31, "failure")]})
    _, sha, jobs = ap.default_head_jobs("o/r")
    assert sha == MAIN
    assert [j["id"] for j in jobs if j["conclusion"] == "failure"] == [], jobs
    assert ap.main_red([job(99, "failure")], jobs) == []


def test_a_failure_of_the_default_branchs_own_push_run_at_the_head_still_counts(monkeypatch):
    fake(monkeypatch, [run(1, "push", "2026-12-28T03:00:00Z")], {1: [job(11, "failure")]})
    _, _, jobs = ap.default_head_jobs("o/r")
    assert [j["id"] for j in jobs] == [11]
