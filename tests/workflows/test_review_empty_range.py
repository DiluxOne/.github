"""#1532 C1: a sync pull request refreshed by an empty commit (#1523) has a
new head whose range since the last review changes no file. The review's
scope step then reviewed `incremental`, the brief diffed nothing, and the
reviewer found the description did not match it, so a person was asked.
Now `pick_mode` passes `empty_range` to review-count.py `mode`, which answers
`full`: the brief diffs the whole pull request from its base, and the
description is matched against it. Real git repos."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/review-count.py"
GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
}
BOT = "dilux-bot[bot]"
RECORD = {"risk": "low", "complexity": "low", "blocking": False, "count": 1, "spent": 1.0,
          "criteria": [], "findings": []}


def ok(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=GIT_ENV)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def sync_repo(tmp_path):
    """main with a.txt; the sync branch changes a shared file (the reviewed
    head, LAST)."""
    repo = tmp_path / "r"
    repo.mkdir(parents=True)
    ok(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("one\n")
    ok(repo, "add", "a.txt")
    ok(repo, "commit", "-q", "-m", "base")
    ok(repo, "checkout", "-q", "-b", "chore/org-sync")
    (repo / "AGENTS.md").write_text("the organisation's rules\n")
    ok(repo, "add", "AGENTS.md")
    ok(repo, "commit", "-q", "-m", "chore: sync the organisation's files")
    return repo, ok(repo, "rev-parse", "HEAD"), ok(repo, "rev-parse", "main")


def mode(state):
    r = subprocess.run([sys.executable, str(SCRIPT), "mode"], input=json.dumps(state), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def run_scope(tmp_path, repo, last, head, base):
    """claude-review.yml's scope step as written, gh stood in, on REPO."""
    import yaml
    job = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    run = next(s for s in job["steps"] if s.get("id") == "scope")["run"]
    rec = {**RECORD, "sha": last}
    comments = [{"user": {"login": BOT}, "body": f"<!-- dx-review -->\nSummary\n<!-- dx-review-record {json.dumps(rec)} -->"}]
    (tmp_path / "comments.json").write_text(json.dumps(comments))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "gh").write_text(
        "#!/bin/bash\n"
        'case "$*" in\n'
        "  *'pr view'*author*) echo false ;;\n"
        "  *'pr view'*labels*) echo false ;;\n"
        f"  *'/comments'*) cat '{tmp_path}/comments.json' ;;\n"
        "esac\n")
    (bin_dir / "gh").chmod(0o755)
    out = tmp_path / "out"
    out.write_text("")
    if not (repo / ".dx-central").exists():
        (repo / ".dx-central").symlink_to(ROOT)
    env = dict(GIT_ENV, PATH=f"{bin_dir}:{os.environ['PATH']}", GITHUB_OUTPUT=str(out), GITHUB_REPOSITORY="o/r", RUNNER_TEMP=str(tmp_path),
               GITHUB_RUN_ID="1", GH_TOKEN="x", BOT=BOT, PR="9", HEAD=head, BASE=base, ACTION="synchronize", FLOOR="low", MAX_AUTO="5",
               MODEL="m", EFFORT="low")
    r = subprocess.run(["bash", "-c", run], cwd=repo, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    return dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)


def test_c1_an_empty_refresh_commit_is_reviewed_against_the_whole_diff(tmp_path):
    repo, last, base = sync_repo(tmp_path)
    ok(repo, "commit", "-q", "--allow-empty", "-m", "chore: refresh the sync pull request")
    head = ok(repo, "rev-parse", "HEAD")
    got = run_scope(tmp_path, repo, last, head, base)
    # The whole pull request from its base, not the empty range since LAST.
    assert got["mode"] == "full", got
    assert got["range"] == "", got


def test_c1_a_range_that_changes_a_file_stays_incremental(tmp_path):
    repo, last, base = sync_repo(tmp_path)
    (repo / "AGENTS.md").write_text("the organisation's rules, changed\n")
    ok(repo, "commit", "-q", "-am", "chore: sync again")
    head = ok(repo, "rev-parse", "HEAD")
    got = run_scope(tmp_path, repo, last, head, base)
    assert got["mode"] == "incremental", got
    assert got["range"] == f"{last}..{head}", got


def test_c1_mode_answers_full_for_an_empty_range_and_ignores_it_when_absent():
    state = {"full": False, "last": "a" * 40, "head": "b" * 40, "has_verdict": True, "settled": 0,
             "count": 1, "max": 5, "incremental": True, "own": False, "blocking": False}
    assert mode({**state, "empty_range": True}) == "full"
    assert mode({**state, "empty_range": False}) == "incremental"
    assert mode(state) == "incremental"
    # The cap and the ceiling still hold over an empty range.
    assert mode({**state, "empty_range": True, "count": 5}) == "capped"
    assert mode({**state, "empty_range": True, "spent": 20, "ceiling": 20}) == "over-budget"

