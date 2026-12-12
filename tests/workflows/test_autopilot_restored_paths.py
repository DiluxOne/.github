"""#1065: before the agent runs, claude-code-action restores the configuration
paths from the default branch into the tree and the index ("PR head is
untrusted"). "What the agent left" (the work job's `left` step) never commits
that restore as the agent's work, and sets back one an agent's own commit
carried, so the pull request's own version of those paths survives the round,
while everything else the agent left is still committed. The step runs as
written, in a throwaway repository, with the engine's helpers stood in."""
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
JOBS = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
LEFT_SUBJECT = "chore(autopilot): work left when the run ended"
KEEP_SUBJECT = "chore(autopilot): keep the configuration the run started with"


def left():
    return next(s for s in JOBS["work"]["steps"] if s.get("id") == "left")


# The paths the action restores, from its log ("Restoring .claude, ... from
# origin/main (PR head is untrusted)"); the step's one list must be this.
RESTORED = [".claude", ".mcp.json", ".claude.json", ".gitmodules", ".ripgreprc", "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".husky"]


def restored():
    """The step's one list of the paths the action restores."""
    m = re.search(r"^\s*restored=\(([^)]*)\)", left()["run"], re.M)
    return m.group(1).split() if m else []


# A file in each restored path: a directory gets one file inside it.
DIRS = {".claude": ".claude/settings.json", ".husky": ".husky/pre-commit"}


def file_of(path):
    return DIRS.get(path, path)


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout


def repo_at_start(tmp_path, path, at_main=True):
    """main has one version of `path` (none when not `at_main`), the pull
    request's head (START) another; returns the repository and START."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "dilux-bot[bot]")
    git(repo, "config", "user.email", "1+dilux-bot[bot]@users.noreply.github.com")
    git(repo, "config", "commit.gpgsign", "false")
    (repo / ".git/info/exclude").write_text("/.dx-central/\n/.dx-io/\n/.dx-out/\n")
    f = repo / file_of(path)
    f.parent.mkdir(parents=True, exist_ok=True)
    if at_main:
        f.write_text("main text\n")
    (repo / "app.py").write_text("x = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: main")
    # The step compares with origin/<default>, as the work's checkout has it.
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    git(repo, "checkout", "-q", "-b", "fix/7-x")
    f.write_text("pull request text\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "fix: the rename")
    return repo, git(repo, "rev-parse", "HEAD").strip()


def restore(repo, path, at_main=True):
    """The action's restore from main, in the tree and the index."""
    if at_main:
        git(repo, "checkout", "main", "--", path)
    else:
        git(repo, "rm", "-r", "-q", "--", path)


def run_left(tmp_path, repo, start, outbox=""):
    (repo / ".dx-central/scripts").mkdir(parents=True, exist_ok=True)
    (repo / ".dx-central/scripts/autopilot.py").write_text(
        "import sys\nprint('false' if sys.argv[1:] == ['verify', 'need'] else '')\nsys.exit(1 if sys.argv[1:] == ['work-log'] else 0)\n"
    )
    (repo / ".dx-io").mkdir(exist_ok=True)
    (repo / ".dx-io/outbox.jsonl").write_text(outbox)
    out = tmp_path / "out"
    out.write_text("")
    env = dict(os.environ, START=start, WORK_LOG="", WORK_STARTED="", DX_IO=str(repo / ".dx-io"),
               GITHUB_OUTPUT=str(out), ENGINE="false", DEFAULT="main")
    done = subprocess.run(["bash", "-eo", "pipefail", "-c", left()["run"]], cwd=repo, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    return done


def bundled(repo, start):
    """The commits the bundle carries and its tip, as the apply job reads it."""
    b = repo / ".dx-out/work.bundle"
    assert b.exists()
    tip = git(repo, "bundle", "list-heads", str(b)).split()[0]
    return git(repo, "log", "--format=%s", f"{start}..{tip}").splitlines(), tip


def changed(repo, rev):
    return git(repo, "show", "--name-only", "--format=", rev).splitlines()


def test_the_list_is_what_the_action_restores():
    assert restored() == RESTORED


def test_c1_the_work_left_commit_does_not_change_agents_md(tmp_path):
    repo, start = repo_at_start(tmp_path, "AGENTS.md")
    restore(repo, "AGENTS.md")
    (repo / "app.py").write_text("x = 2\n")
    run_left(tmp_path, repo, start)
    subjects, tip = bundled(repo, start)
    assert subjects == [LEFT_SUBJECT]
    assert changed(repo, tip) == ["app.py"]
    assert git(repo, "show", f"{tip}:AGENTS.md") == "pull request text\n"
    # The tree the later steps read is the head's.
    assert git(repo, "status", "--porcelain") == ""


@pytest.mark.parametrize("path", RESTORED)
@pytest.mark.parametrize("at_main", [True, False], ids=["main-has-it", "main-lacks-it"])
def test_c2_no_restored_path_differs_from_start_in_the_bundle(tmp_path, path, at_main):
    repo, start = repo_at_start(tmp_path, path, at_main)
    restore(repo, path, at_main)
    (repo / "app.py").write_text("x = 2\n")
    run_left(tmp_path, repo, start)
    _, tip = bundled(repo, start)
    assert git(repo, "diff", "--name-only", start, tip, "--", path) == ""
    assert git(repo, "status", "--porcelain") == ""


def test_c2_a_path_start_lacks_stays_out(tmp_path):
    # START has no CLAUDE.md, main has one: the action's restore adds it.
    repo, start = repo_at_start(tmp_path, "AGENTS.md")
    git(repo, "checkout", "-q", "main")
    (repo / "CLAUDE.md").write_text("main's claude\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: claude")
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    git(repo, "checkout", "-q", "fix/7-x")
    restore(repo, "CLAUDE.md")
    (repo / "app.py").write_text("x = 2\n")
    run_left(tmp_path, repo, start)
    _, tip = bundled(repo, start)
    assert changed(repo, tip) == ["app.py"]
    assert not (repo / "CLAUDE.md").exists()


def test_c2_an_agents_commit_that_carried_the_restore_is_set_back(tmp_path):
    repo, start = repo_at_start(tmp_path, "AGENTS.md")
    restore(repo, "AGENTS.md")
    (repo / "app.py").write_text("x = 2\n")
    git(repo, "commit", "-q", "-am", "fix: the app (C1)")
    run_left(tmp_path, repo, start)
    subjects, tip = bundled(repo, start)
    assert subjects == [KEEP_SUBJECT, "fix: the app (C1)"]
    assert changed(repo, tip) == ["AGENTS.md"]
    assert git(repo, "show", f"{tip}:AGENTS.md") == "pull request text\n"
    assert "Assisted-by: Claude Opus 5.5 (Anthropic)" in git(repo, "log", "-1", "--format=%B", tip)


def test_c2_an_agents_change_on_purpose_stays(tmp_path):
    repo, start = repo_at_start(tmp_path, "AGENTS.md")
    restore(repo, "AGENTS.md")
    # The agent writes its own AGENTS.md and commits it.
    (repo / "AGENTS.md").write_text("the agent's text\n")
    git(repo, "commit", "-q", "-am", "docs: the rules (C1)")
    run_left(tmp_path, repo, start)
    subjects, tip = bundled(repo, start)
    assert subjects == ["docs: the rules (C1)"]
    assert git(repo, "show", f"{tip}:AGENTS.md") == "the agent's text\n"


def test_c2_main_text_named_in_the_agents_commit_stays(tmp_path):
    repo, start = repo_at_start(tmp_path, "AGENTS.md")
    restore(repo, "AGENTS.md")
    git(repo, "commit", "-q", "-am", "fix: put AGENTS.md back as main has it (C1)")
    run_left(tmp_path, repo, start)
    subjects, tip = bundled(repo, start)
    assert subjects == ["fix: put AGENTS.md back as main has it (C1)"]
    assert git(repo, "show", f"{tip}:AGENTS.md") == "main text\n"


def test_c3_the_agents_other_files_are_still_work_left(tmp_path):
    repo, start = repo_at_start(tmp_path, "AGENTS.md")
    restore(repo, "AGENTS.md")
    (repo / "app.py").write_text("x = 2\n")
    (repo / "test_app.py").write_text("def test(): pass\n")
    run_left(tmp_path, repo, start)
    subjects, tip = bundled(repo, start)
    assert subjects == [LEFT_SUBJECT]
    assert sorted(changed(repo, tip)) == ["app.py", "test_app.py"]


def test_after_the_agents_end_the_restore_is_still_not_committed(tmp_path):
    repo, start = repo_at_start(tmp_path, "AGENTS.md")
    restore(repo, "AGENTS.md")
    run_left(tmp_path, repo, start, outbox='{"kind": "ready"}\n')
    assert not (repo / ".dx-out/work.bundle").exists()
    assert (repo / "AGENTS.md").read_text() == "pull request text\n"
    assert git(repo, "status", "--porcelain") == ""
