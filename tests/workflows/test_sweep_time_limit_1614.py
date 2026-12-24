"""#1614: the sweep of a repository with many pull requests ends.

The `sweep` job of autopilot-sweep.yml had 15 minutes. DiluxOne/diluxone-fm's,
with 31 open pull requests and the App's shared API limit to wait on, was
cancelled there every hour, so its last steps never ran. The workflow is read
with yaml.safe_load."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
# An App token lasts an hour, and the job mints it once, at its start.
TOKEN_MINUTES = 60


def sweep():
    path = ROOT / ".github" / "workflows" / "autopilot-sweep.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["sweep"]


def test_c1_the_sweep_of_a_repository_has_45_minutes():
    assert sweep().get("timeout-minutes") == 45


def test_c2_the_waiting_gh_is_told_the_job_s_own_limit():
    told = [(s.get("env") or {}).get("TIMEOUT") for s in sweep()["steps"] if "gh-wait.sh --install" in str(s.get("run") or "")]
    assert told == [45]


def test_c3_the_job_ends_ten_minutes_before_its_token_does():
    job = sweep()
    minted = [s for s in job["steps"] if str(s.get("uses") or "").startswith("actions/create-github-app-token@")]
    assert minted, "the job mints its token"
    assert job["timeout-minutes"] <= TOKEN_MINUTES - 10
