"""#1509: the engine's tests ran in one job that took 15 to 21 minutes, on
the pull request and again in the merge queue. They run in shards at once,
and the required check "Scripts (self-tests)" passes only when every shard
did, naming the one that did not. The steps run as the workflow writes them."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import autopilot  # noqa: E402

NAME = "Scripts (self-tests)"


def jobs():
    return yaml.safe_load((ROOT / ".github/workflows/pull-request.yml").read_text(encoding="utf-8"))["jobs"]


def shards():
    return {k: j for k, j in jobs().items() if str(j.get("name") or "").startswith(NAME + " / ")}


def gather(results):
    """The gathering job's last step on RESULTS {shard: result}."""
    steps = jobs()["scripts"]["steps"]
    assert steps[-1].get("env") == {"NEEDS": "${{ toJSON(needs) }}"}, "the check gathers no shard"
    env = {**os.environ, "NEEDS": json.dumps({k: {"result": r, "outputs": {}} for k, r in results.items()})}
    return subprocess.run(["bash", "-ec", steps[-1]["run"]], cwd=ROOT, env=env, capture_output=True, text=True)


def test_c1_the_check_gathers_every_shard():
    got = shards()
    assert len(got) >= 4, list(got)
    check = jobs()["scripts"]
    assert check["name"] == NAME and sorted(check["needs"]) == sorted(got)
    assert check["if"] == "always()"
    # They run at once, on every event the workflow runs on.
    assert all("needs" not in j and "if" not in j for j in got.values())


def test_c1_every_test_file_is_in_one_shard(tmp_path):
    """Each shard's pytest step, with pip and pytest stood in: the files the
    shards hand to pytest are every test file, once."""
    handed = []
    for key, job in shards().items():
        for step in job["steps"]:
            if not str(step.get("name") or "").startswith("tests/ (pytest)"):
                continue
            home = tmp_path / key
            home.mkdir()
            real = subprocess.run(["bash", "-c", "command -v python3"], capture_output=True, text=True).stdout.strip()
            (home / "python3").write_text(f'#!/bin/bash\ncase "$2" in\n  pip) ;;\n  pytest) printf "%s\\n" "$@" >> "{home}/handed" ;;\n  *) exec "{real}" "$@" ;;\nesac\n')
            (home / "python3").chmod(0o755)
            r = subprocess.run(["bash", "-ec", step["run"]], cwd=ROOT, capture_output=True, text=True,
                               env={**os.environ, "PATH": f"{home}:{os.environ['PATH']}", "RUNNER_TEMP": str(home)})
            assert r.returncode == 0, r.stdout + r.stderr
            handed += [a for a in (home / "handed").read_text().splitlines() if a.endswith(".py")]
    every = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py"))
    assert sorted(handed) == every


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_c2_a_shard_that_did_not_pass_fails_the_check_by_name(result):
    green = dict.fromkeys(shards(), "success")
    assert gather(green).returncode == 0
    for shard in green:
        got = gather({**green, shard: result})
        assert got.returncode != 0 and f"::error::{shard}: {result}" in got.stdout, got.stdout + got.stderr


def test_c2_a_missing_shard_fails_the_check():
    green = dict.fromkeys(shards(), "success")
    assert gather(green).returncode == 0
    green.popitem()
    assert gather(green).returncode != 0
    assert gather({}).returncode != 0


def shard_jobs(shard, gathered="failure"):
    """A run whose second shard ended `shard`, and the check that gathers them."""
    return ([{"id": n, "name": f"Scripts (self-tests) / shard {n} of 5", "conclusion": shard if n == 2 else "success"} for n in range(1, 6)]
            + [{"id": 9, "name": "Scripts (self-tests)", "conclusion": gathered}, {"id": 10, "name": "review / Claude review", "conclusion": "skipped"}])


def test_a_cancelled_shard_starts_no_fix_round():
    # A person cancelled the shard: the check that gathers it is red for
    # that alone, and there is nothing to fix.
    jobs = autopilot.with_timeouts(shard_jobs("cancelled"), {2: "The run was canceled by @someone."})
    assert autopilot.checks_failed(jobs, [], "a" * 40) == []
    assert "shard 2 of 5" in autopilot.cancelled_why(jobs)


def test_a_shard_that_failed_or_ran_out_of_time_starts_one():
    limit = "The job running on runner X has exceeded the maximum execution time of 20 minutes."
    for jobs in (autopilot.with_timeouts(shard_jobs("failure"), {}), autopilot.with_timeouts(shard_jobs("cancelled"), {2: limit})):
        assert "Scripts (self-tests) / shard 2 of 5" in [j["name"] for j in autopilot.checks_failed(jobs, [], "a" * 40)]
        assert autopilot.cancelled_why(jobs) == ""
    # The gathering check red on its own is a failure like any other.
    alone = autopilot.with_timeouts(shard_jobs("success"), {})
    assert [j["name"] for j in autopilot.checks_failed(alone, [], "a" * 40)] == ["Scripts (self-tests)"]


def test_a_shard_that_is_no_number_is_a_usage_error():
    got = subprocess.run([sys.executable, str(ROOT / "scripts/self-test-shards.py"), "files", "--shard", "x", "--of", "4"], capture_output=True, text=True)
    assert got.returncode == 2 and "Traceback" not in got.stderr


def test_job_limit_reads_the_shard_and_not_its_gathering_check():
    text = (ROOT / ".github/workflows/pull-request.yml").read_text(encoding="utf-8")
    assert autopilot.job_limit(text, "Scripts (self-tests) / shard 2 of 5") == 20
    assert autopilot.job_limit(text, "Scripts (self-tests)") == 5
