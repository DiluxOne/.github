"""#1578: whether a pull request's own failed check is fixable asks the head
of the default branch for that check. GitHub files the runs of comments and
labels under that head too (195 runs in DiluxOne/diluxone-fm, 2 of them of
`ci`), and the jobs of every one were read again for each pull request: 2
minutes each, and the sweep's job cut at 15. Only the runs of the failed
checks' workflows are read now."""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("autopilot_1578", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

HEAD, MAIN = "h" * 40, "m" * 40


def job(id, workflow, name, conclusion):
    return {"id": id, "workflow_name": workflow, "name": name, "status": "completed", "conclusion": conclusion}


# The runs at the head of the default branch, and their jobs.
RUNS = [(1, "ci"), (2, "Issues"), (3, "e2e"), (4, "Issues (forks)"), (5, "Pull request comments"), (6, "ci")]
JOBS = {1: [job(11, "ci", "unit", "failure")], 2: [job(21, "Issues", "triage", "success")], 3: [job(31, "e2e", "browser", "success")],
        4: [job(41, "Issues (forks)", "triage", "success")], 5: [job(51, "Pull request comments", "reply", "success")],
        6: [job(61, "ci", "unit", "success")]}


def fake(monkeypatch, jobs=JOBS):
    """gh, answering for the default branch; the runs whose jobs were read."""
    read = []

    def gh(*args, **_):
        path = next(a for a in args if a.startswith("repos/"))
        if path == "repos/o/r":
            return json.dumps({"default_branch": "main"})
        if path == "repos/o/r/commits/main":
            return json.dumps({"sha": MAIN})
        if path.startswith(f"repos/o/r/actions/runs?head_sha={MAIN}"):
            return json.dumps([{"total_count": len(RUNS), "workflow_runs": [{"id": i, "name": n, "event": "push"} for i, n in RUNS]}])
        run = int(re.match(r"repos/o/r/actions/runs/(\d+)/jobs", path).group(1))
        read.append(run)
        return json.dumps([{"jobs": jobs[run]}])

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "job_log", lambda repo, job: ("FAIL the total includes the tax", ""))
    monkeypatch.setattr(ap, "board_state", lambda repo, pr, kind: ({}, True))
    return read


def test_c1_only_the_runs_of_the_failed_checks_workflow_are_read(monkeypatch):
    read = fake(monkeypatch)
    got = ap.own_fix_of("o/r", 9, HEAD, [job(91, "ci", "unit", "failure")])
    assert sorted(read) == [1, 6], read
    assert got["fix"] is True, got


def test_c2_the_runs_of_both_workflows_are_read(monkeypatch):
    read = fake(monkeypatch)
    got = ap.own_fix_of("o/r", 9, HEAD, [job(91, "ci", "unit", "failure"), job(92, "e2e", "browser", "failure")])
    assert sorted(read) == [1, 3, 6], read
    assert got["fix"] is True, got


def test_c1_a_failed_check_with_no_workflow_name_reads_every_run(monkeypatch):
    read = fake(monkeypatch)
    ap.own_fix_of("o/r", 9, HEAD, [dict(job(91, "ci", "unit", "failure"), workflow_name=None)])
    assert sorted(read) == [1, 2, 3, 4, 5, 6], read


def test_c3_a_check_that_fails_on_main_is_not_fixable(monkeypatch):
    fake(monkeypatch, {**JOBS, 6: [job(61, "ci", "unit", "failure")]})
    got = ap.own_fix_of("o/r", 9, HEAD, [job(91, "ci", "unit", "failure")])
    assert got["fix"] is False and got["why"] == "unit fails at the head of the default branch too", got


def test_c3_a_check_that_does_not_run_on_main_is_not_fixable(monkeypatch):
    fake(monkeypatch)
    got = ap.own_fix_of("o/r", 9, HEAD, [job(91, "nightly", "unit", "failure")])
    assert got["fix"] is False and got["why"] == "unit does not pass at the head of the default branch", got


def test_c4_main_red_reads_every_run(monkeypatch):
    read = fake(monkeypatch)
    default, sha, jobs = ap.default_head_jobs("o/r")
    assert (default, sha) == ("main", MAIN) and sorted(read) == [1, 2, 3, 4, 5, 6]
    assert sorted(j["id"] for j in jobs) == [11, 21, 31, 41, 51, 61]
