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
    assert getattr(w.ap, "LIMIT_RESULTS_HOURS", 99) + 24 <= min(kept) * 24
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
