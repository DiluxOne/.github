"""#2028 C2: a fact the step depends on whose answer did not come (`pending`,
`unknown`) makes the step a wait that names it, before that wait's longest
time. The combinations are generated from `step_table.ROWS`: each row's facts,
one and two at a time and all at once, on an item that row answers for.
#2059 C6: a split parent is no issue with no parts."""
import datetime
import itertools
import re
import sys
from pathlib import Path

import pytest

NOW = datetime.datetime(2026, 12, 31, 12, tzinfo=datetime.timezone.utc)
KINDS = ("issue", "pull request")
OPEN = ("pending", "unknown")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))


def bugs():
    """tests/workflows/test_table_bugs.py, which has the items and the table:
    read once the script is there, so that without it a test fails and says
    so."""
    assert (ROOT / "scripts/step_table.py").exists(), "scripts/step_table.py is not there: nothing gives an item's next step from its facts"
    import test_table_bugs
    return test_table_bugs


def table():
    return bugs().table()


def longest():
    return bugs().longest()


def item(mod, kind, changed):
    return bugs().item(mod, kind, changed)


def stamp(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def ask(mod, facts, steps=None, now=NOW):
    return mod.decide(facts, longest(), steps or {}, now)


def rows(mod, kind):
    """(the row, an item it answers for), for each alternative it takes."""
    for row in mod.ROWS[kind]:
        most = max(len(asked) for asked in row.when.values())
        for i in range(most):
            facts = item(mod, kind, {})
            for name, asked in row.when.items():
                facts[name] = mod.fact_that(name, asked[min(i, len(asked) - 1)], stamp(NOW))
            yield row, facts


def without(facts, names, states):
    """FACTS with no answer yet for NAMES: nothing says since when."""
    return {**facts, **{name: {"state": state, "value": None, "at": stamp(NOW), "since": None} for name, state in zip(names, states)}}


def combinations(names):
    """Each of NAMES, each two of them and all of them, in each state."""
    for some in [*itertools.combinations(names, 1), *itertools.combinations(names, 2)]:
        for states in itertools.product(OPEN, repeat=len(some)):
            yield some, states
    for state in OPEN:
        yield tuple(names), (state,) * len(names)


@pytest.mark.parametrize("kind", KINDS)
def test_c2_an_answer_that_did_not_come_is_a_wait_that_names_it(kind):
    mod, seen = table(), 0
    for row, facts in rows(mod, kind):
        got = ask(mod, facts)
        # The item is the row's: what follows is about its own facts.
        assert (got["step"], got["why"]) == (row.step, row.why), (row.says, got)
        for names, states in combinations(tuple(row.when)):
            got, seen = ask(mod, without(facts, names, states)), seen + 1
            assert got["step"] == "wait" and got["fact"] in names, (row.says, names, states, got)
            assert got["since"] == stamp(NOW) and f"`{got['fact']}`" in got["reason"], got
    assert seen > 1000, f"only {seen} combinations: the rows declare almost no fact"


@pytest.mark.parametrize("kind", KINDS)
def test_c2_no_answer_missing_anywhere_ever_gives_another_step(kind):
    """Any fact of the item, whether the row declares it or not: the step is
    the same, or a wait for that fact, never a third."""
    mod = table()
    for row, facts in rows(mod, kind):
        same = ask(mod, facts)
        for name, state in itertools.product(facts, OPEN):
            got = ask(mod, without(facts, (name,), (state,)))
            assert got["step"] == same["step"] or (got["step"], got["fact"]) == ("wait", name), (row.says, name, state, got)
            if name in row.when:
                assert (got["step"], got["fact"]) == ("wait", name), (row.says, name, state, got)


@pytest.mark.parametrize("kind", KINDS)
def test_c2_it_waits_up_to_the_longest_time_of_that_fact(kind):
    mod, waits = table(), longest()
    # The last row answers for the item nothing stops: it asks for most facts.
    *_, (row, facts) = rows(mod, kind)
    for name, state in itertools.product(row.when, OPEN):
        limit = waits["facts"].get(name, waits["default"])
        minutes = limit if isinstance(limit, int) else 60 * 24 * 365 if limit == "none" else limit["after-reset"]
        since = NOW - datetime.timedelta(minutes=minutes - 1)
        facts_then = {**facts, name: {"state": state, "value": None, "at": stamp(NOW), "since": stamp(since)}}
        got = ask(mod, facts_then)
        assert (got["step"], got["fact"], got["since"]) == ("wait", name, stamp(since)), (name, state, got)


@pytest.mark.parametrize("wrong", [None, 3, "yes", {}, {"state": True}, {"state": "maybe"}, {"state": "no", "value": "what"}], ids=str)
def test_c2_what_the_table_cannot_read_is_no_answer(wrong):
    """A fact the file lacks or holds as something else, a state or a value
    the table does not know: none of them opens a step."""
    mod = table()
    facts = item(mod, "pull request", {})
    facts["merge_state"] = wrong
    assert (ask(mod, facts)["step"], ask(mod, facts)["fact"]) == ("wait", "merge_state")
    del facts["merge_state"]
    assert (ask(mod, facts)["step"], ask(mod, facts)["fact"]) == ("wait", "merge_state")
    assert (ask(mod, {"accepted": wrong})["step"], ask(mod, {"accepted": wrong})["fact"]) == ("wait", "open")


def test_c2_facts_that_do_not_say_which_kind_it_is_open_no_step():
    """Only the facts both kinds have: nothing acts on what may be a pull
    request as if it were an issue."""
    mod = table()
    both = {name: one for name, one in item(mod, "issue", {}).items() if set(KINDS) == set(mod.facts_mod.FACTS[name].of)}
    assert (ask(mod, both)["step"], ask(mod, both)["fact"]) == ("wait", "accepted")


def test_c2_a_value_that_does_not_say_which_no_it_is_is_no_answer():
    mod = table()
    for name, value in (("dropped", {"reason": None, "by": "q"}), ("dropped", {"reason": "manual", "by": None}), ("dropped", None), ("checks_green", None)):
        state = "yes" if name == "dropped" else "no"
        got = ask(mod, item(mod, "pull request", {name: {"state": state, "value": value}}))
        assert (got["step"], got["fact"]) == ("wait", name), (name, value, got)


def test_c2_no_row_asks_for_an_answer_that_did_not_come():
    mod = table()
    for kind in KINDS:
        assert mod.ROWS[kind], kind
        for row in mod.ROWS[kind]:
            assert row.when and all(re.fullmatch("(yes|no)(:[a-z]+)?", asked) for name in row.when for asked in row.when[name]), row


@pytest.mark.parametrize("name,value", [("merge_state", ("no", "dirty")), ("merge_state", ("no", "behind")), ("draft", ("yes", None)), ("checks_green", ("no", ["unit"])),
                                        ("required_started", ("no", ["a.yml"])), ("review", ("no", {"risk": "low"})), ("decision", ("no", "person")),
                                        ("dropped", ("yes", {"reason": "failed_checks", "by": "q"}))])
def test_c2_nothing_is_done_on_the_autopilots_own_before_its_issue_is_accepted(name, value):
    mod = table()
    for gate in ("issue_accepted", "names_issue"):
        for state in ("no", *OPEN):
            facts = item(mod, "pull request", {name: dict(zip(("state", "value"), value)), gate: {"state": state}})
            assert (ask(mod, facts)["step"], ask(mod, facts)["fact"]) == ("wait", gate), (name, value, state, ask(mod, facts))


def test_c6_a_split_parent_never_starts_whole_again():
    """Its parts are its work. All of them closed looks like an issue with
    none, which starts: the board's split tells the two apart."""
    mod = table()
    parts = {"parts_open": {"state": "no"}, "pull_request": {"state": "no"}}
    assert ask(mod, item(mod, "issue", parts))["step"] == "start", "an issue with no parts starts"
    done = ask(mod, item(mod, "issue", {**parts, "split": {"state": "yes", "value": "done"}}))
    assert (done["step"], done["fact"]) == ("none", None), done
    # One the board or GitHub does not say is done, or that was not read.
    for split in ({"state": "yes", "value": "open"}, {"state": "yes", "value": None}, {"state": "unknown", "value": "HTTP 502"}):
        for now in (NOW, NOW + datetime.timedelta(days=30)):
            got = ask(mod, item(mod, "issue", {**parts, "split": split}), now=now)
            assert (got["step"], got["fact"]) == ("wait", "split"), (split, got)


def test_c6_the_facts_of_a_split_parent_give_no_start():
    """From GitHub to the step: every part closed, the board not told yet."""
    mod = table()
    import fake_github as gh
    body, repo = "### Problem\n\nIt stops.\n", "acme/shop"
    rows = [{"key": f"P{n}", "repo": repo, "number": 10 + n, "state": "started"} for n in (1, 2)]

    def step(**state):
        parent = gh.issue(1, body=body, labels=["accepted"], parts=[{"number": n, "closed": True} for n in (11, 12)], comments=[gh.board_comment(state)] if state else [])
        world = gh.FakeGitHub({repo: gh.repository([parent], seals=gh.seals(1, body))})
        found = mod.facts_mod.read_item(repo, 1, world.gh, stamp(NOW))
        assert found["parts_open"]["state"] == "no"
        return ask(mod, found)["step"]
    assert step() == "start"
    assert step(split={"decided": "split", "parts": rows}) == "none"


def test_c2_the_decision_reads_no_clock_no_file_and_no_github(monkeypatch):
    """The same facts give the same answer, with nothing to read from."""
    mod = table()
    facts, waits = item(mod, "pull request", {"review": {"state": "pending"}}), longest()
    before = repr((facts, waits))

    def none(*args, **more):
        raise AssertionError("decide read something")
    monkeypatch.setattr("builtins.open", none)
    monkeypatch.setattr(mod.facts_mod.subprocess, "run", none)
    first = mod.decide(facts, waits, {}, NOW)
    assert first == mod.decide(facts, waits, {}, NOW) and first["fact"] == "review"
    assert repr((facts, waits)) == before, "decide changed what it was given"
