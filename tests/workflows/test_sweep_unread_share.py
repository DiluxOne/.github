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


def sweep(tmp_path, numbers, unread):
    """The sweep's loop over NUMBERS of o/r, with every `gh pr view` of a
    number in UNREAD failing, then its last step, in the same RUNNER_TEMP."""
    cases = "".join(
        f'  "pr view {n} "*) echo "HTTP 500: Internal Server Error" >&2; exit 1 ;;\n' if n in unread
        else f"  \"pr view {n} \"*) echo '{json.dumps(dict(CLEAN, number=n))}' ;;\n" for n in numbers)
    found = "\\n".join(f"o/r {n}" for n in numbers)
    gh = ('case "$*" in\n'
          f'  "search prs"*) printf "{found}\\n" ;;\n'
          f"{cases}"
          '  "api -X GET search/issues"*) echo 0 ;;\n'
          "esac\n")
    stubs = {"gh": gh, "claude": "exit 1", "sleep": ""}
    env = {"REPO": "o/r", "OWNER": "o"}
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
