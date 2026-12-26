"""#1437 C1, C2: the sweep fails when it could not read more than a set share
of the pull requests it tried, and names them. A broken engine release made
every `gh pr view` fail while every run stayed green: the loop warned and
went on for each one, and work stopped in silence. The loop still goes on
past an unread one (C2), and writes what it tried and what it could not
read; the job's last step, "The items it could not read (#1437)", checks
the share (scripts/read-share.py) and fails the job above it (C1)."""
import json

import steps

CLEAN = {"isDraft": False, "mergeStateStatus": "CLEAN", "labels": [{"name": "autopilot"}], "headRefOid": "abc",
         "baseRefName": "main", "author": {"login": "dilux-bot[bot]"}, "closingIssuesReferences": [], "body": ""}
LAST = "The items it could not read (#1437)"


def sweep(tmp_path, numbers, unread, note=None):
    """The sweep's loop over NUMBERS of o/r, with every `gh pr view` of a
    number in UNREAD failing, then its last step, in the same RUNNER_TEMP;
    NOTE, what scripts/gh-wait.sh wrote in DX_RATE_NOTE."""
    cases = "".join(
        f'  "pr view {n} "*) echo "HTTP 500: Internal Server Error" >&2; exit 1 ;;\n' if n in unread
        else f"  \"pr view {n} \"*) echo '{json.dumps(dict(CLEAN, number=n))}' ;;\n" for n in numbers)
    found = "\\n".join(f"o/r {n}" for n in numbers)
    gh = ('case "$*" in\n'
          f'  "search prs"*) printf "{found}\\n" ;;\n'
          f"{cases}"
          # #1438: autopilot.py candidates' search finds no issue.
          '  "api -X GET search/issues"*"-f page="*) echo \'{"total_count": 0, "items": []}\' ;;\n'
          '  "api -X GET search/issues"*) echo 0 ;;\n'
          "esac\n")
    stubs = {"gh": gh, "claude": "exit 1", "sleep": ""}
    env = {"REPO": "o/r", "OWNER": "o"}
    if note is not None:
        (tmp_path / "rate-limited").write_text(note)
        env["DX_RATE_NOTE"] = str(tmp_path / "rate-limited")
    loop = steps.run(steps.step("autopilot-sweep.yml", "Bring each one in step", job="sweep"), tmp_path,
                     stubs=stubs, env=env)
    last = steps.step("autopilot-sweep.yml", LAST, job="sweep")
    assert last.get("if") == "always()"
    check = steps.run(last, tmp_path, stubs=stubs, env=env)
    return loop, check


def test_every_pull_request_unread_fails_the_job_and_names_them(tmp_path):
    loop, check = sweep(tmp_path, [1, 2, 3], unread={1, 2, 3})
    assert loop.code == 0, loop.stdout + loop.stderr
    assert check.code != 0, check.stdout + check.stderr
    out = check.stdout + check.stderr
    assert "::error::3 of 3" in out
    for n in (1, 2, 3):
        assert f"o/r#{n}" in out


def test_one_unread_among_five_goes_on_and_warns(tmp_path):
    loop, check = sweep(tmp_path, [1, 2, 3, 4, 5], unread={3})
    assert loop.code == 0, loop.stdout + loop.stderr
    for n in (1, 2, 4, 5):
        assert f"o/r#{n}: nothing" in loop.stdout or f"o/r#{n}: " in loop.stdout
    assert "o/r#3: " not in loop.stdout.replace("o/r#3 could not be read", "")
    assert check.code == 0, check.stdout + check.stderr
    assert "::warning::" in check.stdout and "o/r#3" in check.stdout
    assert "::error::" not in check.stdout + check.stderr


def test_nothing_tried_nothing_fails(tmp_path):
    loop, check = sweep(tmp_path, [], unread=set())
    assert loop.code == 0, loop.stdout + loop.stderr
    assert check.code == 0, check.stdout + check.stderr


# The other engine jobs that loop over pull requests or issues and drop an
# unread one with a warning: the same two files and the same last check.
JOBS = [("autopilot-sweep.yml", "sweep"), ("issue-triage.yml", "stale"), ("issue-accepted.yml", "rerun"),
        ("review-learnings.yml", "learn"), ("fork-run-approval.yml", "find")]


def test_each_engine_loop_writes_what_it_could_not_read_and_checks_it():
    for wf, job in JOBS:
        found = [s for _, s in steps.steps_of(wf, job)]
        names = [s.get("name") for s in found]
        assert LAST in names, f"{wf} {job}"
        last = found[names.index(LAST)]
        assert last.get("if") == "always()" and "read-share.py check" in last["run"], f"{wf} {job}"
        loops = [s for s in found[:names.index(LAST)] if "read-unread.txt" in (s.get("run") or "")]
        assert loops and all("read-seen.txt" in s["run"] for s in loops), f"{wf} {job}"
        assert any("gh-wait.sh --install" in (s.get("run") or "") for s in found), f"{wf} {job}: no waiting gh"


def test_the_gate_rerun_goes_on_past_one_unread_and_warns(tmp_path):
    gh = ('case "$*" in\n'
          "  \"api graphql\"*) printf '1 a\\n2 b\\n3 c\\n' ;;\n"
          '  *"head_sha=b"*) echo "HTTP 502" >&2; exit 1 ;;\n'
          '  *"head_sha="*) echo "9 completed success" ;;\n'
          "esac\n")
    env = {"NUMBER": "7", "WORKFLOW": "Pull request"}
    loop = steps.run(steps.step("issue-accepted.yml", "Re-run the failed gate of each pull request", job="rerun"),
                     tmp_path, stubs={"gh": gh}, env=env)
    assert loop.code == 0, loop.stdout + loop.stderr
    assert "#1: its last run" in loop.stdout and "#3: its last run" in loop.stdout
    check = steps.run(steps.step("issue-accepted.yml", LAST, job="rerun"), tmp_path, stubs={"gh": gh}, env=env)
    assert check.code == 0, check.stdout + check.stderr
    assert "::warning::1 of 3 pull requests could not be read: o/r#2." in check.stdout


def test_1676_c1_the_rate_limit_that_stopped_the_job_fails_nothing(tmp_path):
    # Its step's failure rolls a release back, and the limit is no release's.
    _, check = sweep(tmp_path, [1, 2, 3], unread={1, 2, 3}, note="1798152800\n")
    assert check.code == 0, check.stdout + check.stderr
    assert "::error::" not in check.stdout + check.stderr
    assert "::warning::3 of 3" in check.stdout and "o/r#2" in check.stdout and "2026-12-24T22:53:20Z" in check.stdout


def test_1676_c3_a_note_with_no_reset_is_no_limit(tmp_path):
    _, check = sweep(tmp_path, [1, 2, 3], unread={1, 2, 3}, note="")
    assert check.code != 0 and "::error::3 of 3" in check.stdout + check.stderr
