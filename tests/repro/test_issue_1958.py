"""#1958: a split parent's end reads the checks at the part's merge commit; the
runs of another issue's round (started by an `issues` event, attached to the
commit that was main's head) are not checks of that commit's code, so they
neither hold the parent (still running) nor fail a met criterion (failed or
cancelled)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("split_1958", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

ROW = {"part": "P1", "key": "o/r#1", "repo": "o/r", "number": 1, "criteria": ["C1"], "depends_on": [], "state": "merged"}
BODY = "- [x] **C1** Given …\n  Test: tests/test_one.py\n"

# workflow run id -> (check suite id, the event that started it)
RUNS = {5001: (7001, "push"), 5002: (7002, "issues")}


def check_run(cid, run_id, status, conclusion):
    return {"id": cid, "name": f"job {cid}", "status": status, "conclusion": conclusion,
            "app": {"slug": "github-actions"}, "check_suite": {"id": RUNS[run_id][0]},
            "details_url": f"https://github.com/o/r/actions/runs/{run_id}/job/{cid}"}


class Reader:
    """The reader as _validate uses it: the merge commit has a push run that
    succeeded and the round of another issue, started by an `issues` event."""

    def __init__(self, other_status, other_conclusion):
        self.runs = [check_run(101, 5001, "completed", "success"),
                     check_run(102, 5002, other_status, other_conclusion)]

    def closing(self, repo, n):
        return [{"number": 7, "merged": True, "sha": "d95cff6c"}]

    def api(self, path, repo=None, *a):
        if path.endswith("/pulls/7"):
            return {"body": BODY, "head": {"sha": "headsha"}}
        if "/check-runs" in path:
            return {"total_count": len(self.runs), "check_runs": self.runs}
        if "/actions/runs" in path:
            # Whatever way the event of a workflow run is read: one run, or the commit's list.
            listing = [{"id": i, "check_suite_id": s, "event": e, "head_sha": "d95cff6c"} for i, (s, e) in RUNS.items()]
            one = next((r for r in listing if path.split("?")[0].rstrip("/").endswith(f"/runs/{r['id']}")), {})
            return dict(one, workflow_runs=listing, total_count=len(listing))
        return {"default_branch": "main"}


def decide(other_status, other_conclusion):
    validate = split._validate(Reader(other_status, other_conclusion), "tests/test_flow.py")
    return validate(ROW, "C1")


def test_a_criterion_is_met_while_a_run_started_by_an_issue_is_still_in_progress():
    assert decide("in_progress", None) is True


def test_a_criterion_is_met_when_a_run_started_by_an_issue_failed_or_was_cancelled():
    assert decide("completed", "failure") is True
    assert decide("completed", "cancelled") is True
