"""#1539: a sync pull request whose last review judged its description
against an empty incremental range (an empty, non-merge commit at its head,
before v7.51.2's `empty_range`, #1532) was found not to match, and its
decision asked a person. The sweep's plain re-run of that decision job
reuses the old verdict and the old workflow file, so nothing changed. Now
the sweep sees such a verdict (`empty_range_verdict`) and asks for a whole
new review of the pull request at the same head (`review:full`, then the
description toggled, rereview_apply), whose decision runs the latest
engine's sync step: its `lane-settle` accepts the lane's issue on the
receipts when the named commit compares `ahead` or `identical` (C2). A fake
gh for the sweep; autonomy.settle for the lane."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_verdict_redecided_on_policy import ap  # noqa: E402
import steps as steps_lib  # noqa: E402  tests/workflows/steps.py: a workflow's step as YAML

ROOT = Path(__file__).resolve().parents[2]
HEAD, LATEST = "a" * 40, "f" * 40
MISMATCH = "the review finds the description does not match the code (G6)"


def verdict_fn():
    fn = getattr(ap, "empty_range_verdict", None)
    assert callable(fn), "autopilot.py has no empty_range_verdict: a verdict on an empty range is never seen"
    return fn


def head_commit(files=0, parents=1):
    return {"sha": HEAD, "parents": [{"sha": "p"}] * parents, "files": [{"filename": f"f{i}"} for i in range(files)]}


def record(**over):
    return {"sha": HEAD, "mode": "incremental", "description_matches": False, "blocking": False, **over}


def board(**over):
    return {"description_mismatch_head": HEAD, "person_merges": MISMATCH, "person_merges_head": HEAD,
            "decision": "person", "person_merges_policy": ap.verdict_digest(), **over}


def sweep(monkeypatch, *, st=None, rec=None, commit=None, fail=None, passes=2):
    """sweep_decision_rerun on pull request #5, PASSES times, with the real
    rereview_apply: what gh was asked, the board and what each pass
    returns."""
    st = board() if st is None else dict(st)
    rec = record() if rec is None else rec
    commit = head_commit() if commit is None else commit
    node = {"number": 5, "isDraft": False, "headRefOid": HEAD, "baseRefName": "main", "isCrossRepository": False,
            "labels": {"nodes": []}, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]}}
    comments = [{"user": {"login": ap.BOT}, "body": f"{ap.REVIEW_MARK}\n<!-- dx-review-record {json.dumps(rec)} -->"}]
    calls = []

    def gh(*args, input_text=None):
        calls.append(args)
        if args[:2] == ("api", "graphql"):
            return json.dumps([{"data": {"repository": {"pullRequests": {"nodes": [node]}}}}])
        if args[0] in ("label", "pr"):
            if fail == "write":
                raise RuntimeError("HTTP 502")
            return ""
        path = next((a for a in args[1:] if a.startswith("repos/")), "")
        if "/comments" in path:
            if fail == "comments":
                raise RuntimeError("HTTP 502")
            return json.dumps([comments] if "--slurp" in args else comments)
        if path.endswith(f"/commits/{HEAD}"):
            if fail == "commit":
                raise RuntimeError("HTTP 502")
            return json.dumps(commit)
        if "/actions/runs?" in path:
            return json.dumps([{"workflow_runs": [{"id": 9, "status": "completed"}], "total_count": 1}])
        if "/actions/runs/9/jobs" in path:
            return json.dumps({"jobs": [{"id": 77, "name": f"Pipeline / {ap.DECISION_JOB}"}]})
        if "/actions/jobs/77/rerun" in path or "/actions/runs/9/rerun" in path:
            # The decision's job alone, or its whole run outside the engine
            # repository (#1663): either reuses the old verdict.
            return ""
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: (dict(st), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item, **keys: st.update(keys))
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: {"body": "What changes\n"})
    monkeypatch.setattr(ap, "checks_done_green", lambda rollup, but_decision=False: True)
    failed = [ap.sweep_decision_rerun("DiluxOne/site", LATEST) for _ in range(passes)]
    return calls, st, failed


def asked_full(calls):
    return [c for c in calls if c[:2] == ("pr", "edit") and "review:full" in c]


def edited_body(calls):
    return [c for c in calls if c[:2] == ("pr", "edit") and "--body-file" in c]


def job_reruns(calls):
    return [c for c in calls if any(("/actions/jobs/" in str(a) or "/actions/runs/" in str(a)) and str(a).endswith("/rerun") for a in c)]


# --- C1 -----------------------------------------------------------------

def test_c1_a_verdict_on_an_empty_incremental_range_is_seen():
    fn = verdict_fn()
    assert fn(board(), record(), head_commit(), HEAD) == "rereview"
    # Not done again at a head already asked.
    assert fn(board(empty_rereview_head=HEAD), record(), head_commit(), HEAD) == ""
    # Unread: the commit could not be read; never before the board's gate.
    assert fn(board(), record(), None, HEAD) == "unread"
    assert fn(board(description_mismatch_head="b" * 40), record(), None, HEAD) == ""


@pytest.mark.parametrize("st,rec,commit", [
    (board(description_mismatch_head="b" * 40), record(), head_commit()),
    ({k: v for k, v in board().items() if k != "description_mismatch_head"}, record(), head_commit()),
    (board(), record(mode="full"), head_commit()),
    (board(), record(description_matches=True), head_commit()),
    (board(), record(sha="b" * 40), head_commit()),
    (board(), None, head_commit()),
    (board(), record(), head_commit(files=1)),
    (board(), record(), head_commit(parents=2)),
], ids=["another head", "no mismatch", "a full review", "it matched", "another record", "no record", "a file changed", "a merge"])
def test_c1_any_other_verdict_is_left_as_it_is(st, rec, commit):
    assert verdict_fn()(st, rec, commit, HEAD) == ""


def test_c1_the_sweep_asks_a_whole_review_once_and_never_the_old_job(monkeypatch):
    calls, st, failed = sweep(monkeypatch)
    # A whole review: `review:full`, then the description toggled, once.
    assert len(asked_full(calls)) == 1, calls
    assert len(edited_body(calls)) == 1, calls
    assert st.get("empty_rereview_head") == HEAD
    # The old run's decision job, which reuses the old verdict, is not re-run.
    assert job_reruns(calls) == [], calls
    assert failed == [[], []]


@pytest.mark.parametrize("case", [
    {"rec": record(mode="full")}, {"rec": record(description_matches=True)},
    {"commit": head_commit(files=2)}, {"commit": head_commit(parents=2)},
    {"st": {k: v for k, v in board().items() if k != "description_mismatch_head"}},
], ids=["full", "matched", "files", "merge", "no mismatch"])
def test_c1_no_other_pull_request_is_reviewed_again(monkeypatch, case):
    verdict_fn()
    calls, st, _ = sweep(monkeypatch, **case)
    assert asked_full(calls) == [] and "empty_rereview_head" not in st


def test_c1_the_gate_is_the_board_nothing_else_is_read(monkeypatch):
    verdict_fn()
    st = {k: v for k, v in board().items() if k != "description_mismatch_head"}
    calls, _, _ = sweep(monkeypatch, st=st)
    assert not any(str(a).endswith(f"/commits/{HEAD}") for c in calls for a in c)


@pytest.mark.parametrize("fail", ["commit", "comments", "write"])
def test_c1_what_cannot_be_read_or_asked_waits_for_the_next_sweep(monkeypatch, fail):
    verdict_fn()
    calls, st, failed = sweep(monkeypatch, fail=fail)
    assert failed == [[5], [5]], failed
    assert "empty_rereview_head" not in st and "decision_rerun_head" not in st
    assert job_reruns(calls) == []


# --- C2 -----------------------------------------------------------------

def test_c2_the_re_decision_is_marked_on_the_board_for_the_latest_release(monkeypatch):
    verdict_fn()
    _, st, _ = sweep(monkeypatch, passes=1)
    assert (st.get("empty_rereview_head"), st.get("decision_rerun_head"), st.get("decision_rerun_ref")) == (HEAD, HEAD, LATEST)
    # Once decided again for the latest release, the person's re-run does
    # not ask again either.
    assert ap.decision_rerun({"isDraft": False, "headRefOid": HEAD, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]}},
                             st, LATEST)[0] == ""


def test_c2_the_new_decision_settles_the_lane_on_the_receipts():
    """The whole pipeline that review starts decides the pull request with
    the latest engine: its sync step reads the lane again (lane-settle),
    and an `accept` is written on the receipts as policy's decision."""
    lane = steps_lib.step("auto-merge.yml", "lane")
    assert "steps.engine.outputs.ref" in lane["env"]["CENTRAL_REF"]
    run = lane["run"]
    assert "autonomy.py\" lane-settle" in run
    assert "DECIDED=policy" in run and "receipts.py\" lane-decision" in run


@pytest.mark.parametrize("merged", [True], ids=["ahead or identical"])
def test_c2_ahead_or_identical_is_accepted(merged):
    from test_sync_lane_settle import autonomy, settle, sync_issue
    mod = autonomy()
    assert settle(mod, sync_issue(mod), merged)[0] == "accept"
    # The compare's `ahead` and `identical` both read as merged.
    assert any(s in (ROOT / "scripts/autonomy.py").read_text() for s in ('("ahead", "identical")', "('ahead', 'identical')"))
