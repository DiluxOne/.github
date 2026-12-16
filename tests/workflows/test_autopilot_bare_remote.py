"""#1259 C1: the autopilot's `make pre-pr` gives what the repository's CI
gives. claude-code-action leaves `safe.bareRepository=explicit` in the
runner's global git config; a repository whose checks push to a local bare
remote and run git inside it fails under it and passes in its CI. The
engine scopes it: `prepr_env` (check's `make pre-pr`, verify's) and
`sandbox_env` (Test first) give git's default back, keeping every other
entry of the environment's git configuration in `prepr_env`."""
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

MAKEFILE = """pre-pr:
\trm -rf remote.git
\tgit init -q --bare remote.git
\tgit push -q remote.git HEAD:refs/heads/main
\tcd remote.git && git rev-parse --verify refs/heads/main
"""


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_bare_remote", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(*args, cwd, env):
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


@pytest.fixture
def world(tmp_path, monkeypatch):
    if not shutil.which("make") or not shutil.which("git"):
        pytest.skip("make and git are needed")
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"), GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
    # As the action leaves it: the global file, and its own entries in the
    # environment's git configuration.
    git("config", "--global", "safe.bareRepository", "explicit", cwd=repo, env=env)
    env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0="/dev/null")
    (repo / "Makefile").write_text(MAKEFILE, encoding="utf-8")
    git("init", "-q", "-b", "work", cwd=repo, env=env)
    git("add", "Makefile", cwd=repo, env=env)
    git("commit", "-q", "-m", "x", cwd=repo, env=env)
    monkeypatch.chdir(repo)
    return env


def test_the_bare_remote_fails_under_the_actions_setting(world):
    # The failure the issue saw: what the engine scopes away.
    proc = subprocess.run(["make", "pre-pr"], env=world, capture_output=True, text=True)
    assert proc.returncode != 0


def test_make_pre_pr_passes_with_prepr_env(world, tmp_path):
    ap = autopilot()
    env = ap.prepr_env(str(tmp_path), world)
    assert ap.make_pre_pr(120, log=str(tmp_path / "out.log"), env=env) == 0, (tmp_path / "out.log").read_text()
    # The action's own entries stay; the scoped one comes after them.
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert (env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"]) == ("core.hooksPath", "/dev/null")
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == ("safe.bareRepository", "all")


def test_sandbox_env_keeps_the_scoped_entry_alone(world, tmp_path):
    ap = autopilot()
    env = dict(world, GIT_CONFIG_PARAMETERS="'http.extraheader'='AUTHORIZATION: basic x'", GH_TOKEN="t")
    out = ap.sandbox_env(env)
    assert ap.make_pre_pr(120, log=str(tmp_path / "out.log"), env=out) == 0, (tmp_path / "out.log").read_text()
    git_cfg = {k: v for k, v in out.items() if k.startswith("GIT_CONFIG_") and k != "GIT_CONFIG_NOSYSTEM"}
    assert git_cfg == {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.bareRepository", "GIT_CONFIG_VALUE_0": "all"}
    assert "GH_TOKEN" not in out
