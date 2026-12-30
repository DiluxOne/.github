"""#1972: a split parent is validated on the checks of the code only. A run
started by an event that brings no code (`workflow_dispatch`, `schedule`,
`workflow_run`), cancelled or still in progress at the part's merge commit,
neither makes the parent wait nor makes a met criterion read as not met."""
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("split_1972", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

REPO = "o/a"
MERGE = "m" * 40
ROW = {"repo": REPO, "number": 1}
BODY = "- [x] **C1** Given …\n  Test: tests/test_one.py\n"
ACTIONS = {"id": 15368, "slug": "github-actions"}


def run(cid, rid, event, status, conclusion):
    """A check run of a GitHub Actions workflow run RID started by EVENT,
    carrying every link a reader may follow from it to that workflow run."""
    return {"id": cid, "name": f"job {cid}", "status": status, "conclusion": conclusion, "app": ACTIONS,
            "check_suite": {"id": rid + 1000}, "head_sha": MERGE,
            "details_url": f"https://github.com/{REPO}/actions/runs/{rid}/job/{cid}",
            "workflow_run": {"id": rid, "event": event}}


def workflow_run(rid, event, status, conclusion):
    return {"id": rid, "event": event, "status": status, "conclusion": conclusion, "head_sha": MERGE,
            "check_suite_id": rid + 1000, "repository": {"full_name": REPO}}


class Reader:
    """depends.py's reader as _validate uses it, with the merge commit's
    check runs and GitHub's list of workflow runs at that commit."""

    def __init__(self, checks, workflow_runs):
        self.checks, self.workflow_runs = checks, workflow_runs

    def closing(self, repo, n):
        return [{"number": 7, "merged": True, "sha": MERGE}]

    def api(self, path, repo=None, *a, **k):
        if path.endswith("/pulls/7"):
            return {"body": BODY, "head": {"sha": "h" * 40}}
        if f"/commits/{MERGE}/check-runs" in path:
            return {"total_count": len(self.checks), "check_runs": self.checks}
        m = re.search(r"/actions/runs/(\d+)(?:\?|$)", path)
        if m:
            return next((w for w in self.workflow_runs if w["id"] == int(m.group(1))), {})
        if "/actions/runs" in path:
            return {"total_count": len(self.workflow_runs), "workflow_runs": self.workflow_runs}
        return {"default_branch": "main"}


def validated(other_event, status, conclusion):
    checks = [run(1, 10, "push", "completed", "success"), run(2, 20, other_event, status, conclusion)]
    runs = [workflow_run(10, "push", "completed", "success"), workflow_run(20, other_event, status, conclusion)]
    return split._validate(Reader(checks, runs), "tests/test_flow.py")(ROW, "C1")


def test_a_cancelled_dispatch_run_does_not_make_a_met_criterion_read_as_not_met():
    assert validated("workflow_dispatch", "completed", "cancelled") is True


def test_a_scheduled_or_workflow_run_still_in_progress_is_not_waited_for():
    assert validated("schedule", "in_progress", None) is True
    assert validated("workflow_run", "queued", None) is True
