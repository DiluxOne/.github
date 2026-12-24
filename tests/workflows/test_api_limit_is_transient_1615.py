"""#1615: a job stopped by GitHub's API limit is not a failure of the change.

`own_fixable` (scripts/autopilot.py) says whether a failed check of a pull
request is the change's to fix in a round. DiluxOne/diluxone-fm#612's only red
check was a job of the engine whose log named GitHub's API limit: a round
started, found nothing to fix and stopped for a person. Pure functions only."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JOB = {"id": 1, "name": "waiting / What waits on whom", "workflow_name": "Issues", "conclusion": "failure", "status": "completed"}
MAIN = [dict(JOB, id=9, conclusion="success")]


@pytest.fixture(scope="module")
def ap():
    spec = importlib.util.spec_from_file_location("autopilot_1615", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def decided(ap, log):
    return ap.own_fixable([JOB], MAIN, {1: log}, {}, "a" * 40)


@pytest.mark.parametrize("line", [
    "gh: API rate limit exceeded for installation ID 1. (HTTP 403)",
    "HTTP 403: You have exceeded a secondary rate limit. Please wait a few minutes before you try again.",
])
def test_c1_the_api_s_own_lines_start_no_round(ap, line):
    got = decided(ap, line)
    assert got["fix"] is False, got
    assert ap.rerunnable(line), "it is one to run again"


@pytest.mark.parametrize("line", [
    "RuntimeError: the board could not be read: gh: GitHub's API rate limit (primary) is spent: it waits 60 s, until 2026-12-23T23:44:50Z, and runs `gh api --paginate…` again.",
    "##[error]GitHub's API rate limit for the App resets at 2026-12-23T23:26:13Z, after this job's time: left for the next run",
])
def test_c2_the_waiting_gh_s_lines_start_no_round(ap, line):
    got = decided(ap, line)
    assert got["fix"] is False, got
    assert ap.rerunnable(line), "it is one to run again"


def test_c2_the_lines_are_the_ones_gh_wait_writes():
    said = (ROOT / "scripts" / "gh-wait.sh").read_text(encoding="utf-8")
    assert "GitHub's API rate limit ($kind) is spent: it waits" in said
    assert "GitHub's API rate limit for the App resets at $(iso \"$at\"), after this job's time" in said


def test_c3_any_other_failure_starts_a_round_as_today(ap):
    assert decided(ap, "Expected: 121, got 120")["fix"] is True
    # A test that failed is the change's, whatever else its log names.
    log = "gh: API rate limit exceeded\nFAILED tests/test_a.py::test_b - AssertionError\n1 failed, 3 passed"
    assert not ap.rerunnable(log)
    assert decided(ap, log)["fix"] is True
