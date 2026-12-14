"""The nightly whole regression runs only on a day something reached the
default branch, and every Monday for drift (#1146, the maintainer's call of
14 December 2026): scripts/changes.sh on a `schedule` run."""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MONDAY = 1797206400   # 2026-12-14 00:00 UTC, a Monday
TUESDAY = MONDAY + 86400


def nightly(tmp_path, committed, now):
    repo = tmp_path / "repo"
    repo.mkdir()
    # A throwaway repository with a git config of its own, empty: the commit
    # only carries a date for the script to read.
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_DATE": f"@{committed}", "GIT_COMMITTER_DATE": f"@{committed}",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "x"], cwd=repo, check=True, env=env)
    out = tmp_path / "out"
    out.write_text("")
    run_env = {**os.environ, "EVENT": "schedule", "DX_NOW": str(now), "GITHUB_OUTPUT": str(out),
               "RUNNER_TEMP": str(tmp_path), "DEFAULT_POLICY": "/dev/null", "GITHUB_REPOSITORY": "O/p"}
    subprocess.run(["bash", str(ROOT / "scripts/changes.sh")], cwd=repo, env=run_env, capture_output=True, text=True)
    return out.read_text()


def test_a_merge_today_runs_the_whole_regression(tmp_path):
    assert "code=true" in nightly(tmp_path, TUESDAY + 3600 * 20, TUESDAY + 86400 + 6 * 3600)


def test_nothing_merged_since_last_night_runs_nothing(tmp_path):
    assert "code=false" in nightly(tmp_path, MONDAY - 86400 * 3, TUESDAY + 6 * 3600)


def test_monday_runs_whole_anyway_for_drift(tmp_path):
    assert "code=true" in nightly(tmp_path, MONDAY - 86400 * 3, MONDAY + 6 * 3600)
