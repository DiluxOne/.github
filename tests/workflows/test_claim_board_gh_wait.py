"""#1588: the claim and the board outlast a short API limit. Every job of
issue-claim.yml and waiting-update.yml that calls GitHub installs the
waiting gh (scripts/gh-wait.sh) once the central scripts are there and
before its first call; `view` stays out, its failure is a warning."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_gh_rate_limit_wait as wait  # noqa: E402
from steps import workflow  # noqa: E402

JOBS = [("issue-claim.yml", "claim"), ("issue-claim.yml", "more"), ("issue-claim.yml", "daily"),
        ("waiting-update.yml", "update"), ("waiting-update.yml", "main-red")]


def job(name, job_id):
    return workflow(name)["jobs"][job_id]


def install(name, job_id):
    return next((s for s in job(name, job_id)["steps"] if wait.install_step(s)), None)


@pytest.mark.parametrize("name,job_id", JOBS)
def test_c1_c2_the_waiting_gh_is_installed_before_the_first_call(name, job_id):
    steps = job(name, job_id)["steps"]
    at = [i for i, s in enumerate(steps) if wait.install_step(s)]
    assert len(at) == 1, f"{name} {job_id} installs it {len(at)} times"
    fetched = next(i for i, s in enumerate(steps) if "git init -q .dx-central" in str(s.get("run")))
    calls = next(i for i, s in enumerate(steps) if (s.get("env") or {}).get("GH_TOKEN"))
    assert fetched < at[0] < calls
    assert (steps[at[0]].get("env") or {}).get("TIMEOUT") == job(name, job_id)["timeout-minutes"]


def test_c3_the_claims_first_call_waits_a_short_limit_out(tmp_path):
    found = install("issue-claim.yml", "claim")
    assert found, "the claim's job does not install the waiting gh"
    scripts = tmp_path / ".dx-central" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "gh-wait.sh").write_text(wait.WRAPPER.read_text(encoding="utf-8"), encoding="utf-8")
    (scripts / "claim.py").write_text('import subprocess, sys\nsys.exit(subprocess.run(["gh", "api", "comments"]).returncode)\n', encoding="utf-8")
    path, exported = tmp_path / "path", tmp_path / "exported"
    env = wait.env_for(tmp_path, tmp_path, GITHUB_PATH=path, GITHUB_ENV=exported, RUNNER_TEMP=tmp_path, TIMEOUT="10")
    ran = subprocess.run(["bash", "-c", found["run"]], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert ran.returncode == 0, ran.stderr
    env.update(line.split("=", 1) for line in exported.read_text().splitlines())
    # RESET 0: no reset is given, as of a short limit; it backs off.
    env.update(PATH=f"{path.read_text().strip()}:{env['PATH']}", RESET="0", FAILS="1", DX_RATE_BACKOFF="0", GITHUB_REPOSITORY="o/r", PULL_REQUEST="")
    step = next(s for s in job("issue-claim.yml", "claim")["steps"] if s.get("id") == "claim")
    ran = subprocess.run(["bash", "-c", step["run"]], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    made = [c["args"][1] for c in wait.calls(tmp_path)]
    assert made == ["repos/o/r/contents/.github/autonomy.yml"] * 2 + ["comments"], made


@pytest.mark.parametrize("name,job_id", JOBS)
def test_c4_a_ref_without_it_goes_on(tmp_path, name, job_id):
    found = install(name, job_id)
    assert found, f"{name} {job_id} does not install the waiting gh"
    assert subprocess.run(["bash", "-c", found["run"]], cwd=tmp_path, env={"PATH": "/usr/bin:/bin", "TIMEOUT": "10"}).returncode == 0
