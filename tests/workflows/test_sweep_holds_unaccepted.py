"""#1547: the hourly sweep holds the pull request of an issue that is not
accepted. A draft autopilot pull request with a red check gets a re-run or a
fix round from autopilot-sweep.yml's "Bring each one in step"; when its
issue lost `accepted` (a maintainer paused it), the sweep asks the one
predicate of acceptance (#1438, `autopilot.py accepted`) first and leaves
the pull request as it is, with one line that says why: no check runs
again, no `autopilot:continue` is added. Once `accepted` is back, the next
pass asks for it as before; an issue a policy lane accepted, with no
`accepted` label, is never held.

The step runs with a fake gh (a Python script answering from FAKE_DATA)
and the receipts' fixture for the seals."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402
from accepted_fx import lane_issue, lane_run, person_issue, seal, sub_issue  # noqa: E402

PR = {"number": 5, "isDraft": True, "mergeStateStatus": "BLOCKED", "labels": [{"name": "autopilot"}], "headRefOid": "abc",
      "baseRefName": "main", "author": {"login": "dilux-bot[bot]"}, "closingIssuesReferences": [{"number": 7}], "body": ""}

FAKE = r'''
import json, os, sys
data = json.load(open(os.environ["FAKE_DATA"]))
args = sys.argv[1:]
line = " ".join(args)
def pages(key, items):
    if "--slurp" in args:
        print(json.dumps([{key: items, "total_count": len(items)}]))
    else:
        print(json.dumps({key: items, "total_count": len(items)}))
if args[:2] == ["search", "prs"]:
    print("o/r 5")
elif args[:1] == ["search"]:
    print("")
elif args[:2] == ["pr", "view"]:
    print(json.dumps(data["pr"]))
elif args[:2] == ["issue", "view"]:
    fields = args[args.index("--json") + 1].split(",") if "--json" in args else []
    if "--jq" in args:
        print(json.dumps(data["issue_labels"]))
    else:
        print(json.dumps({"labels": [{"name": n} for n in data["issue_labels"]], "closedByPullRequestsReferences": [{"number": 5}],
                          "state": "OPEN", "assignees": [], "body": data["issue"]["body"]}))
elif args[:2] == ["api", "graphql"]:
    q = next((a for a in args if a.startswith("query=")), "")
    if "isInMergeQueue" in q:
        print(json.dumps({"data": {"repository": {"pullRequest": {"id": "P", "headRefOid": "abc", "isInMergeQueue": False}}}}))
    elif "i=7" in args and data.get("issue_down"):
        print("gh: Bad Gateway (HTTP 502)", file=sys.stderr)
        sys.exit(1)
    elif "i=7" in args:
        print(json.dumps({"data": {"repository": {"issue": data["issue"]}}}))
    else:
        print("graphql: no", file=sys.stderr)
        sys.exit(1)
elif "/contents/.github/" in line:
    print(data.get("contents_err") or "gh: Not Found (HTTP 404)", file=sys.stderr)
    sys.exit(1)
elif "/check-runs" in line:
    pages("check_runs", data["checks"])
elif "actions/runs?head_sha=" in line:
    pages("workflow_runs", data["runs"])
elif "/rules/branches/" in line:
    print("[[]]")
elif "/branches/" in line:
    print("{}")
elif line.endswith("/logs"):
    print(data["log"])
elif "/commits/" in line:
    print("2026-12-20T10:00:00Z")
elif args[:2] == ["run", "list"] or args[:2] == ["run", "view"]:
    print("")
elif args[:1] == ["label"] or args[:2] == ["issue", "edit"]:
    print("")
elif "-X" in args and "POST" in args:
    print("")
elif "search/issues" in line:
    print(json.dumps({"total_count": 0, "items": []}) if "page=" in line else "0")
else:
    print("[]")
'''


def check(i, conclusion="cancelled"):
    return {"id": i, "name": "unit", "status": "completed", "conclusion": conclusion, "app": {"slug": "github-actions"},
            "details_url": f"https://github.com/o/r/actions/runs/{900 + i}/job/{i}", "html_url": f"https://github.com/o/r/runs/{i}",
            "started_at": "2026-12-20T10:00:00Z", "completed_at": "2026-12-20T10:30:00Z"}


def wf_run(i):
    return {"id": 900 + i, "name": "CI", "status": "completed", "conclusion": "cancelled", "run_attempt": 1, "path": ".github/workflows/ci.yml",
            "html_url": f"https://github.com/o/r/actions/runs/{900 + i}", "created_at": "2026-12-20T10:00:00Z"}


def sweep(tmp_path, issue, tries=1, env=None, answers=None):
    """The step on draft #5 (closing #7) whose check `unit` was cancelled
    TRIES times at its head (1: a re-run; 3: a fix round), #7 read as
    ISSUE (accepted_fx), sealed."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    fx = tmp_path / "fx"
    fx.mkdir(exist_ok=True)
    seal(fx, 7, issue["body"])
    fake, data = tmp_path / "fake_gh.py", tmp_path / "fake.json"
    fake.write_text(FAKE, encoding="utf-8")
    labels = [n["name"] for n in issue["labels"]["nodes"]]
    data.write_text(json.dumps({"pr": PR, "issue": issue, "issue_labels": labels, "checks": [check(i) for i in range(1, tries + 1)],
                                "runs": [wf_run(i) for i in range(1, tries + 1)], "log": "##[error]The operation was canceled.", **(answers or {})}), encoding="utf-8")
    s = steps.step("autopilot-sweep.yml", "Bring each one in step", job="sweep")
    ran = steps.run(s, tmp_path, stubs={"gh": f'exec python3 -I "{fake}" "$@"', "claude": "exit 1", "sleep": ""},
                    env=dict({"REPO": "o/r", "OWNER": "o", "FAKE_DATA": str(data), "RECEIPTS_FIXTURE": str(fx), "DX_AUTOPILOT": "",
                              "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"}, **(env or {})))
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def reruns(ran):
    return [c for c in ran.of("gh") if any(a.endswith("/rerun") for a in c)]


def continues(ran):
    return [c for c in ran.of("gh") if c[:2] == ["issue", "edit"] and "--add-label" in c and "autopilot:continue" in c]


def labelled(ran):
    return [c for c in ran.of("gh") if "--add-label" in c or c[:2] == ["label", "create"]]


# --- C1: an issue with no `accepted`: nothing runs again, no label, one line.

def test_c1_a_red_check_of_an_unaccepted_issue_is_not_rerun(tmp_path):
    ran = sweep(tmp_path, person_issue(7, labels=()), tries=1)
    log = ran.stdout + ran.stderr
    assert not reruns(ran), log
    assert not labelled(ran), log
    assert "o/r#5: held: its issue #7 is not accepted" in ran.stdout, log
    assert "no check re-run, no continue asked" in ran.stdout, log


def test_c1_a_fix_round_of_an_unaccepted_issue_is_not_asked(tmp_path):
    ran = sweep(tmp_path, person_issue(7, labels=()), tries=3)
    log = ran.stdout + ran.stderr
    assert not continues(ran) and not labelled(ran), log
    assert "o/r#5: held: its issue #7 is not accepted" in ran.stdout, log
    # Nothing is written on the issue's board for a round that does not start.
    board = tmp_path / "fx" / "comments" / "7" / "board.md"
    assert not board.exists() or "red_checks" not in board.read_text(encoding="utf-8"), log


# --- C2: `accepted` back: the re-run and the continue as today.

def test_c2_accepted_again_the_check_runs_again(tmp_path):
    ran = sweep(tmp_path, person_issue(7), tries=1)
    log = ran.stdout + ran.stderr
    assert "held" not in ran.stdout, log
    assert [c[-1] for c in reruns(ran)] == ["repos/o/r/actions/jobs/1/rerun"], log


def test_c2_accepted_again_the_continue_is_asked(tmp_path):
    ran = sweep(tmp_path, person_issue(7), tries=3)
    log = ran.stdout + ran.stderr
    assert "held" not in ran.stdout, log
    assert continues(ran), log


# --- C3: a policy lane's issue, with no `accepted` label, is never held.

def test_c3_a_lane_issue_is_not_held(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    issue = lane_issue(7, "bugfix-reproduced")
    ran = sweep(tmp_path, issue, tries=3, env={"LANE_RUN": str(lane_run(tmp_path, "issue-repro.yml"))})
    log = ran.stdout + ran.stderr
    assert "held" not in ran.stdout, log
    assert continues(ran), log


def test_c2_the_same_pull_request_goes_on_in_the_first_pass_after_accepted_is_back(tmp_path):
    # One pass with `accepted` taken off: held. The next, with it back, on
    # the same runner's cache: the continue is asked, with no other step.
    held = sweep(tmp_path / "paused", person_issue(7, labels=()), tries=3)
    assert "o/r#5: held: its issue #7 is not accepted" in held.stdout and not continues(held)
    back = sweep(tmp_path / "paused", person_issue(7), tries=3)
    log = back.stdout + back.stderr
    assert "held" not in back.stdout, log
    assert continues(back), log
    # The label was taken off first, as every continue the sweep asks (#1530).
    edits = [c for c in back.of("gh") if c[:2] == ["issue", "edit"]]
    assert edits.index(next(c for c in edits if "--remove-label" in c)) < edits.index(continues(back)[0])


def test_c3_a_lane_issue_s_check_runs_again(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    issue = lane_issue(7, "bugfix-reproduced")
    ran = sweep(tmp_path, issue, tries=1, env={"LANE_RUN": str(lane_run(tmp_path, "issue-repro.yml"))})
    log = ran.stdout + ran.stderr
    assert "held" not in ran.stdout, log
    assert [c[-1] for c in reruns(ran)] == ["repos/o/r/actions/jobs/1/rerun"], log


def test_c3_a_delegated_sub_issue_is_not_held(tmp_path):
    # No `accepted` and no lane label: accepted through its parent.
    ran = sweep(tmp_path, sub_issue(7), tries=3)
    log = ran.stdout + ran.stderr
    assert "held" not in ran.stdout, log
    assert continues(ran), log


# --- Fails closed: what cannot be read is neither accepted nor held.

def unread(ran):
    log = ran.stdout + ran.stderr
    assert not reruns(ran) and not continues(ran) and not labelled(ran), log
    assert "held" not in ran.stdout, log
    assert "o/r#5: left for the next pass: its acceptance could not be read" in ran.stdout, log


def test_a_repository_policy_read_that_fails_but_404_waits_for_the_next_pass(tmp_path):
    # An accepted issue, but .github/autonomy.yml answers 502: no re-run.
    unread(sweep(tmp_path, person_issue(7), tries=1, answers={"contents_err": "gh: Bad Gateway (HTTP 502)"}))


def test_a_repository_policy_read_that_fails_but_404_asks_no_continue(tmp_path):
    unread(sweep(tmp_path, person_issue(7), tries=3, answers={"contents_err": "gh: Bad Gateway (HTTP 502)"}))


def test_an_issue_that_cannot_be_read_waits_for_the_next_pass(tmp_path):
    # `autopilot.py accepted` exits 2: neither a re-run nor a held line.
    unread(sweep(tmp_path, person_issue(7), tries=1, answers={"issue_down": True}))
    unread(sweep(tmp_path / "round", person_issue(7), tries=3, answers={"issue_down": True}))


def test_the_workflow_gives_the_step_dx_autopilot():
    # The predicate reads DX_AUTOPILOT (the lanes' switch); the tests set it
    # by hand, so the workflow's own env is checked here.
    env = steps.step("autopilot-sweep.yml", "Bring each one in step", job="sweep").get("env") or {}
    assert env.get("DX_AUTOPILOT") == "${{ vars.DX_AUTOPILOT }}", env
