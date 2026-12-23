"""#1574: a run whose latest attempt was cancelled before it had any job is
refused by GitHub's `rerun-failed-jobs` ("This workflow run cannot be
retried", HTTP 403), and the sweep asked for it on every pass. Now the whole
run is asked for once. And a ready pull request in conflict with main whose
red checks only ask for a re-run gets the round that merges main first
(DiluxOne/diluxone-fm#540, #563 and #565)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("autopilot_1574", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

NOT_RETRIED = "gh: This workflow run cannot be retried (HTTP 403)"
OLD_ATTEMPT = "gh: Only jobs from the current attempt can be re-run (HTTP 403)"
RUNNING = "gh: The workflow run containing this job is already running (HTTP 403)"
FAILED_JOBS, WHOLE = "runs/77/rerun-failed-jobs", "runs/77/rerun"


def red(name, id):
    return {"id": id, "name": name, "status": "completed", "conclusion": "failure", "app": ap.ACTIONS_APP, "run_id": 77,
            "url": f"https://github.com/o/r/actions/runs/77/job/{id}", "started_at": None, "completed_at": None,
            "log": "FAIL one test", "limit": None}


def steps_of(*runs):
    steps = ap.head_check_steps([], list(runs), [])
    assert [s["step"] for s in steps] == ["rerun"] * len(runs), steps
    return steps


def apply(steps, refuse):
    """The paths posted, and the checks said to have failed."""
    posted = []

    def call(*args):
        path = args[-1].removeprefix("repos/o/r/actions/")
        posted.append(path)
        if path in refuse:
            raise RuntimeError(refuse[path])
        return ""

    return posted, ap.head_checks_apply("o/r", 5, 7, "a" * 40, steps, call=call, board=lambda *a, **k: None)


def test_c1_the_whole_run_is_asked_for_once(capsys):
    posted, failed = apply(steps_of(red("unit", 2), red("e2e", 3)), {FAILED_JOBS: NOT_RETRIED})
    assert posted == [FAILED_JOBS, WHOLE] and failed == []
    said = capsys.readouterr().out
    assert f"re-ran `unit`, `e2e` ({WHOLE}" in said and "could not be re-run" not in said, said


def test_c1_a_job_of_an_earlier_attempt_gets_there_too():
    posted, failed = apply(steps_of(red("unit", 2)), {"jobs/2/rerun": OLD_ATTEMPT, FAILED_JOBS: NOT_RETRIED})
    assert posted == ["jobs/2/rerun", FAILED_JOBS, WHOLE] and failed == []


def test_c1_a_whole_run_already_running_is_no_failure():
    posted, failed = apply(steps_of(red("unit", 2), red("e2e", 3)), {FAILED_JOBS: NOT_RETRIED, WHOLE: RUNNING})
    assert posted == [FAILED_JOBS, WHOLE] and failed == []


def test_c2_the_whole_run_refused_too_is_a_failure(capsys):
    posted, failed = apply(steps_of(red("unit", 2), red("e2e", 3)), {FAILED_JOBS: NOT_RETRIED, WHOLE: NOT_RETRIED})
    assert posted == [FAILED_JOBS, WHOLE] and failed == ["unit", "e2e"]
    assert "could not be re-run" in capsys.readouterr().out


def test_c2_any_other_refusal_never_asks_for_the_whole_run():
    for error in ("HTTP 502: Bad Gateway", "Resource not accessible by integration (HTTP 403)"):
        posted, failed = apply(steps_of(red("unit", 2), red("e2e", 3)), {FAILED_JOBS: error})
        assert posted == [FAILED_JOBS] and failed == ["unit", "e2e"], error


def sweep(merge, draft=False, labels=(), issue_labels=(), board=None):
    pr = {"number": 5, "isDraft": draft, "mergeStateStatus": merge, "headRefOid": "a" * 40, "body": "",
          "labels": [{"name": n} for n in ("autopilot", *labels)], "author": {"login": ap.BOT_LOGINS[0]}}
    return ap.sweep_step(pr, issue_labels, pr_board=board, head_steps=steps_of(red("unit", 2), red("e2e", 3)))


def test_c3_a_conflict_with_main_goes_before_the_re_run():
    what, why = sweep("DIRTY")
    assert what == "continue", (what, why)
    assert (what, why) == ap.sweep_step({"number": 5, "isDraft": False, "mergeStateStatus": "DIRTY", "headRefOid": "a" * 40,
                                         "labels": [{"name": "autopilot"}], "author": {"login": ap.BOT_LOGINS[0]}})


def test_c4_with_no_conflict_the_checks_run_again():
    for merge in ("BLOCKED", "UNSTABLE", "BEHIND", "UNKNOWN"):
        assert sweep(merge)[0] == "rerun", merge


def test_a_conflict_with_no_round_to_start_is_as_before():
    # A draft's re-run, a continue already asked for: the re-run stays.
    assert sweep("DIRTY", draft=True)[0] == "rerun"
    assert sweep("DIRTY", issue_labels=["autopilot:continue"])[0] == "rerun"
    # A person has it: nothing.
    assert sweep("DIRTY", labels=["needs-human"])[0] == ""


def test_a_run_with_a_red_gate_is_never_run_whole():
    gate = dict(red("review / Claude review", 9))
    steps = [s for s in ap.head_check_steps([], [red("unit", 2), gate], []) if s["step"] == "rerun"]
    for error in (OLD_ATTEMPT, NOT_RETRIED):
        posted, failed = apply(steps, {"jobs/2/rerun": error})
        assert posted == ["jobs/2/rerun"] and failed == ["unit"], error
