"""#1949: a test that could not run (`limit`, its set-up failed or it took
too long) runs once more in the same run, and the "Test first" verdict reads
its second result. The reproduction (tests/repro/test_issue_1949.py) asserts
that `again` picks it; here, what it does not: `gather` reads the second
result, a second `limit` still fails with its own reason, a result that is a
verdict is never replaced, and `again` picks the unreached and the limited
together, a head-only result's too, and never a head-only one that ran.

The results files are named as the workflow's jobs name them, and read
through the script's own command line."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "test-first.py"
A, B, C = "tests/unit/test_a.py", "tests/unit/test_b.py", "tests/unit/test_c.py"


def result(test, base, head, reason=None):
    found = {"test": test, "base": base, "head": head}
    if reason:
        found["why"] = {side: {"reason": reason, "lines": [f"Error: {reason}"]} for side in ("base", "head") if found[side] == "limit"}
    return found


def cli(tmp_path, command, files, tests, kind="fix"):
    """`test-first.py COMMAND` over FILES ({name: results}): (exit code,
    what it printed, its outputs)."""
    folder = tmp_path / "results"
    folder.mkdir()
    for name, results in files.items():
        (folder / name).write_text(json.dumps({"ok": False, "message": "", "results": results, "unreached": []}), encoding="utf-8")
    out = tmp_path / "out"
    out.write_text("", encoding="utf-8")
    env = {"PATH": os.environ["PATH"], "TESTS": json.dumps([{"test": t, "way": "py"} for t in tests]), "TYPE": kind, "JOBS": "1",
           "RESULTS_DIR": str(folder), "GITHUB_OUTPUT": str(out)}
    done = subprocess.run([sys.executable, str(SCRIPT), command], cwd=ROOT, env=env, capture_output=True, text=True)
    outputs = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines() if "=" in line)
    return done.returncode, done.stdout + done.stderr, outputs


def picked(outputs):
    return [t["test"] for shard in json.loads(outputs["shards"]) for t in shard["tests"]]


@pytest.mark.parametrize("first", [("limit", "passed"), ("reproduced", "limit"), ("limit", "limit")])
def test_gather_reads_the_second_result_of_a_test_that_could_not_run(tmp_path, first):
    code, said, _ = cli(tmp_path, "gather", {
        "results-0.json": [result(A, *first, reason="the set-up failed")],
        "results-again-0.json": [result(A, "reproduced", "passed")]}, [A])
    assert code == 0, said
    assert f"`{A}` fails at the base and passes at the head" in said


def test_the_second_result_is_read_even_when_it_fails(tmp_path):
    code, said, _ = cli(tmp_path, "gather", {
        "results-0.json": [result(A, "limit", "passed")],
        "results-again-0.json": [result(A, "reproduced", "reproduced")]}, [A])
    assert code == 1
    assert f"`{A}` does not pass at the head" in said, said


def test_a_second_limit_still_fails_with_the_second_runs_reason(tmp_path):
    code, said, _ = cli(tmp_path, "gather", {
        "results-0.json": [result(A, "limit", "passed", reason="first reason")],
        "results-again-0.json": [result(A, "limit", "passed", reason="second reason")]}, [A])
    assert code == 1
    assert f"`{A}` could not run at the base: second reason" in said, said
    assert "first reason" not in said


def test_a_second_run_that_left_no_result_leaves_the_first_limit_standing(tmp_path):
    code, said, _ = cli(tmp_path, "gather", {
        "results-0.json": [result(A, "limit", "passed", reason="first reason")], "results-again-0.json": []}, [A])
    assert code == 1
    assert f"`{A}` could not run at the base: first reason" in said, said
    assert "did not run" not in said


@pytest.mark.parametrize("first", [("reproduced", "reproduced"), ("passed", "passed"), ("broken", "broken")])
def test_a_first_result_that_is_a_verdict_is_never_replaced(tmp_path, first):
    code, said, _ = cli(tmp_path, "gather", {
        "results-0.json": [result(A, *first)], "results-again-0.json": [result(A, "reproduced", "passed")]}, [A])
    assert code == 1, said
    assert f"| `{A}` | {first[0]} | {first[1]} |" in said, said


def test_again_picks_the_unreached_and_the_limited_and_says_which_is_which(tmp_path):
    code, said, outputs = cli(tmp_path, "again", {
        "results-0.json": [result(A, "reproduced", "limit"), result(B, "broken", "passed")]}, [A, B, C])
    assert code == 0, said
    assert (picked(outputs), outputs["count"]) == ([A, C], "2")
    assert f"`{C}` not reached; `{A}` could not run" in said, said


def test_again_picks_a_head_only_limit_and_never_one_that_ran(tmp_path):
    code, said, outputs = cli(tmp_path, "again", {
        "results-0.json": [result(A, "skipped", "limit"), result(B, "skipped", "passed")]}, [A, B], kind="head")
    assert code == 0, said
    assert (picked(outputs), outputs["count"]) == ([A], "1")


def test_gather_reads_a_head_only_tests_second_result(tmp_path):
    code, said, _ = cli(tmp_path, "gather", {
        "results-0.json": [result(A, "skipped", "limit")], "results-again-0.json": [result(A, "skipped", "passed")]}, [A], kind="head")
    assert code == 0, said
    assert f"`{A}` pass at the head" in said, said


def test_again_runs_nothing_when_every_test_gave_a_result(tmp_path):
    code, said, outputs = cli(tmp_path, "again", {
        "results-0.json": [result(A, "broken", "broken"), result(B, "passed", "reproduced")]}, [A, B])
    assert code == 0, said
    assert (json.loads(outputs["shards"]), outputs["count"]) == ([], "0")
