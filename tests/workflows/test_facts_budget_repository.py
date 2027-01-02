"""What reading a whole repository costs (#1984 C10, #2027): 25 open pull
requests and 50 open issues take 11 GraphQL points at most (C10 asks for 20
or fewer), and no REST read, for a pull request or for anything; one item
takes 1, and 1 more when it names another (#2059): a pull request, whose
issue's seals can only be asked for once its number is known. The facts are
the same either way.

The cost is what tests/workflows/fake_github.py adds up, as GitHub documents
it, of the queries scripts/facts.py really sends."""
import functools
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/facts.py"
sys.path.insert(0, str(Path(__file__).resolve().parent))
NOW = "2026-01-02T00:00:00Z"
REPO = "acme/shop"
BODY = "### Problem\n\nIt stops.\n\n### Spec: approach\n\nDo it.\n\n### Spec: files\n\na.py\n"
# The contract's most: C11's arithmetic stands on it (test_facts_budget_hour.py).
MOST = 11
MANY_CHECKS, LATE_BOARD, CLOSED_BY_BOTH = 1001, 1, 2


@functools.lru_cache(maxsize=1)
def facts():
    assert SCRIPT.exists(), "scripts/facts.py is not there: no reader gives an item's facts"
    spec = importlib.util.spec_from_file_location("facts", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # The settings files, which no read changes, parsed once for all of them.
    mod.deciders.load_yaml = functools.lru_cache(mod.deciders.load_yaml)
    mod.receipts.schema_mod.read_yaml = functools.lru_cache(mod.receipts.schema_mod.read_yaml)
    return mod


def busy(pulls=25, issues=50, main=()):
    """A repository as busy as C10 says: every item with a board and labels,
    a pull request with more checks than one page, an issue whose board is
    not among its first nor its last comments; and MAIN, the checks of its
    default branch's head."""
    import fake_github as gh
    items, sealed = [], {}
    talk = [gh.comment(f"word {n}", by="ana") for n in range(30)]
    for n in range(1, issues + 1):
        items.append(gh.issue(n, body=BODY, labels=["accepted"], assignees=["boss"], blocked_by=[{"number": 7}],
                              comments=[*talk, gh.board_comment({"infra_rerun": 5}), *talk] if n == LATE_BOARD else [gh.board_comment({"asked": gh.WHEN})]))
        sealed.update(gh.seals(n, BODY))
    for n in range(1001, 1001 + pulls):
        head = gh.sha(n)
        items.append(gh.pull(n, labels=["autopilot"], closes=[n - 1000, CLOSED_BY_BOTH] if n == MANY_CHECKS else [n - 1000],
                             comments=[gh.board_comment({"decision": "merge", "decision_head": head}, "PullRequest"), gh.review_comment(head)],
                             checks=[{"name": f"check {i}", "status": "COMPLETED", "conclusion": "SUCCESS"} for i in range(129)]
                             + [{"name": "the last", "status": "IN_PROGRESS"}] if n == MANY_CHECKS else [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}],
                             suites=[{"path": ".github/workflows/ci.yml"}]))
    return gh.FakeGitHub({REPO: gh.repository(items, rules=[{"contexts": ["tests"]}, {"workflows": [".github/workflows/ci.yml"]}], seals=sealed, main=main)})


def checks_of_main(total):
    return [{"name": f"check {c}", "status": "COMPLETED", "conclusion": "SUCCESS"} for c in range(total)]


def busier(pulls=25, issues=50, main=None):
    """As busy, with all that the facts of #2059 read: red checks, pull
    requests GitHub did not link or whose issue closed, stops, an empty range
    judged, issues that wait for the core, and a lane's whose Dependabot pull
    request merged: what an item names and is not at hand is read too."""
    import fake_github as gh
    eng = facts().engine()
    dep = lambda n: eng.dependabot_red_issue(REPO, {"number": n, "title": "Bump it", "headRefName": f"dependabot/npm_and_yarn/g{n}-0123456789", "headRefOid": gh.sha(n)}, [])["body"]  # noqa: E731
    by_bot = [{"on": True, "label": "needs-human", "by": gh.BOT + "[bot]", "at": gh.WHEN}]
    talk = [gh.comment(f"word {n}", by="ana") for n in range(30)]
    items, sealed = [], {}
    for n in range(1, issues + 1):
        more = {"body": BODY, "labels": ["accepted"], "comments": [gh.board_comment({"core_wait": 1000 + n % pulls + 1})]}
        if n % 5 == 0:
            more = {"body": dep(2000 + n), "labels": ["accepted", "lane:dependabot-red"]}
            items.append(gh.pull(2000 + n, author="dependabot[bot]", labels=[], closed=gh.WHEN, merged=True))
        elif n % 5 == 1:
            more = {**more, "labels": ["accepted", "needs-human", "incomplete"], "events": by_bot, "comments": [*talk, *more["comments"], *talk], "hidden": 1}
        items.append(gh.issue(n, **more))
        sealed.update(gh.seals(n, more["body"]))
    for i, n in enumerate(range(1001, 1001 + pulls)):
        head, mine = gh.sha(n), i + 1 if i % 5 else 3000 + i
        if not i % 5:
            items.append(gh.issue(mine, body=BODY, closed=gh.WHEN))
        record = gh.review_comment(head, mode="incremental", description_matches=False) if i % 5 == 1 else gh.review_comment(head)
        items.append(gh.pull(n, labels=["autopilot", "needs-human"] if i % 5 == 2 else ["autopilot"], events=by_bot if i % 5 == 2 else [], closes=[] if i % 2 else [mine],
                             body=f"Closes #{mine}\n", branch=f"feat/{mine}-it", changed=0,
                             comments=[*talk, gh.board_comment({"description_mismatch_head": head}, "PullRequest"), record, *talk],
                             checks=[{"name": f"check {c}", "status": "COMPLETED", "conclusion": "FAILURE" if c == 128 else "SUCCESS"} for c in range(129)],
                             suites=[{"path": ".github/workflows/ci.yml"}]))
    main = checks_of_main(129)[-100:] if main is None else main
    return gh.FakeGitHub({REPO: gh.repository(items, rules=[{"contexts": ["check 1"]}, {"workflows": [".github/workflows/ci.yml"]}], seals=sealed, main=main)})


def test_c10_a_busy_repository_takes_eleven_points_and_no_rest():
    mod, world = facts(), busy()
    found = mod.read_repository(REPO, world.gh, NOW)
    assert len(found) == 75
    assert world.points <= MOST <= 20, world.queries
    assert world.rest == []
    # Really read: nothing of it is unknown, the long lists among it.
    unread = {(n, name): f["value"] for n, item in found.items() for name, f in item.items() if f["state"] == "unknown"}
    assert unread == {}
    assert (found[MANY_CHECKS]["checks_finished"]["state"], found[MANY_CHECKS]["checks_finished"]["value"]) == ("pending", ["the last"])
    assert found[LATE_BOARD]["infra_failed"]["value"]["run"] == 5
    assert (found[3]["asked"]["state"], found[3]["accepted_by_decider"]["state"], found[3]["prd_sealed"]["state"]) == ("yes", "yes", "yes")
    assert [found[1002][n]["state"] for n in ("checks_green", "required_started", "review", "decision")] == ["yes"] * 4


@pytest.mark.parametrize("number", [LATE_BOARD, CLOSED_BY_BOTH, 40, MANY_CHECKS, 1002])
def test_c10_one_item_takes_a_point_and_one_more_for_what_it_names(number):
    mod, world = facts(), busy()
    whole = mod.read_repository(REPO, world.gh, NOW)[number]
    world.points = 0
    assert mod.read_item(REPO, number, world.gh, NOW) == whole
    assert world.points == (2 if number > 1000 else 1) and world.rest == []


@pytest.mark.parametrize("made", ["busy", "busier"])
def test_a_default_branch_of_300_checks_costs_no_point_more(made):
    """#2117: its first 100 and its last with the items, the 100 between them
    in the query for what was left short; past 300, a point for each 100."""
    mod = facts()
    for total, most in ((300, MOST), (500, MOST + 2)):
        world = (busy if made == "busy" else busier)(main=checks_of_main(total))
        found = mod.read_repository(REPO, world.gh, NOW)
        # The one left short is told too, and none waits for what was not read.
        assert {item["main_red"]["state"] for item in found.values() if "main_red" in item} == {"no"}
        assert world.points <= most and world.rest == [], world.queries


@pytest.mark.parametrize("total,points", [(100, 2), (300, 2), (301, 3), (1200, 11), (5000, 11)])
def test_one_pull_request_with_a_red_check_reads_the_default_branchs_at_this_cost(total, points):
    """#2117: and never more than REST_ROUNDS pages of it."""
    mod, world = facts(), busier(main=checks_of_main(total))
    assert mod.read_item(REPO, 1002, world.gh, NOW)["main_red"]["state"] == ("no" if total <= 1200 else "unknown")
    assert world.points == points and world.rest == []


def test_c10_more_items_cost_more_pages_not_a_read_each():
    mod, world = facts(), busy(pulls=60, issues=120)
    assert len(mod.read_repository(REPO, world.gh, NOW)) == 180
    # Three pages of each kind, the seals, what was left short.
    assert len(world.queries) == 8 and world.rest == []


def through(world, stop):
    """WORLD's gh, which gives no answer where STOP(variables, how many were
    asked) says so."""
    asked = []

    def gh(args, input=None):
        asked.append(json.loads(input)["variables"])
        if stop(asked[-1], len(asked)):
            raise RuntimeError("gh: HTTP 504")
        return world.gh(args, input=input)
    return gh, asked


def test_c10_a_page_github_does_not_answer_is_asked_for_in_smaller_ones():
    mod, world = facts(), busy()
    whole = mod.read_repository(REPO, world.gh, NOW)
    gh, asked = through(world, lambda variables, n: variables.get("first") == 50)
    assert mod.read_repository(REPO, gh, NOW) == whole
    assert [v["first"] for v in asked if "first" in v] == [25, 50, 25, 25]


def test_c10_what_a_first_page_left_short_and_was_not_read_is_unknown():
    mod, world = facts(), busy()
    whole = mod.read_repository(REPO, world.gh, NOW)
    gh, _ = through(world, lambda variables, n: n == 4)
    found = mod.read_repository(REPO, gh, NOW)
    changed = {(n, name): f["state"] for n, item in found.items() for name, f in item.items() if f != whole[n][name]}
    assert set(changed.values()) == {"unknown"} and {n for n, _ in changed} == {LATE_BOARD, MANY_CHECKS}
    assert {name for n, name in changed if n == MANY_CHECKS} == {"checks_finished", "checks_green", "failure", "main_red", "required_started", "verdict"}
    # A rate limit ends the read: nothing is asked after it.
    def limited(args, input=None):
        limited.asked += 1
        if limited.asked == 3:
            raise RuntimeError("gh: API rate limit exceeded for installation (HTTP 403)")
        return world.gh(args, input=input)
    limited.asked = 0
    found = mod.read_repository(REPO, limited, NOW)
    assert limited.asked == 3 and found[LATE_BOARD]["infra_failed"]["state"] == found[3]["prd_sealed"]["state"] == "unknown"
    # And with no seals read, no issue is said to be unsealed.
    gh, _ = through(world, lambda variables, n: n == 3)
    found = mod.read_repository(REPO, gh, NOW)
    assert {found[n]["prd_sealed"]["state"] for n in found if n < 1000} == {"unknown"}


def test_c10_the_fake_counts_as_github_documents_it():
    """The example of GitHub's own documentation: 100 repositories, 50 issues
    of each, 60 labels of each: 5,101 requests, 51 points (52 here: rounded
    up)."""
    facts()
    import fake_github as gh
    fields = [(None, "issues", "issues", {"first": 100, "states": "OPEN"}, [(None, "nodes", "nodes", {}, [
        (None, "subIssues", "subIssues", {"first": 50}, [(None, "nodes", "nodes", {}, [
            (None, "labels", "labels", {"first": 60}, [(None, "totalCount", "totalCount", {}, None)])])])])])]
    assert gh.cost(fields, "Repository", {})[0] == 5101


def test_c10_the_fake_refuses_what_github_would():
    facts()
    import fake_github as gh
    world = gh.FakeGitHub({REPO: gh.repository([gh.issue(1)])})

    def ask(inside):
        query = 'query { repository(owner: "acme", name: "shop") { %s } }' % inside
        return json.loads(world.gh(["api", "graphql", "--input", "-"], input=json.dumps({"query": query})))
    assert ask("issue(number: 1) { number }")["data"]["repository"]["issue"] == {"number": 1}
    for wrong in ("issue(number: 1) { headRefOid }", "issue(number: 1) { labels { nodes { name } } }", "issue(number: 1) { labels(first: 101) { nodes { name } } }",
                  "issue(number: 1) { labels(first: 1) }", "issue(number: 1) { labels(first: 1, states: OPEN) { nodes { name } } }",
                  "issueOrPullRequest(number: 1) { ... on Issue { state } ... on PullRequest { state } }"):
        with pytest.raises(AssertionError):
            ask(wrong)
