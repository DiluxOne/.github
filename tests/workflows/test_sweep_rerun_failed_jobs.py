"""#1493: the sweep re-ran the failed jobs of one run one by one: GitHub
refused all but the first ("already running", HTTP 403), and the pass ended
with "the continue could not be asked for". Now a run with two failed jobs or
more gets one `rerun-failed-jobs`, a run already running is no failure, and a
job GitHub refuses because its run has a later attempt goes through its run
(DiluxOne/diluxone-fm#540, #563 and #565)."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("autopilot_1493", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

OLD_ATTEMPT = "gh: Only jobs from the current attempt can be re-run (HTTP 403)"
RUNNING = "gh: The workflow run containing this job is already running (HTTP 403)"


def red(name, id, run):
    return {"id": id, "name": name, "status": "completed", "conclusion": "failure", "app": ap.ACTIONS_APP, "run_id": run,
            "url": f"https://github.com/o/r/actions/runs/{run}/job/{id}", "started_at": None, "completed_at": None,
            "log": "FAIL one test", "limit": None}


def apply(runs, refuse=None, left=(), dead=()):
    """head_check_steps' answer to RUNS through head_checks_apply: the paths
    posted, and the checks it says failed. REFUSE: {path end: error};
    LEFT, red checks no step re-runs; DEAD, cancelled runs of the head."""
    posted = []

    def call(*args):
        path = args[-1]
        posted.append(path.removeprefix("repos/o/r/actions/"))
        for end, error in (refuse or {}).items():
            if path.endswith(end):
                raise RuntimeError(error)
        return ""

    steps = ap.head_check_steps(["absent"] if dead else [], [*runs, *left], list(dead))
    assert [s["step"] for s in steps] == ["rerun"] * (len(runs) + len(dead)), steps
    return posted, ap.head_checks_apply("o/r", 5, 7, "a" * 40, steps, call=call, board=lambda *a, **k: None)


def test_c1_five_failed_jobs_of_one_run_are_one_call(capsys):
    posted, failed = apply([red(f"suite {i}", i, 77) for i in range(1, 6)])
    assert posted == ["runs/77/rerun-failed-jobs"] and failed == []
    said = capsys.readouterr().out
    assert all(f"`suite {i}`" in said for i in range(1, 6)), said


def test_c2_one_failed_job_is_re_run_alone():
    posted, failed = apply([red("lint", 1, 70), red("unit", 2, 77), red("e2e", 3, 77)])
    assert posted == ["jobs/1/rerun", "runs/77/rerun-failed-jobs"] and failed == []


@pytest.mark.parametrize("runs, end", [
    ([red("unit", 2, 77)], "jobs/2/rerun"),
    ([red("unit", 2, 77), red("e2e", 3, 77)], "runs/77/rerun-failed-jobs"),
])
def test_c3_a_run_already_running_is_no_failure(runs, end, capsys):
    posted, failed = apply(runs, {end: RUNNING})
    assert posted == [end] and failed == []
    assert "could not be re-run" not in capsys.readouterr().out


def test_c3_any_other_refusal_still_fails():
    for error in ("HTTP 502: Bad Gateway", "Resource not accessible by integration (HTTP 403)"):
        posted, failed = apply([red("unit", 2, 77), red("e2e", 3, 77)], {"rerun-failed-jobs": error})
        assert posted == ["runs/77/rerun-failed-jobs"] and failed == ["unit", "e2e"], error


def test_a_job_of_an_earlier_attempt_goes_through_its_run():
    posted, failed = apply([red("unit", 2, 77)], {"jobs/2/rerun": OLD_ATTEMPT})
    assert posted == ["jobs/2/rerun", "runs/77/rerun-failed-jobs"] and failed == []
    # Refused there too: said, and tried again by the next sweep.
    posted, failed = apply([red("unit", 2, 77)], {"jobs/2/rerun": OLD_ATTEMPT, "rerun-failed-jobs": "HTTP 502"})
    assert posted == ["jobs/2/rerun", "runs/77/rerun-failed-jobs"] and failed == ["unit"]


def test_a_run_with_a_red_gate_is_never_re_run_by_its_failed_jobs():
    review = red("review / Claude review", 9, 77)
    # The gate stays the pipeline's: one job runs, the rest at the next pass.
    posted, failed = apply([red("unit", 2, 77), red("e2e", 3, 77)], {"jobs/3/rerun": RUNNING}, left=[review])
    assert posted == ["jobs/2/rerun", "jobs/3/rerun"] and failed == []
    posted, failed = apply([red("unit", 2, 77)], {"jobs/2/rerun": OLD_ATTEMPT}, left=[review])
    assert posted == ["jobs/2/rerun"] and failed == ["unit"]
    # A gate red in another run holds nothing here.
    posted, failed = apply([red("unit", 2, 77), red("e2e", 3, 77)], left=[red("review / Claude review", 9, 78)])
    assert posted == ["runs/77/rerun-failed-jobs"] and failed == []


def test_a_run_re_run_whole_is_not_asked_again_for_its_jobs():
    dead = {"id": 77, "status": "completed", "conclusion": "cancelled", "run_attempt": 1, "url": ""}
    posted, failed = apply([red("unit", 2, 77), red("e2e", 3, 77)], dead=[dead])
    assert posted == ["runs/77/rerun"] and failed == []


def test_an_earlier_attempts_run_already_running_is_no_failure():
    posted, failed = apply([red("unit", 2, 77)], {"jobs/2/rerun": OLD_ATTEMPT, "rerun-failed-jobs": RUNNING})
    assert posted == ["jobs/2/rerun", "runs/77/rerun-failed-jobs"] and failed == []
