"""#1949: a pull request the autopilot stopped, whose head the hourly sweep
already ran again for a release, has a way back when its only failed checks
are "Test first" for a test that could not run (`limit`): `sweep setup-rerun`
runs those failed jobs again, once per head and release. gh is stood in; the
log the sweep reads is what the real scripts/test-first.py `gather` prints,
as GitHub's jobs/{id}/logs gives it."""
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from steps import evaluate, workflow

ROOT = Path(__file__).resolve().parents[2]
HEAD, RELEASE, NEWER = "a" * 40, "b" * 40, "c" * 40
A, B = "tests/unit/test_a.py", "tests/unit/test_b.py"
VERDICT = "test-first / Test first"
GATHER = "test-first / Test first (every job's results)"
AGAIN = "test-first / Test first (the tests not reached, again) 0"
FAILED = (VERDICT, GATHER, AGAIN)
PIPELINE, OTHER = 55, 56
LIMIT = (A, "limit", "passed")
SLOW = "Setting up took longer than the way's 15 minutes (npx wp-env start)."


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_limit_rerun", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # At the base there is none: each test fails on this assertion.
    assert callable(getattr(mod, "limit_rerun", None)), "autopilot.py has no limit_rerun"
    return mod


def ago(**when):
    return (datetime.now(timezone.utc) - timedelta(**when)).strftime("%Y-%m-%dT%H:%M:%SZ")


def gathered(tmp_path, results, unreached=(), lines=("Error: too slow",)):
    """The raw log of "Test first (every job's results)" for RESULTS
    [(test, base, head)], a test that could not run saying LINES."""
    folder = tmp_path / f"results-{len(list(tmp_path.iterdir()))}"
    folder.mkdir()
    docs = [{"test": t, "base": b, "head": h, "why": {side: {"reason": SLOW, "lines": list(lines)} for side, got in (("base", b), ("head", h)) if got == "limit"}}
            for t, b, h in results]
    (folder / "results-0.json").write_text(json.dumps({"results": docs}), encoding="utf-8")
    env = {"PATH": os.environ["PATH"], "TYPE": "fix", "RESULTS_DIR": str(folder),
           "TESTS": json.dumps([{"test": t, "way": "py"} for t in [r[0] for r in results] + list(unreached)])}
    done = subprocess.run([sys.executable, str(ROOT / "scripts/test-first.py"), "gather"], env=env, capture_output=True, text=True)
    said = done.stdout.replace("\n::error::", "\n##[error]")
    rows = ["##[group]Run actions/checkout@v7", "##[endgroup]", "ok", "##[group]Run set -uo pipefail", "python3 test-first.py gather", "##[endgroup]",
            *said.splitlines(), "##[error]Process completed with exit code 1.", "Post job cleanup."]
    return "\n".join(f"2026-12-30T10:00:00.1234567Z {row}" for row in rows)


def checks(red=FAILED, more=()):
    names = [("conventions / Conventions", "SUCCESS"), ("test-first / Test first (plan)", "SUCCESS"),
             ("test-first / Test first (the tests, no secrets) 0", "SUCCESS"), *((n, "FAILURE") for n in red), *more]
    return [{"__typename": "CheckRun", "name": n, "status": "COMPLETED", "conclusion": c} for n, c in names] + [
        {"__typename": "StatusContext", "context": "ci/x", "state": "SUCCESS"}]


def pr(nodes=None, head=HEAD, labels=("autopilot", "needs-human"), author="dilux-bot[bot]"):
    """An open pull request as the sweep's GraphQL (OPEN_PRS) reads it."""
    return {"number": 8, "isDraft": False, "headRefOid": head, "headRefName": "fix/7-x", "isCrossRepository": False,
            "author": {"login": author}, "labels": {"nodes": [{"name": l} for l in labels]},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": "FAILURE", "contexts": {
                "pageInfo": {"hasNextPage": False}, "nodes": checks() if nodes is None else nodes}}}}]}}


# The boards the sweep leaves when it ran a head again for RELEASE.
DECIDED = {"decision_rerun_head": HEAD, "decision_rerun_ref": RELEASE}
SET_UP = {"setup_stop": "Setting up the way failed (x)", "setup_stop_head": HEAD, "setup_stop_ref": NEWER,
          "setup_rerun_head": HEAD, "setup_rerun_ref": RELEASE}
REREVIEWED = {"rereview_ran": f"{HEAD}:abc", "stop_swept_head": HEAD, "stop_swept_ref": RELEASE}


class World:
    """o/r with the autopilot's pull request #8 at HEAD, stopped by the bot,
    closing the accepted issue #7: gh stood in, its calls kept."""

    def __init__(self, tmp_path, monkeypatch, board=DECIDED, node=None, log=None, red=FAILED, latest=RELEASE):
        fx = tmp_path / "fx"
        fx.mkdir()
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("LATEST_REF", latest), ("GITHUB_RUN_ID", "4242")):
            monkeypatch.setenv(k, v)
        self.env, self.ap = monkeypatch.setenv, autopilot()
        if board:
            self.ap.set_board("o/r", 8, "pr", **board)
        self.node, self.log, self.log_error = node or pr(), log if log is not None else gathered(tmp_path, [LIMIT, (B, "reproduced", "passed")]), ""
        self.runs = [{"id": OTHER, "status": "completed", "conclusion": "success", "head_sha": HEAD, "created_at": ago(minutes=5)},
                     {"id": PIPELINE, "status": "completed", "conclusion": "failure", "head_sha": HEAD, "created_at": ago(hours=3)}]
        self.jobs = {PIPELINE: self.listed(red), OTHER: [{"id": 1, "name": "test-first", "conclusion": "skipped"}]}
        self.labelled_by, self.refuse, self.busy = "dilux-bot[bot]", False, []
        self.accepted = (True, "a person's `accepted`")
        self.posted, self.read = [], []
        monkeypatch.setattr(self.ap, "gh", self.gh)
        monkeypatch.setattr(self.ap, "job_log", self.job_log)
        monkeypatch.setattr(self.ap, "accepted_now", lambda repo, n, pol, var: (*self.accepted, {"number": n}))
        monkeypatch.setattr(self.ap, "runs_busy", lambda repo, n, *a, **k: list(self.busy))

    @staticmethod
    def listed(red, green=("conventions / Conventions", "test-first / Test first (plan)", "test-first / Test first (the tests, no secrets) 0")):
        return [{"id": 900 + i, "name": n, "conclusion": "failure" if n in red else "success"} for i, n in enumerate((*green, *red))]

    def gh(self, *args, input_text=None):
        a = [str(x) for x in args]
        if a[:3] == ["api", "-X", "POST"]:
            self.posted.append(a[3])
            # What the sweep marked is on the board before it asks.
            assert self.ap.board_state("o/r", 8, "pr")[0].get("limit_rerun_head") == HEAD, "asked before it was marked"
            if self.refuse:
                raise RuntimeError("HTTP 403: Unable to retry this workflow run because it was created over a month ago")
            return ""
        if a[:2] == ["api", "graphql"]:
            return json.dumps([{"data": {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": False}, "nodes": [self.node]}}}}])
        if a[:3] == ["pr", "view", "8"]:
            return json.dumps({"closingIssuesReferences": [{"number": 7}]})
        self.read.append(a[1])
        if a[1].startswith("repos/o/r/actions/runs?"):
            assert f"head_sha={HEAD}" in a[1]
            return json.dumps([{"workflow_runs": self.runs, "total_count": len(self.runs)}])
        if a[1] == "repos/o/r/issues/8/events":
            return json.dumps([[{"event": "labeled", "label": {"name": "needs-human"}, "actor": {"login": self.labelled_by}}]])
        for run, jobs in self.jobs.items():
            if a[1].startswith(f"repos/o/r/actions/runs/{run}/jobs?"):
                return json.dumps([{"jobs": jobs, "total_count": len(jobs)}])
        raise AssertionError(f"not read here: {a}")

    def job_log(self, repo, job):
        assert job == next(j["id"] for j in self.jobs[PIPELINE] if j["name"] == GATHER), "only the job that gathers the results is read"
        return ("", self.log_error) if self.log_error else (self.ap.failed_steps(self.log), "")

    def sweep(self, code=0):
        """One hourly pass: what it asked GitHub to run."""
        self.posted.clear()
        assert self.ap.main(["sweep", "setup-rerun"]) == code
        return list(self.posted)

    def board(self):
        st, intact = self.ap.board_state("o/r", 8, "pr")
        assert intact
        return st


AGAIN_ONCE = [f"repos/o/r/actions/runs/{PIPELINE}/rerun-failed-jobs"]
WHOLE_ONCE = [f"repos/o/r/actions/runs/{PIPELINE}/rerun"]


# C3 -------------------------------------------------------------------------

@pytest.mark.parametrize("board", [DECIDED, SET_UP, REREVIEWED], ids=["decision", "set-up", "review"])
def test_the_failed_jobs_run_again_once_per_head_and_release(tmp_path, monkeypatch, board):
    w = World(tmp_path, monkeypatch, board)
    assert w.sweep() == AGAIN_ONCE
    assert (w.board().get("limit_rerun_head"), w.board().get("limit_rerun_ref")) == (HEAD, RELEASE)
    # Red again under the same release: nothing more.
    assert w.sweep() == [] and w.sweep() == []


def test_a_newer_release_runs_them_once_more(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    assert w.sweep() == AGAIN_ONCE
    w.env("LATEST_REF", NEWER)
    assert w.sweep() == AGAIN_ONCE
    assert w.board().get("limit_rerun_ref") == NEWER
    assert w.sweep() == []


def test_a_run_whose_second_pass_ended_green_runs_whole(tmp_path, monkeypatch):
    # A run of a release older than the AGAIN of test-first.yml: its failed
    # jobs only read the results, so the job that runs the test is not one.
    red = (VERDICT, GATHER)
    w = World(tmp_path, monkeypatch, node=pr(checks(red)), red=red)
    assert w.sweep() == WHOLE_ONCE
    assert w.sweep() == []


def test_a_run_whose_results_files_are_about_to_go_runs_whole(tmp_path, monkeypatch):
    # The verdict reads the first pass's results files, which the workflow
    # keeps a few days: past that, only a whole run has them all.
    kept = {s["with"]["retention-days"] for j in workflow("test-first.yml")["jobs"].values() for s in j["steps"] if "retention-days" in (s.get("with") or {})}
    w = World(tmp_path, monkeypatch)
    assert w.sweep() == AGAIN_ONCE
    assert w.ap.LIMIT_RESULTS_HOURS + 24 <= min(kept) * 24
    w.runs[1]["created_at"] = ago(days=min(kept))
    w.env("LATEST_REF", NEWER)
    assert w.sweep() == WHOLE_ONCE


def test_a_refusal_by_github_is_said_and_not_asked_every_hour(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch)
    w.refuse = True
    assert w.sweep() == AGAIN_ONCE
    assert "::warning::#8" in capsys.readouterr().out
    assert w.sweep() == []


def test_a_board_that_cannot_be_written_runs_nothing(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    assert w.sweep() == AGAIN_ONCE, "the case runs when its board can be written"
    w.env("LATEST_REF", NEWER)

    def failing(*args, **keys):
        raise RuntimeError("HTTP 502")

    monkeypatch.setattr(w.ap, "set_board", failing)
    assert w.sweep(code=1) == []


def test_a_log_that_cannot_be_read_waits_for_the_next_sweep(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    w.log_error = "gh: Bad Gateway (HTTP 502)"
    assert w.sweep(code=1) == [] and not w.board().get("limit_rerun_head")
    w.log_error = ""
    assert w.sweep() == AGAIN_ONCE
    # One GitHub no longer keeps never comes back: said, and no failed sweep.
    w.env("LATEST_REF", NEWER)
    w.log_error = "gh: Gone (HTTP 410)"
    assert w.sweep() == []


# C4 -------------------------------------------------------------------------

def runs_nothing(w, code=0):
    """Nothing asked and nothing written, however many sweeps pass."""
    return w.sweep(code) == [] and w.sweep(code) == [] and not w.board().get("limit_rerun_head")


@pytest.mark.parametrize("more", [
    ("review / Claude review", "FAILURE"), ("tests / E2E", "CANCELLED"), ("auto-merge / Auto-merge decision", "TIMED_OUT")])
def test_any_other_failed_check_runs_nothing_again(tmp_path, monkeypatch, more):
    w = World(tmp_path, monkeypatch, node=pr(checks(more=[more])))
    assert runs_nothing(w)
    # Not even its log is read.
    assert w.read == []
    w.node = pr()
    assert w.sweep() == AGAIN_ONCE, "that check alone held it"


def test_a_red_status_or_a_check_still_running_runs_nothing_again(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, node=pr([*checks(), {"__typename": "StatusContext", "context": "ci/y", "state": "FAILURE"}]))
    assert runs_nothing(w)
    w.node = pr([*checks(), {"__typename": "CheckRun", "name": "tests / E2E", "status": "IN_PROGRESS", "conclusion": None}])
    assert runs_nothing(w)
    w.node = pr()
    assert w.sweep() == AGAIN_ONCE


def test_another_failed_job_of_that_run_runs_nothing_again(tmp_path, monkeypatch):
    # Red in the run though the head's checks do not list it: a re-run of
    # the run's failed jobs would run it too.
    w = World(tmp_path, monkeypatch)
    w.jobs[PIPELINE].append({"id": 990, "name": "review / Claude review", "conclusion": "failure"})
    assert runs_nothing(w)
    w.jobs[PIPELINE].pop()
    assert w.sweep() == AGAIN_ONCE


@pytest.mark.parametrize("results, unreached", [
    # Ran and failed at the head, beside the one that could not run.
    ([LIMIT, (B, "reproduced", "reproduced")], ()),
    # The same test: it could not run at the base, and failed at the head.
    ([(A, "limit", "reproduced")], ()),
    # `broken`, at the head or beside a `limit`.
    ([LIMIT, (B, "reproduced", "broken")], ()),
    ([(A, "broken", "limit")], ()),
    # Did not run at all.
    ([LIMIT], (B,)),
    # No `limit`: a fix whose test does not show the bug.
    ([(A, "passed", "passed")], ()),
], ids=["another-failed", "failed-at-the-head", "another-broken", "broken-beside", "did-not-run", "no-limit"])
def test_a_test_that_ran_and_failed_runs_nothing_again(tmp_path, monkeypatch, results, unreached):
    log = gathered(tmp_path, results, unreached)
    assert f"| `{results[0][0]}` | {results[0][1]} | {results[0][2]} |" in log, "the table is there"
    w = World(tmp_path, monkeypatch, log=log)
    assert runs_nothing(w)
    assert any("/jobs?" in path for path in w.read), "the verdict's own table decided it"


def test_every_kind_of_limit_beside_tests_that_passed_runs_again(tmp_path, monkeypatch):
    # What the cases above are not: a `limit` at either side or both, beside
    # tests that passed at the head whatever they gave at the base.
    for i, results in enumerate(([(A, "limit", "limit")], [(A, "reproduced", "limit")], [LIMIT, (B, "broken", "passed")],
                                 [(A, "skipped", "limit"), (B, "skipped", "passed")])):
        folder = tmp_path / str(i)
        folder.mkdir()
        assert World(folder, monkeypatch, log=gathered(folder, results)).sweep() == AGAIN_ONCE, results


ROWS = ["| Test | At the base | At the head |", "| --- | --- | --- |", f"| `{A}` | limit | passed |"]


@pytest.mark.parametrize("lines", [
    ROWS, ["```", *ROWS, "```"], ["```", "``````", *ROWS],
    # A line that looks like a step's start cuts the log inside the fence.
    ["##[group]Run x", "##[endgroup]", *ROWS], ["##[group]Run x", "##[endgroup]", *ROWS, "```", "x", "````", "y"]],
    ids=["plain", "fenced", "longer-fence", "a-step", "a-step-and-fences"])
def test_a_table_the_tests_own_output_imitates_is_never_read(tmp_path, monkeypatch, lines):
    log = gathered(tmp_path, [LIMIT, (B, "limit", "reproduced")], lines=lines)
    w = World(tmp_path, monkeypatch, log=log)
    assert runs_nothing(w)


def test_a_failed_plan_or_no_table_runs_nothing_again(tmp_path, monkeypatch):
    # The verdict failed for its plan: no job gathered any result.
    w = World(tmp_path, monkeypatch)
    w.jobs[PIPELINE] = [{"id": 1, "name": f"{VERDICT} (plan)", "conclusion": "failure"}, {"id": 2, "name": GATHER, "conclusion": "skipped"},
                        {"id": 3, "name": VERDICT, "conclusion": "failure"}]
    assert runs_nothing(w)
    # A run at the same head, newer, whose plan failed, decides over an older.
    w.jobs[PIPELINE], w.jobs[OTHER] = World.listed(FAILED), w.jobs[PIPELINE]
    assert runs_nothing(w)
    w.jobs[OTHER] = []
    w.log = "2026-12-30T10:00:00.1234567Z ##[error]The central scripts could not be fetched from DiluxOne/.github; nothing of this job ran."
    assert runs_nothing(w)


def test_a_head_the_sweep_never_ran_again_runs_nothing(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, board={"decision_rerun_head": "e" * 40, "decision_rerun_ref": RELEASE})
    assert runs_nothing(w)
    for board in ({}, {"decision_rerun_head": HEAD}, {"rereview_ran": f"{HEAD}:abc"}, {"stop_swept_head": HEAD, "stop_swept_ref": RELEASE}):
        assert w.ap.limit_rerun(pr(), board, ["autopilot", "needs-human"], RELEASE)[0] == "", board
    assert w.ap.limit_rerun(pr(), DECIDED, ["autopilot", "needs-human"], RELEASE)[0] == "rerun"
    assert w.ap.limit_rerun(pr(), DECIDED, ["autopilot", "needs-human"], "")[0] == "", "the latest release could not be read"


def test_what_a_person_holds_runs_nothing_again(tmp_path, monkeypatch, capsys):
    w = World(tmp_path, monkeypatch)
    # A person's own needs-human, another's pull request, a claimed one, a
    # fork's, one no longer stopped.
    w.labelled_by = "someone"
    assert runs_nothing(w)
    w.labelled_by = "dilux-bot[bot]"
    for node in (pr(author="someone"), pr(labels=("autopilot", "needs-human", "claimed")), dict(pr(), isCrossRepository=True), pr(labels=("autopilot",))):
        w.node = node
        assert runs_nothing(w)
    w.node = pr()
    # Its issue no longer accepted, or its run in progress.
    w.accepted = (False, "nobody accepted it")
    assert runs_nothing(w)
    assert "#8: held: its issue #7 is not accepted (nobody accepted it)" in capsys.readouterr().out
    w.accepted, w.busy = (True, "a person's `accepted`"), [123]
    assert runs_nothing(w)
    # A board edited by hand.
    w.busy = []
    with monkeypatch.context() as m:
        real = w.ap.board_state
        m.setattr(w.ap, "board_state", lambda *a: (real(*a)[0], False))
        assert w.sweep() == []
    assert w.sweep() == AGAIN_ONCE, "each of them alone held it"


# C5 -------------------------------------------------------------------------

def needs_of(jobs, name):
    needs = jobs[name].get("needs") or []
    return [needs] if isinstance(needs, str) else needs


def runs_again(jobs, failed):
    """The jobs GitHub runs again for "re-run failed jobs": FAILED, and every
    job that depends on one of them, at any distance."""
    again = set(failed)
    while True:
        more = {n for n in jobs if n not in again and again & set(needs_of(jobs, n))}
        if not more:
            return again
        again |= more


def test_the_merge_decision_is_taken_again_in_the_same_run(tmp_path, monkeypatch):
    # The sweep asks the run itself, never one job of "Test first" alone: a
    # job's own re-run would leave out what the others give the decision.
    w = World(tmp_path, monkeypatch)
    assert w.sweep() == AGAIN_ONCE
    # In "Test first", the job that runs the test, its verdict's two after it.
    checked = workflow("test-first.yml")["jobs"]
    assert runs_again(checked, {"again", "gather", "verdict"}) == {"again", "gather", "verdict"}
    assert "again" in needs_of(checked, "gather") and "gather" in needs_of(checked, "verdict")
    # In a product's pipeline, the decision, which needs the whole of it.
    pipeline = workflow("org-pull-request.yml")["jobs"]
    assert pipeline["test-first"]["uses"].startswith("DiluxOne/.github/.github/workflows/test-first.yml@")
    again = runs_again(pipeline, {"test-first"})
    assert "auto-merge" in again and "test-first" in needs_of(pipeline, "auto-merge")
    # Not the review: its verdict at the same head is reused, not paid again.
    assert "review" not in again


@pytest.mark.parametrize("current, starts", [("true", True), ("false", False)])
def test_the_decision_starts_with_the_reviews_kept_outputs(tmp_path, monkeypatch, current, starts):
    w = World(tmp_path, monkeypatch)
    assert w.sweep() == AGAIN_ONCE
    # Its `if:` as GitHub reads it in the second attempt: the review's result
    # and outputs are the first's. It holds for a head that is still current.
    said = {"github.event_name": "pull_request", "github.repository": "o/r", "needs.review.result": "success",
            "needs.review.outputs.current": current, "needs.review.outputs.rate-limited": ""}
    assert evaluate(workflow("org-pull-request.yml")["jobs"]["auto-merge"]["if"], said) is starts


def test_a_whole_run_takes_the_decision_again_too(tmp_path, monkeypatch):
    red = (VERDICT, GATHER)
    w = World(tmp_path, monkeypatch, node=pr(checks(red)), red=red)
    assert w.sweep() == WHOLE_ONCE
    # In DiluxOne/.github the decision is in the engine's run, which every
    # end of the pull request's run starts, a re-run's too.
    engine, own = workflow("pull-request-engine.yml"), workflow("pull-request.yml")
    started = (engine.get("on") or engine[True])["workflow_run"]
    assert own["name"] in started["workflows"] and started["types"] == ["completed"]
    assert "auto-merge" in engine["jobs"] and "test-first" in own["jobs"]
