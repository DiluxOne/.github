"""Drift is caught on `main`, once (#1068 C3): every plugin repository runs
its checks on `main` every night, Plugin Check against today's WordPress
included, whatever merged; a failure opens one issue with Type Bug and the
run linked, and a second failing night adds its run to the same issue."""
import os
import stat
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TUESDAY = 1797206400 + 86400   # 2026-12-15 00:00 UTC


def quiet_night(tmp_path):
    """scripts/changes.sh on the scheduled run of a Tuesday whose `main`
    got nothing since three days before: what it answers."""
    repo = tmp_path / "repo"
    repo.mkdir()
    committed = TUESDAY - 86400 * 3
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_DATE": f"@{committed}", "GIT_COMMITTER_DATE": f"@{committed}",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "x"], cwd=repo, check=True, env=env)
    out = tmp_path / "out"
    out.write_text("")
    subprocess.run(["bash", str(ROOT / "scripts/changes.sh")], cwd=repo, capture_output=True, text=True,
                   env={**os.environ, "EVENT": "schedule", "DX_NOW": str(TUESDAY + 6 * 3600), "GITHUB_OUTPUT": str(out),
                        "RUNNER_TEMP": str(tmp_path), "DEFAULT_POLICY": "/dev/null", "GITHUB_REPOSITORY": "O/p"})
    return dict(line.split("=", 1) for line in out.read_text().split())


def test_the_plugin_template_runs_every_night_and_records_a_failure():
    flow = yaml.safe_load((ROOT / "workflow-templates/plugin-checks-wp.yml").read_text(encoding="utf-8"))
    on = flow.get(True) or flow.get("on") or {}
    assert [c["cron"].split()[2:] for c in on.get("schedule") or []] == [["*", "*", "*"]]
    record = flow["jobs"]["weekly-failure"]
    assert "github.event_name == 'schedule'" in record["if"] and record["uses"].startswith("DiluxOne/.github/.github/workflows/weekly-failure.yml@")


def test_plugin_check_runs_on_a_quiet_night_for_the_world_outside(tmp_path):
    """Nothing merged: the slow suites wait for Monday (#1146), but Plugin
    Check, which reads today's WordPress, runs every night."""
    got = quiet_night(tmp_path)
    assert got.get("plugin_check") == "true", got
    assert got.get("code") == "false", got


def fake_gh(tmp_path):
    """A stand-in for gh: the open ci:weekly issue in a file, every call logged."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text("""#!/usr/bin/env bash
echo "$*" >> "$LOG"
case "$1 $2 $3" in
  "issue list "*) cat "$STATE" ;;
  "api -X POST") echo 7 > "$STATE"; echo "7 Bug" ;;
  "api repos/"*) echo Bug ;;
esac
""")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    state, log = tmp_path / "open", tmp_path / "log"
    state.write_text("")
    log.write_text("")
    return {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "STATE": str(state), "LOG": str(log),
            "GITHUB_REPOSITORY": "O/p", "SHA": "0123456789abcdef"}, log


def test_one_issue_of_type_bug_and_the_next_night_adds_to_it(tmp_path):
    env, log = fake_gh(tmp_path)
    script = str(ROOT / "scripts/weekly-failure.sh")
    subprocess.run(["bash", script], env={**env, "RUN_URL": "https://github.com/O/p/actions/runs/1"}, check=True, capture_output=True)
    first = log.read_text()
    assert "api -X POST repos/O/p/issues" in first and "-f type=Bug" in first and "actions/runs/1" in first
    log.write_text("")
    subprocess.run(["bash", script], env={**env, "RUN_URL": "https://github.com/O/p/actions/runs/2"}, check=True, capture_output=True)
    second = log.read_text()
    assert "-X POST" not in second
    assert "issue comment 7 --repo O/p" in second and "actions/runs/2" in second


def test_the_label_and_the_issue_say_nightly():
    labels = yaml.safe_load((ROOT / "labels.yml").read_text(encoding="utf-8"))
    weekly = next(l for l in labels["labels"] if l["name"] == "ci:weekly")
    assert "nightly" in weekly["description"], weekly
    assert "weekly full run" not in (ROOT / "scripts/weekly-failure.sh").read_text(encoding="utf-8")
