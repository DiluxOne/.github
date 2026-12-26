"""#1718: duplicate lane issues of one Dependabot group are closed. When
several open `dependabot-red` issues share a group (the Dependabot branch
their body names, less its digest), the sweep keeps the lowest and closes
each other one as not planned, with a comment that links the one kept, and
the autopilot's open pull request of it with the same link; its branch is
left as it is. A duplicate a person holds, or whose autopilot pull request
merged or is in the merge queue, is never closed; nor is anything in a group
whose lowest issue carries `needs-human`."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "DiluxOne/diluxone-users-pro-wordpress"
A1 = "dependabot/composer/composer-c15cba939e"
A2 = "dependabot/composer/composer-a9330080aa"
A3 = "dependabot/composer/composer-0123456789"
OTHER = "dependabot/composer/wordpress-0123456789"
SINGLE = "dependabot/npm_and_yarn/lodash-4.17.21"
FIX = [{"step": "fix", "check": "unit", "url": "u", "conclusion": "failure", "why": "`unit` failed twice"}]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    assert hasattr(mod, "dependabot_red_duplicates"), "the lane closes no duplicate issue of a group"
    return mod


def lane_issue(ap, number, pr_number, branch, **kw):
    pr = {"number": pr_number, "title": "Bump the composer group", "headRefName": branch, "headRefOid": "b" * 40,
          "url": f"https://github.com/{PRODUCT}/pull/{pr_number}"}
    issue = {"number": number, "state": "OPEN", "stateReason": None, "labels": [{"name": "lane:dependabot-red"}],
             "assignees": [], "url": f"https://github.com/{PRODUCT}/issues/{number}",
             "body": ap.dependabot_red_issue(PRODUCT, pr, FIX)["body"]}
    issue.update(kw)
    return issue


def mine_pr(number, closes, state="OPEN", queued=False):
    return {"number": number, "url": f"https://github.com/{PRODUCT}/pull/{number}", "state": state,
            "isInMergeQueue": queued, "closingIssuesReferences": [{"number": closes}]}


def fake_gh(issues, mine, calls, dependabot=(), unreadable=False):
    def read(*args):
        calls.append(args)
        if args[:2] == ("pr", "list") and "app/dependabot" in args:
            return json.dumps(list(dependabot))
        if args[:2] == ("issue", "list"):
            return json.dumps(issues)
        if args[:2] == ("pr", "list"):
            # gh pr list has no isInMergeQueue (gh-fields check): it is never asked for there.
            assert "isInMergeQueue" not in args[args.index("--json") + 1]
            return json.dumps([{k: v for k, v in p.items() if k != "isInMergeQueue"} for p in mine])
        if args[:2] == ("api", "graphql"):
            number = int(next(a for a in args if a.startswith("p="))[2:])
            if unreadable:
                raise RuntimeError("HTTP 502")
            queued = any(p["number"] == number and p.get("isInMergeQueue") for p in mine)
            return json.dumps({"data": {"repository": {"pullRequest": {"id": "P", "headRefOid": "h", "isInMergeQueue": queued}}}})
        return ""
    return read


def offline(ap, monkeypatch):
    monkeypatch.setattr(ap.autonomy, "lane_open", lambda *a: (True, "open"))
    monkeypatch.setattr(ap.autonomy, "policy_in_force", lambda: {})
    monkeypatch.setattr(ap, "dependabot_red_script", lambda script, args, env: (1, "not here", "") if script == "autonomy.py" else (0, "", ""))
    monkeypatch.setattr(ap, "issue_comments", lambda repo, number: [])


def closes(calls, kind):
    return [c for c in calls if c[:2] == (kind, "close")]


def test_c1_the_lowest_stays_and_the_others_close_as_not_planned(monkeypatch):
    ap = load("autopilot_1718_c1")
    offline(ap, monkeypatch)
    issues = [lane_issue(ap, 30, 20, A1), lane_issue(ap, 34, 22, A2), lane_issue(ap, 38, 24, A3)]
    got = ap.dependabot_red_duplicates(issues, [])
    assert [(g["kept"]["number"], [d["number"] for d, _ in g["close"]]) for g in got] == [(30, [34, 38])]
    calls = []
    assert ap.dependabot_red_dedupe(PRODUCT, True, fake_gh(issues, [], calls)) == []
    closed = closes(calls, "issue")
    assert [c[2] for c in closed] == ["34", "38"]
    kept = f"https://github.com/{PRODUCT}/issues/30"
    for c in closed:
        assert c[c.index("--reason") + 1] == "not planned"
        assert kept in c[c.index("--comment") + 1] and ap.AI_LINE in c[c.index("--comment") + 1]
    # Without --apply it only says what it would do.
    calls = []
    assert ap.dependabot_red_dedupe(PRODUCT, False, fake_gh(issues, [], calls)) == []
    assert not closes(calls, "issue") and not closes(calls, "pr")
    # The sweep's pass runs it first.
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh(issues, [], calls)) == []
    assert [c[2] for c in closes(calls, "issue")] == ["34", "38"]
    # Never in the organisation's own repository.
    calls = []
    assert ap.dependabot_red_apply(ap.DEPENDABOT_CENTRAL, True, fake_gh(issues, [], calls)) == []
    assert not closes(calls, "issue")


def test_c2_the_duplicates_open_autopilot_pull_request_closes_with_the_same_link(monkeypatch):
    ap = load("autopilot_1718_c2")
    offline(ap, monkeypatch)
    issues = [lane_issue(ap, 30, 20, A1), lane_issue(ap, 34, 22, A2)]
    # The kept issue's own pull request stays; the duplicate's open one closes, its closed one is left.
    mine = [mine_pr(31, 30), mine_pr(35, 34), mine_pr(33, 34, state="CLOSED")]
    got = ap.dependabot_red_duplicates(issues, mine)
    assert [(d["number"], [p["number"] for p in prs]) for d, prs in got[0]["close"]] == [(34, [35])]
    calls = []
    assert ap.dependabot_red_dedupe(PRODUCT, True, fake_gh(issues, mine, calls)) == []
    prs, done = closes(calls, "pr"), closes(calls, "issue")
    assert [c[2] for c in prs] == ["35"] and [c[2] for c in done] == ["34"]
    # The same link, and its branch left as it is.
    assert prs[0][prs[0].index("--comment") + 1] == done[0][done[0].index("--comment") + 1]
    assert f"https://github.com/{PRODUCT}/issues/30" in prs[0][-1]
    assert not any("--delete-branch" in c or "-d" in c for c in prs)
    assert not any(c[:2] == ("api", "-X") and "DELETE" in c for c in calls)
    # The pull request closes before its issue.
    assert calls.index(prs[0]) < calls.index(done[0])


def test_c3_a_held_merged_or_queued_duplicate_is_left(monkeypatch):
    ap = load("autopilot_1718_c3")
    offline(ap, monkeypatch)
    lane = {"name": "lane:dependabot-red"}
    cases = [
        ([lane_issue(ap, 34, 22, A2, labels=[lane, {"name": "claimed"}])], [mine_pr(35, 34)]),
        ([lane_issue(ap, 34, 22, A2, assignees=[{"login": "ana"}])], [mine_pr(35, 34)]),
        ([lane_issue(ap, 34, 22, A2)], [mine_pr(35, 34, state="MERGED")]),
        ([lane_issue(ap, 34, 22, A2)], [mine_pr(35, 34, queued=True)]),
        ([lane_issue(ap, 34, 22, A2)], [mine_pr(33, 34, state="MERGED"), mine_pr(35, 34)]),
    ]
    for dup, mine in cases:
        issues = [lane_issue(ap, 30, 20, A1)] + dup
        assert ap.dependabot_red_duplicates(issues, mine) == [], (dup[0]["labels"], dup[0]["assignees"], mine)
        calls = []
        assert ap.dependabot_red_dedupe(PRODUCT, True, fake_gh(issues, mine, calls)) == []
        assert not closes(calls, "issue") and not closes(calls, "pr")
    # The bot assigned holds nothing; the other duplicate of the group still closes.
    issues = [lane_issue(ap, 30, 20, A1), lane_issue(ap, 34, 22, A2, labels=[lane, {"name": "claimed"}]),
              lane_issue(ap, 38, 24, A3, assignees=[{"login": "dilux-bot[bot]"}])]
    calls = []
    assert ap.dependabot_red_dedupe(PRODUCT, True, fake_gh(issues, [mine_pr(35, 34)], calls)) == []
    assert [c[2] for c in closes(calls, "issue")] == ["38"] and not closes(calls, "pr")


def test_c4_different_groups_or_no_group_close_nothing(monkeypatch):
    ap = load("autopilot_1718_c4")
    offline(ap, monkeypatch)
    lane = {"name": "lane:dependabot-red"}
    for issues in ([lane_issue(ap, 30, 20, A1), lane_issue(ap, 34, 22, OTHER)],
                   [lane_issue(ap, 30, 20, SINGLE), lane_issue(ap, 34, 22, SINGLE)],
                   [lane_issue(ap, 30, 20, A1), {"number": 34, "state": "OPEN", "labels": [lane], "assignees": [],
                                                 "body": "start from its branch `dependabot/composer/composer-a9330080aa`"}],
                   [lane_issue(ap, 30, 20, A1, state="CLOSED", stateReason="NOT_PLANNED"), lane_issue(ap, 34, 22, A2)]):
        assert ap.dependabot_red_duplicates(issues, [mine_pr(35, 34)]) == []
        calls = []
        assert ap.dependabot_red_dedupe(PRODUCT, True, fake_gh(issues, [mine_pr(35, 34)], calls)) == []
        assert not closes(calls, "issue") and not closes(calls, "pr")


def test_c5_a_stopped_lowest_closes_nothing_in_its_group(monkeypatch):
    ap = load("autopilot_1718_c5")
    offline(ap, monkeypatch)
    lane = {"name": "lane:dependabot-red"}
    stopped = lane_issue(ap, 30, 20, A1, labels=[lane, {"name": "needs-human"}])
    issues = [stopped, lane_issue(ap, 34, 22, A2), lane_issue(ap, 38, 24, A3),
              # Another group's duplicates still close.
              lane_issue(ap, 40, 26, OTHER), lane_issue(ap, 42, 28, "dependabot/composer/wordpress-abcdef0123")]
    mine = [mine_pr(35, 34)]
    assert [g["kept"]["number"] for g in ap.dependabot_red_duplicates(issues, mine)] == [40]
    calls = []
    assert ap.dependabot_red_dedupe(PRODUCT, True, fake_gh(issues, mine, calls)) == []
    assert [c[2] for c in closes(calls, "issue")] == ["42"] and not closes(calls, "pr")
    # The lowest is never passed over for the next one: a stopped second one is closed by an open lowest.
    issues = [lane_issue(ap, 30, 20, A1), lane_issue(ap, 34, 22, A2, labels=[lane, {"name": "needs-human"}])]
    assert [(g["kept"]["number"], [d["number"] for d, _ in g["close"]]) for g in ap.dependabot_red_duplicates(issues, [])] == [(30, [34])]


def test_c1_a_closed_duplicates_dependabot_pull_request_takes_its_groups_issue(monkeypatch):
    ap = load("autopilot_1718_items")
    offline(ap, monkeypatch)
    dep = {"number": 22, "title": "Bump the composer group", "author": {"login": "dependabot[bot]"}, "state": "OPEN",
           "headRefName": A2, "headRefOid": "b" * 40, "baseRefName": "main", "url": f"https://github.com/{PRODUCT}/pull/22"}
    kept, dup = lane_issue(ap, 30, 20, A1), lane_issue(ap, 34, 22, A2, state="CLOSED", stateReason="NOT_PLANNED")
    pairs = ap.dependabot_red_items(PRODUCT, fake_gh([kept, dup], [], [], [dep]))
    # Not paired with its closed duplicate (which would close it as unworkable): it takes the kept issue, superseded by its work.
    assert [(p["number"], i) for p, i in pairs] == [(22, None)] and pairs[0][0]["group_issue"]["number"] == 30
    assert ap.dependabot_red_step(PRODUCT, pairs[0][0], FIX, None) == ("supersede", kept["url"])
    # A duplicate closed unfinished with no lower open one (or only a stopped one), or stopped, keeps its own pairing, as today.
    for issues in ([lane_issue(ap, 34, 22, A2, state="CLOSED", stateReason="NOT_PLANNED")],
                   [dict(kept, labels=[{"name": "lane:dependabot-red"}, {"name": "needs-human"}]), dup],
                   [kept, lane_issue(ap, 34, 22, A2, state="CLOSED", stateReason="NOT_PLANNED",
                                     labels=[{"name": "lane:dependabot-red"}, {"name": "needs-human"}])]):
        pairs = ap.dependabot_red_items(PRODUCT, fake_gh(issues, [], [], [dep]))
        assert [(p["number"], i and i["number"]) for p, i in pairs if p["number"] == 22] == [(22, 34)]


def test_c3_queue_is_read_from_graphql_and_an_unread_one_is_left(monkeypatch):
    ap = load("autopilot_1718_queue")
    offline(ap, monkeypatch)
    issues = [lane_issue(ap, 30, 20, A1), lane_issue(ap, 34, 22, A2)]
    calls = []
    assert ap.dependabot_red_dedupe(PRODUCT, True, fake_gh(issues, [mine_pr(35, 34, queued=True)], calls)) == []
    assert any(c[:2] == ("api", "graphql") and "p=35" in c for c in calls)
    assert not closes(calls, "issue") and not closes(calls, "pr")
    calls = []
    assert ap.dependabot_red_dedupe(PRODUCT, True, fake_gh(issues, [mine_pr(35, 34)], calls, unreadable=True)) == []
    assert not closes(calls, "issue") and not closes(calls, "pr")
