"""#1686: a result of the pull request engine copied onto the head is listed by
GitHub as a job of the pull request's own run; what re-runs a job runs the
engine's in its place, and the engine does not read its copies as a review
of the run's own. gh stood in; the jq of review-reply.yml runs for real."""
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/.github"
HEAD = "a" * 40
RUN, ENGINE, COPY, REAL = 100, 200, 9001, 8001
DECISION = "auto-merge / Auto-merge decision"
REVIEW = "review / Claude review"
SUMMARY = f"Mirrored from the pull request engine's run https://github.com/{REPO}/actions/runs/{ENGINE} (#1610)."


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_mirrored", ROOT / f"scripts/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class GitHub:
    """gh stood in: a pull request's run RUN that holds the copy COPY of the
    engine's job REAL, of the run ENGINE; `posted` keeps the re-runs."""

    def __init__(self, name=DECISION, summary=SUMMARY, title=HEAD, status="completed", path=".github/workflows/pull-request-engine.yml", dead=False):
        self.name, self.summary, self.title, self.status, self.path, self.dead = name, summary, title, status, path, dead
        self.posted = []

    def __call__(self, *args, **_):
        url = next(a for a in args if a.startswith("repos/"))
        if "POST" in args:
            self.posted.append(url)
            return "{}"
        if f"check-runs/{COPY}" in url:
            return json.dumps({"id": COPY, "name": self.name, "external_id": str(ENGINE), "output": {"summary": self.summary}})
        if self.dead and f"runs/{ENGINE}" in url:
            raise RuntimeError("gh: HTTP 502")
        if f"runs/{ENGINE}/jobs" in url:
            jobs, key = [{"id": 8000, "name": "engine · read"}, {"id": REAL, "name": self.name}], "jobs"
        elif url.endswith(f"runs/{ENGINE}"):
            return json.dumps({"id": ENGINE, "path": self.path, "display_title": self.title, "status": self.status})
        elif f"runs/{RUN}/jobs" in url:
            jobs, key = [{"id": 1, "name": "actionlint"}, {"id": COPY - 1, "name": self.name}, {"id": COPY, "name": self.name}], "jobs"
        elif "actions/runs?head_sha" in url:
            jobs, key = [{"id": RUN, "status": "completed"}], "workflow_runs"
        else:
            raise AssertionError(f"not read here: {url}")
        page = {"total_count": len(jobs), key: jobs}
        return json.dumps([page] if "--slurp" in args else page)


def decide(monkeypatch, api):
    ap = load("autopilot")
    boards = []
    monkeypatch.setattr(ap, "gh", api)
    monkeypatch.setattr(ap, "open_pr_nodes", lambda *a: [{
        "number": 8, "isDraft": False, "headRefOid": HEAD, "isCrossRepository": False,
        "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": "PENDING", "contexts": {
            "pageInfo": {"hasNextPage": False}, "nodes": [{"__typename": "CheckRun", "name": "x", "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}])
    monkeypatch.setattr(ap, "board_state", lambda *a, **k: ({}, True))
    monkeypatch.setattr(ap, "set_board", lambda *a, **k: boards.append(k))
    return ap.sweep_decision_rerun(REPO, "c" * 40), boards


def test_c1_the_engines_own_decision_runs_again(monkeypatch):
    api = GitHub()
    failed, boards = decide(monkeypatch, api)
    assert api.posted == [f"repos/{REPO}/actions/jobs/{REAL}/rerun"]
    assert failed == [] and boards[0]["decision_rerun_head"] == HEAD


@pytest.mark.parametrize("api", [GitHub(status="in_progress"), GitHub(title="b" * 40), GitHub(path=".github/workflows/release-lane.yml"), GitHub(dead=True)],
                         ids=["not ended", "another head", "another workflow", "unread"])
def test_c2_nothing_runs_again_and_the_next_sweep_looks(monkeypatch, api):
    failed, boards = decide(monkeypatch, api)
    assert api.posted == []
    assert boards == [], "marked as run again: the next sweep would not look"
    assert failed == ([8] if api.dead else [])


def test_c1_a_job_of_the_runs_own_runs_again_as_before(monkeypatch):
    api = GitHub(summary="")
    decide(monkeypatch, api)
    assert api.posted == [f"repos/{REPO}/actions/jobs/{COPY}/rerun"]


def test_c3_a_red_copy_runs_the_engines_job_again(capsys):
    ap, api = load("autopilot"), GitHub(name="waiting / What waits on whom")
    step = {"step": "rerun", "target": "job", "id": COPY, "run_id": None, "check": api.name, "why": "it failed"}
    assert ap.head_checks_apply(REPO, 8, "", HEAD, [step], call=api, board=lambda *a, **k: None) == []
    assert api.posted == [f"repos/{REPO}/actions/jobs/{REAL}/rerun"]
    api = GitHub(name=api.name, status="in_progress")
    assert ap.head_checks_apply(REPO, 8, "", HEAD, [step], call=api, board=lambda *a, **k: None) == []
    assert api.posted == [] and "left to the next sweep" in capsys.readouterr().out


def test_c3_two_red_copies_of_one_run_run_the_engines_failed_jobs_again():
    ap, api = load("autopilot"), GitHub()
    steps = [{"step": "rerun", "target": "job", "id": COPY, "run_id": RUN, "check": c, "why": "it failed"} for c in ("a", "b")]
    steps[1]["id"] = COPY - 1
    assert hasattr(ap, "mirrored_job"), "nothing tells a copy from a job"
    ap.mirrored_job = lambda repo, head, run, job, read=None: (ENGINE, REAL if job == COPY else REAL + 1)
    ap.head_checks_apply(REPO, 8, "", HEAD, steps, call=api, board=lambda *a, **k: None)
    assert api.posted == [f"repos/{REPO}/actions/runs/{ENGINE}/rerun-failed-jobs"], "the pull request's own run is never asked"


def test_c3_a_copy_that_cannot_be_read_fails_alone(capsys):
    ap = load("autopilot")
    step = {"step": "rerun", "target": "job", "id": COPY, "run_id": None, "check": "a", "why": "it failed"}
    api = GitHub(dead=True)
    assert ap.head_checks_apply(REPO, 8, "", HEAD, [step], call=api, board=lambda *a, **k: None) == ["a"]
    assert api.posted == [] and "::warning::" in capsys.readouterr().out


def test_c4_the_engine_does_not_read_its_copies_as_the_runs_review(monkeypatch):
    run = load("pr-run")
    page = f"https://github.com/{REPO}"
    jobs = [{"name": "actionlint", "html_url": f"{page}/actions/runs/{RUN}/job/1"}, {"name": REVIEW, "html_url": f"{page}/runs/{COPY}"}]
    monkeypatch.setattr(run, "gh", lambda *a, **k: json.dumps([{"jobs": jobs}]))
    assert not run.legacy(run.jobs_of(REPO, RUN))
    # A run whose own YAML holds the review is still left to it.
    jobs[1]["html_url"] = f"{page}/actions/runs/{RUN}/job/2"
    assert run.legacy(run.jobs_of(REPO, RUN))


def test_c5_a_settled_finding_runs_the_engines_review_again():
    text = (ROOT / ".github/workflows/review-reply.yml").read_text(encoding="utf-8")
    jq = re.search(r"commits/\$HEAD/check-runs\" --paginate \\\n\s+--jq '([^']+)'", text).group(1)
    checks = [{"name": REVIEW, "status": "completed", "external_id": str(ENGINE), "details_url": f"https://github.com/{REPO}/runs/{COPY}", "output": {"summary": SUMMARY}},
              {"name": REVIEW, "status": "completed", "external_id": "x", "details_url": f"https://github.com/{REPO}/actions/runs/{RUN}/job/3", "output": {"summary": None}}]
    got = subprocess.run(["jq", "-r", jq], input=json.dumps({"check_runs": checks}), capture_output=True, text=True, check=True)
    assert got.stdout.split() == [str(ENGINE), str(RUN)]
