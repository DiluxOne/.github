"""#1500: a required workflow that did not start at a pull request's head is
started again by the hourly sweep (scripts/autopilot.py `sweep
required-start`). The base branch's `workflows` rules name the required
workflow by its path; the Actions runs at the head say whether it ran.
A run that ended in `startup_failure` (no jobs, so no check is ever
"absent") is re-run once (C1); a head with no run of it at all gets one
empty commit through the API on the autopilot's own branch, since the
ruleset's workflow runs on a push alone (C2); a run that succeeded starts
nothing (C3)."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1500", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load()
H = "a" * 40
NEW = "b" * 40
REQUIRED = ".github/workflows/org-pull-request.yml"
RULES = [{"type": "workflows", "parameters": {"workflows": [{"path": REQUIRED, "repository_id": 1, "ref": "refs/heads/main"}]}}]
RUN_PATH = f"DiluxOne/.github/{REQUIRED}@refs/heads/main"


def fn(name):
    got = getattr(ap, name, None)
    assert got is not None, f"scripts/autopilot.py has no {name} (#1500)"
    return got


def run(rid=7, conclusion="startup_failure", attempt=1, status="completed", path=RUN_PATH):
    return {"id": rid, "path": path, "status": status, "conclusion": conclusion, "run_attempt": attempt, "head_sha": H}


def pr(**more):
    out = {"number": 5, "head": H, "isDraft": False, "isCrossRepository": False, "own": True}
    out.update(more)
    return out


def node(**more):
    out = {"number": 5, "isDraft": False, "headRefOid": H, "baseRefName": "main", "isCrossRepository": False,
           "author": {"login": ap.org.APP}, "labels": {"nodes": [{"name": "autopilot"}]}}
    out.update(more)
    return out


def sweep(monkeypatch, runs, nodes=None, board=None, fail=(), rules=RULES):
    """sweep_required_start on the open pull requests NODES (one autopilot
    pull request by default), with RUNS at the head and GitHub's writes
    failing for FAIL ("rerun", "push"): the calls, the board's writes, the
    pushes and what it returns."""
    calls, writes, pushes = [], [], []
    state = dict(board or {})

    def gh(*args, input_text=None):
        calls.append(args)
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": nodes if nodes is not None else [node()]}}}})
        if "/rules/branches/" in args[1]:
            return json.dumps(rules)
        if "head_sha=" in args[1]:
            return json.dumps({"workflow_runs": runs})
        if args[:3] == ("api", "-X", "POST") and args[3].endswith("/rerun"):
            if "rerun" in fail:
                raise RuntimeError("HTTP 403: refused")
            return ""
        raise AssertionError(args)

    def push(repo, n, call=None, message=""):
        pushes.append((n, message))
        if "push" in fail:
            raise RuntimeError("HTTP 422: refused")
        return NEW

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: (dict(state), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **keys: writes.append((n, keys)))
    monkeypatch.setattr(ap, "review_push", push)
    failed = fn("sweep_required_start")("o/r")
    return calls, writes, pushes, failed


def reruns(calls):
    return [c[3] for c in calls if c[:3] == ("api", "-X", "POST")]


# C1: a run that ended in `startup_failure` is started again for the head.

def test_c1_a_startup_failure_on_its_first_attempt_is_rerun():
    what, why, rid = fn("required_start_step")([REQUIRED], [run()], pr(), {})
    assert (what, rid) == ("rerun", 7), why
    assert "startup_failure" in why


def test_c1_any_pull_request_gets_the_rerun_not_only_the_autopilots():
    what, _, rid = fn("required_start_step")([REQUIRED], [run()], pr(own=False, isCrossRepository=True), {})
    assert (what, rid) == ("rerun", 7)


def test_c1_the_latest_run_of_the_path_is_the_one_read():
    runs = [run(rid=3, conclusion="success"), run(rid=9), run(rid=4, conclusion="success", path=".github/workflows/other.yml")]
    what, _, rid = fn("required_start_step")([REQUIRED], runs, pr(), {})
    assert (what, rid) == ("rerun", 9)


def test_c1_the_sweep_reruns_the_run_at_the_head(monkeypatch):
    calls, writes, pushes, failed = sweep(monkeypatch, [run()])
    assert reruns(calls) == ["repos/o/r/actions/runs/7/rerun"]
    assert pushes == [] and failed == []
    assert any(c[1] == f"repos/o/r/actions/runs?head_sha={H}&per_page=100" for c in calls)
    assert any(c[1] == "repos/o/r/rules/branches/main" for c in calls)


def test_c1_a_refused_rerun_writes_the_board(monkeypatch):
    calls, writes, pushes, failed = sweep(monkeypatch, [run()], fail=("rerun",))
    assert writes == [(5, {"required_unstarted_head": H})]
    assert failed == []


def test_c1_a_draft_is_left_to_its_author(monkeypatch):
    calls, writes, pushes, failed = sweep(monkeypatch, [run()], nodes=[node(isDraft=True)])
    assert reruns(calls) == [] and writes == [] and pushes == []


def test_c1_a_board_edited_by_hand_starts_nothing(monkeypatch):
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: ({}, False))
    calls = []

    def gh(*args, input_text=None):
        calls.append(args)
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [node()]}}}})
        if "/rules/branches/" in args[1]:
            return json.dumps(RULES)
        if "head_sha=" in args[1]:
            return json.dumps({"workflow_runs": [run()]})
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "set_board", lambda *a, **k: (_ for _ in ()).throw(AssertionError("written")))
    assert fn("sweep_required_start")("o/r") == []
    assert reruns(calls) == []


def test_c1_an_unread_pull_request_is_returned(monkeypatch):
    def gh(*args, input_text=None):
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [node()]}}}})
        if "/rules/branches/" in args[1]:
            return json.dumps(RULES)
        raise RuntimeError("HTTP 502")

    monkeypatch.setattr(ap, "gh", gh)
    assert fn("sweep_required_start")("o/r") == [5]


def test_c1_no_workflows_rule_on_the_base_starts_nothing():
    what, _, _ = fn("required_start_step")([], [run()], pr(), {})
    assert what == ""
