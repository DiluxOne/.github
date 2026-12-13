"""#1121: Test first runs a pull request's test at the base with the pull
request's other files under tests/ (helpers, fixtures) from the head, so a
spec that imports a new helper fails there on its assertion, not on the
missing helper (DiluxOne/diluxone-users-wordpress#262). Files outside
tests/ stay the base's; a support path outside tests/ is refused."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PASS = '<testsuites><testsuite><testcase name="x" classname="issue-1.spec.ts"/></testsuite></testsuites>'


def git(repo, *args):
    # A throwaway repository: none of the user's own git configuration.
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   cwd=repo, check=True, capture_output=True, env=env)


def repo_with_helper(tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests/repro").mkdir(parents=True)
    (repo / "src/code.txt").write_text("base\n")
    (repo / "tests/repro/issue-1.spec.ts").write_text("x\n")
    git(repo, "init", "-q", ".")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "test: base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    (repo / "src/code.txt").write_text("head\n")
    (repo / "tests/support").mkdir()
    (repo / "tests/support/helper.ts").write_text("helper\n")
    (repo / "tests/repro/issue-1.spec.ts").write_text("y\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fix: head")
    return repo, base


def run_ref(repo, base, run, support):
    spec = {"run": run + " && printf %s '" + PASS + "' > build/j.xml", "junit": "build/j.xml", "minutes": 1,
            "test": "tests/repro/issue-1.spec.ts"}
    env = {**os.environ, "DX_REPRO_UNCONFINED": "1", "TEST_REF": "HEAD", "SPEC": json.dumps(spec), "GITHUB_OUTPUT": "",
           "TEST_SUPPORT": support}
    got = subprocess.run(["bash", str(ROOT / "scripts/repro-run.sh"), "run-ref", base, "tests/repro/issue-1.spec.ts"],
                         cwd=repo, env=env, capture_output=True, text=True)
    return [line for line in got.stdout.splitlines() if line.startswith("outcome=")][-1:], got


def test_c1_the_base_gets_the_pull_requests_helper(tmp_path):
    repo, base = repo_with_helper(tmp_path)
    got, _ = run_ref(repo, base, "grep -qx helper tests/support/helper.ts && grep -qx base src/code.txt", "tests/support/helper.ts")
    assert got == ["outcome=passed"], got


import pytest


@pytest.mark.parametrize("path", ["src/code.txt", "tests/../src/code.txt"])
def test_c2_a_support_path_outside_tests_is_refused(tmp_path, path):
    """Refused: no outcome at all, the refusal said, run-ref's exit 2;
    never a run on a tree the path was written over."""
    repo, base = repo_with_helper(tmp_path)
    got, done = run_ref(repo, base, "grep -qx base src/code.txt", path)
    assert got == [], (got, done.stdout[-400:])
    assert "Not a test support path" in done.stderr, done.stderr[-400:]
    assert done.returncode == 2, done.returncode


def test_test_first_hands_the_support_files_to_the_base():
    spec = importlib.util.spec_from_file_location("test_first", ROOT / "scripts/test-first.py")
    tf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tf)
    assert hasattr(tf, "support_files"), "no support_files"
    assert tf.support_files(["tests/e2e/support/cli.ts", "tests/e2e/network/a.spec.ts", "src/x.php", "tests/../x"],
                            "tests/e2e/network/a.spec.ts") == ["tests/e2e/support/cli.ts"]


def test_another_test_of_the_pull_request_stays_out_of_the_base():
    spec = importlib.util.spec_from_file_location("test_first", ROOT / "scripts/test-first.py")
    tf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tf)
    assert hasattr(tf, "support_files"), "no support_files"
    assert len(__import__("inspect").signature(tf.support_files).parameters) == 3, "support_files takes no tests"
    assert tf.support_files(["tests/Unit/HelperTrait.php", "tests/Unit/OtherTest.php", "tests/Unit/ATest.php"],
                            "tests/Unit/ATest.php", {"tests/Unit/ATest.php", "tests/Unit/OtherTest.php"}) == ["tests/Unit/HelperTrait.php"]
