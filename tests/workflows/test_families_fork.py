"""A fork's pull request and the family list (#1367 C7).

A contributor from a fork can never read the list, and is not held for it:
no job that runs a fork's code, or runs on a fork's pull request, mints a
token that reads `.families` or calls the family reader; its checks go on
with the repository's own rules and say so in one line of the summary; and
nothing it posts names what is in the list."""
import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
LINE = "family rules are checked by the engine's own run, not this one"


def workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def text_of(job):
    return yaml.safe_dump(job)


def test_c7_only_the_engines_trusted_jobs_mint_a_token_for_the_list():
    minting = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        jobs = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("jobs") or {}
        for name, job in jobs.items():
            for step in job.get("steps") or []:
                if ".families" in str((step.get("with") or {}).get("repositories", "")):
                    minting.append((path.name, name))
    # The family proposal's job (#1368) writes the proposal issue there,
    # under the maintainer's option A.
    # #1369: the draft job, the `parts` job and the sweep read the family of
    # a split among it (the maintainer's option 1 on #1700); none of them
    # runs a model. #1370: the `family` job reads it again in every round
    # after the draft, for the `verify` job's family check, with no model
    # and none of the pull request's code checked out.
    assert sorted(minting) == [("autopilot-sweep.yml", "sweep"), ("autopilot.yml", "draft"), ("autopilot.yml", "family"), ("autopilot.yml", "parts"), ("autopilot.yml", "prep"),
                               ("org-drift.yml", "families"), ("org-drift.yml", "family-proposal")], minting
    # None runs on a pull request's event: the autopilot's start is an
    # issue's, the daily check and the proposal a schedule's.
    drift = workflow("org-drift.yml")
    assert set(drift[True]) == {"schedule", "workflow_dispatch"}
    prep = workflow("autopilot.yml")["jobs"]["prep"]
    step = next(s for s in prep["steps"] if s.get("id") == "famsec")
    assert "steps.what.outputs.mode == 'start'" in step["if"]


def test_c7_the_fork_jobs_have_no_token_for_the_list_and_never_call_the_reader():
    fork = workflow("fork-pull-request.yml")
    for name, job in fork["jobs"].items():
        t = text_of(job)
        assert ".families" not in t and "families.py" not in t, name
    job = workflow("pull-request.yml")["jobs"].get("families-fork")
    assert job, "pull-request.yml has no families-fork job"
    t = text_of(job)
    assert ".families" not in t and "families.py" not in t and "secrets" not in t
    assert job.get("permissions") == {}
    assert "head.repo.full_name != github.repository" in job["if"]


def run_steps(job, tmp_path):
    summary = tmp_path / "summary.md"
    for step in job["steps"]:
        if "run" not in step:
            continue
        env = {"PATH": os.environ["PATH"], "GITHUB_STEP_SUMMARY": str(summary), "RUNNER_TEMP": str(tmp_path)}
        env.update({k: str(v) for k, v in (step.get("env") or {}).items() if "${{" not in str(v)})
        got = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True, text=True, env=env, cwd=tmp_path, timeout=60)
        assert got.returncode == 0, got.stderr
        assert "families.yml" not in got.stdout + got.stderr
    return summary.read_text(encoding="utf-8") if summary.exists() else ""


def test_c7_the_forks_check_passes_with_no_token_and_says_so(tmp_path):
    job = workflow("pull-request.yml")["jobs"].get("families-fork")
    assert job, "pull-request.yml has no families-fork job"
    said = run_steps(job, tmp_path)
    assert said.strip() == LINE


def test_c7_the_forks_own_run_says_so_too(tmp_path):
    record = workflow("fork-pull-request.yml")["jobs"]["record"]
    step = next((s for s in record["steps"] if LINE in str(s.get("run", ""))), None)
    assert step, "fork-pull-request.yml's record job does not say who checks the family rules"
    summary = tmp_path / "s.md"
    got = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True, text=True,
                         env={"PATH": os.environ["PATH"], "GITHUB_STEP_SUMMARY": str(summary)}, timeout=60)
    assert got.returncode == 0 and summary.read_text(encoding="utf-8").strip() == LINE
    # It posts nothing: no comment, no token.
    assert not re.search(r"gh (issue|pr) comment", text_of(record))
