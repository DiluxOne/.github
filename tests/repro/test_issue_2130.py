"""A merge group's run that ended `cancelled` because a job hit its own time
limit is a failed run of the group: the drop is not put back as one "with no
failed check of its own", and it is counted on the board under the name of
the job that was cut. `gh` is stood in by a script on PATH; the board by a dict."""
import importlib.util
import json
import os
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"
HEAD = "a" * 40
GROUP = "gh-readonly-queue/main/pr-9-" + "b" * 40
LIMIT = "The job running on runner GitHub Actions 7 has exceeded the maximum execution time of 30 minutes."

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(a) + "\n")
s = " ".join(a)
limit = os.environ["FAKE_LIMIT"]
jobs = [
    {"id": 201, "name": "unit", "status": "completed", "conclusion": "cancelled", "run_id": 101},
    {"id": 202, "name": "test", "status": "completed", "conclusion": "failure", "run_id": 101},
    {"id": 203, "name": "coverage", "status": "completed", "conclusion": "failure", "run_id": 101},
]
if a[:2] == ["pr", "merge"]:
    sys.exit(0)
if "--jq" in a and "select(.user.type" in s:
    sys.exit(0)
if a[:2] == ["pr", "view"] and "closingIssuesReferences" in s:
    print("")
elif a[:2] == ["pr", "view"]:
    print(os.environ["FAKE_VIEW"])
elif "rules/branches" in s:
    print(json.dumps({"type": "merge_queue"}))
elif "actions/runs?event=merge_group" in s:
    print(os.environ["FAKE_RUNS"])
elif "/actions/runs/101/jobs" in s:
    print(json.dumps([{"jobs": jobs}] if "--slurp" in a else {"jobs": jobs}))
elif "/check-runs/201/annotations" in s:
    print(json.dumps([{"message": limit}]))
elif "/check-runs/" in s and s.endswith("/annotations"):
    print("[]")
elif "/actions/jobs/201/logs" in s:
    print("##[error]" + limit)
elif "/actions/jobs/" in s and s.endswith("/logs"):
    print("##[error]Process completed with exit code 1.")
elif a[:2] == ["api", "repos/o/r/pulls/9"]:
    print(json.dumps({"body": "## What changes\n\nIt.", "user": {"login": "dilux-bot[bot]"}}))
elif a[:1] == ["api"] and a[1].endswith("/pulls/9/commits"):
    print("fix: it")
else:
    print("[]")
'''


@pytest.fixture()
def world(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "gh.log"
    log.write_text("", encoding="utf-8")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GH_LOG", str(log))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    monkeypatch.setenv("FAKE_LIMIT", LIMIT)
    monkeypatch.setenv("FAKE_VIEW", json.dumps({"state": "OPEN", "isDraft": False, "headRefOid": HEAD, "mergeStateStatus": "CLEAN",
                                                "baseRefName": "main", "labels": [{"name": "autopilot"}]}))
    run = {"id": 101, "name": "pipeline", "head_branch": GROUP, "created_at": "2027-01-02T06:00:00Z",
           "conclusion": "cancelled", "html_url": "https://github.com/o/r/actions/runs/101"}
    monkeypatch.setenv("FAKE_RUNS", json.dumps({"workflow_runs": [run]}))

    spec = importlib.util.spec_from_file_location("autopilot_2130", ROOT / "scripts" / "autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)

    board = {}
    monkeypatch.setattr(ap, "board_state", lambda repo, number, item="issue": (dict(board), True))

    def set_board(repo, number, item="issue", body=None, **keys):
        for k, v in keys.items():
            if v is None:
                board.pop(k, None)
            else:
                board[k] = v
    monkeypatch.setattr(ap, "set_board", set_board)

    class W:
        pass
    w = W()
    w.ap, w.board = ap, board
    w.merges = lambda: [c for c in (json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()) if c[:2] == ["pr", "merge"]]
    return w


def test_a_merge_group_cut_by_a_jobs_time_limit_is_not_put_back_as_having_no_failed_check(world, monkeypatch, capsys):
    monkeypatch.setenv("QUEUE_REASON", "CI_FAILURE")
    monkeypatch.setenv("QUEUE_SENDER", "github-merge-queue[bot]")
    monkeypatch.setenv("QUEUE_HEAD", HEAD)
    world.ap.main(["queue-back"])
    out = capsys.readouterr().out.strip().splitlines()
    step = json.loads(out[-1])
    assert step["action"] != "requeue", step
    assert world.merges() == []


def test_the_drop_of_a_group_cut_by_a_time_limit_is_counted_under_the_job_that_was_cut(world, capsys):
    assert world.ap.main(["queue-step"]) == 0
    drops = world.board.get("queue_drops") or []
    assert len(drops) == 1, (drops, capsys.readouterr().out)
    assert "unit" in drops[0]["checks"]
