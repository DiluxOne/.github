"""#1662: the pull request engine is on main before the `pull_request`
workflows leave it their jobs, as GitHub starts a `workflow_run` workflow
only from the default branch: the pull request that moves them (#1610) gets
its review from it.

C1: a run that has a `review` job of its own is left alone. C2: one that has
none and leaves its record gets the review and the merge decision from
main's files. C3: a fork's gets no job that holds a secret."""
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
ENGINE = WF / "pull-request-engine.yml"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402
SHA = "a" * 40
OWN = ("read", "checks", "mirror")
CALLS = {"review": "claude-review.yml", "auto-merge": "auto-merge.yml", "autopilot-fix": "autopilot.yml",
         "assignee": "pull-request-assignee.yml", "waiting": "waiting-update.yml", "screenshots": "pr-screenshots.yml"}
GATES = ["conventions / Conventions (branch, title, commits)", "actionlint", "Scripts (self-tests)", "security-gate / Security gate", "test-first / Test first"]


def engine():
    assert ENGINE.is_file(), "the pull request engine is not on main"
    return yaml.safe_load(ENGINE.read_text(encoding="utf-8"))["jobs"]


def read(tmp_path, jobs, head_repo="o/r", record=b"7\nsynchronize\n", workflow="Pull request"):
    """`pr-run.py read`'s exit and outputs on a run with JOBS, gh stood in."""
    script = ROOT / "scripts/pr-run.py"
    assert script.is_file(), "no scripts/pr-run.py"
    pr = {"number": 7, "state": "open", "draft": False, "title": "feat: x", "author_association": "MEMBER", "labels": [{"name": "autopilot"}],
          "head": {"sha": SHA, "ref": "feat/7-x", "repo": {"full_name": head_repo}}, "base": {"sha": "b" * 40, "ref": "main"},
          "user": {"login": "bot[bot]", "type": "Bot"}}
    run = {"id": 5, "name": workflow, "event": "pull_request", "head_sha": SHA, "head_repository": {"full_name": head_repo}}
    (tmp_path / "event.json").write_text(json.dumps({"workflow_run": run}), encoding="utf-8")
    (tmp_path / "jobs.json").write_text(json.dumps([{"jobs": jobs}]), encoding="utf-8")
    (tmp_path / "pr.json").write_text(json.dumps(pr), encoding="utf-8")
    if record is not None:
        (tmp_path / "record").write_bytes(record)
    (tmp_path / "bin").mkdir()
    gh = tmp_path / "bin/gh"
    gh.write_text(f"""#!/usr/bin/env bash
case "$*" in
  *"/jobs?"*) cat {tmp_path}/jobs.json ;;
  *"/pulls/"*) cat {tmp_path}/pr.json ;;
  *) exit 1 ;;
esac
""", encoding="utf-8")
    gh.chmod(0o755)
    env = dict(os.environ, PATH=f"{tmp_path}/bin:{os.environ['PATH']}", GITHUB_EVENT_PATH=str(tmp_path / "event.json"),
               GITHUB_OUTPUT=str(tmp_path / "out"), GITHUB_REPOSITORY="o/r", DX_BOT_LOGIN="bot[bot]")
    env.pop("GITHUB_STEP_SUMMARY", None)
    done = subprocess.run([sys.executable, str(script), "read", str(tmp_path / "record")], env=env, capture_output=True, text=True, timeout=60)
    out = tmp_path / "out"
    return done, steps.outputs(out.read_text(encoding="utf-8")) if out.exists() else {}


def starts(got, review=None):
    """The engine's jobs that start on `read`'s outputs GOT."""
    ctx = {"always()": True, "github.repository": "DiluxOne/.github"}
    ctx.update({f"needs.read.outputs.{k}": v for k, v in got.items()})
    ctx.update({f"needs.review.{k}": v for k, v in (review or {"result": "skipped"}).items()})
    out = []
    for name in CALLS:
        cond = str(engine()[name]["if"]).strip().removeprefix("${{").removesuffix("}}").strip()
        if steps.evaluate(cond, steps._Absent(ctx)):
            out.append(name)
    return sorted(out)


def green(*names):
    return [{"name": n, "status": "completed", "conclusion": "success"} for n in names]


@pytest.mark.parametrize("own", ["review / Claude review", "review"], ids=["it ran", "it was skipped"])
@pytest.mark.parametrize("workflow", ["Pull request", "Pull request edited"])
def test_c1_a_run_with_its_own_review_is_left_alone(tmp_path, own, workflow):
    done, got = read(tmp_path, green(*GATES, own), record=None, workflow=workflow)
    assert done.returncode == 0 and got["go"] == "false", done.stderr
    assert starts(got) == []


def test_c1_todays_pull_request_workflows_have_their_own_review_or_leave_a_record():
    for name in ("pull-request.yml", "pull-request-edited.yml"):
        jobs = yaml.safe_load((WF / name).read_text(encoding="utf-8"))["jobs"]
        assert ("review" in jobs) != ("record" in jobs), name


def test_c2_a_run_with_no_review_gets_it_and_the_decision_from_main(tmp_path):
    done, got = read(tmp_path, green(*GATES))
    assert done.returncode == 0, done.stderr
    assert (got["go"], got["review"], got["number"], got["head-sha"]) == ("true", "true", "7", SHA)
    assert {"review", "auto-merge"} <= set(starts(got, {"result": "success", "outputs.blocking": "false"}))
    for job, reusable in CALLS.items():
        # `./` on workflow_run is main's commit.
        assert engine()[job]["uses"] == f"./.github/workflows/{reusable}" and engine()[job]["with"]["central-ref"] == "main", job


def test_c2_a_red_gate_gets_a_fix_round_and_no_review(tmp_path):
    _, got = read(tmp_path, [dict(j, conclusion="failure") if j["name"].startswith("Scripts") else j for j in green(*GATES)])
    assert "review" not in starts(got) and "autopilot-fix" in starts(got)


def test_c3_a_forks_run_starts_no_job_that_holds_a_secret(tmp_path):
    done, got = read(tmp_path, green(*GATES), head_repo="someone/r")
    assert done.returncode == 0 and (got["go"], got["fork"]) == ("false", "true")
    assert starts(got) == []
    for name in OWN:
        assert "secrets" not in engine()[name] and "secrets." not in yaml.safe_dump(engine()[name]), name


def test_c2_the_engine_never_takes_a_reports_test_to_a_shared_runner():
    # On workflow_run the event names no pull request, so a runner chosen by
    # the event's branch would be the organisation's VM.
    job = yaml.safe_load((WF / "auto-merge.yml").read_text(encoding="utf-8"))["jobs"]["repro"]
    assert job["runs-on"] == "ubuntu-latest"


@pytest.mark.parametrize("by_input,code", [("7", 1), ("", 0)], ids=["the engine", "the pull request's event"])
def test_c2_a_description_not_read_is_never_reviewed_as_empty(tmp_path, by_input, code):
    jobs = yaml.safe_load((WF / "claude-review.yml").read_text(encoding="utf-8"))["jobs"].values()
    step = next(s for j in jobs for s in j.get("steps") or [] if s.get("id") == "description")
    assert step["env"]["BY_INPUT"] == "${{ inputs.pr }}"
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    gh.chmod(0o755)
    env = dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}", GITHUB_REPOSITORY="o/r", PR="7", RUNNER_TEMP=str(tmp_path),
               GITHUB_OUTPUT=str(tmp_path / "out"), BY_INPUT=by_input, EVENT_BODY="" if by_input else "the event's")
    done = subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == code, done.stdout + done.stderr
    if not by_input:
        assert "the event's" in (tmp_path / "out").read_text(encoding="utf-8")


def test_c2_each_call_gets_only_the_secrets_its_workflow_names():
    for job, reusable in CALLS.items():
        text = (WF / reusable).read_text(encoding="utf-8")
        used = {n for n in re.findall(r"secrets\.([A-Z0-9_]+)", text)}
        given = engine()[job]["secrets"]
        assert given == {n: "${{ secrets.%s }}" % n for n in used}, job
