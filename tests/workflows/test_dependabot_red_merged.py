"""#1684: a lane issue whose Dependabot pull request merged is closed. When
Dependabot's pull request that an open `dependabot-red` issue names has
merged, its update is already on the default branch: the sweep closes the
issue as completed with a comment that links the merged pull request, and
the autopilot's open pull request of it with the same link, its branch left
as it is. An issue a person holds, or whose autopilot pull request merged,
is never closed by this rule; and when Dependabot's state cannot be read,
nothing is closed and the run says so."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "DiluxOne/diluxone-users-wordpress"
FIX = [{"step": "fix", "check": "unit", "url": "u", "conclusion": "failure", "why": "`unit` failed twice"}]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    assert hasattr(mod, "dependabot_red_landed"), "the lane closes no issue whose Dependabot pull request merged"
    return mod


def dep_url(number):
    return f"https://github.com/{PRODUCT}/pull/{number}"


def lane_issue(ap, number, pr_number, **kw):
    pr = {"number": pr_number, "title": "Bump vite", "headRefName": f"dependabot/npm_and_yarn/vite-{pr_number}",
          "headRefOid": "b" * 40, "url": dep_url(pr_number)}
    issue = {"number": number, "state": "OPEN", "stateReason": None, "labels": [{"name": "lane:dependabot-red"}],
             "assignees": [], "url": f"https://github.com/{PRODUCT}/issues/{number}",
             "body": ap.dependabot_red_issue(PRODUCT, pr, FIX)["body"]}
    issue.update(kw)
    return issue


def mine_pr(number, closes, state="OPEN"):
    return {"number": number, "url": f"https://github.com/{PRODUCT}/pull/{number}", "state": state,
            "closingIssuesReferences": [{"number": closes}]}


def fake_gh(issues, mine, calls, states, queued=None):
    """STATES: Dependabot's pull request number -> its state, or an
    exception to raise when it is read, or None for an answer with no
    state. QUEUED: the autopilot's pull request number -> whether it is in
    the merge queue, or an exception to raise (default: not queued)."""
    queued = queued or {}
    def read(*args):
        calls.append(args)
        if args[:2] == ("api", "graphql"):
            n = int(args[-1].removeprefix("p="))
            got = queued.get(n, False)
            if isinstance(got, Exception):
                raise got
            return json.dumps({"data": {"repository": {"pullRequest": {"id": "P", "headRefOid": "h", "isInMergeQueue": got}}}})
        if args[:2] == ("pr", "list") and "app/dependabot" in args:
            return "[]"
        if args[:2] == ("issue", "list"):
            return json.dumps(issues)
        if args[:2] == ("pr", "list"):
            return json.dumps(mine)
        if args[:2] == ("pr", "view"):
            got = states.get(int(args[2]), RuntimeError("HTTP 404"))
            if isinstance(got, Exception):
                raise got
            return json.dumps({"url": dep_url(int(args[2]))} if got is None else {"state": got, "url": dep_url(int(args[2]))})
        return ""
    return read


def offline(ap, monkeypatch):
    monkeypatch.setattr(ap.autonomy, "lane_open", lambda *a: (True, "open"))
    monkeypatch.setattr(ap.autonomy, "policy_in_force", lambda: {})
    monkeypatch.setattr(ap, "dependabot_red_script", lambda script, args, env: (1, "not here", "") if script == "autonomy.py" else (0, "", ""))
    monkeypatch.setattr(ap, "issue_comments", lambda repo, number: [])


def closes(calls, kind):
    return [c for c in calls if c[:2] == (kind, "close")]


def comment(call):
    return call[call.index("--comment") + 1]


def test_c1_an_open_lane_issue_whose_dependabot_pull_request_merged_closes_as_completed(monkeypatch):
    ap = load("autopilot_1684_c1")
    offline(ap, monkeypatch)
    issues = [lane_issue(ap, 336, 332), lane_issue(ap, 340, 338),
              lane_issue(ap, 342, 339, state="CLOSED", stateReason="COMPLETED")]
    states = {332: "MERGED", 338: "OPEN", 339: "MERGED"}
    got = ap.dependabot_red_landed(issues, [], {n: {"state": s, "url": dep_url(n)} for n, s in states.items()})
    assert [(i["number"], url) for i, url, _ in got["close"]] == [(336, dep_url(332))] and got["unread"] == []
    # A Dependabot pull request closed unmerged gives nothing (out of scope).
    assert ap.dependabot_red_landed(issues[:1], [], {332: {"state": "CLOSED", "url": dep_url(332)}}) == {"close": [], "unread": [], "queued": []}
    calls = []
    failed, held = ap.dependabot_red_merged(PRODUCT, True, fake_gh(issues, [], calls, states))
    assert failed == [] and held == [336]
    done = closes(calls, "issue")
    assert [c[2] for c in done] == ["336"]
    assert done[0][done[0].index("--reason") + 1] == "completed"
    assert dep_url(332) in comment(done[0]) and ap.AI_LINE in comment(done[0])
    # Each open lane issue's Dependabot pull request is read exactly; a closed issue's is not read.
    assert sorted(c[2] for c in calls if c[:2] == ("pr", "view")) == ["332", "338"]
    # Without --apply it only says what it would do.
    calls = []
    assert ap.dependabot_red_merged(PRODUCT, False, fake_gh(issues, [], calls, states)) == ([], [336])
    assert not closes(calls, "issue") and not closes(calls, "pr")
    # The sweep's pass runs it.
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh(issues, [], calls, states)) == []
    assert [c[2] for c in closes(calls, "issue")] == ["336"]
    # A URL that is not the repository's pull request falls back to its number.
    assert "#332" in ap.dependabot_red_merged_comment("javascript:x", 332)


def test_c1_a_stopped_issue_whose_dependabot_pull_request_merged_closes_as_completed_not_unplanned(monkeypatch):
    ap = load("autopilot_1684_c1_stopped")
    offline(ap, monkeypatch)
    lane = {"name": "lane:dependabot-red"}
    issues = [lane_issue(ap, 336, 332, labels=[lane, {"name": "needs-human"}])]
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh(issues, [], calls, {332: "MERGED"})) == []
    done = closes(calls, "issue")
    assert [(c[2], c[c.index("--reason") + 1]) for c in done] == [("336", "completed")]


def test_c2_its_open_autopilot_pull_request_closes_with_the_same_link_and_its_branch_stays(monkeypatch):
    ap = load("autopilot_1684_c2")
    offline(ap, monkeypatch)
    issues = [lane_issue(ap, 336, 332)]
    # The open one closes; a closed one, and another issue's, are left.
    mine = [mine_pr(335, 336), mine_pr(333, 336, state="CLOSED"), mine_pr(341, 340)]
    got = ap.dependabot_red_landed(issues, mine, {332: {"state": "MERGED", "url": dep_url(332)}})
    assert [(i["number"], [p["number"] for p in prs]) for i, _, prs in got["close"]] == [(336, [335])]
    calls = []
    assert ap.dependabot_red_merged(PRODUCT, True, fake_gh(issues, mine, calls, {332: "MERGED"})) == ([], [336])
    prs, done = closes(calls, "pr"), closes(calls, "issue")
    assert [c[2] for c in prs] == ["335"] and [c[2] for c in done] == ["336"]
    # The same link, and its branch left as it is.
    assert comment(prs[0]) == comment(done[0]) and dep_url(332) in comment(prs[0])
    assert not any("--delete-branch" in c or "-d" in c for c in prs)
    assert not any(c[:2] == ("api", "-X") and "DELETE" in c for c in calls)
    assert not any("git/refs" in " ".join(map(str, c)) for c in calls)
    # The pull request closes before its issue.
    assert calls.index(prs[0]) < calls.index(done[0])
    # A pull request that fails to close is a warning, counted, and nothing more for that issue.
    def failing(*args):
        if args[:2] == ("pr", "close"):
            calls.append(args)
            raise RuntimeError("HTTP 502")
        return base(*args)
    calls = []
    base = fake_gh(issues, mine, calls, {332: "MERGED"})
    assert ap.dependabot_red_merged(PRODUCT, True, failing) == ([336], [336])
    assert not closes(calls, "issue")


def test_c3_a_held_issue_or_one_whose_autopilot_pull_request_merged_is_left(monkeypatch):
    ap = load("autopilot_1684_c3")
    offline(ap, monkeypatch)
    lane = {"name": "lane:dependabot-red"}
    merged = {332: {"state": "MERGED", "url": dep_url(332)}}
    cases = [
        (lane_issue(ap, 336, 332, labels=[lane, {"name": "claimed"}]), [mine_pr(335, 336)]),
        (lane_issue(ap, 336, 332, assignees=[{"login": "ana"}]), [mine_pr(335, 336)]),
        (lane_issue(ap, 336, 332), [mine_pr(335, 336, state="MERGED")]),
        (lane_issue(ap, 336, 332), [mine_pr(333, 336, state="MERGED"), mine_pr(335, 336)]),
    ]
    for issue, mine in cases:
        assert ap.dependabot_red_landed([issue], mine, merged) == {"close": [], "unread": [], "queued": []}, (issue["labels"], issue["assignees"], mine)
        calls = []
        assert ap.dependabot_red_merged(PRODUCT, True, fake_gh([issue], mine, calls, {332: "MERGED"})) == ([], [])
        assert not closes(calls, "issue") and not closes(calls, "pr")
        # Nothing is read for it either.
        assert not [c for c in calls if c[:2] == ("pr", "view")]
    # The bot assigned holds nothing.
    issue = lane_issue(ap, 336, 332, assignees=[{"login": "dilux-bot[bot]"}])
    calls = []
    assert ap.dependabot_red_merged(PRODUCT, True, fake_gh([issue], [], calls, {332: "MERGED"})) == ([], [336])
    assert [c[2] for c in closes(calls, "issue")] == ["336"]


def test_c4_an_unread_state_closes_nothing_and_the_run_says_so(monkeypatch, capsys):
    ap = load("autopilot_1684_c4")
    offline(ap, monkeypatch)
    lane = {"name": "lane:dependabot-red"}
    issues = [lane_issue(ap, 336, 332)]
    assert ap.dependabot_red_landed(issues, [mine_pr(335, 336)], {332: None}) == {"close": [], "unread": [(issues[0], 332)], "queued": []}
    assert ap.dependabot_red_landed(issues, [], {}) == {"close": [], "unread": [(issues[0], 332)], "queued": []}
    for states in ({332: RuntimeError("HTTP 502")}, {332: None}, {332: ValueError("not JSON")}):
        calls = []
        assert ap.dependabot_red_merged(PRODUCT, True, fake_gh(issues, [mine_pr(335, 336)], calls, states)) == ([], [336])
        assert not closes(calls, "issue") and not closes(calls, "pr")
        out = capsys.readouterr().out
        assert "::warning::" in out and "#336" in out and "#332" in out and "nothing is closed" in out
    # A stopped issue whose Dependabot state could not be read is not closed as not planned by the leftover path either.
    stopped = [lane_issue(ap, 336, 332, labels=[lane, {"name": "needs-human"}])]
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh(stopped, [], calls, {332: RuntimeError("HTTP 502")})) == []
    assert not closes(calls, "issue") and not closes(calls, "pr")
    assert "nothing is closed" in capsys.readouterr().out


def test_a_queued_autopilot_pull_request_is_not_closed_and_its_issue_stays_open(monkeypatch, capsys):
    """The review of #1752: as the #1718 pass, never close an autopilot pull
    request in the merge queue; one whose queue state cannot be read counts
    as queued. Its issue stays open, and the leftover path leaves it too."""
    ap = load("autopilot_1684_queued")
    offline(ap, monkeypatch)
    lane = {"name": "lane:dependabot-red"}
    for queued in ({335: True}, {335: RuntimeError("HTTP 502")}, {335: ValueError("not JSON")}):
        for labels in ([lane], [lane, {"name": "needs-human"}]):
            issues = [lane_issue(ap, 336, 332, labels=labels)]
            calls = []
            assert ap.dependabot_red_merged(PRODUCT, True, fake_gh(issues, [mine_pr(335, 336)], calls, {332: "MERGED"}, queued)) == ([], [336])
            assert not closes(calls, "issue") and not closes(calls, "pr")
            assert [c[-1] for c in calls if c[:2] == ("api", "graphql")] == ["p=335"]
            assert "merge queue" in capsys.readouterr().out
            calls = []
            assert ap.dependabot_red_apply(PRODUCT, True, fake_gh(issues, [mine_pr(335, 336)], calls, {332: "MERGED"}, queued)) == []
            assert not closes(calls, "issue") and not closes(calls, "pr")
    # Read as not queued, it closes; an issue with no open pull request reads no queue.
    issues = [lane_issue(ap, 336, 332), lane_issue(ap, 340, 338)]
    calls = []
    assert ap.dependabot_red_merged(PRODUCT, True, fake_gh(issues, [mine_pr(335, 336)], calls, {332: "MERGED", 338: "MERGED"}, {335: False})) == ([], [336, 340])
    assert [c[2] for c in closes(calls, "pr")] == ["335"] and [c[2] for c in closes(calls, "issue")] == ["336", "340"]
    assert [c[-1] for c in calls if c[:2] == ("api", "graphql")] == ["p=335"]
