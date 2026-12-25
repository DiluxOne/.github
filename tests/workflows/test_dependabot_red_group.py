"""#1525: a Dependabot update reopened under a new branch is not worked
twice. Dependabot names a grouped update's branch
`dependabot/<ecosystem>/[<directory>/]<group>-<10 hex digest>`, and the
digest changes with every new version set, so a new pull request of the
same group comes on a new branch. The `dependabot-red` lane matches a red
Dependabot pull request to the lane issue already open for its group (the
branch less that digest), read back from the branch the issue's body names,
and supersedes it with a link to that issue's work instead of opening a
second issue."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "DiluxOne/diluxone-users-pro-wordpress"
OLD = "dependabot/composer/composer-c15cba939e"
NEW = "dependabot/composer/composer-a9330080aa"
OTHER = "dependabot/composer/wordpress-0123456789"

FIX = [{"step": "fix", "check": "unit", "url": f"https://github.com/{PRODUCT}/actions/runs/5/job/6", "conclusion": "failure",
        "why": "`unit` failed twice at this head", "output": "FAILED tests/test_x.py::test_y"}]
RERUN = [{"step": "rerun", "target": "job", "id": 6, "check": "unit", "why": "`unit` failed once at this head"}]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def group_key(ap, branch):
    assert hasattr(ap, "dependabot_group_key"), "the lane reads no group from a Dependabot branch"
    return ap.dependabot_group_key(branch)


def dependabot_pr(number, branch, **kw):
    pr = {"number": number, "title": f"Bump the composer group with {number} updates", "author": {"login": "dependabot[bot]"},
          "state": "OPEN", "headRefName": branch, "headRefOid": "b" * 40, "baseRefName": "main",
          "url": f"https://github.com/{PRODUCT}/pull/{number}"}
    pr.update(kw)
    return pr


def lane_issue(ap, number, pr, **kw):
    body = ap.dependabot_red_issue(PRODUCT, pr, FIX)["body"]
    issue = {"number": number, "state": "OPEN", "stateReason": None, "labels": [{"name": "lane:dependabot-red"}],
             "assignees": [], "url": f"https://github.com/{PRODUCT}/issues/{number}", "body": body}
    issue.update(kw)
    return issue


def fake_gh(prs, issues, mine, calls, opened=None):
    opened = list(opened or [f"https://github.com/{PRODUCT}/issues/106"])

    def read(*args):
        calls.append(args)
        if args[:2] == ("pr", "list") and "app/dependabot" in args:
            return json.dumps(prs)
        if args[:2] == ("issue", "list"):
            return json.dumps(issues)
        if args[:2] == ("pr", "list"):
            return json.dumps(mine)
        if args[0] == "api" and "/rules/branches/" in args[1]:
            return json.dumps([[{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "unit"}]}}]])
        if args[0] == "api" and "/branches/" in args[1]:
            return "{}"
        if args[0] == "api" and "/check-runs" in args[1]:
            return json.dumps([{"check_runs": [{"id": i, "name": "unit", "status": "completed", "conclusion": "failure",
                                                "app": {"slug": "github-actions"}, "details_url": f"https://github.com/{PRODUCT}/actions/runs/5/job/{i}",
                                                "html_url": f"https://github.com/{PRODUCT}/actions/runs/5/job/{i}",
                                                "started_at": f"2026-12-20T1{i}:00:00Z", "completed_at": f"2026-12-20T1{i}:10:00Z"}
                                               for i in (1, 2)]}])
        if args[0] == "api" and "/actions/runs?" in args[1]:
            return json.dumps([{"workflow_runs": []}])
        if args[0] == "api" and args[1].endswith("/logs"):
            return "FAILED tests/test_x.py::test_y - AssertionError"
        if args[:3] == ("api", "-X", "POST"):
            return (opened.pop(0) if opened else f"https://github.com/{PRODUCT}/issues/999") + "\n"
        return ""
    return read


def offline(ap, monkeypatch):
    monkeypatch.setattr(ap.autonomy, "lane_open", lambda *a: (True, "open"))
    monkeypatch.setattr(ap.autonomy, "policy_in_force", lambda: {})
    # The hand-off is test_dependabot_red_accepted.py's; here the lane refuses it, offline.
    monkeypatch.setattr(ap, "dependabot_red_script", lambda script, args, env: (1, "not here", "") if script == "autonomy.py" else (0, "", ""))


def test_c1_the_group_key_drops_only_dependabots_digest():
    ap = load("autopilot_1525_key")
    assert group_key(ap, OLD) == group_key(ap, NEW) == "dependabot/composer/composer"
    assert group_key(ap, "dependabot/npm_and_yarn/web/app-deps-0a1b2c3d4e") == "dependabot/npm_and_yarn/web/app-deps"
    # No digest (a single dependency's update), or not Dependabot's: no group.
    assert group_key(ap, "dependabot/npm_and_yarn/lodash-4.17.21") == ""
    assert group_key(ap, "feat/12-composer-c15cba939e") == ""
    assert group_key(ap, "") == "" and group_key(ap, None) == ""


def test_c1_a_new_red_pull_request_of_an_open_group_is_superseded(monkeypatch):
    ap = load("autopilot_1525_c1")
    offline(ap, monkeypatch)
    old, new = dependabot_pr(100, OLD), dependabot_pr(105, NEW)
    issue = lane_issue(ap, 102, old)
    mine = [{"number": 103, "url": f"https://github.com/{PRODUCT}/pull/103", "state": "OPEN", "closingIssuesReferences": [{"number": 102}]}]
    # The lookup attaches the group's issue to the new pull request, never in its own slot.
    pairs = ap.dependabot_red_items(PRODUCT, fake_gh([new], [issue], mine, []))
    assert len(pairs) == 1 and pairs[0][1] is None and (pairs[0][0].get("group_issue") or {}).get("number") == 102
    # Re-runs first, as today; then superseded with the link to the autopilot's pull request.
    assert ap.dependabot_red_step(PRODUCT, dict(new, group_issue=pairs[0][0]["group_issue"]), RERUN, None)[0] == "rerun"
    assert ap.dependabot_red_step(PRODUCT, dict(new, group_issue=pairs[0][0]["group_issue"]), FIX, None) == ("supersede", mine[0]["url"])
    # The sweep opens no issue and closes #105 with the link.
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([new], [issue], mine, calls)) == []
    assert not any(c[:3] == ("api", "-X", "POST") for c in calls)
    closed = [c for c in calls if c[:2] == ("pr", "close")]
    assert len(closed) == 1 and closed[0][2] == "105" and mine[0]["url"] in closed[0][-1]
    # With no pull request of the autopilot yet, the link is the issue's.
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([new], [issue], [], calls)) == []
    assert not any(c[:3] == ("api", "-X", "POST") for c in calls)
    closed = [c for c in calls if c[:2] == ("pr", "close")]
    assert len(closed) == 1 and closed[0][2] == "105" and issue["url"] in closed[0][-1]
    # The old pull request still open keeps its own issue, and its hand-off, once.
    pairs = ap.dependabot_red_items(PRODUCT, fake_gh([old, new], [issue], mine, []))
    assert [(p["number"], i and i["number"]) for p, i in pairs] == [(100, 102), (105, None)]
    assert "group_issue" not in pairs[0][0] and (pairs[1][0].get("group_issue") or {}).get("number") == 102


def test_c1_two_of_one_group_in_one_sweep_open_one_issue(monkeypatch):
    ap = load("autopilot_1525_c1_pass")
    offline(ap, monkeypatch)
    calls = []
    prs = [dependabot_pr(105, NEW), dependabot_pr(108, OLD)]
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh(prs, [], [], calls)) == []
    assert len([c for c in calls if c[:3] == ("api", "-X", "POST")]) == 1
    closed = [c for c in calls if c[:2] == ("pr", "close")]
    assert len(closed) == 1 and closed[0][2] == "108" and f"https://github.com/{PRODUCT}/issues/106" in closed[0][-1]


def test_c2_with_no_open_issue_of_its_group_the_lane_opens_its_issue(monkeypatch):
    ap = load("autopilot_1525_c2")
    offline(ap, monkeypatch)
    # A stopped issue's own closing is test_dependabot_red_taken.py's; its comments are none here, offline.
    monkeypatch.setattr(ap, "issue_comments", lambda repo, number: [])
    new = dependabot_pr(105, NEW)
    old = dependabot_pr(100, OLD)
    # No lane issue, or only one stopped, or closed: the group has none open, so its issue opens as today.
    for issues in ([], [lane_issue(ap, 102, old, labels=[{"name": "lane:dependabot-red"}, {"name": "needs-human"}])],
                   [lane_issue(ap, 102, old, state="CLOSED", stateReason="COMPLETED")]):
        pairs = ap.dependabot_red_items(PRODUCT, fake_gh([new], issues, [], []))
        assert [p for p, _ in pairs if p["number"] == 105][0].get("group_issue") is None
        calls = []
        assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([new], issues, [], calls)) == []
        made = [c for c in calls if c[:3] == ("api", "-X", "POST")]
        assert len(made) == 1 and "labels[]=lane:dependabot-red" in made[0]
        assert not any(c[:2] == ("pr", "close") and c[2] == "105" for c in calls)
    # Re-runs first, as today: no issue while a re-run is left.
    assert ap.dependabot_red_step(PRODUCT, new, RERUN, None)[0] == "rerun"
    # A single dependency's update (no digest) keeps one issue per pull request.
    single = dependabot_pr(110, "dependabot/npm_and_yarn/lodash-4.17.21")
    issue = lane_issue(ap, 111, dependabot_pr(109, "dependabot/npm_and_yarn/lodash-4.17.20"))
    pairs = ap.dependabot_red_items(PRODUCT, fake_gh([single], [issue], [], []))
    assert pairs[0][0].get("group_issue") is None
    assert ap.dependabot_red_step(PRODUCT, pairs[0][0], FIX, None)[0] == "open"


def test_c3_two_groups_of_one_ecosystem_each_get_their_own_issue(monkeypatch):
    ap = load("autopilot_1525_c3")
    offline(ap, monkeypatch)
    assert group_key(ap, OTHER) != group_key(ap, NEW)
    # The composer group's issue open: the wordpress group's red pull request is not superseded by it.
    issue = lane_issue(ap, 102, dependabot_pr(100, OLD))
    other = dependabot_pr(120, OTHER)
    pairs = ap.dependabot_red_items(PRODUCT, fake_gh([other], [issue], [], []))
    assert pairs[0][0].get("group_issue") is None
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([other], [issue], [], calls)) == []
    assert len([c for c in calls if c[:3] == ("api", "-X", "POST")]) == 1
    assert not any(c[:2] == ("pr", "close") for c in calls)
    # Both groups red in one sweep, with no issue yet: one issue each, none closed.
    calls = []
    opened = [f"https://github.com/{PRODUCT}/issues/106", f"https://github.com/{PRODUCT}/issues/121"]
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr(105, NEW), other], [], [], calls, opened)) == []
    made = [c for c in calls if c[:3] == ("api", "-X", "POST")]
    assert len(made) == 2 and any("#105" in a for a in made[0]) and any("#120" in a for a in made[1])
    assert not any(c[:2] == ("pr", "close") for c in calls)
