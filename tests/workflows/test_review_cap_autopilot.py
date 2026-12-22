"""#1062 C1: an autopilot pull request whose fifth review blocked, and whose
fix round then pushed a change for those findings, gets that push reviewed
without anyone adding `review:full`. A person's pull request keeps today's
cap. The choice is `review-count.py mode`, a pure function; claude-review.yml's
scope step only calls it (run here as written, with gh stood in)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
FLOWS = ROOT / ".github/workflows"
SCRIPT = ROOT / "scripts/review-count.py"
BOT = "dilux-bot[bot]"


def mode(state):
    r = subprocess.run([sys.executable, str(SCRIPT), "mode"], input=json.dumps(state), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


BASE = {"full": False, "last": "a1", "head": "b2", "has_verdict": True, "settled": 0, "count": 5, "max": 5, "incremental": True}


def test_an_autopilot_pull_request_whose_capped_review_blocked_is_reviewed_again():
    assert mode({**BASE, "own": True, "blocking": True}) == "incremental"
    assert mode({**BASE, "own": True, "blocking": True, "incremental": False}) == "full"


def test_a_persons_pull_request_keeps_the_cap():
    assert mode({**BASE, "own": False, "blocking": True}) == "capped"


def test_an_autopilot_pull_request_whose_last_review_passed_keeps_the_cap():
    assert mode({**BASE, "own": True, "blocking": False}) == "capped"


def test_the_other_modes_are_as_before():
    assert mode({**BASE, "full": True, "own": False}) == "full"
    assert mode({**BASE, "head": "a1", "own": True, "blocking": True}) == "reuse"
    assert mode({**BASE, "count": 2, "own": False}) == "incremental"
    assert mode({**BASE, "count": 2, "own": False, "incremental": False}) == "full"
    assert mode({**BASE, "last": "", "count": 0, "has_verdict": False, "own": False}) == "full"


def test_a_broken_input_is_an_error():
    r = subprocess.run([sys.executable, str(SCRIPT), "mode"], input="[", capture_output=True, text=True)
    assert r.returncode != 0


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def scope():
    job = yaml.safe_load((FLOWS / "claude-review.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    return next(s for s in job["steps"] if s.get("id") == "scope")


def run_scope(tmp_path, own, blocking):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "-q", "--allow-empty", "-m", "feat: one (C1)")
    reviewed = git(repo, "rev-parse", "HEAD")
    # A push that changes a file: an empty range is reviewed full (#1532).
    (repo / "pushed.txt").write_text("pushed\n")
    git(repo, "add", "pushed.txt")
    git(repo, "commit", "-q", "-m", "fix: the review's findings")
    head = git(repo, "rev-parse", "HEAD")
    rec = {"sha": reviewed, "count": 5, "risk": "low", "complexity": "low", "blocking": blocking}
    comments = [{"user": {"login": BOT}, "body": f"<!-- dx-review -->\nSummary\n<!-- dx-review-record {json.dumps(rec)} -->"}]
    (tmp_path / "comments.json").write_text(json.dumps(comments))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(
        "#!/bin/bash\n"
        'case "$*" in\n'
        f"  *'pr view'*author*) echo {'true' if own else 'false'} ;;\n"
        "  *'pr view'*labels*) echo false ;;\n"
        f"  *'/comments'*) cat '{tmp_path}/comments.json' ;;\n"
        "esac\n")
    (bin_dir / "gh").chmod(0o755)
    out = tmp_path / "out"
    out.write_text("")
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", GITHUB_OUTPUT=str(out), GITHUB_REPOSITORY="o/r", RUNNER_TEMP=str(tmp_path),
               GITHUB_RUN_ID="1", GH_TOKEN="x", BOT=BOT, PR="9", HEAD=head, BASE=base, ACTION="synchronize", FLOOR="low", MAX_AUTO="5",
               MODEL="m", EFFORT="low")
    central = repo / ".dx-central"
    central.symlink_to(ROOT)
    r = subprocess.run(["bash", "-c", scope()["run"]], cwd=repo, env=env, capture_output=True, text=True, timeout=60)
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return r, outputs


def test_the_scope_step_reviews_the_fix_rounds_push(tmp_path):
    r, out = run_scope(tmp_path, own=True, blocking=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["mode"] == "incremental"


def test_the_scope_step_caps_a_persons_pull_request(tmp_path):
    r, out = run_scope(tmp_path, own=False, blocking=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out["mode"] == "capped"


def test_the_scope_step_reads_whether_the_pull_request_is_the_autopilots():
    run = scope()["run"]
    assert "review-count.py mode" in run
    assert "author" in run and '"autopilot"' in run
