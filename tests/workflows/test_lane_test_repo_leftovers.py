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
