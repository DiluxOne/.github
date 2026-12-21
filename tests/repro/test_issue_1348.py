"""#1348: a pull request the merge queue drops stayed out until a person put
it back. `next_step` answered `none` for a drop with no failed check of its
own, and nothing queued again one a person had queued. The drop's reason,
who made it and the head it dropped are read from GitHub's `dequeued`
event (`queue_out`): one dropped for another pull request's failure, or a
queue cleared, at an unchanged head, goes back (`requeue`, `autopilot.py
queue-back`, through merge-method.py as auto-merge.yml does), one a person
took out stays out, and no round pushes into the queue (`leave_queue`).
`gh` is stood in by a script on PATH, which logs every call; the board by
a dict."""
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"
HEAD = "a" * 40

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(a) + "\n")
s = " ".join(a)
if a[:2] == ["pr", "merge"]:
    sys.exit(int(os.environ.get("FAKE_MERGE_RC", "0")))
if "--jq" in a and "select(.user.type" in s:
    # #1377: the pull request's board, which merge-method.py reads first: none.
    sys.exit(0)
if a[:2] == ["pr", "view"] and "closingIssuesReferences" in s:
    print("")
elif a[:2] == ["pr", "view"]:
    print(os.environ["FAKE_VIEW"])
elif "rules/branches" in s:
    print(json.dumps({"type": "merge_queue"}))
elif "actions/runs?event=merge_group" in s:
    print(os.environ.get("FAKE_RUNS", '{"workflow_runs": []}'))
elif a[:2] == ["api", "repos/o/r/pulls/9"]:
    print(json.dumps({"body": "## What changes\n\nIt.", "user": {"login": "dilux-bot[bot]"}}))
elif a[:1] == ["api"] and a[1].endswith("/pulls/9/commits"):
    print("fix: it")
else:
    print("[]")
'''


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("autopilot_1348", "autopilot.py")


def need(mod, *names):
    """The change's functions are there: at the base, an assertion that
    says which is missing, never an AttributeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def state(**pr):
    base = {"number": 9, "author_is_bot": True, "draft": False, "labels": ["autopilot"], "merge": "clean", "head": HEAD,
            "body": "", "dequeued": True}
    return {"issue": {"state": "OPEN", "labels": ["accepted"]}, "prs": [], "lane": "human-issue", "may_start": [True, ""],
            "seal": "match", "spec": True, "pr": {**base, **pr}, "runs": 1, "cap": 5, "round": 1, "rounds": 3}


def group_run(conclusion, sha="b" * 40):
    return {"id": 101, "name": "pipeline", "head_branch": f"gh-readonly-queue/main/pr-9-{sha}", "created_at": "2026-12-16T10:00:00Z",
            "conclusion": conclusion, "html_url": "https://github.com/o/r/actions/runs/101"}


@pytest.fixture()
def github(tmp_path, monkeypatch):
    """`gh` on PATH, its calls logged; the pull request's board a dict."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "gh.log"
    log.write_text("", encoding="utf-8")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GH_LOG", str(log))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    monkeypatch.setenv("FAKE_VIEW", json.dumps({"state": "OPEN", "isDraft": False, "headRefOid": HEAD, "mergeStateStatus": "CLEAN",
                                                "baseRefName": "main", "labels": [{"name": "autopilot"}]}))
    board = {}

    class G:
        pass

    g = G()
    g.board = board
    g.calls = lambda: [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
    g.merges = lambda: [c for c in g.calls() if c[:2] == ["pr", "merge"]]
    return g


def wire(ap, github, monkeypatch):
    monkeypatch.setattr(ap, "board_state", lambda repo, number, item="issue": (dict(github.board), True))

    def set_board(repo, number, item="issue", body=None, **keys):
        for k, v in keys.items():
            if v is None:
                github.board.pop(k, None)
            else:
                github.board[k] = v
    monkeypatch.setattr(ap, "set_board", set_board)


def queue_back(ap, monkeypatch, capsys, reason, sender, head=HEAD):
    monkeypatch.setenv("QUEUE_REASON", reason)
    monkeypatch.setenv("QUEUE_SENDER", sender)
    monkeypatch.setenv("QUEUE_HEAD", head)
    rc = ap.main(["queue-back"])
    out = capsys.readouterr().out.strip().splitlines()
    return rc, json.loads(out[-1]) if out else {}


# C1: dropped with no failed check of its own, at an unchanged head.
@pytest.mark.parametrize("reason", ["QUEUE_CLEARED", "CI_FAILURE"])
def test_c1_a_drop_with_no_failed_check_of_its_own_goes_back(ap, github, monkeypatch, capsys, reason):
    need(ap, "queue_out")
    out = ap.queue_out(reason, "github-merge-queue[bot]", BOT, HEAD, HEAD, {}, failed=False)
    assert out == "back"
    step = ap.next_step(state(queue_out=out))
    assert step["action"] == "requeue"
    assert step["action"] in ap.BOT_ACTIONS
    wire(ap, github, monkeypatch)
    monkeypatch.setenv("FAKE_RUNS", json.dumps({"workflow_runs": [group_run("success")]}))
    rc, said = queue_back(ap, monkeypatch, capsys, reason, "github-merge-queue[bot]")
    assert rc == 0, said
    assert said["action"] == "requeue"
    merges = github.merges()
    assert len(merges) == 1, github.calls()
    m = merges[0]
    assert "--auto" in m and m[m.index("--match-head-commit") + 1] == HEAD
    assert "--body" in m and m[m.index("--body") + 1].startswith("## What changes")
    assert github.board.get("queue_back", {}).get("head") == HEAD


def test_c1_a_moved_head_is_not_put_back(ap, github, monkeypatch, capsys):
    need(ap, "queue_out")
    assert ap.queue_out("QUEUE_CLEARED", "x", BOT, HEAD, "c" * 40, {}) == "moved"
    assert ap.next_step(state(queue_out="moved"))["action"] == "none"
    wire(ap, github, monkeypatch)
    rc, said = queue_back(ap, monkeypatch, capsys, "QUEUE_CLEARED", "github-merge-queue[bot]", head="c" * 40)
    assert rc == 0 and said["action"] == "none"
    assert github.merges() == []


@pytest.mark.parametrize("view", [{"isDraft": True}, {"labels": [{"name": "autopilot"}, {"name": "needs-human"}]}, {"state": "CLOSED"}])
def test_c1_queue_back_refuses_a_draft_needs_human_or_closed(ap, github, monkeypatch, capsys, view):
    need(ap, "queue_out")
    wire(ap, github, monkeypatch)
    base = json.loads(os.environ["FAKE_VIEW"])
    monkeypatch.setenv("FAKE_VIEW", json.dumps({**base, **view}))
    rc, said = queue_back(ap, monkeypatch, capsys, "QUEUE_CLEARED", "github-merge-queue[bot]")
    assert rc == 0 and said["action"] != "requeue"
    assert github.merges() == []


def test_c1_a_failed_enqueue_writes_merge_failed(ap, github, monkeypatch, capsys):
    need(ap, "queue_out")
    wire(ap, github, monkeypatch)
    monkeypatch.setenv("FAKE_MERGE_RC", "1")
    rc, said = queue_back(ap, monkeypatch, capsys, "QUEUE_CLEARED", "github-merge-queue[bot]")
    assert rc == 0 and said["action"] == "requeue"
    assert "could not" in said["why"]
    assert len(github.merges()) == 1


# C2: dropped on a failed check of its own: the queue's fix round; its green
# head goes back through auto-merge's decision, never the old head.
def test_c2_a_drop_on_its_own_failed_check_is_the_fix_round_then_its_green_head_is_queued(ap, github, monkeypatch, capsys):
    need(ap, "queue_out")
    assert ap.queue_out("CI_FAILURE", "github-merge-queue[bot]", BOT, HEAD, HEAD, {}, failed=True) == "failed"
    step = ap.next_step(state(queue_out="failed", queue_failed=True))
    assert (step["action"], step.get("as")) == ("queue", "fix")
    wire(ap, github, monkeypatch)
    monkeypatch.setenv("FAKE_RUNS", json.dumps({"workflow_runs": [group_run("failure")]}))
    rc, said = queue_back(ap, monkeypatch, capsys, "CI_FAILURE", "github-merge-queue[bot]")
    assert rc == 1 and said["action"] == "queue"
    assert github.merges() == []
    # The round pushed a new head; a late drop event of the old one puts
    # nothing back.
    green = "d" * 40
    base = json.loads(os.environ["FAKE_VIEW"])
    monkeypatch.setenv("FAKE_VIEW", json.dumps({**base, "headRefOid": green}))
    rc, said = queue_back(ap, monkeypatch, capsys, "CI_FAILURE", "github-merge-queue[bot]", head=HEAD)
    assert rc == 0 and said["out"] == "moved" and said["action"] == "none"
    assert github.merges() == []
    # auto-merge.yml's decision at the green head is to merge: its path,
    # merge-method.py merge, queues that head.
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "merge-method.py"), "merge"],
                       env={**os.environ, "PR": "9", "HEAD": green, "BODY": "b", "BASE_REF": "main"}, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    merges = github.merges()
    assert len(merges) == 1 and merges[0][merges[0].index("--match-head-commit") + 1] == green


# C3: a person took it out of the queue: it stays out, and the board says so.
def test_c3_a_person_who_took_it_out_is_obeyed(ap, github, monkeypatch, capsys):
    need(ap, "queue_out")
    assert ap.queue_out("MANUAL", "ann", BOT, HEAD, HEAD, {}) == "person"
    step = ap.next_step(state(queue_out="person", queue_out_by="ann"))
    assert (step["action"], step["for"], step["who"]) == ("wait", "queue", "ann")
    assert "@ann took it out of the merge queue: it stays out until a person queues it again" in step["why"]
    assert "queue" in ap.PERSON_DECISIONS
    wire(ap, github, monkeypatch)
    rc, said = queue_back(ap, monkeypatch, capsys, "MANUAL", "ann")
    assert rc == 0 and said["action"] == "wait" and said["who"] == "ann"
    assert github.merges() == []
    assert (github.board.get("queue_out_by"), github.board.get("queue_out_head")) == ("ann", HEAD)
    # The hourly sweep reads the same from the board, and never puts it back.
    swept = ap.next_step(state(dequeued=False, queue_out_by="ann", queue_out_head=HEAD))
    assert (swept["action"], swept["for"], swept["who"]) == ("wait", "queue", "ann")
    pr = {"number": 9, "isDraft": False, "mergeStateStatus": "CLEAN", "labels": [{"name": "autopilot"}], "author": {"login": BOT},
          "headRefOid": HEAD}
    what, why = ap.sweep_step(pr, ["accepted"], pr_board={"queue_out_by": "ann", "queue_out_head": HEAD})
    assert what == "" and "stays out" in why
    # At a new head, or once the queue drops it again for another reason,
    # the removal no longer holds.
    assert ap.next_step(state(dequeued=False, queue_out_by="ann", queue_out_head="e" * 40))["action"] != "wait"
    rc, said = queue_back(ap, monkeypatch, capsys, "QUEUE_CLEARED", "github-merge-queue[bot]")
    assert said["action"] == "requeue" and "queue_out_by" not in github.board


def test_c3_the_waiting_view_says_it_stays_out(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    w = load("waiting_1348", "waiting.py")
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: ({"queue_out_by": "ann", "queue_out_head": HEAD}, True))
    pr = {"number": 9, "isDraft": False, "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]},
          "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": "SUCCESS"}}}]}}
    what, who = w.blocker(pr, rounds=3)
    assert "ann took it out of the merge queue" in what and "stays out" in what
    pr["commits"]["nodes"][0]["commit"]["oid"] = "e" * 40
    assert "took it out" not in w.blocker(pr, rounds=3)[0]


class QueuedGitHub:
    """GitHub's API for a pull request in the merge queue: a push to its
    branch is refused while it is queued, as GitHub refuses it."""

    def __init__(self, queued=True, fail=None):
        self.queued, self.fail, self.calls = queued, fail, []

    def __call__(self, *args, **_):
        self.calls.append(args)
        s = " ".join(str(a) for a in args)
        if self.fail and self.fail in s:
            raise RuntimeError(f"gh: {self.fail} failed (HTTP 502)")
        if "dequeuePullRequest" in s:
            self.queued = False
            return json.dumps({"data": {"dequeuePullRequest": {"mergeQueueEntry": {"id": "MQE"}}}})
        if "isInMergeQueue" in s:
            return json.dumps({"data": {"repository": {"pullRequest": {"id": "PR_9", "headRefOid": HEAD, "isInMergeQueue": self.queued}}}})
        if "/pulls/9" in s:
            return json.dumps({"sha": HEAD, "ref": "fix/9-x"})
        if "/git/commits/" in s:
            return "t1\n"
        if "POST" in args and "/git/commits" in s:
            return "c2\n"
        if "PATCH" in args and "/git/refs/heads/" in s:
            if self.queued:
                raise RuntimeError("gh: Changes must be made through the merge queue (HTTP 422)")
            return "{}"
        return "{}"

    def index(self, text):
        return next(i for i, c in enumerate(self.calls) if text in " ".join(str(a) for a in c))


# C4: a round with something to push on a pull request in the queue takes it
# out first; the push is accepted, and the drop that follows is its own.
def test_c4_a_push_takes_it_out_of_the_queue_first(ap, github, monkeypatch, capsys):
    need(ap, "queue_out", "leave_queue")
    wire(ap, github, monkeypatch)
    gh = QueuedGitHub()
    sha = ap.review_push(REPO, 9, call=gh)
    assert sha == "c2"
    assert gh.index("dequeuePullRequest") < gh.index("/git/refs/heads/")
    assert github.board.get("queue_out_self") == HEAD
    # Not in the queue: nothing is dequeued, and the push goes as before.
    calm = QueuedGitHub(queued=False)
    assert ap.review_push(REPO, 9, call=calm) == "c2"
    assert not any("dequeuePullRequest" in " ".join(map(str, c)) for c in calm.calls)
    # The `dequeued` event that follows is the bot's own: no person's wait,
    # no round, nothing put back, no `needs-human`.
    for sender in (BOT, "ann"):
        out = ap.queue_out("MANUAL", sender, BOT, HEAD, HEAD, github.board)
        assert out == "self"
        step = ap.next_step(state(queue_out=out, queue_out_by=sender))
        assert step["action"] == "none"
    rc, said = queue_back(ap, monkeypatch, capsys, "MANUAL", BOT)
    assert rc == 0 and said["action"] == "none" and github.merges() == []


@pytest.mark.parametrize("fail", ["isInMergeQueue", "dequeuePullRequest"])
def test_c4_a_queue_that_cannot_be_left_stops_the_push_with_its_reason(ap, github, monkeypatch, fail):
    need(ap, "queue_out", "leave_queue", "queue_held")
    wire(ap, github, monkeypatch)
    gh = QueuedGitHub(fail=fail)
    with pytest.raises(RuntimeError) as err:
        ap.review_push(REPO, 9, call=gh)
    assert str(err.value).startswith("Not pushed:") and ap.queue_held(str(err.value))
    assert not any("/git/refs/heads/" in " ".join(map(str, c)) for c in gh.calls)
    assert "merge queue" in github.board.get("queue_hold", "")
    # The api-commit.py push of a round stops the same way, before it runs.
    ran = []
    monkeypatch.setenv("BRANCH", "fix/9-x")
    monkeypatch.setattr(ap, "leave_queue", lambda repo, pr, call=None, board=None: (_ for _ in ()).throw(RuntimeError(str(err.value))))
    monkeypatch.setattr(ap, "api_push", lambda branch: ran.append(branch) or 0)
    assert ap.push_branch(REPO, 9, "") != 0 and ran == []
    # Its end is no needs-human: the pull request is still in the queue.
    assert ap.queue_held(f"{str(err.value)}") and not ap.queue_held("Not pushed: abc: POST repos/o/r/git/trees: (HTTP 403)")


# C4, review of #1352: a dequeue that fails leaves it in the queue at the same
# head, so its next real drop there is no longer read as the autopilot's own.
def test_c4_a_failed_dequeue_leaves_no_self_marker(ap, github, monkeypatch):
    need(ap, "queue_out", "leave_queue", "queue_unleave")
    wire(ap, github, monkeypatch)
    with pytest.raises(RuntimeError):
        ap.review_push(REPO, 9, call=QueuedGitHub(fail="dequeuePullRequest"))
    assert "queue_out_self" not in github.board
    out = ap.queue_out("CI_FAILURE", "github-merge-queue[bot]", BOT, HEAD, HEAD, github.board, failed=True)
    assert out == "failed"
    assert ap.next_step(state(queue_out=out, queue_failed=True))["action"] != "none"


# C4, review of #1352: the dequeue went through but the push failed: the head
# did not move, so the marker goes, on every push path.
def test_c4_a_failed_push_after_the_dequeue_clears_the_self_marker(ap, github, monkeypatch, tmp_path):
    need(ap, "leave_queue", "queue_unleave")
    wire(ap, github, monkeypatch)
    # review_push: the ref's update is refused.
    with pytest.raises(RuntimeError):
        ap.review_push(REPO, 9, call=QueuedGitHub(fail="/git/refs/heads/"))
    assert "queue_out_self" not in github.board
    assert ap.queue_out("MANUAL", BOT, BOT, HEAD, HEAD, github.board) == "back"
    # push_branch: api-commit.py fails.
    monkeypatch.setenv("BRANCH", "fix/9-x")
    monkeypatch.setattr(ap, "leave_queue", lambda repo, pr, call=None, board=None: github.board.update(queue_out_self=HEAD) or HEAD)
    monkeypatch.setattr(ap, "api_push", lambda branch: 1)
    assert ap.push_branch(REPO, 9, "") == 1
    assert "queue_out_self" not in github.board
    # A push that goes keeps it: the drop that follows is the autopilot's own.
    monkeypatch.setattr(ap, "api_push", lambda branch: 0)
    assert ap.push_branch(REPO, 9, "") == 0 and github.board.get("queue_out_self") == HEAD
    github.board.pop("queue_out_self")
    # workflows-push: the branch moved, the push is refused.
    work = tmp_path / "w"
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    for i in range(2):
        subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", f"c{i}"], check=True)
    parent = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD^"], capture_output=True, text=True, check=True).stdout.strip()
    monkeypatch.setenv("WORKDIR", str(work))
    monkeypatch.setenv("HEAD", parent)
    monkeypatch.setattr(ap, "workflows_api_push", lambda branch, workdir: (_ for _ in ()).throw(RuntimeError("the push was refused")))
    assert ap.main(["workflows-push"]) == 0
    assert "queue_out_self" not in github.board


# C4, review of #1352: workflows-push says a queue's refusal as it is, never as
# a moved branch.
def test_c4_workflows_push_names_the_queue_not_a_moved_branch(ap, github, monkeypatch, tmp_path, capsys):
    need(ap, "leave_queue", "queue_held")
    wire(ap, github, monkeypatch)
    work = tmp_path / "w"
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    for i in range(2):
        subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", f"c{i}"], check=True)
    parent = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD^"], capture_output=True, text=True, check=True).stdout.strip()
    monkeypatch.setenv("WORKDIR", str(work))
    monkeypatch.setenv("HEAD", parent)
    monkeypatch.setenv("BRANCH", "fix/9-x")
    pushed = []
    monkeypatch.setattr(ap, "leave_queue", lambda repo, pr, call=None, board=None: (_ for _ in ()).throw(RuntimeError(f"Not pushed: {ap.QUEUE_HOLD}: x")))
    monkeypatch.setattr(ap, "workflows_api_push", lambda branch, workdir: pushed.append(branch) or "c")
    assert ap.main(["workflows-push"]) == 0 and pushed == []
    out = capsys.readouterr().out
    assert ap.queue_held(out) and "moved" not in out


# C5: a person queued it; the queue dropped it for another pull request's
# failure: their decision to merge that head stands, and it goes back.
@pytest.mark.parametrize("sender", ["github-merge-queue[bot]", "ann"])
def test_c5_one_a_person_queued_goes_back_after_anothers_failure(ap, github, monkeypatch, capsys, sender):
    need(ap, "queue_out")
    wire(ap, github, monkeypatch)
    # ann had taken it out once, then queued it again by hand at this head.
    github.board.update(queue_out_by="ann", queue_out_head=HEAD)
    monkeypatch.setenv("FAKE_RUNS", json.dumps({"workflow_runs": [group_run("success")]}))
    assert ap.queue_out("CI_FAILURE", sender, BOT, HEAD, HEAD, github.board) == "back"
    rc, said = queue_back(ap, monkeypatch, capsys, "CI_FAILURE", sender)
    assert rc == 0 and said["action"] == "requeue", said
    merges = github.merges()
    assert len(merges) == 1 and merges[0][merges[0].index("--match-head-commit") + 1] == HEAD
    assert "queue_out_by" not in github.board


# C6: the cap of requeues spent on the same check: #1179's bug, as today.
def test_c6_four_drops_on_one_check_open_the_bug_with_no_requeue(ap, github, monkeypatch, capsys):
    need(ap, "queue_out")
    drops = [{"group": f"gh-readonly-queue/main/pr-9-{i:03x}", "at": f"2026-12-1{i}T10:00:00Z", "checks": ["E2E"],
              "runs": [f"https://github.com/o/r/actions/runs/{100 + i}"]} for i in range(4)]
    out = ap.queue_out("CI_FAILURE", "github-merge-queue[bot]", BOT, HEAD, HEAD, {}, failed=True)
    assert out == "failed"
    step = ap.next_step(state(queue_out=out, queue_failed=True, queue_drops=drops))
    assert (step["action"], step["check"]) == ("queue-bug", "E2E")
    wire(ap, github, monkeypatch)
    github.board["queue_drops"] = drops
    monkeypatch.setenv("FAKE_RUNS", json.dumps({"workflow_runs": [group_run("failure")]}))
    rc, said = queue_back(ap, monkeypatch, capsys, "CI_FAILURE", "github-merge-queue[bot]")
    # Exit 1: the QUEUE path's queue-step and queue-bug have it, as today;
    # nothing is put back, and no round starts from queue-back.
    assert rc == 1 and said["action"] == "queue-bug"
    assert github.merges() == []


def test_c6_the_queue_path_files_the_bug_before_anything_is_put_back():
    text = (ROOT / ".github" / "workflows" / "autopilot.yml").read_text(encoding="utf-8")
    calls = [f"python3 .dx-central/scripts/autopilot.py {c}" for c in ("queue-step", "queue-bug", "queue-back", "queue-failed")]
    assert all(c in text for c in calls), [c for c in calls if c not in text]
    step_at, bug_at, back_at, failed_at = (text.index(c) for c in calls)
    assert step_at < bug_at < back_at < failed_at
    # The event's untrusted text reaches the script through env alone.
    for key, expr in (("QUEUE_REASON", "github.event.reason"), ("QUEUE_SENDER", "github.event.sender.login"),
                      ("QUEUE_HEAD", "github.event.pull_request.head.sha")):
        uses = [l.strip() for l in text.splitlines() if expr + " }}" in l]
        assert f"{key}: ${{{{ {expr} }}}}" in uses
        assert all(re.fullmatch(r"[A-Z_]+: \$\{\{ [^}]+ \}\}", u) for u in uses), uses


def test_a_drop_on_a_conflict_is_the_round_that_merges_main(ap, github, monkeypatch, capsys):
    need(ap, "queue_out")
    assert ap.queue_out("MERGE_CONFLICT", "github-merge-queue[bot]", BOT, HEAD, HEAD, {}) == "conflict"
    step = ap.next_step(state(queue_out="conflict"))
    assert (step["action"], step.get("how"), step.get("as")) == ("merge-main", "conflicted", "fix")
    wire(ap, github, monkeypatch)
    rc, said = queue_back(ap, monkeypatch, capsys, "MERGE_CONFLICT", "github-merge-queue[bot]")
    assert rc == 3 and said["action"] == "merge-main" and github.merges() == []


def test_a_person_with_no_login_is_still_obeyed(ap):
    need(ap, "queue_out")
    assert ap.queue_out("MANUAL", "", BOT, HEAD, HEAD, {}) == "person"
    step = ap.next_step(state(queue_out="person", queue_out_by=""))
    assert (step["action"], step["for"]) == ("wait", "queue") and step["why"].startswith("A person took it out")
