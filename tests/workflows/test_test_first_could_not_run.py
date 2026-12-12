"""A way whose run fails before any test reports (#1047): the "Test first"
check says the test could not run, with its last error lines, and the
autopilot quotes them instead of asking for a re-run.

The run here is what diluxone-users-wordpress#262's was: the repository's
own setup project calls wp-env, every call dies with
ERR_SOCKET_CLOSED_BEFORE_CONNECTION, and Playwright writes no JUnit report.
It used to be `broken` at the base and at the head, with no reason, and the
autopilot read it as an empty log (scripts/repro-run.sh,
scripts/test-first.py, scripts/autopilot.py)."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TF = load("test-first")
TEST = "tests/e2e/network/x.spec.ts"
ERR = "Error [ERR_SOCKET_CLOSED_BEFORE_CONNECTION]: Socket closed before the connection was established"
# What the run prints: the project's setup, then wp-env dying, then the
# stack, and no report.
RUN = ("echo 'Running 3 tests using 1 worker'; "
       "echo '[network-setup] > network.setup.ts:42 creates the sites'; "
       f"echo '{ERR}' >&2; echo '    at runWpEnv (tests/e2e/support/cli.ts:44:11)'; "
       f"echo '{ERR}' >&2; echo '  1 failed'; echo '  2 did not run'; exit 1")
SPEC = {"run": RUN, "junit": "build/dx-repro-junit.xml", "minutes": 1, "test": TEST}


def commit(root, files, message):
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    git = ["git", "-C", str(root)]
    subprocess.run([*git, "add", "-A"], check=True, capture_output=True)
    subprocess.run([*git, "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-qm", message], check=True, capture_output=True)
    return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    base = commit(root, {"plugin.php": "<?php // buggy\n"}, "chore: base")
    head = commit(root, {"plugin.php": "<?php // fixed\n", TEST: "test('menu', () => {});\n"}, "fix: menu")
    return root, base, head


def env_of(tmp_path, **more):
    env = {**os.environ, "DX_REPRO_UNCONFINED": "1", "RUNNER_TEMP": str(tmp_path), **more}
    env.pop("GITHUB_OUTPUT", None)
    return env


def test_c2_a_run_that_writes_no_report_is_no_verdict_with_its_reason(repo, tmp_path):
    root, base, head = repo
    out = tmp_path / "out"
    done = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "run-ref", base, TEST, str(out)], cwd=root,
                          env=env_of(tmp_path, SPEC=json.dumps(SPEC), TEST_REF=head), capture_output=True, text=True, timeout=120)
    assert TF.outcome_of(done.stdout) == "limit", done.stdout + done.stderr
    assert "the test could not run" in (out / "reason.txt").read_text(encoding="utf-8")
    assert ERR in (out / "output-tail.txt").read_text(encoding="utf-8")


def test_c2_the_check_says_it_could_not_run_and_shows_the_last_error_lines(repo, tmp_path):
    root, base, head = repo
    summary = tmp_path / "summary.md"
    tests = [{"test": TEST, "way": "browser-network", "sandbox": "", "spec": SPEC}]
    done = subprocess.run(["python3", str(ROOT / "scripts" / "test-first.py"), "run"], cwd=root,
                          env=env_of(tmp_path, DIR=str(root), CENTRAL=str(ROOT), TESTS=json.dumps(tests), TYPE="fix", BASE=base,
                                     HEAD=head, GITHUB_STEP_SUMMARY=str(summary)),
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 1, done.stdout + done.stderr
    said = summary.read_text(encoding="utf-8")
    for text in (said, done.stdout):
        assert f"| `{TEST}` | limit | limit |" in text, text
        assert f"`{TEST}` could not run at the base: " in text, text
        assert f"`{TEST}` could not run at the head: " in text, text
        assert "the test could not run" in text, text
        assert "Last error lines" in text, text
        assert ERR in text, text
        assert "broken" not in text, text
        assert "Run it again" not in text, text


def test_c2_the_last_error_lines_are_scrubbed_cut_and_fenced(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    token = "ghp_" + "a" * 36
    (out / "reason.txt").write_text("The run ended before any test reported (no JUnit report): the test could not run.\n", encoding="utf-8")
    (out / "output-tail.txt").write_text("\n".join([f"line {i}" for i in range(40)] + [f"Error: {token}", "Error: " + "x" * 900,
                                                                                         "Error: ```` breaks a fence"]) + "\n",
                                         encoding="utf-8")
    got = TF.unrunnable(str(out))
    assert got["reason"].endswith("the test could not run.")
    assert token not in "\n".join(got["lines"]) and "[redacted]" in got["lines"][0]
    assert all(len(line) <= 300 for line in got["lines"])
    assert len(got["lines"]) == 3
    results = [{"test": TEST, "base": "limit", "head": "limit", "why": {"base": got, "head": got}}]
    text = TF.summary(TF.verdict("fix", results)[1], results)
    block = text.split("Last error lines", 1)[1]
    assert "`````" in block and "Error: ```` breaks a fence" in block
    # No error line: the last 15 lines.
    (out / "output-tail.txt").write_text("\n".join(f"line {i}" for i in range(40)) + "\n", encoding="utf-8")
    assert TF.unrunnable(str(out))["lines"] == [f"line {i}" for i in range(25, 40)]
