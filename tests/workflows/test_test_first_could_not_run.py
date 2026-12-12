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
# The browser-network way's: its run reaches wp-env through the relay
# alone (no wp-env here, so none starts: the calls fail as they did).
SPEC = {"run": RUN, "junit": "build/dx-repro-junit.xml", "minutes": 1, "test": TEST,
        "relay": {"bin": "node_modules/.bin/wp-env", "script": str(ROOT / "kinds" / "wordpress-plugin" / "wp-env-relay.py")}}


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


def test_c2_a_way_with_no_relay_keeps_broken_for_a_run_that_writes_no_report(repo, tmp_path):
    """Any other way's run with no report is a test written wrong, which
    issue-repro.yml retries once and the fix round has the agent repair
    (the review of #1050): never `limit`."""
    root, base, head = repo
    out = tmp_path / "out"
    spec = {k: v for k, v in SPEC.items() if k != "relay"}
    done = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "run-ref", base, TEST, str(out)], cwd=root,
                          env=env_of(tmp_path, SPEC=json.dumps(spec), TEST_REF=head), capture_output=True, text=True, timeout=120)
    assert TF.outcome_of(done.stdout) == "broken", done.stdout + done.stderr
    assert not (out / "reason.txt").exists() or "could not run" not in (out / "reason.txt").read_text(encoding="utf-8")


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
    assert "Last error lines" in text
    assert "\n`````\nError: [redacted]\n" in text and "\nError: ```` breaks a fence\n`````\n" in text
    # No error line: the last 15 lines.
    (out / "output-tail.txt").write_text("\n".join(f"line {i}" for i in range(40)) + "\n", encoding="utf-8")
    assert TF.unrunnable(str(out))["lines"] == [f"line {i}" for i in range(25, 40)]


AP = load("autopilot")
JOB = "test-first / Test first"
WHY = {"reason": "The run ended before any test reported (no JUnit report): the test could not run.",
       "lines": [ERR, "    at runWpEnv (tests/e2e/support/cli.ts:44:11)", ERR, "  1 failed"]}
UNRUNNABLE = [{"test": TEST, "base": "limit", "head": "limit", "why": {"base": WHY, "head": WHY}}]


def failed_log(results):
    """The run job's log as `gh run view --log-failed` gives it: each line
    after the job's name, the step's and a timestamp."""
    text = TF.summary(TF.verdict("fix", results)[1], results)
    return "\n".join(f"{JOB}\tRun the tests\t2026-12-12T10:00:00.0000000Z {line}" for line in text.splitlines())


def test_c3_the_autopilot_picks_the_lines_out_of_the_failed_jobs_log():
    raw = failed_log(UNRUNNABLE)
    for log in (raw, AP.checks_log_text(8, [({"name": JOB, "html_url": "u"}, raw)])):
        found = AP.test_first_unrunnable(log)
        assert found, log
        assert any(f"`{TEST}` could not run at the base: " in r for r in found["reasons"]), found
        assert ERR in "\n".join(found["lines"]) and "  1 failed" in found["lines"], found


def test_c3_its_stop_comment_quotes_them_and_asks_for_no_re_run():
    found = AP.test_first_unrunnable(failed_log(UNRUNNABLE))
    comment = AP.unrunnable_comment(found)
    assert comment.startswith(AP.STOP)
    assert "could not run" in comment and ERR in comment and "at runWpEnv (tests/e2e/support/cli.ts:44:11)" in comment
    assert "re-run" not in comment.lower() and "run it again" not in comment.lower(), comment
    assert "needs-human" in comment


def test_c3_its_quote_is_fenced_and_scrubbed():
    token = "ghp_" + "b" * 36
    why = {"reason": WHY["reason"], "lines": ["Error: ```` @maintainer " + token]}
    found = AP.test_first_unrunnable(failed_log([{"test": TEST, "base": "limit", "head": "passed", "why": {"base": why}}]))
    comment = AP.unrunnable_comment(found)
    assert token not in comment and "`````" in comment
    # Every quoted line is inside the fence: no mention reaches the comment's text.
    rows = comment.splitlines()
    fences = [i for i, row in enumerate(rows) if row == "`````"]
    assert len(fences) == 2, comment
    assert not [row for i, row in enumerate(rows) if "@maintainer" in row and not fences[0] < i < fences[1]]


def test_c3_a_log_with_no_such_block_gives_nothing():
    for log in ("", AP.checks_log_text(8, [({"name": JOB, "html_url": "u"}, "| t.py | broken | passed |")]),
                failed_log([{"test": TEST, "base": "broken", "head": "passed"}])):
        assert not AP.test_first_unrunnable(log)


# gh, as the fix round's `may` step calls it: the run's failed jobs, the
# pull request's comments and head, and each job's failed log.
GH = r"""#!/usr/bin/env bash
case "$*" in
  "api repos/o/r/actions/runs/1/jobs"*) printf '[{"jobs":[{"id":5,"name":"test-first / Test first","conclusion":"failure","html_url":"u"}]}]' ;;
  "api repos/o/r/issues/8/comments"*) printf '[[]]' ;;
  "pr view 8"*) printf '{"headRefOid":"abc"}' ;;
  "api --allow-escape-sequences repos/o/r/actions/jobs/5/logs"*) cat "@LOG@" ;;
  *) echo "unexpected gh $*" >&2; exit 1 ;;
esac
"""


@pytest.mark.parametrize("unrunnable", [True, False])
def test_c3_the_fix_round_stops_on_it_and_starts_the_agent_otherwise(tmp_path, unrunnable):
    log = tmp_path / "log.txt"
    log.write_text(failed_log(UNRUNNABLE if unrunnable else [{"test": TEST, "base": "broken", "head": "passed"}]), encoding="utf-8")
    (tmp_path / "gh").write_text(GH.replace("@LOG@", str(log)), encoding="utf-8")
    (tmp_path / "gh").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r", "PR": "8", "GITHUB_RUN_ID": "1"}
    done = subprocess.run(["python3", str(ROOT / "scripts" / "autopilot.py"), "checks-stop"], env=env,
                          capture_output=True, text=True, timeout=60)
    if unrunnable:
        assert done.returncode == 0, done.stdout + done.stderr
        assert done.stdout.startswith(AP.STOP) and ERR in done.stdout and "re-run" not in done.stdout.lower()
    else:
        assert done.returncode == 1, done.stdout + done.stderr
        assert AP.STOP not in done.stdout
    workflow = (ROOT / ".github" / "workflows" / "autopilot.yml").read_text(encoding="utf-8")
    assert "autopilot.py checks-stop" in workflow


def test_c3_the_fix_prompt_never_asks_for_a_re_run_of_a_test_that_could_not_run():
    note = AP.test_first_note(AP.checks_log_text(8, [({"name": JOB, "html_url": "u"}, "| t.py | broken | passed |")]))
    assert "could not run" in note and "never ask for a re-run" in note.lower()
