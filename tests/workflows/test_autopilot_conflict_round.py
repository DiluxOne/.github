"""A fix round on a pull request in conflict with main (#1292): the engine
merges main first and keeps both sides where both only added lines (C1);
a conflict it cannot resolve ends the round with a stop that names the
files and hunks (C2); a ready pull request whose check failed after main
moved gets a fix round from the sweep (C3). Each test fails at the base
(C4): no `merge-main`, no `conflict_left`, no `checks_failed` in the sweep."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "autopilot.py"
FLOWS = ROOT / ".github" / "workflows"
BOT = "dilux-bot[bot]"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1292", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load()


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def repo_in_conflict(tmp_path, base, ours, theirs, name="notes.txt"):
    """A clone whose branch and `origin/main` changed `name` from `base`
    each its own way."""
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "t")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "commit.gpgsign", "false")
    (r / name).write_text(base, encoding="utf-8")
    (r / "other.txt").write_text("same\n", encoding="utf-8")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "base")
    git(r, "checkout", "-q", "-b", "fix/1-x")
    (r / name).write_text(ours, encoding="utf-8")
    git(r, "commit", "-q", "-am", "ours")
    git(r, "checkout", "-q", "main")
    (r / name).write_text(theirs, encoding="utf-8")
    git(r, "commit", "-q", "-am", "theirs")
    git(r, "update-ref", "refs/remotes/origin/main", "main")
    git(r, "checkout", "-q", "fix/1-x")
    return r


def merge_main(r, *extra):
    env = dict(os.environ, DX_BOT_LOGIN=BOT, DX_BOT_APP="dilux-bot")
    return subprocess.run(["python3", str(SCRIPT), "merge-main", "main", *extra], cwd=r, capture_output=True, text=True, env=env)


def work_step(sid):
    jobs = yaml.safe_load((FLOWS / "autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    return next(s for s in jobs["work"]["steps"] if s.get("id") == sid)


# C1 ------------------------------------------------------------------------


def test_c1_both_sides_added_lines_merge_commit_keeps_both(tmp_path):
    r = repo_in_conflict(tmp_path, "one\ntwo\n", "one\ntwo\nours-a\nours-b\n", "one\ntwo\ntheirs-a\n")
    out = merge_main(r)
    assert out.returncode == 0, out.stdout + out.stderr
    parents = git(r, "log", "-1", "--format=%P").split()
    assert len(parents) == 2
    assert git(r, "rev-parse", "origin/main").strip() in parents
    text = (r / "notes.txt").read_text(encoding="utf-8")
    assert text == "one\ntwo\nours-a\nours-b\ntheirs-a\n"
    for mark in ("<<<<<<<", "=======", ">>>>>>>", "|||||||"):
        assert mark not in text
    assert git(r, "status", "--porcelain") == ""
    assert git(r, "log", "-1", "--format=%s").strip() == "Merge origin/main"
    assert "Assisted-by:" in git(r, "log", "-1", "--format=%B")


def test_c1_a_clean_merge_and_one_already_in_are_merged_too(tmp_path):
    r = repo_in_conflict(tmp_path, "one\ntwo\nthree\n", "zero\none\ntwo\nthree\n", "one\ntwo\nthree\nfour\n")
    out = merge_main(r)
    assert out.returncode == 0, out.stdout + out.stderr
    assert (r / "notes.txt").read_text(encoding="utf-8") == "zero\none\ntwo\nthree\nfour\n"
    head = git(r, "rev-parse", "HEAD")
    again = merge_main(r)
    assert again.returncode == 0 and git(r, "rev-parse", "HEAD") == head


def test_c1_the_task_step_calls_merge_main():
    run = work_step("task")["run"]
    assert 'autopilot.py merge-main "$DEFAULT"' in run
    assert "git merge -q --no-edit" not in run
