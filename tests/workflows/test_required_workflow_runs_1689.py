"""#1689: whether an issue has an autopilot run in progress is read while a run
of the organisation's required workflow is too. gh stood in as it answers on
GitHub: `gh run view` and `gh run rerun` look the run's workflow up in the
repository and get a 404 for a required one; the API answers."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/diluxone-x"
REQUIRED, OURS, OTHER = "11", "12", "13"
JOBS = {REQUIRED: ["review / Claude review", "Merge verdict"],
        OURS: [f"job {i}" for i in range(120)] + ["Autopilot (continue) · may it run · #7"],
        OTHER: ["Autopilot (start) · may it run · #70"]}


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_required_runs", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def github(*args, input_text=None):
    """gh: REQUIRED and OURS in progress, OTHER queued."""
    if args[:2] == ("run", "list"):
        return f"{REQUIRED}\n{OURS}\n" if "in_progress" in args else f"{OTHER}\n"
    if args[0] == "run":
        raise RuntimeError(f"failed to get run: HTTP 404: Not Found (https://api.github.com/repos/{REPO}/actions/workflows/1)")
    names = next(jobs for run, jobs in JOBS.items() if args[1].startswith(f"repos/{REPO}/actions/runs/{run}/jobs"))
    return "\n".join(names if "--paginate" in args else names[:100])


def busy(gh, number=7):
    """The runs read, or the error a read ended in."""
    try:
        return autopilot().runs_busy(REPO, number, gh)
    except RuntimeError as err:
        return str(err)


def test_c1_c2_the_issues_run_is_found_beside_a_required_workflows():
    assert busy(github) == [OURS]
    assert busy(github, 8) == [], "an issue with no run of its own is free"


def test_c3_a_refused_read_is_still_an_error():
    def refused(*args, input_text=None):
        if args[0] == "api":
            raise RuntimeError("HTTP 502")
        return github(*args)
    with pytest.raises(RuntimeError):
        autopilot().runs_busy(REPO, 7, refused)


def test_c4_the_failed_jobs_of_a_required_workflows_run_run_again(monkeypatch, capsys):
    ap, posted = autopilot(), []

    def gh(*args, **kw):
        if args[:2] == ("pr", "list"):
            return json.dumps([{"number": 9, "author": {"login": "app/dilux-bot"}, "headRefOid": "h9"}])
        if args[0] == "run":
            return github(*args)
        if args[1].endswith("/issues/9/comments"):
            return json.dumps([[{"user": {"login": "dilux-bot[bot]"}, "body": ap.MAIN_RED_MARK.format(number=12)}]])
        if "actions/runs?head_sha=h9" in args[1]:
            return json.dumps({"workflow_runs": [{"id": 5, "status": "completed", "conclusion": "failure", "name": "Pull request"}]})
        if "PUT" in args:
            raise RuntimeError("gh: merge conflict between base and head (HTTP 422)")
        posted.append(args)
        return ""

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("ISSUE", "12")
    assert ap.main(["main-red-closed"]) == 0
    assert posted == [("api", "-X", "POST", f"repos/{REPO}/actions/runs/5/rerun-failed-jobs")]
    assert "could not run again" not in capsys.readouterr().out
