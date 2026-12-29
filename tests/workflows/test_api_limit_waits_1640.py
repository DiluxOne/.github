"""#1640: an engine job cut by GitHub's API rate limit waits for the reset.

A failed check at an autopilot pull request's head whose log shows GitHub's
API limit (API_LIMIT, #1615) and no failed test is the limit's, not the
change's: no fix round starts, it runs again once the limit reset (C1), a
stop made only for such checks comes off once they succeeded (C2), never a
stop with a product's failure or a person's label (C3), and with its tries
spent the board says it waits on the limit and names the job (C4)."""
import datetime
import importlib.util
import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HEAD = "a" * 40
JOB = "waiting / What waits on whom"
LIMITED = "gh: API rate limit exceeded for installation ID 1. (HTTP 403)"
WAITED = ("##[error]GitHub's API rate limit for the App resets at 2026-12-23T23:26:13Z, after this job's time: "
          "left for the next run")
ENDED = "2026-12-23T23:00:00Z"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def ap():
    sys.path.insert(0, str(ROOT / "scripts"))
    return _load("autopilot_1640", ROOT / "scripts" / "autopilot.py")


def epoch(iso):
    return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def run(i, conclusion="failure", log=LIMITED, name=JOB, ended=ENDED):
    return {"id": i, "name": name, "status": "completed", "conclusion": conclusion, "app": "github-actions", "run_id": 100 + i,
            "url": f"https://github.com/o/r/actions/runs/{100 + i}/job/{i}", "started_at": ended, "completed_at": ended,
            "log": log if conclusion != "success" else None, "needs": []}


def steps_at(ap, required, runs, now):
    assert "now" in inspect.signature(ap.head_check_steps).parameters, "head_check_steps reads no time: it cannot wait for a reset"
    return ap.head_check_steps(required, runs, [], now=now)


# C1 -------------------------------------------------------------------------

def test_c1_the_reset_is_read_from_the_log_or_an_hour_after_the_attempt(ap):
    assert hasattr(ap, "api_limit_reset"), "no reset is read from a limited job's log"
    assert ap.api_limit_reset(WAITED, ENDED) == epoch("2026-12-23T23:26:13Z")
    assert ap.api_limit_reset("gh: GitHub's API rate limit resets at 1766532373", ENDED) == 1766532373
    # No time in the log: the primary limit's window after the attempt's end.
    assert ap.api_limit_reset(LIMITED, ENDED) == epoch(ENDED) + 3600
    # A forged far-future reset is capped at an hour after the attempt.
    assert ap.api_limit_reset("GitHub's API rate limit for the App resets at 2099-01-01T00:00:00Z", ENDED) == epoch(ENDED) + 3600


def test_c1_before_the_reset_nothing_runs_and_no_round_starts(ap):
    steps = steps_at(ap, [JOB], [run(1)], epoch(ENDED) + 60)
    assert [s["step"] for s in steps] == ["limit-wait"], steps
    assert steps[0]["check"] == JOB and steps[0]["reset"] == epoch(ENDED) + 3600
    assert ap.red_checks_of(steps) == []
    pr = {"headRefOid": HEAD, "isDraft": False, "labels": [{"name": "autopilot"}], "author": {"login": "dilux-bot[bot]"}}
    what, why = ap.head_steps_step(steps, pr)
    assert what == "" and JOB in why, (what, why)


def test_c1_once_the_reset_passed_it_runs_again(ap):
    steps = steps_at(ap, [JOB], [run(1)], epoch(ENDED) + 3601)
    assert [s["step"] for s in steps] == ["rerun"], steps
    assert ap.red_checks_of(steps) == []


def test_c1_a_limit_with_a_failed_test_is_the_change_s_as_today(ap):
    log = LIMITED + "\nFAILED tests/test_a.py::test_b - AssertionError\n1 failed"
    steps = steps_at(ap, [JOB], [run(1, log=log), run(2, log=log)], epoch(ENDED) + 60)
    assert [s["step"] for s in steps] == ["fix"]


def test_c1_dependabot_s_pass_opens_no_issue_while_it_waits(ap):
    steps = steps_at(ap, [JOB], [run(1)], epoch(ENDED) + 60)
    pr = {"number": 3, "state": "OPEN", "author": {"login": "app/dependabot"}, "headRefName": "dependabot/npm/x-1"}
    what, why = ap.dependabot_red_step("o/r", pr, steps, None)
    assert what == "" and "limit" in why, (what, why)


def test_c1_the_board_names_it_and_clears_it(ap):
    steps = steps_at(ap, [JOB], [run(1)], epoch(ENDED) + 60)
    wrote = []
    ap.head_checks_apply("o/r", 5, 7, HEAD, steps, call=lambda *a: "", board=lambda *a, **k: wrote.append((a, k)), state={})
    keys = [k for a, k in wrote if a[1] == 5]
    assert keys and keys[-1]["api_limit_checks"] == [JOB] and keys[-1]["api_limit_head"] == HEAD
    assert keys[-1]["api_limit_spent"] is False and keys[-1]["api_limit_reset"] == int(epoch(ENDED) + 3600)
    wrote.clear()
    state = {"api_limit_head": HEAD, "api_limit_checks": [JOB]}
    ap.head_checks_apply("o/r", 5, 7, HEAD, [], call=lambda *a: "", board=lambda *a, **k: wrote.append((a, k)), state=state,
                         limit_board=True)
    assert [k for a, k in wrote if a[1] == 5] == [{"api_limit_checks": None, "api_limit_head": None, "api_limit_reset": None,
                                                    "api_limit_spent": None}]
