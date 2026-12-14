"""A push to main does not run again what the merge queue tested (#1167):
scripts/changes.sh answers "tested" when the pushed commit is the one a
`merge_group` run passed, and "everything" on any doubt."""
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHA = "e37b0b8e37b0b8e37b0b8e37b0b8e37b0b8e37b0"

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
data = json.load(open(os.environ["FAKE_GH_DATA"]))
url = next(a for a in sys.argv[1:] if a.startswith("repos/"))
path = url.split("?")[0]
for key, value in data.items():
    if path.endswith(key):
        print(json.dumps(value))
        sys.exit(0)
sys.exit(1)
'''


def run(tmp_path, data):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    (tmp_path / "data.json").write_text(json.dumps(data))
    out = tmp_path / "out"
    out.write_text("")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "FAKE_GH_DATA": str(tmp_path / "data.json"),
           "EVENT": "push", "HEAD_SHA": SHA, "GH_TOKEN": "x", "GITHUB_REPOSITORY": "DiluxOne/p",
           "GITHUB_OUTPUT": str(out), "RUNNER_TEMP": str(tmp_path), "DEFAULT_POLICY": "/dev/null"}
    done = subprocess.run(["bash", str(ROOT / "scripts/changes.sh")], cwd=tmp_path, env=env, capture_output=True, text=True)
    return out.read_text(), done.stdout


def suite(i, branch, status="completed", app="github-actions"):
    return {"id": i, "head_branch": branch, "status": status, "app": {"slug": app}}


def runs(*conclusions):
    return {"check_runs": [{"name": f"r{n}", "status": "completed", "conclusion": c} for n, c in enumerate(conclusions)]}


def test_c1_the_queues_green_run_on_this_very_commit_skips_the_slow_suites(tmp_path):
    out, said = run(tmp_path, {
        f"commits/{SHA}/check-suites": {"check_suites": [suite(1, "gh-readonly-queue/main/pr-243-abc"), suite(2, "main", "in_progress")]},
        "check-suites/1/check-runs": runs("success", "skipped"),
    })
    assert "code=false" in out and "plugin_check=false" in out, said


def test_c2_a_failed_check_in_the_queues_run_runs_everything(tmp_path):
    out, said = run(tmp_path, {
        f"commits/{SHA}/check-suites": {"check_suites": [suite(1, "gh-readonly-queue/main/pr-243-abc")]},
        "check-suites/1/check-runs": runs("success", "failure"),
        f"commits/{SHA}/pulls": [],
    })
    assert "code=true" in out, said


def test_c3_no_queue_run_on_this_commit_runs_everything(tmp_path):
    out, said = run(tmp_path, {
        f"commits/{SHA}/check-suites": {"check_suites": [suite(2, "main")]},
        f"commits/{SHA}/pulls": [],
    })
    assert "code=true" in out, said


def test_c4_a_queue_run_still_going_or_unreadable_runs_everything(tmp_path):
    out, said = run(tmp_path, {
        f"commits/{SHA}/check-suites": {"check_suites": [suite(1, "gh-readonly-queue/main/pr-1-a", "in_progress")]},
        f"commits/{SHA}/pulls": [],
    })
    assert "code=true" in out, said


def test_c5_an_api_that_does_not_answer_runs_everything(tmp_path):
    out, said = run(tmp_path, {})
    assert "code=true" in out, said


def test_c6_a_suite_of_another_app_on_a_queue_branch_proves_nothing(tmp_path):
    out, said = run(tmp_path, {
        f"commits/{SHA}/check-suites": {"check_suites": [suite(1, "gh-readonly-queue/main/pr-1-a", app="some-app")]},
        "check-suites/1/check-runs": runs("success"),
        f"commits/{SHA}/pulls": [],
    })
    assert "code=true" in out, said
