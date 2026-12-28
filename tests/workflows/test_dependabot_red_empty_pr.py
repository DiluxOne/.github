"""#1654: the `dependabot-red` lane closes Dependabot's pull request as
superseded only once the autopilot's own pull request of its issue changes
files. The draft the workflow opens from the Spec, before any code, carries
nothing: Dependabot's update stays open, and so does it when the files could
not be read."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "DiluxOne/diluxone-offload-wordpress"
MINE_URL = f"https://github.com/{PRODUCT}/pull/31"
ISSUE_URL = f"https://github.com/{PRODUCT}/issues/30"


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def dependabot_pr():
    return {"number": 12, "title": "Bump lodash", "author": {"login": "dependabot[bot]"}, "state": "OPEN",
            "headRefName": "dependabot/npm_and_yarn/lodash-4.17.21", "url": f"https://github.com/{PRODUCT}/pull/12"}


FIX = [{"step": "fix", "check": "unit", "why": "`unit` failed twice at this head"}]


def issue_with(mine, **kw):
    issue = {"number": 30, "state": "OPEN", "labels": ["lane:dependabot-red"], "prs": [mine], "url": ISSUE_URL}
    issue.update(kw)
    return issue


def mine_pr(**kw):
    pr = {"number": 31, "url": MINE_URL, "state": "OPEN"}
    pr.update(kw)
    return pr


def test_c1_an_empty_pull_request_leaves_dependabots_open():
    ap = load("autopilot_1654_c1")
    what, why = ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, issue_with(mine_pr(changedFiles=0)))
    assert what == "" and MINE_URL in why and "changes no files" in why
    # Its issue closed as completed with an empty pull request: still open.
    closed = issue_with(mine_pr(changedFiles=0, state="MERGED"), state="CLOSED", stateReason="COMPLETED")
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, closed)[0] == ""


def sweep(ap, monkeypatch, mine):
    """Run the lane's sweep offline on one lane issue whose autopilot pull
    request is MINE (the list's own fields); [the calls made]."""
    import json
    monkeypatch.setattr(ap.autonomy, "lane_open", lambda *a: (True, "open"))
    monkeypatch.setattr(ap.autonomy, "policy_in_force", lambda: {})
    monkeypatch.setattr(ap, "dependabot_red_script", lambda script, args, env: (1, "not here", ""), raising=False)
    monkeypatch.setattr(ap, "head_check_steps", lambda *a, **k: FIX, raising=False)
    body = ap.dependabot_red_issue(PRODUCT, dependabot_pr(), FIX)["body"]
    issue = {"number": 30, "state": "OPEN", "labels": [{"name": "lane:dependabot-red"}], "url": ISSUE_URL, "body": body}
    calls = []

    def read(*args):
        calls.append(args)
        if args[:2] == ("pr", "list") and "app/dependabot" in args:
            return json.dumps([dependabot_pr()])
        if args[:2] == ("issue", "list"):
            return json.dumps([issue])
        if args[:2] == ("pr", "list"):
            fields = args[args.index("--json") + 1].split(",")
            return json.dumps([{k: v for k, v in dict(mine, closingIssuesReferences=[{"number": 30}]).items() if k in fields}])
        if args[:2] == ("pr", "view") and "state,url" in args:
            # #1684: Dependabot's pull request, still open.
            return json.dumps({"state": "OPEN", "url": dependabot_pr()["url"]})
        if args[:2] == ("pr", "view") and "commits" in args:
            # The review of #1853: the autopilot's own commits after its start.
            return json.dumps({"commits": [{"messageHeadline": "chore(autopilot): start on #30"}, {"messageHeadline": "fix(deps): the new version"}]})
        if args[0] == "api":
            return "[]"
        return ""
    ap.dependabot_red_apply(PRODUCT, True, read)
    return calls


def test_c2_a_pull_request_that_changes_files_supersedes_dependabots(monkeypatch):
    ap = load("autopilot_1654_c2")
    calls = sweep(ap, monkeypatch, mine_pr(changedFiles=4))
    # The sweep reads the files its pull requests change, in the list it already makes.
    asked = []
    ap.dependabot_red_items(PRODUCT, lambda *a: asked.append(a) or "[]")
    listed = [c for c in asked if c[:2] == ("pr", "list") and "autopilot" in c]
    assert len(listed) == 1 and "changedFiles" in listed[0][listed[0].index("--json") + 1].split(",")
    closed = [c for c in calls if c[:2] == ("pr", "close")]
    assert len(closed) == 1 and closed[0][2] == "12" and MINE_URL in closed[0][-1]
    what, why = ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, issue_with(mine_pr(changedFiles=1)))
    assert what == "supersede" and why == MINE_URL


def test_c3_files_that_could_not_be_read_leave_dependabots_open(monkeypatch):
    ap = load("autopilot_1654_c3")
    # The list did not carry them: the sweep closes nothing.
    calls = sweep(ap, monkeypatch, mine_pr())
    assert not any(c[:2] == ("pr", "close") for c in calls)
    for bad in ({}, {"changedFiles": None}, {"changedFiles": "3"}, {"changedFiles": True}, {"changedFiles": -1}):
        what, why = ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, issue_with(mine_pr(**bad)))
        assert what == "" and "could not be read" in why and MINE_URL in why, bad
    # Never the closed issue's fallback either.
    closed = issue_with(mine_pr(state="MERGED"), state="CLOSED", stateReason="COMPLETED")
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, closed)[0] == ""
    # The `close` path does not change: a stop still closes both.
    stopped = issue_with(mine_pr(), labels=["lane:dependabot-red", "needs-human"], stop="pin it below 5")
    assert ap.dependabot_red_step(PRODUCT, dependabot_pr(), FIX, stopped)[0] == "close"
