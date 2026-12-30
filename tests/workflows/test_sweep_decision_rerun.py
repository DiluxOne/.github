"""#1274 C1, C2, C4: the hourly sweep runs the merge decision again on an open
green pull request whose board waits on checks that are no longer running
(GitHub still expects a required check, none is queued or in progress), and
on one whose last decision failed under an engine older than the latest
release. Only the decision job of the head's last pull request pipeline run
is re-run, once per head (and per release), and the board records it.
Pure `decision_rerun` and `decision_job`; `sweep decision-rerun` runs here
with gh stood in; the wiring is read from the workflows."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SWEEP = (ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8")
HEAD = "a" * 40
LATEST = "c" * 40
OLDER = "b" * 40


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_decision_rerun", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # At the base neither exists: each test fails on this assertion.
    assert callable(getattr(mod, "decision_rerun", None)) and callable(getattr(mod, "decision_job", None)), \
        "autopilot.py has no decision_rerun / decision_job"
    return mod


def pr(state="PENDING", nodes=None, draft=False, head=HEAD, number=8):
    """An open pull request as the sweep's GraphQL reads it."""
    nodes = [{"__typename": "CheckRun", "name": "Review", "status": "COMPLETED", "conclusion": "SUCCESS"},
             {"__typename": "StatusContext", "context": "ci/x", "state": "SUCCESS"}] if nodes is None else nodes
    return {"number": number, "isDraft": draft, "headRefOid": head,
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {
                "state": state, "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}]}}


# C1 -------------------------------------------------------------------------

def test_green_with_a_check_still_expected_runs_the_decision_again():
    ap = autopilot()
    assert ap.decision_rerun(pr("PENDING"), {}, LATEST)[0] == "rerun"
    assert ap.decision_rerun(pr("EXPECTED"), {}, LATEST)[0] == "rerun"


def test_once_per_head():
    ap = autopilot()
    assert ap.decision_rerun(pr(), {"decision_rerun_head": HEAD}, LATEST)[0] == ""
    # A new head is decided again by its own pipeline, and re-run once too.
    assert ap.decision_rerun(pr(head="d" * 40), {"decision_rerun_head": HEAD}, LATEST)[0] == "rerun"


def test_nothing_while_a_check_runs_or_failed_or_on_a_draft():
    ap = autopilot()
    running = [{"__typename": "CheckRun", "name": "Review", "status": "IN_PROGRESS", "conclusion": None}]
    queued = [{"__typename": "StatusContext", "context": "ci/x", "state": "PENDING"}]
    failed = [{"__typename": "CheckRun", "name": "Review", "status": "COMPLETED", "conclusion": "FAILURE"}]
    assert ap.decision_rerun(pr(nodes=running), {}, LATEST)[0] == ""
    assert ap.decision_rerun(pr(nodes=queued), {}, LATEST)[0] == ""
    assert ap.decision_rerun(pr("FAILURE", nodes=failed), {}, LATEST)[0] == ""
    assert ap.decision_rerun(pr(draft=True), {}, LATEST)[0] == ""
    # Green with nothing expected and no failed decision: a person's merge, nothing to re-run.
    assert ap.decision_rerun(pr("SUCCESS"), {}, LATEST)[0] == ""
    # More contexts than were read: not known to be finished.
    many = pr()
    many["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["pageInfo"]["hasNextPage"] = True
    assert ap.decision_rerun(many, {}, LATEST)[0] == ""


def test_the_decision_job_of_the_heads_last_pipeline_run():
    ap = autopilot()
    runs = [{"id": 3, "status": "completed", "head_sha": HEAD}, {"id": 2, "status": "completed", "head_sha": HEAD}]
    jobs = {3: [{"id": 30, "name": "Conventions / Check"}],
            2: [{"id": 20, "name": "Pipeline / Auto-merge / Auto-merge decision"}, {"id": 21, "name": "Pipeline / Review"}]}
    assert ap.decision_job(runs, lambda rid: jobs[rid]) == (2, 20)
    # Its run still going: nothing now, the next sweep sees it.
    assert ap.decision_job([{"id": 2, "status": "in_progress"}], lambda rid: jobs[rid]) is None
    assert ap.decision_job([], lambda rid: []) is None


class World:
    """o/r with its open pull request #8 at HEAD: gh stood in, logging the calls."""

    def __init__(self, tmp_path, monkeypatch, node, board=None, run_status="completed", refuse=False):
        fx = tmp_path / "fx"
        fx.mkdir()
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("LATEST_REF", LATEST)):
            monkeypatch.setenv(k, v)
        for k in ("PR", "NUMBER", "BODY"):
            monkeypatch.delenv(k, raising=False)
        self.ap = ap = autopilot()
        if board:
            ap.set_board("o/r", 8, "pr", **board)
        self.calls = []

        def fake_gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            if a[:2] == ["api", "graphql"]:
                return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [node]}}}})
            if a[:1] == ["api"] and a[1].startswith("repos/o/r/actions/runs?"):
                return json.dumps({"workflow_runs": [{"id": 55, "status": run_status, "head_sha": HEAD}]})
            if a[:1] == ["api"] and a[1].startswith("repos/o/r/actions/runs/55/jobs"):
                return json.dumps({"jobs": [{"id": 900, "name": "Pipeline / Auto-merge / Auto-merge decision"}]})
            if refuse and a[:3] == ["api", "-X", "POST"]:
                raise RuntimeError("HTTP 403: Unable to retry this workflow run because it was created over a month ago")
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)

    def reran(self):
        """What was asked to run again: `job` (the decision's alone), `run`
        (the whole run, #1663) or nothing."""
        asked = [c[3] for c in self.calls if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/rerun")]
        assert len(asked) <= 1, asked
        return {"repos/o/r/actions/jobs/900/rerun": "job", "repos/o/r/actions/runs/55/rerun": "run"}[asked[0]] if asked else ""


def test_the_sweep_reruns_the_decision_job_and_records_the_head(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr())
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert w.reran() == "job", w.calls
    st, intact = w.ap.board_state("o/r", 8, "pr")
    assert intact and st.get("decision_rerun_head") == HEAD and st.get("decision_rerun_ref") == LATEST
    # The next sweep finds it re-run at this head: nothing again.
    w.calls.clear()
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert not w.reran(), w.calls


def test_a_rerun_github_refuses_is_tried_once_and_fails_nothing(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(), refuse=True)
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    st, _ = w.ap.board_state("o/r", 8, "pr")
    assert st.get("decision_rerun_head") == HEAD
    w.calls.clear()
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert not w.reran(), "not asked again every hour"


def test_a_run_still_going_is_left_to_the_next_sweep(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr(), run_status="in_progress")
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert not w.reran()
    st, _ = w.ap.board_state("o/r", 8, "pr")
    assert not st.get("decision_rerun_head")


def test_the_sweep_wires_the_rerun_and_the_board_keys():
    assert "autopilot.py sweep decision-rerun" in SWEEP
    receipts = (ROOT / "scripts/receipts.py").read_text(encoding="utf-8")
    for key in ("decision_rerun_head", "decision_rerun_ref", "merge_failed_ref"):
        assert key in receipts, key
    # The token that re-runs it already holds actions: write (#1062 C4): no permission widened.
    assert "permission-actions: write" in SWEEP
    # The hourly list counts a repository with an open, non-draft pull request.
    assert 'gh search prs --owner "$OWNER" --state open --draft=false' in SWEEP


# C2 -------------------------------------------------------------------------

def engine_ref():
    path = ROOT / "scripts/engine-ref.py"
    assert path.is_file(), "scripts/engine-ref.py does not exist"
    spec = importlib.util.spec_from_file_location("engine_ref_c2", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def merge_method():
    spec = importlib.util.spec_from_file_location("merge_method_c2", ROOT / "scripts/merge-method.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # #1377: its board read first, with no round under way on it.
    mod.read_board = lambda repo, pr: ({}, True)
    return mod


def failed_board(ref=OLDER, **more):
    return dict({"merge_failed": "the merge failed: GraphQL: Pull request is not mergeable", "merge_failed_head": HEAD,
                 "merge_failed_ref": ref}, **more)


def test_a_failed_decision_under_an_older_engine_runs_again_once_per_release():
    ap = autopilot()
    # Green, nothing expected: the failure alone asks for it.
    assert ap.decision_rerun(pr("SUCCESS"), failed_board(), LATEST)[0] == "rerun"
    # One written before #1274, with no engine named: older than any release.
    no_ref = failed_board()
    no_ref.pop("merge_failed_ref")
    assert ap.decision_rerun(pr("SUCCESS"), no_ref, LATEST)[0] == "rerun"
    # It failed under the latest release already: a person's, as the board says.
    assert ap.decision_rerun(pr("SUCCESS"), failed_board(LATEST), LATEST)[0] == ""
    # Re-run at this head for this release: not again; the next release, again.
    done = failed_board(decision_rerun_head=HEAD, decision_rerun_ref=LATEST)
    assert ap.decision_rerun(pr("SUCCESS"), done, LATEST)[0] == ""
    assert ap.decision_rerun(pr("SUCCESS"), done, "e" * 40)[0] == "rerun"
    # A failure at another head is that head's, decided by its own pipeline.
    assert ap.decision_rerun(pr("SUCCESS", head="d" * 40), failed_board(), LATEST)[0] == ""
    # The latest release unknown: no release to compare with, nothing for the failure.
    assert ap.decision_rerun(pr("SUCCESS"), failed_board(), "")[0] == ""


FAILED_DECISION = [{"__typename": "CheckRun", "name": "Review", "status": "COMPLETED", "conclusion": "SUCCESS"},
                   {"__typename": "CheckRun", "name": "Pipeline / Auto-merge / Auto-merge decision",
                    "status": "COMPLETED", "conclusion": "FAILURE"}]


def test_the_failed_decisions_own_check_does_not_hide_it():
    ap = autopilot()
    # merge-method.py exits 1 when the merge fails, so the decision's own
    # check is red: that red is the failure the re-run is for.
    assert ap.decision_rerun(pr("FAILURE", nodes=FAILED_DECISION), failed_board(), LATEST)[0] == "rerun"
    # With no failure on its board, its red check alone counts (#1282 C1);
    # another check red: nothing.
    assert ap.decision_rerun(pr("FAILURE", nodes=FAILED_DECISION), {}, LATEST)[0] == "rerun"
    other = FAILED_DECISION + [{"__typename": "CheckRun", "name": "Tests", "status": "COMPLETED", "conclusion": "FAILURE"}]
    assert ap.decision_rerun(pr("FAILURE", nodes=other), failed_board(), LATEST)[0] == ""


def test_the_sweep_reruns_a_failed_decision_whose_check_is_red(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr("FAILURE", nodes=FAILED_DECISION), board=failed_board())
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert w.reran() == "run", w.calls


def test_the_sweep_reruns_a_failed_decision_after_a_release(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr("SUCCESS"), board=failed_board())
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert w.reran() == "run", w.calls
    st, _ = w.ap.board_state("o/r", 8, "pr")
    assert st.get("decision_rerun_head") == HEAD and st.get("decision_rerun_ref") == LATEST
    w.calls.clear()
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert not w.reran(), "within one release, once"


def test_the_failure_names_the_engine_it_failed_under(monkeypatch):
    mm = merge_method()
    assert callable(getattr(mm, "engine_ref", None)), "merge-method.py names no engine"
    written = []
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (written.append(pairs), (True, ""))[1])
    monkeypatch.setattr(mm, "engine_ref", lambda: LATEST)
    assert mm.failed("o/r", 8, HEAD, "the merge failed: x") == 1
    assert f"merge_failed_ref={json.dumps(LATEST)}" in written[-1], written
    # The clear takes it off with the failure.
    monkeypatch.setattr(mm, "board_has_failure", lambda repo, pr: True)
    monkeypatch.setattr(mm, "method", lambda repo, base: ("squash", "ok"))
    monkeypatch.setattr(mm, "gh", lambda *a: (0, "", ""))
    for k, v in (("GITHUB_REPOSITORY", "o/r"), ("PR", "8"), ("HEAD", HEAD), ("BODY", "b"), ("BASE_REF", "main")):
        monkeypatch.setenv(k, v)
    assert mm.merge() == 0
    assert "merge_failed_ref=" in written[-1], written


def test_the_latest_release_is_the_highest_major_tag():
    er = engine_ref()
    ls = "\n".join((f"{OLDER}\trefs/tags/v6", f"{'1' * 40}\trefs/tags/v7", f"{LATEST}\trefs/tags/v7^{{}}",
                    f"{'2' * 40}\trefs/tags/v7-next", f"{'3' * 40}\trefs/tags/v7.34.5", f"{'4' * 40}\trefs/tags/v10x"))
    # The annotated tag's commit (peeled), never the tag object.
    assert er.pick_tag(ls) == ("v7", LATEST)
    assert er.pick_tag(ls, "v6") == ("v6", OLDER)
    assert er.pick_tag("") == ("", "")


def test_the_sweep_passes_the_latest_release():
    assert "engine-ref.py latest" in SWEEP and "LATEST_REF" in SWEEP


# #1477 C1 -------------------------------------------------------------------

WHY = "risk is high (above the lane's medium)"


def person_board(ref=OLDER, head=HEAD, **more):
    """A board whose decision asked a person at HEAD, under the engine REF (None: no `decision_ref`)."""
    board = {"person_merges": WHY, "person_merges_head": head, "decision": "person"}
    if ref is not None:
        board["decision_ref"] = ref
    return dict(board, **more)


def test_a_persons_decision_under_an_older_engine_runs_again():
    ap = autopilot()
    assert ap.decision_rerun(pr("SUCCESS"), person_board(), LATEST)[0] == "rerun"
    # The pull request's own check of the decision is green too: no exception for it.
    green = pr("SUCCESS", nodes=[{"__typename": "CheckRun", "name": "Review", "status": "COMPLETED", "conclusion": "SUCCESS"},
                                 {"__typename": "CheckRun", "name": "Pipeline / Auto-merge / Auto-merge decision",
                                  "status": "COMPLETED", "conclusion": "SUCCESS"}])
    assert ap.decision_rerun(green, person_board(), LATEST)[0] == "rerun"
    # `person_merges` alone, as a board written before #1477 holds it, counts as well.
    only = person_board()
    only.pop("decision")
    assert ap.decision_rerun(pr("SUCCESS"), only, LATEST)[0] == "rerun"


def test_the_sweep_reruns_a_persons_decision_after_a_release(tmp_path, monkeypatch):
    # Decided under today's policy (#1391 has nothing to say): the engine's commit alone asks for it.
    w = World(tmp_path, monkeypatch, pr("SUCCESS"), board=person_board(person_merges_policy=autopilot().verdict_digest()))
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert w.reran() == "run", w.calls
    st, intact = w.ap.board_state("o/r", 8, "pr")
    assert intact and st.get("decision_rerun_head") == HEAD and st.get("decision_rerun_ref") == LATEST


def test_a_persons_decision_names_the_engine_it_was_given_under(monkeypatch):
    mm = merge_method()
    written = []
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (written.append(pairs), (True, ""))[1])
    monkeypatch.setattr(mm, "engine_ref", lambda: LATEST)
    assert mm.person("o/r", 8, HEAD, WHY) == 0
    assert 'decision="person"' in written[-1], written
    assert f"decision_ref={json.dumps(LATEST)}" in written[-1], written


# #1477 C2 -------------------------------------------------------------------

def test_a_persons_decision_is_re_run_once_per_head_and_release():
    ap = autopilot()
    done = person_board(decision_rerun_head=HEAD, decision_rerun_ref=LATEST)
    assert ap.decision_rerun(pr("SUCCESS"), done, LATEST)[0] == ""
    # A newer release: again, once.
    assert ap.decision_rerun(pr("SUCCESS"), done, "e" * 40)[0] == "rerun"
    # Re-run at another head: this head's, once.
    assert ap.decision_rerun(pr("SUCCESS"), person_board(decision_rerun_head="d" * 40, decision_rerun_ref=LATEST), LATEST)[0] == "rerun"


def test_a_second_sweep_re_runs_nothing(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, pr("SUCCESS"), board=person_board(person_merges_policy=autopilot().verdict_digest()))
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert w.reran() == "run", w.calls
    w.calls.clear()
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert not w.reran(), "within one release, once"
    # The next release: the sweep runs it again.
    monkeypatch.setenv("LATEST_REF", "e" * 40)
    w.calls.clear()
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert w.reran() == "run", w.calls


# #1477 C3 -------------------------------------------------------------------

def test_a_persons_decision_with_no_engine_named_is_decided_again_once(tmp_path, monkeypatch):
    ap = autopilot()
    # Written before #1477: no `decision_ref`, older than any release.
    assert ap.decision_rerun(pr("SUCCESS"), person_board(ref=None), LATEST)[0] == "rerun"
    w = World(tmp_path, monkeypatch, pr("SUCCESS"), board=person_board(ref=None, person_merges_policy=ap.verdict_digest()))
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert w.reran() == "run", w.calls
    st, _ = w.ap.board_state("o/r", 8, "pr")
    assert w.ap.decision_rerun(pr("SUCCESS"), st, LATEST)[0] == ""
    w.calls.clear()
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert not w.reran(), "once"


# #1477 C4 -------------------------------------------------------------------

def test_a_decision_under_the_latest_release_re_runs_nothing():
    ap = autopilot()
    assert ap.decision_rerun(pr("SUCCESS"), person_board(LATEST), LATEST)[0] == ""
    # Another head's decision is that head's: its own pipeline decides.
    assert ap.decision_rerun(pr("SUCCESS"), person_board(head="d" * 40), LATEST)[0] == ""
    # A check red: nothing.
    red = [{"__typename": "CheckRun", "name": "Tests", "status": "COMPLETED", "conclusion": "FAILURE"}]
    assert ap.decision_rerun(pr("FAILURE", nodes=red), person_board(), LATEST)[0] == ""
    # The latest release unknown: nothing to compare with.
    assert ap.decision_rerun(pr("SUCCESS"), person_board(), "")[0] == ""
    # A decision that merged, or a board with no decision: nothing, as today.
    assert ap.decision_rerun(pr("SUCCESS"), {"decision": "merge", "decision_ref": OLDER}, LATEST)[0] == ""


def test_every_end_of_the_decision_names_its_outcome_and_engine(monkeypatch):
    mm = merge_method()
    written = []
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (written.append(pairs), (True, ""))[1])
    monkeypatch.setattr(mm, "engine_ref", lambda: LATEST)
    assert mm.failed("o/r", 8, HEAD, "the merge failed: x") == 1
    assert 'decision="failed"' in written[-1] and f"decision_ref={json.dumps(LATEST)}" in written[-1], written
    # Auto-merge turned on: written every time, in one write, so the next sweep leaves it alone.
    monkeypatch.setattr(mm, "board_has_failure", lambda repo, pr: False)
    monkeypatch.setattr(mm, "method", lambda repo, base: ("squash", "ok"))
    monkeypatch.setattr(mm, "gh", lambda *a: (0, "", ""))
    for k, v in (("GITHUB_REPOSITORY", "o/r"), ("PR", "8"), ("HEAD", HEAD), ("BODY", "b"), ("BASE_REF", "main")):
        monkeypatch.setenv(k, v)
    written.clear()
    assert mm.merge() == 0
    assert written == [('decision="merge"', f"decision_ref={json.dumps(LATEST)}", f"decision_head={json.dumps(HEAD)}")], written
    # With a failure on the board, the clear goes in the same write.
    monkeypatch.setattr(mm, "board_has_failure", lambda repo, pr: True)
    written.clear()
    assert mm.merge() == 0
    assert len(written) == 1 and "merge_failed=" in written[0] and 'decision="merge"' in written[0], written


def test_a_stale_verdict_still_asks_its_review_first(tmp_path, monkeypatch):
    """#1391 stays beside #1477: a person's decision from an older engine and
    another policy, whose review record lacks the `reasons`, asks for the
    full review first instead of re-running a decision that has no reasons."""
    w = World(tmp_path, monkeypatch, pr("SUCCESS"), board=person_board(person_merges_policy="0" * 16))
    asked = []
    monkeypatch.setattr(w.ap, "stale_rereview", lambda repo, n, head, st, digest: (asked.append(n), True)[1])
    assert w.ap.main(["sweep", "decision-rerun"]) == 0
    assert asked == [8] and not w.reran(), w.calls


# #1663 ----------------------------------------------------------------------

def test_a_stop_under_an_older_engine_is_decided_by_the_whole_run(tmp_path, monkeypatch):
    # GitHub keeps a job re-run alone on its first run's reusable workflow.
    w = World(tmp_path, monkeypatch, pr("SUCCESS"), board=person_board(person_merges_policy=autopilot().verdict_digest()))
    w.ap.main(["sweep", "decision-rerun"])
    assert w.reran() == "run", w.calls


def test_the_engines_own_repository_runs_the_job_alone(tmp_path, monkeypatch):
    # Its pipeline calls its own files, no release's.
    w = World(tmp_path, monkeypatch, pr("SUCCESS"), board=person_board(person_merges_policy=autopilot().verdict_digest()))
    monkeypatch.setattr(w.ap, "engine_repo", lambda repo: True)
    w.ap.main(["sweep", "decision-rerun"])
    assert w.reran() == "job", w.calls


def test_a_policys_stale_verdict_under_an_older_release_runs_the_whole_run(tmp_path, monkeypatch):
    # Both reasons at once: the release's workflow decides that one too.
    w = World(tmp_path, monkeypatch, pr("SUCCESS"), board=person_board(person_merges_policy="old"))
    monkeypatch.setattr(w.ap, "stale_verdicts", lambda prs, records, digest: [{"action": "decide"}])
    w.ap.main(["sweep", "decision-rerun"])
    assert w.reran() == "run", w.calls
