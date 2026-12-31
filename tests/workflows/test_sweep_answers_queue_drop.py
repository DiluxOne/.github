"""#1706: a pull request the merge queue dropped in a product stayed out: the
engine answered a drop only on GitHub's `dequeued` event, which GitHub never
sends to a workflow a ruleset requires. The hourly sweep now reads the drop
from the pull request's timeline and takes that event's step: the queue's fix
round, back to the queue, or nothing. The steps run as written, with a fake
gh and the receipts' fixture for the boards."""
import json
import re
import shlex
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402
from accepted_fx import person_issue, seal  # noqa: E402
from test_sweep_holds_unaccepted import FAKE as BASE, check, reruns, wf_run  # noqa: E402

HEAD, AT = "a" * 40, "2026-12-25T07:08:31Z"
PR = {"number": 5, "state": "OPEN", "isDraft": False, "mergeStateStatus": "CLEAN", "labels": [{"name": "autopilot"}], "headRefOid": HEAD, "baseRefName": "main",
      "headRefName": "feat/7-x", "author": {"login": "dilux-bot"}, "closingIssuesReferences": [{"number": 7}], "body": "", "isCrossRepository": False}

# The answers this file needs, ahead of the shared fake's.
FAKE = r'''
import json, os, sys
data = json.load(open(os.environ["FAKE_DATA"]))
args = sys.argv[1:]
line = " ".join(args)
def say(what):
    print(what if isinstance(what, str) else json.dumps(what))
    sys.exit(0)
if args[:2] == ["api", "graphql"] and "timelineItems" in line and "REMOVED_FROM_MERGE_QUEUE_EVENT" in line:
    say({"data": {"repository": {"pullRequest": data["node"]}}})
if args[:2] == ["api", "graphql"] and "isInMergeQueue" in line:
    say({"data": {"repository": {"pullRequest": {"id": "P", "headRefOid": data["node"]["headRefOid"], "isInMergeQueue": data["node"]["isInMergeQueue"]}}}})
if "actions/runs?event=merge_group" in line:
    say({"workflow_runs": data["groups"]})
if "/rules/branches/" in line and "--jq" in args:
    say({"type": "merge_queue"})
if args[:2] == ["pr", "merge"]:
    say("")
if args[:1] == ["api"] and args[1].endswith("/pulls/5"):
    say({"body": "## What changes\n\nIt.", "user": {"login": "dilux-bot[bot]"}})
if args[:1] == ["api"] and args[1].endswith("/pulls/5/commits"):
    say("fix: it")
if args[:2] == ["issue", "edit"] and "--add-label" in args and data.get("no_label"):
    print("gh: Bad Gateway (HTTP 502)", file=sys.stderr)
    sys.exit(1)
if "-X" in args and "POST" in args and "/rerun" in line:
    for path, error in data.get("rerun_refused", {}).items():
        if path in line:
            print(error, file=sys.stderr)
            sys.exit(1)
# The jobs of a run, and the default branch's head with its own run.
if args[:1] == ["api"] and "jobs" in data and args[1].startswith("repos/o/r/actions/runs/") and "/jobs" in args[1]:
    say([{"jobs": data["jobs"].get(args[1].split("/")[5], [])}])
if args == ["api", "repos/o/r"]:
    say({"default_branch": "main"})
if args == ["api", "repos/o/r/commits/main"]:
    say({"sha": "m" * 40})
if "actions/runs?head_sha=" + "m" * 40 in line:
    runs = data.get("main_runs", [])
    say([{"workflow_runs": runs, "total_count": len(runs)}] if "--slurp" in args else {"workflow_runs": runs, "total_count": len(runs)})
''' + BASE


def left(reason="failed_checks", who="github-merge-queue"):
    return {"__typename": "RemovedFromMergeQueueEvent", "createdAt": AT, "reason": reason, "actor": {"login": who}}


JOINED = {"__typename": "AddedToMergeQueueEvent"}
PUSHED = {"__typename": "PullRequestCommit"}


def node(*events, queued=False, state="CLEAN"):
    return {"state": "OPEN", "isDraft": False, "isInMergeQueue": queued, "headRefOid": HEAD, "mergeStateStatus": state,
            "commits": {"nodes": [{"commit": {"oid": HEAD, "committedDate": "2026-12-25T06:35:01Z"}}]}, "timelineItems": {"nodes": list(events)}}


def group(conclusion="failure", status="completed"):
    return {"id": 88, "name": "ci", "status": status, "conclusion": conclusion, "head_branch": "gh-readonly-queue/main/pr-5-" + "b" * 40,
            "created_at": "2026-12-25T06:50:49Z", "html_url": "https://github.com/o/r/actions/runs/88"}


def sweep(tmp_path, where, groups=(), labels=("accepted",), **answers):
    """One pass of the sweep over ready pull request #5 (closing #7)."""
    fx = tmp_path / "fx"
    fx.mkdir(parents=True, exist_ok=True)
    issue = person_issue(7, labels=labels)
    seal(fx, 7, issue["body"])
    fake, data = tmp_path / "fake_gh.py", tmp_path / "fake.json"
    fake.write_text(FAKE, encoding="utf-8")
    data.write_text(json.dumps({"pr": PR, "issue": issue, "issue_labels": list(labels), "checks": [], "runs": [], "log": "",
                                "node": where, "groups": list(groups), **answers}), encoding="utf-8")
    return steps.run(steps.step("autopilot-sweep.yml", "Bring each one in step", job="sweep"), tmp_path,
                     stubs={"gh": f'exec python3 -I "{fake}" "$@"', "claude": "exit 1", "sleep": ""},
                     env={"REPO": "o/r", "OWNER": "o", "FAKE_DATA": str(data), "RECEIPTS_FIXTURE": str(fx), "DX_AUTOPILOT": "",
                          "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"})


def board(tmp_path, number):
    path = tmp_path / "fx" / "comments" / str(number) / "board.md"
    found = re.search(r"<!-- dx-state v1 (.*?) -->", path.read_text(encoding="utf-8"), re.S) if path.exists() else None
    return json.loads(found.group(1)) if found else {}


def continues(ran):
    return [c for c in ran.of("gh") if c[:2] == ["issue", "edit"] and "--add-label" in c and "autopilot:continue" in c]


def merges(ran):
    return [c for c in ran.of("gh") if c[:2] == ["pr", "merge"]]


def test_c1_a_drop_on_a_failed_check_starts_the_queues_round(tmp_path):
    ran = sweep(tmp_path, node(JOINED, left()), [group()])
    log = ran.stdout + ran.stderr
    assert ran.code == 0 and len(continues(ran)) == 1 and not merges(ran), log
    assert board(tmp_path, 5).get("queue_fix") == {"at": AT, "reason": "failed_checks", "sender": "github-merge-queue", "head": HEAD}, log
    assert board(tmp_path, 7).get("swept") is True, log


def test_c1_a_conflict_that_is_over_reaches_the_round_as_its_failed_check(tmp_path):
    ran = sweep(tmp_path, node(JOINED, left("merge_conflict")), [group()])
    assert len(continues(ran)) == 1, ran.stdout
    assert board(tmp_path, 5)["queue_fix"]["reason"] == "failed_checks"


def test_c1_a_continue_not_asked_for_leaves_the_drop_for_the_next_pass(tmp_path):
    ran = sweep(tmp_path, node(JOINED, left()), [group()], no_label=True)
    log = ran.stdout + ran.stderr
    assert "could not be answered" in log, log
    assert not board(tmp_path, 5).get("queue_answered") and not board(tmp_path, 5).get("queue_fix"), log
    assert len(continues(sweep(tmp_path, node(JOINED, left()), [group()]))) == 1


def test_c1_a_group_still_running_waits_for_the_next_pass(tmp_path):
    ran = sweep(tmp_path, node(JOINED, left()), [group(conclusion=None, status="in_progress")])
    assert not continues(ran) and not merges(ran), ran.stdout
    assert len(continues(sweep(tmp_path, node(JOINED, left()), [group()]))) == 1


# A conflict with a pull request ahead of it, over once GitHub says CLEAN.
@pytest.mark.parametrize("reason", ["failed_checks", "checks_timed_out", "merge_conflict"])
def test_c2_a_drop_with_no_failed_check_goes_back_to_the_queue(tmp_path, reason):
    ran = sweep(tmp_path, node(JOINED, left(reason)), [group("success")])
    log = ran.stdout + ran.stderr
    assert len(merges(ran)) == 1 and not continues(ran), log
    m = merges(ran)[0]
    assert m[m.index("--match-head-commit") + 1] == HEAD and "--auto" in m


def test_c3_one_a_person_took_out_stays_out(tmp_path):
    ran = sweep(tmp_path, node(JOINED, left("manual", "ann")), [group("success")])
    log = ran.stdout + ran.stderr
    assert not merges(ran) and not continues(ran), log
    assert (board(tmp_path, 5).get("queue_out_by"), board(tmp_path, 5).get("queue_out_head")) == ("ann", HEAD), log


def test_c4_a_drop_is_answered_once(tmp_path):
    where, groups = node(JOINED, left()), [group()]
    assert len(continues(sweep(tmp_path, where, groups))) == 1
    again = sweep(tmp_path, where, groups)
    assert not continues(again) and not merges(again), again.stdout


def asked(tmp_path, minutes, **fix):
    """The board of #5 as a round asked for MINUTES ago left it."""
    at = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    st = board(tmp_path, 5)
    sets = {"queue_answered": dict(st["queue_answered"], at=at), "queue_fix": st["queue_fix"], **fix}
    words = " ".join(shlex.quote(f"{k}={json.dumps(v) if v else ''}") for k, v in sets.items())
    ran = steps.run({"run": f"ITEM=pr NUMBER=5 python3 .dx-central/scripts/receipts.py state set {words}"}, tmp_path,
                    env={"RECEIPTS_FIXTURE": str(tmp_path / "fx"), "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"})
    assert ran.code == 0, ran.stdout + ran.stderr


def test_1729_a_drop_no_round_took_is_asked_for_again_five_times_at_most(tmp_path):
    where, groups = node(JOINED, left()), [group()]
    assert len(continues(sweep(tmp_path, where, groups))) == 1
    asked(tmp_path, 50)
    assert not continues(sweep(tmp_path, where, groups)), "its round may still be about to start"
    for n in range(2, 6):
        asked(tmp_path, 70)
        again = sweep(tmp_path, where, groups)
        assert len(continues(again)) == 1, (n, again.stdout + again.stderr)
    asked(tmp_path, 70)
    assert not continues(sweep(tmp_path, where, groups)), "five times at most"


def test_1729_asking_again_that_fails_is_tried_by_the_next_pass(tmp_path):
    where, groups = node(JOINED, left()), [group()]
    assert len(continues(sweep(tmp_path, where, groups))) == 1
    asked(tmp_path, 70)
    failed = sweep(tmp_path, where, groups, no_label=True)
    assert "could not be answered" in failed.stdout + failed.stderr
    assert len(continues(sweep(tmp_path, where, groups))) == 1


def test_1729_a_drop_its_round_took_is_not_asked_for_again(tmp_path):
    where, groups = node(JOINED, left()), [group()]
    assert len(continues(sweep(tmp_path, where, groups))) == 1
    asked(tmp_path, 70, queue_fix=None)  # the round clears it as it starts
    assert not continues(sweep(tmp_path, where, groups))


def test_c4_a_head_that_moved_since_is_left_alone(tmp_path):
    ran = sweep(tmp_path, node(JOINED, left(), PUSHED), [group()])
    assert ran.code == 0 and not continues(ran) and not merges(ran), ran.stdout


@pytest.mark.parametrize("where", [node(JOINED, queued=True), node(JOINED, left(), JOINED), node(), node(JOINED, left(), state="BLOCKED")])
def test_c5_one_in_the_queue_or_never_dropped_is_as_today(tmp_path, where):
    ran = sweep(tmp_path, where, [group()])
    assert ran.code == 0 and not continues(ran) and not merges(ran), ran.stdout
    assert not board(tmp_path, 5).get("queue_answered")


RUNNING = "gh: The workflow run containing this job is already running (HTTP 403)"


def red(tmp_path, refused, jobs=1, where=None, labels=("accepted",), **answers):
    """One pass over #5, dropped, with JOBS cancelled jobs at its head, each
    of its own run; REFUSED: the re-runs GitHub refuses, by path."""
    return sweep(tmp_path, where or node(JOINED, left()), [group()], labels=labels, rerun_refused=refused,
                 checks=[dict(check(i), name=f"unit {i}") for i in range(1, jobs + 1)], runs=[wf_run(i) for i in range(1, jobs + 1)],
                 log="##[error]The operation was canceled.", **answers)


def test_1935_a_drop_is_answered_while_the_red_jobs_run_still_goes(tmp_path):
    ran = red(tmp_path, {"/rerun": RUNNING})
    log = ran.stdout + ran.stderr
    assert ran.code == 0 and len(reruns(ran)) == 1 and "already running" in log, log
    assert len(continues(ran)) == 1 and not merges(ran), log
    assert board(tmp_path, 5).get("queue_answered", {}).get("head") == HEAD, log
    again = red(tmp_path, {"/rerun": RUNNING})
    assert len(reruns(again)) == 1 and not continues(again), "once per drop: " + again.stdout


@pytest.mark.parametrize("refused, jobs", [
    ({}, 1),  # GitHub took the re-run
    ({"jobs/1/rerun": RUNNING}, 2),  # one is running, the other one started
    ({"jobs/1/rerun": RUNNING, "jobs/2/rerun": "gh: Bad Gateway (HTTP 502)"}, 2),  # one could not be asked for
])
def test_1935_a_re_run_that_started_or_failed_leaves_the_drop_for_the_next_pass(tmp_path, refused, jobs):
    ran = red(tmp_path, refused, jobs)
    log = ran.stdout + ran.stderr
    assert len(reruns(ran)) == jobs, log
    assert not continues(ran) and not merges(ran) and "dropped:" not in ran.stdout, log


def test_1935_a_running_red_job_with_no_drop_to_answer_is_as_before(tmp_path):
    for i, (where, labels) in enumerate([(node(), ("accepted",)), (node(JOINED, left()), ("accepted", "autopilot:continue"))]):
        ran = red(tmp_path / str(i), {"/rerun": RUNNING}, where=where, labels=labels)
        log = ran.stdout + ran.stderr
        assert ran.code == 0 and len(reruns(ran)) == 1 and not continues(ran) and not merges(ran), log


def own_red(tmp_path, refused, where=None, **answers):
    """One pass over #5, dropped, with a check of the repository's own red at
    its head, in a run still going, that passes on the default branch."""
    job = {"id": 1, "name": "unit", "status": "completed", "workflow_name": "CI"}
    return sweep(tmp_path, where or node(JOINED, left()), [group()], rerun_refused=refused,
                 **{"checks": [check(1, "failure")], "runs": [dict(wf_run(1), status="in_progress", conclusion=None)],
                    "main_runs": [dict(wf_run(2), event="push", conclusion="success")],
                    "jobs": {"901": [dict(job, conclusion="failure")], "902": [dict(job, id=2, conclusion="success")]},
                    "log": "##[error]Expected: 121, Received: 100", **answers})


def test_1934_c1_a_drop_is_answered_while_the_run_of_its_own_red_check_still_goes(tmp_path):
    ran = own_red(tmp_path, {"/rerun": RUNNING})
    log = ran.stdout + ran.stderr
    assert ran.code == 0 and len(reruns(ran)) == 1 and "already running" in log, log
    assert len(continues(ran)) == 1 and not merges(ran), log
    # The queue's round, not the own check's: it reads the queue's failure.
    assert board(tmp_path, 5).get("queue_fix", {}).get("head") == HEAD and not board(tmp_path, 5).get("own_fix_head"), log


def test_1934_c2_that_drop_already_answered_gets_no_second_round(tmp_path):
    assert len(continues(own_red(tmp_path, {"/rerun": RUNNING}))) == 1
    first = board(tmp_path, 5).get("queue_answered")
    again = own_red(tmp_path, {"/rerun": RUNNING})
    log = again.stdout + again.stderr
    assert again.code == 0 and len(reruns(again)) == 1 and not continues(again) and not merges(again), log
    assert first and first["head"] == HEAD and board(tmp_path, 5)["queue_answered"] == first, log


def test_1934_c3_one_never_dropped_starts_nothing_while_that_run_goes(tmp_path):
    ran = own_red(tmp_path, {"/rerun": RUNNING}, where=node())
    log = ran.stdout + ran.stderr
    assert ran.code == 0 and len(reruns(ran)) == 1 and "already running" in log, log
    assert not continues(ran) and not merges(ran) and not board(tmp_path, 5).get("queue_answered"), log


def test_1934_c4_an_ended_run_with_a_re_run_left_runs_again_first(tmp_path):
    ran = own_red(tmp_path, {}, runs=[dict(wf_run(1), conclusion="failure")])
    log = ran.stdout + ran.stderr
    assert ran.code == 0 and [c[-1] for c in reruns(ran)] == ["repos/o/r/actions/jobs/1/rerun"], log
    assert not continues(ran) and not merges(ran) and "dropped:" not in ran.stdout, log


def test_1934_an_own_red_check_with_no_step_leaves_the_drop_as_before(tmp_path):
    # A check at the head that cannot be read: no step, whatever the drop.
    ran = own_red(tmp_path, {}, checks=[dict(check(1, "failure"), name="")])
    log = ran.stdout + ran.stderr
    assert ran.code == 0 and "o/r#5: nothing: its checks could not be read" in ran.stdout, log
    assert not reruns(ran) and not continues(ran) and not merges(ran) and "dropped:" not in ran.stdout, log


def test_a_drop_of_an_unaccepted_issue_is_held(tmp_path):
    ran = sweep(tmp_path, node(JOINED, left("checks_timed_out")), [group("success")], labels=())
    assert not merges(ran) and not continues(ran), ran.stdout
    assert "held: its issue #7 is not accepted" in ran.stdout


def what(tmp_path, head):
    """The step `what` of the continue the sweep asked for, the board's drop
    at HEAD, the pull request at `HEAD`: its $GITHUB_OUTPUT."""
    fx = tmp_path / "fx"
    fx.mkdir(parents=True)
    fake, data = tmp_path / "fake_gh.py", tmp_path / "fake.json"
    fake.write_text(r'''
import json, os, subprocess, sys
data, args = json.load(open(os.environ["FAKE_DATA"])), sys.argv[1:]
got = {}
if args[:2] == ["issue", "view"]:
    got = {"closedByPullRequestsReferences": [{"number": 5}], "state": "OPEN", "body": "b", "labels": []}
elif args[:2] == ["pr", "view"]:
    got = data["pr"]
elif args[:1] == ["api"]:
    sys.exit(1)
if "--jq" in args:
    sys.exit(subprocess.run(["jq", "-r", args[args.index("--jq") + 1]], input=json.dumps(got), text=True).returncode)
print(json.dumps(got))
''', encoding="utf-8")
    data.write_text(json.dumps({"pr": PR}), encoding="utf-8")
    env = {"MODE": "continue", "ISSUE": "7", "PR": "", "FAKE_DATA": str(data), "RECEIPTS_FIXTURE": str(fx), "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"}
    stubs = {"gh": f'exec python3 -I "{fake}" "$@"', "sleep": ""}
    drop = json.dumps({"at": AT, "reason": "failed_checks\nqueue=x", "sender": "github-merge-queue", "head": head})
    steps.run({"run": f"ITEM=pr NUMBER=5 python3 .dx-central/scripts/receipts.py state set 'queue_fix={drop}'"}, tmp_path, stubs=stubs, env=env)
    ran = steps.run(steps.step("autopilot.yml", "what"), tmp_path, stubs=stubs, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran.output


def test_c1_the_continue_runs_the_queues_round_at_that_head_only(tmp_path):
    out = what(tmp_path / "same", HEAD)
    assert out.get("mode") == "fix" and out.get("queue") == "true", out
    assert (out["queue_reason"], out["queue_sender"], out["queue_head"]) == ("failed_checksqueuex", "github-merge-queue", HEAD)
    moved = what(tmp_path / "moved", "c" * 40)
    assert "queue" not in moved and moved.get("mode") == "continue", moved


# The engine's helpers the step `may` calls, stood in: queue-back keeps what
# it was told of the drop, and answers a failed check of its own.
HELPER = """import json, os, sys
def queue_back():
    pass
cmd = sys.argv[1]
if cmd == "lane": print("human-issue")
elif cmd == "queue-step": print(json.dumps({"action": "queue", "as": "fix"}))
elif cmd == "queue-failed": print("ci (u)")
elif cmd == "queue-back":
    open(os.environ["TOLD"], "w").write(json.dumps([os.environ[k] for k in ("QUEUE_REASON", "QUEUE_SENDER", "QUEUE_HEAD")]))
    print("{}"); sys.exit(1)
"""


@pytest.mark.parametrize("mode, event, swept, told", [
    ("continue", {"github.event.sender.login": "dilux-bot[bot]"}, {"queue": "true", "queue_reason": "failed_checks", "queue_sender": "q", "queue_head": HEAD},
     ["failed_checks", "q", HEAD]),
    ("fix", {"github.event.reason": "CI_FAILURE", "github.event.sender.login": "bob", "github.event.pull_request.head.sha": "d" * 40}, {}, ["CI_FAILURE", "bob", "d" * 40])])
def test_c1_the_round_is_told_the_drop_from_the_board_as_from_the_event(tmp_path, mode, event, swept, told):
    s = steps.step("autopilot.yml", "may", job="prep")
    ctx = {"github.event_name": "pull_request" if mode == "fix" else "issues", "github.event.action": "dequeued" if mode == "fix" else "labeled",
           **event, **{f"steps.what.outputs.{k}": v for k, v in swept.items()}}
    queue = s["env"]["QUEUE"].strip()[3:-2].strip()
    assert steps.evaluate(queue, steps._Absent(ctx)) is True
    task = steps.step("autopilot.yml", "The agent's task", job="prep")["env"]["QUEUE"].strip()[3:-2]
    assert steps.evaluate(task, steps._Absent(ctx)) is True
    exprs = {**ctx, queue: "true", "inputs.mode": mode, "steps.what.outputs.mode": "fix", "steps.what.outputs.issue": "7", "steps.what.outputs.pr": "5",
             "steps.what.outputs.round": "2"}
    files = {".dx-central/scripts/autopilot.py": HELPER, ".dx-central/scripts/autonomy.py": "print('{\"autopilot-rounds\": 5}')",
             ".dx-central/scripts/receipts.py": "import os, sys\nprint('match' if sys.argv[1] == 'verify-prd' else '')\n"
                                                "if sys.argv[1:3] == ['state', 'set']: open(os.environ['WROTE'], 'a').write(' '.join([os.environ.get('NUMBER', ''), *sys.argv[3:]]) + '\\n')"}
    ran = steps.run(s, tmp_path, central=False, files=files, exprs=exprs, env={"TOLD": str(tmp_path / "told"), "WROTE": str(tmp_path / "wrote")},
                    stubs={"gh": 'case "$*" in *"--json labels"*) echo false ;; esac'})
    log = ran.stdout + ran.stderr
    assert ran.code == 0 and ran.output.get("go") == "true", log
    assert json.loads((tmp_path / "told").read_text()) == told, log
    # The drop the sweep left on the board is this round's alone.
    wrote = (tmp_path / "wrote").read_text().splitlines() if (tmp_path / "wrote").exists() else []
    assert ("5 queue_fix=" in wrote) is bool(swept), wrote


@pytest.mark.parametrize("fails", ["queue_fix", "swept", None])
def test_c4_the_drop_is_answered_only_once_its_round_was_asked_for(monkeypatch, fails):
    sys.path.insert(0, str(steps.ROOT / "scripts"))
    import autopilot
    assert hasattr(autopilot, "queue_answer"), "the engine answers no drop but the event's"
    wrote = []

    def set_board(repo, number, item="issue", body=None, **keys):
        if any(k == fails and v is not None for k, v in keys.items()):
            raise RuntimeError("the board could not be written")
        wrote.extend(k for k, v in keys.items() if v is not None)

    def gh(*args, **_):
        if args[:1] == ("api",):
            return json.dumps({"workflow_runs": [group()]})
        wrote.extend(a for a in args if a == "--add-label")
        return ""

    drop = {"at": AT, "reason": "failed_checks", "sender": "github-merge-queue", "head": HEAD}
    monkeypatch.setattr(autopilot, "queue_dropped", lambda *_: (drop, "dropped"))
    monkeypatch.setattr(autopilot, "pr_json", lambda *_: PR)
    monkeypatch.setattr(autopilot, "board_state", lambda *_: ({}, True))
    monkeypatch.setattr(autopilot, "set_board", set_board)
    monkeypatch.setattr(autopilot, "gh", gh)
    if fails:
        with pytest.raises(RuntimeError):
            autopilot.queue_answer("o/r", 5, 7, "dilux-bot[bot]")
        assert "queue_answered" not in wrote
    else:
        assert autopilot.queue_answer("o/r", 5, 7, "dilux-bot[bot]")[0] is True
        assert wrote == ["queue_fix", "swept", "--add-label", "queue_answered"]
