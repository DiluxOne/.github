"""#2080 C3: once the fix round a refusal of the merge decision asked for is
over and pushed nothing, and the same head is refused again for the same
kind of reason, the pull request's board names the refusal and whom it waits
on, and promises no round of the next sweep.

Each board here is what the engine writes: refusal_fix_apply asks the round,
the round starts and ends with no commit, and the decision refuses again.
GitHub is faked: the board and the labels are kept in memory."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
REPO, BOT = "DiluxOne/.github", "dilux-bot[bot]"
PR, ISSUE, CAP = 2079, 2078, 3
HEAD = "2ab2d77" + "0" * 33
TEST_FIRST = "test-first / Test first"
DESCRIPTION = "the description does not match the code"
CRITERIA = "the review does not find C5 met (G6)"
TEST_RED = f"C1: `tests/test_a.py` did not pass in `{TEST_FIRST}` (concluded failure at {HEAD}) (G6)"
WIDENING = "widening not asked: Widens: .github/workflows/x.yml: job a gets issues: write it did not have"
EVIDENCE = f"evidence missing: `{TEST_FIRST}` concluded failure at {HEAD}: each criterion's test must fail at the base and pass at the head"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def ap():
    return load("autopilot_2080_c3", "autopilot.py")


@pytest.fixture(scope="module")
def wt():
    return load("waiting_2080_c3", "waiting.py")


class World:
    """The pull request's board and its issue's labels, in memory."""

    def __init__(self, ap, monkeypatch):
        self.ap, self.board, self.labels = ap, {"rounds": 1}, []
        self.writes = []
        monkeypatch.setattr(ap, "gh", self.gh)
        monkeypatch.setattr(ap, "set_board", self.set_board)

    def gh(self, *args, **kw):
        if args[:2] == ("issue", "edit") and "--add-label" in args:
            self.labels.append(args[args.index("--add-label") + 1])
        return ""

    def set_board(self, repo, number, item="issue", body=None, **keys):
        self.writes.append(keys)
        for k, v in keys.items():
            if v is None:
                self.board.pop(k, None)
            else:
                self.board[k] = v

    def refuse(self, why):
        return self.ap.refusal_fix_apply(REPO, PR, HEAD, why, dict(self.board), ISSUE, list(self.labels), cap=CAP)

    def verdict(self, why):
        return self.ap.verdict_ask_apply(REPO, PR, HEAD, why, dict(self.board), ISSUE, list(self.labels), cap=CAP)

    def round_ran(self, at="2027-01-01T10:00:00Z"):
        """The continue is taken (its label off) and the round ends with no commit."""
        self.labels.clear()
        self.board["round_started"] = at

    def person(self, why):
        """What merge-method.py person writes once refusal-fix asked nothing."""
        self.board.update(person_merges=why, person_merges_head=HEAD, decision="person")
        if why == DESCRIPTION:
            self.board["description_mismatch_head"] = HEAD


@pytest.fixture()
def world(ap, monkeypatch):
    return World(ap, monkeypatch)


def red(name, app="github-actions"):
    return {"__typename": "CheckRun", "name": name, "status": "COMPLETED", "conclusion": "FAILURE", "checkSuite": {"app": {"slug": app}}}


VERDICT = red("Merge verdict", "dilux-gate")


def item(wt, world, *reds, labels=("autopilot",), draft=False, author=BOT):
    rc = wt._receipts()
    green = {"__typename": "CheckRun", "name": "review / Claude review", "status": "COMPLETED", "conclusion": "SUCCESS"}
    return {"__typename": "PullRequest", "number": PR, "title": "t", "url": f"https://github.com/{REPO}/pull/{PR}", "isDraft": draft, "state": "OPEN", "body": "b",
            "author": {"login": author}, "labels": {"nodes": [{"name": n} for n in labels]},
            "repository": {"nameWithOwner": REPO, "name": ".github", "isPrivate": False}, "reviewThreads": {"nodes": []},
            "comments": {"nodes": [{"author": {"login": BOT}, "body": f"{rc.BOARD}\nrows\n" + rc.state_block(world.board)}]},
            "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {
                "state": "FAILURE" if reds else "SUCCESS", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": [green, *reds]}}}}]},
            "closingIssuesReferences": {"nodes": [{"number": ISSUE, "repository": {"nameWithOwner": REPO},
                                                   "labels": {"nodes": [{"name": n} for n in ("accepted", *world.labels)]}}]}}


def row(wt, waits):
    """The board's own row, as receipts.py writes it: cut to what fits."""
    return wt._receipts().waits_row(waits)


def asks_a_person(wt, waits, names):
    """The board's row names the refusal (NAMES) and the maintainer, and
    promises no round of the sweep nor asks for a merge."""
    said = row(wt, waits)
    assert waits["role"] == wt.MAINTAINER, waits
    assert names in said, said
    for never in ("next sweep", "starts its fix round", "starts a fix round", wt.FIX_ROUND, "merge it", "a person's merge"):
        assert never not in waits["what"], waits
    return said


def ran_in_vain(world, why):
    assert world.refuse(why) == "asked"
    world.round_ran()
    assert world.refuse(why) == ""


# The board once the decision refused it again.

def test_a_description_still_refused_asks_the_maintainer_and_no_other_round(world, wt):
    ran_in_vain(world, DESCRIPTION)
    world.person(DESCRIPTION)
    asked = []
    waits = wt.update(REPO, PR, ["boss"], read=lambda: item(wt, world), put=lambda *a: None, desc=lambda r, n: asked.append(n) or True, busy=lambda *a: False)
    asks_a_person(wt, waits, "its description does not match the code")
    assert waits["who"] == ["boss"] and asked == []


@pytest.mark.parametrize("why, reds, names", [
    (TEST_RED, (red(TEST_FIRST), VERDICT), "did not pass in"),
    (TEST_RED, (red(TEST_FIRST), red(f"{TEST_FIRST} (every job's results)")), "did not pass in"),
    (EVIDENCE, (red(TEST_FIRST),), "evidence missing"),
    (CRITERIA, (VERDICT,), "the review does not find C5 met"),
    (CRITERIA, (), "the review does not find C5 met"),
], ids=["test red, with the verdict", "test red, with its own jobs", "evidence", "criterion, the verdict alone", "criterion, a green head"])
def test_a_refusal_still_standing_is_named_on_the_maintainer(world, wt, why, reds, names):
    ran_in_vain(world, why)
    world.person(why)
    waits = wt.waits_of(item(wt, world, *reds), ["boss"])
    said = asks_a_person(wt, waits, names)
    assert waits["who"] == ["boss"]
    # What an answer does: the engine's next round starts from it.
    assert "answer in words" in said, said


def test_a_reason_the_board_cut_is_still_the_refusal_asked_for(world, wt):
    why = "; ".join(f"C{n}: `tests/test_{n}.py` did not pass in `{TEST_FIRST}` (concluded failure at {HEAD})" for n in range(1, 6)) + " (G6)"
    ran_in_vain(world, why)
    world.person(wt._merge_method().first_line(why, 300))
    asks_a_person(wt, wt.waits_of(item(wt, world, red(TEST_FIRST)), ["boss"]), "C1: 'tests/test_1.py' did not pass")


def test_with_the_rounds_spent_it_names_the_refusal_and_how_to_give_one_more(world, wt):
    ran_in_vain(world, CRITERIA)
    world.person(CRITERIA)
    world.board["rounds"] = wt.rounds_cap()
    said = asks_a_person(wt, wt.waits_of(item(wt, world, VERDICT), ["boss"]), "the review does not find C5 met")
    assert "/autopilot more" in said and "answer in words" not in said, said


def test_a_second_round_in_vain_is_a_new_step_to_mention(world, wt):
    ran_in_vain(world, CRITERIA)
    world.person(CRITERIA)
    first = wt.waits_of(item(wt, world), ["boss"])
    assert wt.waits_of(item(wt, world), ["boss"])["step"] == first["step"]
    # The maintainer answered, and that round pushed nothing either.
    world.round_ran("2027-01-02T10:00:00Z")
    assert wt.waits_of(item(wt, world), ["boss"])["step"] != first["step"]


# `Merge verdict`: its own job leaves the board right, before any update.

def test_the_verdicts_job_writes_whom_the_refusal_waits_on(world, wt):
    assert world.verdict(WIDENING) == "asked"
    world.board["waits"] = {"role": wt.AUTOPILOT, "what": wt.FIX_ROUND}
    world.round_ran()
    assert world.verdict(WIDENING) == ""
    asks_a_person(wt, world.board["waits"], "widening not asked")
    assert not world.labels and "stop_kind" not in world.board
    # The next update says the same and keeps its mention; the job then writes nothing.
    waits = wt.waits_of(item(wt, world, VERDICT), ["boss"])
    assert waits["what"].startswith(world.board["waits"]["what"]) and waits["who"] == ["boss"], waits
    assert waits["what"].count("widening not asked") == 1, waits
    world.board["waits"] = waits
    world.writes.clear()
    assert world.verdict(WIDENING) == "" and world.writes == []


def test_the_verdicts_job_leaves_a_stop_and_a_round_to_come_as_they_are(world, wt):
    stop = {"role": wt.MAINTAINER, "what": world.ap.STOP_WAIT_WHAT}
    assert world.verdict(WIDENING) == "asked"
    world.round_ran()
    world.board["waits"] = dict(stop)
    assert world.verdict(WIDENING) == "" and world.board["waits"] == stop
    # A maintainer answered, and the round that starts from it is queued.
    coming = {"role": wt.AUTOPILOT, "what": wt.FIX_ROUND}
    world.board["waits"] = dict(coming)
    world.labels.append("autopilot:continue")
    assert world.verdict(WIDENING) == "" and world.board["waits"] == coming


# G7's own stop: the board names the refusal beside the maintainer.

@pytest.mark.parametrize("why, stop, names", [(WIDENING, "widening_stop_apply", "widening not asked"), (EVIDENCE, "evidence_stop_apply", "evidence missing")],
                         ids=["widening", "evidence"])
def test_the_stop_of_the_merge_decision_names_its_refusal(world, wt, monkeypatch, why, stop, names):
    monkeypatch.setattr(world.ap, "pr_json", lambda *a, **k: {"headRefOid": HEAD})
    monkeypatch.setattr(world.ap, "board_state", lambda *a, **k: (dict(world.board), True))
    ran_in_vain(world, why)
    assert getattr(world.ap, stop)(REPO, PR, ISSUE, why) is True
    waits = wt.waits_of(item(wt, world, labels=("autopilot", "needs-human")), ["boss"])
    asks_a_person(wt, waits, names)
    # A stop for something else, or at another head, names no refusal of this one.
    for other in ({"stop_kind": "agent"}, {"stop_head": "1" * 40}, {"stop_refusal": "untested"}):
        kept = dict(world.board)
        world.board.update(other)
        assert "refused it" not in wt.waits_of(item(wt, world, labels=("autopilot", "needs-human")), ["boss"])["what"], other
        world.board = kept


# What stays as it was.

def test_a_round_still_to_come_or_under_way_is_still_announced(world, wt, monkeypatch):
    monkeypatch.setenv("NOW", "2027-01-01T10:30:00Z")
    assert world.refuse(TEST_RED) == "asked"
    world.person(TEST_RED)
    reds = (red(TEST_FIRST),)
    assert wt.blocker(item(wt, world, *reds), rounds=CAP) == (wt.FIX_ROUND, wt.AUTOPILOT)
    world.round_ran()
    for going in ({"round_running": {"at": "2027-01-01T10:00:00Z"}}, {"lost_round": {"count": 1}}, {"silent_retry": HEAD}):
        kept = dict(world.board)
        world.board.update(going)
        assert wt.blocker(item(wt, world, *reds), rounds=CAP) == (wt.FIX_ROUND, wt.AUTOPILOT), going
        world.board = kept
    # The round a maintainer's answer asked for is queued: that round, on a green head too.
    world.labels.append("autopilot:continue")
    assert wt.blocker(item(wt, world, *reds), rounds=CAP) == (wt.FIX_ROUND, wt.AUTOPILOT)
    assert wt.blocker(item(wt, world), rounds=CAP) == (wt.FIX_ROUND, wt.AUTOPILOT)


def test_a_red_check_the_refusal_does_not_name_keeps_its_own_answer(world, wt):
    ran_in_vain(world, CRITERIA)
    world.person(CRITERIA)
    for reds in ((red("Plugin Check"),), (red("Plugin Check"), VERDICT), (red("Merge verdict"),)):
        assert wt.blocker(item(wt, world, *reds), rounds=CAP) == (wt.NOT_RERUN, wt.AUTOPILOT), reds
    # A verdict that is not red any more refuses nothing.
    world.board.update(verdict_refused_head=HEAD, verdict_refused_why=WIDENING, refusal_fix_kinds=["widening"], person_merges="risk is high")
    assert wt.blocker(item(wt, world), rounds=CAP) == ("a person's merge: risk is high", wt.MAINTAINER)


def test_only_the_autopilots_own_ready_pull_request_reads_it(world, wt):
    ran_in_vain(world, CRITERIA)
    world.person(CRITERIA)
    for other in ({"draft": True}, {"author": "ana"}, {"labels": ()}):
        assert "answer in words" not in wt.waits_of(item(wt, world, VERDICT, **other), ["boss"])["what"], other


def test_the_public_view_never_says_a_private_repositorys_refusal(world, wt):
    ran_in_vain(world, CRITERIA)
    world.person(CRITERIA)
    private = item(wt, world, VERDICT)
    private["repository"]["isPrivate"] = True
    view = wt.render([private], wt.parse("2027-01-02T00:00:00Z"), ["boss"])
    assert "still refused" in view and "C5" not in view, view
