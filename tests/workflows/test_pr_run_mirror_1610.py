"""The engine's checks on the pull request's head (#1610 C4).

A job of a `workflow_run` run reports on main's commit. pull-request-engine.yml
puts the review's check in progress on the head before the review runs
(`checks`), and each job's result there when the run ends (`mirror`), under
the names they had in the `pull_request` run, with their details in the
engine's run (scripts/pr-run.py). merge-verdict.yml decides again when the
engine's run ends, on the head its title names, and reads them.
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
SHA = "a" * 40
RUN_URL = "https://github.com/o/r/actions/runs/77"


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def pr_run():
    path = ROOT / "scripts/pr-run.py"
    assert path.is_file(), "no scripts/pr-run.py"
    spec = importlib.util.spec_from_file_location("pr_run_c4", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def merge_verdict():
    spec = importlib.util.spec_from_file_location("merge_verdict_c4", ROOT / "scripts/merge-verdict.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ENGINE_JOBS = [
    {"name": "engine · read", "conclusion": "success", "html_url": f"{RUN_URL}/job/1"},
    {"name": "engine · checks", "conclusion": "success", "html_url": f"{RUN_URL}/job/2"},
    {"name": "assignee / Issue assignee", "conclusion": "skipped", "html_url": f"{RUN_URL}/job/3"},
    {"name": "review / Current head", "conclusion": "success", "html_url": f"{RUN_URL}/job/4"},
    {"name": "review / Claude review", "conclusion": "success", "html_url": f"{RUN_URL}/job/5"},
    {"name": "auto-merge / Auto-merge decision", "conclusion": "success", "html_url": f"{RUN_URL}/job/6"},
    {"name": "engine · mirror", "conclusion": None, "status": "in_progress", "html_url": f"{RUN_URL}/job/7"},
]


def test_c4_each_job_goes_on_the_head_under_its_name():
    m = pr_run()
    calls = m.mirror_payloads(ENGINE_JOBS, SHA, RUN_URL, 77, {"review / Claude review": 501})
    names = [b["name"] for _, _, b in calls]
    assert names == ["assignee / Issue assignee", "review / Current head", "review / Claude review", "auto-merge / Auto-merge decision"]
    for method, path, body in calls:
        assert body["status"] == "completed" and body["conclusion"]
        # review-reply.yml and claude-review.yml read the run id from it.
        assert "/actions/runs/77/" in body["details_url"]
        if method == "POST":
            assert path == "check-runs" and body["head_sha"] == SHA
    # The one `checks` put in progress is completed in place, not doubled.
    review = [c for c in calls if c[2]["name"] == "review / Claude review"]
    assert review == [("PATCH", "check-runs/501", review[0][2])] and "head_sha" not in review[0][2]


def test_c4_the_review_is_in_progress_on_the_head_before_it_runs():
    body = pr_run().start_payload(SHA, RUN_URL)
    assert (body["name"], body["head_sha"], body["status"], body["details_url"]) == ("review / Claude review", SHA, "in_progress", RUN_URL)
    jobs = load(WF / "pull-request-engine.yml")["jobs"]
    assert "checks" in jobs["review"]["needs"]
    assert jobs["checks"]["permissions"] == {"contents": "read", "checks": "write"} and "secrets" not in jobs["checks"]
    mirror = jobs["mirror"]
    assert mirror["if"].startswith("always()") and mirror["permissions"]["checks"] == "write" and "secrets" not in mirror
    assert {"review", "auto-merge", "autopilot-fix", "waiting", "screenshots", "assignee"} <= set(mirror["needs"])


def test_c4_merge_verdict_decides_again_when_the_engine_ends_and_reads_the_mirrored_checks():
    doc = load(WF / "merge-verdict.yml")
    on = doc.get(True, doc.get("on"))
    assert "Pull request engine" in on["workflow_run"]["workflows"]
    engine = load(WF / "pull-request-engine.yml")
    # The engine's run is titled by the head: the verdict reads it from there.
    assert engine["run-name"] == "${{ github.event.workflow_run.event == 'pull_request' && github.event.workflow_run.head_sha || 'not a pull request' }}"
    m = pr_run()
    assert m.head_of("Pull request engine", SHA, "b" * 40) == SHA
    assert m.head_of("Pull request", "anything", SHA) == SHA
    assert m.head_of("Pull request engine", "not a pull request", "b" * 40) == ""
    assert m.head_of("Pull request engine", "$(id)", "b" * 40) == ""
    # The verdict reads the mirrored review like any check of the head.
    rules = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "review / Claude review", "integration_id": 15368}]}}]
    mirrored = [{"name": "review / Claude review", "status": "completed", "conclusion": "success", "app": {"id": 15368}, "id": 2}]
    mv = merge_verdict()
    got = mv.decide(rules, mirrored) if hasattr(mv, "decide") else None
    assert got and got["status"] == "completed" and got["conclusion"] == "success", got
    running = [dict(mirrored[0], status="in_progress", conclusion=None)]
    assert mv.decide(rules, running)["status"] == "in_progress"


def test_c4_the_verdict_job_takes_the_head_from_the_step_that_reads_it():
    job = load(WF / "merge-verdict.yml")["jobs"]["verdict"]
    steps = {s.get("id"): s for s in job["steps"] if s.get("id")}
    assert "head" in steps
    assert steps["decide"]["env"]["SHA"] == "${{ steps.head.outputs.sha }}"
    publish = next(s for s in job["steps"] if s.get("name") == "The verdict, on the head")
    assert publish["env"]["SHA"] == "${{ steps.head.outputs.sha }}"
    assert "github.event.workflow_run.name == 'Pull request engine'" in job["if"]
    group = load(WF / "merge-verdict.yml")["concurrency"]["group"]
    assert "display_title" in group and "head_sha" in group
