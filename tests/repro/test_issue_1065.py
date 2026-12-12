"""#1065: the "What the agent left" step of the autopilot's work job commits
what the agent left in the tree as work. The action's restore of the
configuration paths from main (AGENTS.md, CLAUDE.md, .husky ...) is in the tree
too, and must never be committed as the agent's work: the pull request's own
change to those paths must survive the round. The step runs as written, in a
throwaway repository, with the engine's helpers stood in."""
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
JOBS = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]


def left():
    return next(s for s in JOBS["work"]["steps"] if s.get("id") == "left")


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout


@pytest.mark.parametrize("path", ["AGENTS.md", "CLAUDE.md", ".husky/pre-commit"])
def test_the_work_left_commit_keeps_the_pull_requests_version_of_a_restored_path(tmp_path, path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "dilux-bot[bot]")
    git(repo, "config", "user.email", "1+dilux-bot[bot]@users.noreply.github.com")
    git(repo, "config", "commit.gpgsign", "false")
    (repo / ".git/info/exclude").write_text("/.dx-central/\n/.dx-io/\n/.dx-out/\n")
    # main's version of the path, and the app.
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text("main text\n")
    (repo / "app.py").write_text("x = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: main")
    # START: the pull request's head, whose version of the path differs from main's.
    git(repo, "checkout", "-q", "-b", "fix/7-x")
    (repo / path).write_text("pull request text\n")
    git(repo, "commit", "-q", "-am", "fix: the rename")
    start = git(repo, "rev-parse", "HEAD").strip()
    # The action restores the path from main (tree and index); the agent changed
    # app.py and ran out of turns before committing it.
    git(repo, "checkout", "main", "--", path)
    (repo / "app.py").write_text("x = 2\n")
    # The engine's helpers the step calls, stood in.
    (repo / ".dx-central/scripts").mkdir(parents=True)
    (repo / ".dx-central/scripts/autopilot.py").write_text(
        "import sys\nprint('false' if sys.argv[1:] == ['verify', 'need'] else '')\nsys.exit(1 if sys.argv[1:] == ['work-log'] else 0)\n"
    )
    (repo / ".dx-io").mkdir()
    (repo / ".dx-io/outbox.jsonl").write_text("")
    out = tmp_path / "out"
    out.write_text("")
    env = dict(os.environ, START=start, WORK_LOG="", WORK_STARTED="", DX_IO=str(repo / ".dx-io"), GITHUB_OUTPUT=str(out), ENGINE="false")
    done = subprocess.run(["bash", "-eo", "pipefail", "-c", left()["run"]], cwd=repo, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    # What the agent left is still committed as work ...
    assert git(repo, "show", "HEAD:app.py") == "x = 2\n"
    # ... and the restore is not: the pushed tip has the pull request's text.
    assert git(repo, "show", f"HEAD:{path}") == "pull request text\n"
