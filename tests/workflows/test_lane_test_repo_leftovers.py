"""#1201: the release lane clears what another run left in the test
repository. `point_callers` (the `move` step) closes an open
`ci/callers-<ref>` pull request left by another run (another candidate, or
failed checks), deletes its branch and opens its own; `wait_merged` queues
the run's callers pull request once it is CLEAN and out of the merge
queue; `back` closes its run's callers pull request left open by a
cancelled run; one opened by a run still in progress on the same candidate
is waited for, as before."""
import base64
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CALLER = "jobs:\n  t:\n    uses: O/.github/.github/workflows/issue-triage.yml@v7\n"
MOVED = CALLER.replace("@v7\n", "@v7-next\n")


def scenarios():
    spec = importlib.util.spec_from_file_location("release_scenarios_1201", ROOT / "scripts/release-scenarios.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Opened(Exception):
    pass


def body(run, candidate):
    return f"The release lane's scenarios.\n\n<!-- dx-lane-callers: run={run} candidate={candidate} -->\n"


def fake_repo(rs, pull, calls, checks="[]", merged=None):
    """A fake gh for the test repository: callers at v7, `pull` ({number,
    body}) open on ci/callers-v7-next until it is closed (or `merged`
    says it merged)."""
    state = {"open": pull is not None, "merged": False}

    def run(*args, input=None):
        calls.append(args)
        if args[:2] == ("api", "repos/o/t/contents/.github/workflows"):
            return json.dumps([{"name": "issues.yml"}])
        if args[:2] == ("api", "repos/o/t/contents/.github/workflows/issues.yml"):
            text = MOVED if state["merged"] else CALLER
            return json.dumps({"content": base64.b64encode(text.encode()).decode()})
        if args[:2] == ("api", "repos/o/t") and "--jq" in args:
            return "main\n"
        if args[:2] == ("pr", "list"):
            if state["open"]:
                return json.dumps([{"number": pull["number"], "url": f"https://x/pull/{pull['number']}", "body": pull["body"]}])
            return "[]"
        if args[:2] == ("pr", "view"):
            if merged and merged(calls):
                state["merged"], state["open"] = True, False
                return json.dumps({"mergedAt": "2026-12-14T00:00:00Z", "state": "MERGED"})
            return json.dumps({"body": pull["body"], "state": "OPEN" if state["open"] else "CLOSED", "mergedAt": None,
                               "headRefOid": "p1", "mergeStateStatus": "BLOCKED", "statusCheckRollup": []})
        if args[:2] == ("pr", "checks"):
            return checks
        if args[:2] == ("pr", "close"):
            state["open"] = False
            return ""
        if args[:2] == ("api", "repos/o/t/git/ref/heads/main"):
            return "h1\n"
        if args[:2] == ("api", "repos/o/t/git/refs"):
            if state["open"]:
                raise rs.GhError("gh api", 1, "", "Reference already exists (HTTP 422)")
            return "{}"
        if args[:2] == ("api", "repos/o/t/git/ref/heads/ci/callers-v7-next"):
            return "p1\n"
        if args[:2] == ("api", "graphql"):
            return "{}"
        if args[:2] == ("pr", "create"):
            raise Opened(input)
        return "[]"
    return run


def move(rs, run):
    """What `point_callers` did: the body of the pull request it opened,
    or None and why it stopped."""
    try:
        rs.point_callers("o/t", "v7-next", run=run, central="O/.github", sleep=lambda s: None, minutes=1)
    except Opened as e:
        return str(e), None
    except RuntimeError as e:
        return None, str(e)
    return None, "it opened nothing"


def test_c1_leftover_callers_pr_is_closed_and_replaced(monkeypatch):
    monkeypatch.setenv("DX_LANE_RUN", "200")
    monkeypatch.setenv("DX_CANDIDATE", "new")
    for why, pull, checks in (
            ("another candidate", {"number": 7, "body": body("100", "old")}, "[]"),
            ("no candidate named", {"number": 7, "body": "an older lane's"}, "[]"),
            ("failed checks", {"number": 7, "body": body("100", "new")}, json.dumps([{"name": "ci", "bucket": "fail"}]))):
        rs = scenarios()
        calls = []
        opened, err = move(rs, fake_repo(rs, pull, calls, checks))
        closes = [c for c in calls if c[:2] == ("pr", "close")]
        assert closes and closes[0][2] == "7" and "--delete-branch" in closes[0], f"{why}: the leftover was not closed: {err}"
        assert opened is not None, f"{why}: no pull request of its own: {err}"
        assert "<!-- dx-lane-callers: run=200 candidate=new -->" in opened, f"{why}: its own is not marked: {opened}"
        creates = [i for i, c in enumerate(calls) if c[:2] == ("pr", "create")]
        assert calls.index(closes[0]) < creates[0], why


def caller(rs, ref="v7"):
    """A caller of the engine (the organisation's central repository) at `ref`."""
    return f"jobs:\n  t:\n    uses: {rs.central_of()}/.github/workflows/issue-triage.yml@{ref}\n"


def queue_repo(rs, calls, merge_state="CLEAN", in_queue=False, files=None):
    """A fake gh for `wait_merged`: pull request 7 open at head p1, its
    merge state `merge_state`, in the merge queue or not, changing
    `files` ({path: (before, after)}); merged once it is queued."""
    files = {".github/workflows/issues.yml": (caller(rs), caller(rs, "v7-next"))} if files is None else files
    state = {"queued": in_queue}

    def run(*args, input=None):
        calls.append(args)
        if args[:2] == ("pr", "view"):
            if state["queued"] and any(c[:2] == ("pr", "merge") for c in calls):
                return json.dumps({"mergedAt": "2026-12-14T00:00:00Z", "state": "MERGED"})
            return json.dumps({"mergedAt": None, "state": "OPEN", "headRefOid": "p1", "mergeStateStatus": merge_state})
        if args[:2] == ("api", "graphql") and input is None:
            return json.dumps({"data": {"repository": {"pullRequest": {"state": "OPEN", "isInMergeQueue": state["queued"]}}}})
        if args[:2] == ("pr", "merge"):
            state["queued"] = True
            return ""
        if args[:2] == ("api", "repos/o/t/pulls/7"):
            return json.dumps({"base": {"sha": "b1"}, "head": {"sha": "p1"}})
        if args[:3] == ("api", "--paginate", "--slurp") and args[3] == "repos/o/t/pulls/7/files":
            return json.dumps([[{"filename": f, "status": "modified"} for f in files]])
        got = re.fullmatch(r"repos/o/t/contents/(.+)\?ref=(\w+)", args[1]) if args[0] == "api" else None
        if got:
            path, sha = got.groups()
            text = files[path][0 if sha == "b1" else 1]
            return json.dumps({"content": base64.b64encode(text.encode()).decode()})
        return "{}"
    return run


def wait(rs, run):
    try:
        rs.wait_merged("o/t", "7", "https://x/pull/7", run, lambda s: None, 1)
    except RuntimeError as e:
        return str(e)
    return None


def test_c2_clean_callers_pr_out_of_queue_is_queued():
    rs = scenarios()
    calls = []
    err = wait(rs, queue_repo(rs, calls))
    merges = [c for c in calls if c[:2] == ("pr", "merge")]
    assert merges, f"a CLEAN callers pull request out of the queue was never queued: {err}"
    assert "--match-head-commit" in merges[0] and merges[0][merges[0].index("--match-head-commit") + 1] == "p1", merges
    assert len(merges) == 1 and err is None, (merges, err)
    for why, kw in (("already in the merge queue", {"in_queue": True}),
                    ("not CLEAN", {"merge_state": "BLOCKED"}),
                    ("changing more than the ref", {"files": {".github/workflows/issues.yml": (caller(rs), caller(rs, "v7-next") + "# more\n")}})):
        calls = []
        wait(rs, queue_repo(rs, calls, **kw))
        assert not [c for c in calls if c[:2] == ("pr", "merge")], f"{why}: queued all the same"


def test_c2_the_opener_waits_for_a_pull_request_another_job_queued():
    """The job that opened it finds it queued already by another job's
    `wait_merged`: its `gh pr merge` fails, and it waits for the queue
    instead of closing it."""
    rs = scenarios()
    calls = []

    def run(*args, input=None):
        calls.append(args)
        if args[:2] == ("pr", "view"):
            merged = sum(1 for c in calls if c[:2] == ("pr", "view")) > 1
            return json.dumps({"mergedAt": "2026-12-14T00:00:00Z" if merged else None, "state": "OPEN", "headRefOid": "p1",
                               "statusCheckRollup": [{"name": "ci", "status": "COMPLETED"}]})
        if args[:2] == ("pr", "checks"):
            return json.dumps([{"name": "ci", "bucket": "pass"}])
        if args[:2] == ("pr", "merge"):
            raise rs.GhError("gh pr merge", 1, "", "pull request is already queued to merge")
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequest": {"state": "OPEN", "isInMergeQueue": True}}}})
        return "{}"

    err = None
    try:
        rs.merge_when_checked("o/t", "7", "https://x/pull/7", "p1", run, lambda s: None, 1)
    except RuntimeError as e:
        err = str(e)
    assert err is None, err


def test_c3_cancelled_run_back_closes_its_callers_pr(monkeypatch, tmp_path):
    rs = scenarios()
    monkeypatch.setenv("DX_LANE_RUN", "300")
    monkeypatch.delenv("DX_CALLERS_TOKEN", raising=False)
    (tmp_path / "move").mkdir()
    out = tmp_path / "results.md"
    for theirs, closes in (("300", True), ("100", False)):
        calls = []

        def run(*args, input=None, token=None):
            calls.append(args)
            if args[:2] == ("pr", "list") and "ci/callers-v7-next" in args:
                return json.dumps([{"number": 9, "url": "https://x/pull/9", "body": body(theirs, "c")}])
            return "[]"
        monkeypatch.setattr(rs, "gh", run)
        # A cancelled move recorded nothing: `back` says it could not tell.
        rs.main(["back", "--repo", "o/t", "--ref", "v7-next", "--moved-dir", str(tmp_path / "move"), "--out", str(out)])
        closed = [c for c in calls if c[:2] == ("pr", "close")]
        if closes:
            assert closed and closed[0][2] == "9" and "--delete-branch" in closed[0], f"its own callers pull request was left open: {calls}"
        else:
            assert not closed, f"another run's callers pull request was closed by this run's back: {closed}"


def test_c4_in_progress_callers_pr_of_same_candidate_is_waited(monkeypatch):
    monkeypatch.setenv("DX_LANE_RUN", "200")
    monkeypatch.setenv("DX_CANDIDATE", "new")
    rs = scenarios()
    calls = []
    pull = {"number": 7, "body": body("100", "new")}
    # Another run on the same candidate, its checks pending: it merges
    # after a poll.
    run = fake_repo(rs, pull, calls, json.dumps([{"name": "ci", "bucket": "pending"}]),
                    merged=lambda calls: sum(1 for c in calls if c[:2] == ("pr", "view")) > 1)
    opened, err = move(rs, run)
    assert not [c for c in calls if c[:2] == ("pr", "close")], "a callers pull request of a run still in progress was closed"
    assert opened is None and err == "it opened nothing", f"it did not wait for it: {opened or err}"
    lists = [c for c in calls if c[:2] == ("pr", "list")]
    assert lists and "body" in lists[0][lists[0].index("--json") + 1].split(","), "it waited without reading whose pull request it is"
    assert any(c[:2] == ("pr", "checks") for c in calls), "it waited without reading its checks"
