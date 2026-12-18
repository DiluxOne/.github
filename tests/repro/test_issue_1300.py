"""#1300: the autopilot's local Test first reads the type from the branch name
(`fix/322-...`), not from the title the outbox will set when the agent retitles
the pull request as `test(tests): ...`."""
import importlib.util
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

GIT_ENV = dict(GIT_CONFIG_GLOBAL="/dev/null", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def git(d, *args):
    return subprocess.run(["git", "-C", str(d), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, **GIT_ENV}).stdout.strip()


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot", ROOT / "scripts" / "autopilot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_local_test_first_reads_the_title_the_outbox_will_set(tmp_path, monkeypatch):
    ap = autopilot()
    repo, io_dir = tmp_path / "repo", tmp_path / "io"
    repo.mkdir()
    io_dir.mkdir()
    git(repo, "init", "-q")
    (repo / "a.txt").write_text("base\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: base")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "fix/322-users-tests")
    (repo / "a.txt").write_text("head\n")
    git(repo, "commit", "-qam", "test(tests): cover the users")
    head = git(repo, "rev-parse", "HEAD")

    # The maintainer answered by retitling: the agent queued the new title.
    ap.queue(str(io_dir), {"kind": "title", "text": "test(tests): cover the users"})

    monkeypatch.chdir(repo)
    monkeypatch.setenv("DX_BASE", base)
    monkeypatch.setenv("BRANCH", "fix/322-users-tests")
    seen = []
    monkeypatch.setattr(ap, "run_test_first", lambda b, h, title, *a, **k: seen.append(title) or ("pass", ""))
    ap.test_first_here(str(io_dir), head)

    assert len(seen) == 1
    assert seen[0].startswith("test(tests):"), seen[0]
