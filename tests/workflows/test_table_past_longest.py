"""#2028 C9: a wait past its longest time (policy/waits.yml) gives the
engine's own step for that fact, each one once; with none left a person is
asked, once, with the fact that is missing and since when. The board's key
`steps` is what remembers it, as scripts/step_table.py's header describes it:
the head, the digest of the facts, the engine, when the step was first
written, and the digest a person was asked about. #2059 C5: what another
engine tried is tried again. C7: a step tried has the time it takes."""
import datetime
import json
import re
import sys
from pathlib import Path

import pytest

NOW = datetime.datetime(2026, 12, 31, 12, tzinfo=datetime.timezone.utc)
LONG_AGO = NOW - datetime.timedelta(days=30)
ISSUE, PULL = "issue", "pull request"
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


def fact(state, value=None, since=None):
    return {"state": state, "value": value, "at": stamp(NOW), "since": since and stamp(since)}


def limit(name, tried=False):
    """(the minutes a wait on NAME may last, whether from a limit's reset);
    TRIED: after a step tried for it, which may have a time of its own."""
    found = longest()["facts"].get(name, longest()["default"])
    if tried and name in longest()["tried"]:
        found = longest()["tried"][name]
    return (found["after-reset"], True) if isinstance(found, dict) else (found, False)


def written(mod, facts, step, at, was=None):
    """The board's key after STEP was taken at AT, as P3 writes it: `asked`
    is the digest when a person was asked, and stays."""
    said = mod.digest(facts)
    return {"step": step, "head": (facts.get("head") or {}).get("value"), "engine": "e", "facts": said, "times": 1, "at": stamp(at), "by": "r",
            "asked": said if step == "ask" else (was or {}).get("asked")}


def climb(mod, facts, name):
    """What the table says of FACTS as time goes by and nothing changes: each
    step, taken and written, then the fact's longest time and a minute."""
    now, steps, said = NOW, {}, []

    def time_of(step):
        """What STEP gets; an hour where the fact has no longest time."""
        found = limit(name, tried=step not in (None, "wait", "ask"))[0]
        return found if isinstance(found, int) else 60
    for _ in range(8):
        minutes = time_of(steps.get("step"))
        got = mod.decide(facts, longest(), steps, now)
        if got["step"] == "wait":
            # Not a minute before: the wait is the fact's, since the step.
            assert got["fact"] == name, got
            if not steps:
                steps = written(mod, facts, "wait", now)
            now += datetime.timedelta(minutes=minutes)
            got = mod.decide(facts, longest(), steps, now)
            if got["step"] == "wait":
                return said + [got]
        said.append(got)
        steps = written(mod, facts, got["step"], now, steps)
        early = mod.decide(facts, longest(), steps, now + datetime.timedelta(minutes=time_of(got["step"]) - 1))
        assert (early["step"], early["fact"]) == ("wait", name), (got, early)
    raise AssertionError(f"it never ends: {[g['step'] for g in said]}")


# The item, the fact, and the steps of the engine's own there are for it.
LADDERS = {
    "no run of a required check": (PULL, "required_started", fact("pending", ["pipeline"]), ["run-check"]),
    "a workflow GitHub could not start": (PULL, "required_started", fact("no", ["a.yml"]), ["run-check"]),
    "a check that never ends": (PULL, "checks_finished", fact("pending", ["unit"]), ["run-check"]),
    "no verdict": (PULL, "review", fact("pending"), ["review"]),
    "a review that blocks": (PULL, "review", fact("no", {"risk": "low"}), ["round", "review"]),
    "a red check": (PULL, "checks_green", fact("no", ["unit"]), ["round", "run-check"]),
    "a conflict": (PULL, "merge_state", fact("no", "dirty"), ["round", "start"]),
    "behind its base": (PULL, "merge_state", fact("no", "behind"), ["update"]),
    "no merge decision": (PULL, "decision", fact("pending"), ["decide"]),
    "a decision that waits": (PULL, "decision", fact("pending", "wait"), ["decide"]),
    "a decision that asked a person": (PULL, "decision", fact("no", "person"), ["decide"]),
    "a decision that merges, and no merge": (PULL, "decision", fact("yes", "merge"), ["enqueue", "decide"]),
    "a draft nothing moves": (PULL, "draft", fact("yes"), ["start"]),
    "a merge state GitHub does not give": (PULL, "merge_state", fact("pending", "unknown"), ["update"]),
    "in the queue for ever": (PULL, "queued", fact("yes"), []),
    "a drop of the queue": (PULL, "dropped", fact("yes", {"reason": "failed_checks", "by": "q"}), ["round", "start"]),
    "a person took it out of the queue": (PULL, "dropped", fact("yes", {"reason": "manual", "by": "ann"}), []),
    "a round that was lost": (PULL, "round_running", fact("yes", "https://x/actions/runs/1"), ["start"]),
    "a board edited by hand": (PULL, "board", fact("no", "edited by hand"), []),
    "the infrastructure": (ISSUE, "infra_failed", fact("yes", {"run": 1, "how": "failed"}), ["start"]),
    "a seal that was not written": (ISSUE, "prd_sealed", fact("pending", "unsealed"), ["seal"]),
    "a seal that could not be read": (ISSUE, "prd_sealed", fact("unknown", "HTTP 502"), []),
    "a lane that does not answer": (ISSUE, "accepted", fact("pending", {"how": "parent", "by": 3}), []),
    "a continue nothing took": (ISSUE, "continue_asked", fact("yes", "ann"), ["start"]),
    "nothing of it can be read": (ISSUE, "open", fact("unknown", "HTTP 502"), []),
    "a stop somebody answered": (PULL, "stop_over", fact("yes", "answered"), ["round", "start"], {"needs_human": fact("yes", "dilux-bot[bot]")}),
    "a run too old to run again": (PULL, "failure", fact("yes", {"why": "old"}), ["update", "start"], {"checks_green": fact("no", ["unit"])}),
    "a check that was cancelled": (PULL, "failure", fact("yes", {"why": "cancelled"}), ["run-check", "start"], {"checks_green": fact("no", ["unit"])}),
    "a verdict a round can fix": (PULL, "verdict", fact("no", {"why": "fixable"}), ["round", "decide"], {"checks_green": fact("no", ["Merge verdict"])}),
    "a verdict a person's": (PULL, "verdict", fact("no", {"why": "person"}), ["decide"], {"checks_green": fact("no", ["Merge verdict"])}),
    "a verdict that never ends": (PULL, "verdict", fact("pending"), ["decide"], {"checks_finished": fact("pending", ["Merge verdict"])}),
    "a review that did not judge it all": (PULL, "judged", fact("no", "second"), ["review", "decide"]),
    "a review whose issue could not be read": (PULL, "judged", fact("unknown", "HTTP 502"), ["review"]),
    "a sync with an empty range judged": (PULL, "judged", fact("no", "range"), ["review"], {"autopilots": fact("no"), "sync": fact("yes")}),
    "a sync's workflow GitHub could not start": (PULL, "required_started", fact("no", ["a.yml"]), ["run-check", "update"], {"autopilots": fact("no"), "sync": fact("yes")}),
    "a draft that is not finished": (PULL, "draft", fact("yes"), ["start"], {"criteria": fact("no", {"done": 1, "total": 3})}),
    "a draft with a red check": (PULL, "draft", fact("yes"), ["start"], {"failure": fact("yes", {"why": "own"})}),
    "no issue it is for": (PULL, "names_issue", fact("no"), []),
    "a draft with its runs spent": (PULL, "runs", fact("no", {"done": 5, "cap": 5}), [], {"draft": fact("yes"), "criteria": fact("no", {"done": 1, "total": 3})}),
    "a red check with the runs spent": (PULL, "runs", fact("no", {"done": 5, "cap": 5}), [], {"checks_green": fact("no", ["unit"])}),
    "a red check with the rounds spent": (PULL, "rounds", fact("no", {"done": 5, "cap": 5}), [], {"checks_green": fact("no", ["unit"])}),
    "a review that blocks with the rounds spent": (PULL, "rounds", fact("no", {"done": 5, "cap": 5}), [], {"review": fact("no", {"risk": "low"})}),
    "a verdict to fix with the rounds spent": (PULL, "rounds", fact("no", {"done": 5, "cap": 5}), [], {"verdict": fact("no", {"why": "fixable"})}),
    "a drop with its rounds spent": (PULL, "drop_rounds", fact("no", {"done": 2, "cap": 2}), [], {"dropped": fact("yes", {"reason": "failed_checks", "by": "q", "check": "own"})}),
    "an acceptance it waited for": (PULL, "issue_accepted", fact("yes", {"item": 7, "waited": True}), ["start"]),
    "an incomplete issue, answered": (ISSUE, "complete", fact("no", "answered"), ["seal"]),
}


@pytest.mark.parametrize("what", LADDERS)
def test_c9_each_step_of_the_engines_own_is_tried_once_then_a_person_is_asked_once(what):
    mod = table()
    kind, name, now, steps, *beside = LADDERS[what]
    facts = {**item(mod, kind, {}), **(beside[0] if beside else {})}
    facts[name] = now
    said = climb(mod, facts, name)
    assert [got["step"] for got in said] == [*steps, "ask", "wait"], said
    ask = said[-2]
    # What is missing, and since when: the last step tried, or the first wait.
    # A row that acts takes its first step at once.
    acts = bool(steps) and mod.decide(facts, longest(), {}, NOW)["step"] == steps[0]
    since = NOW + datetime.timedelta(minutes=(0 if acts or not steps else limit(name)[0]) + limit(name, tried=True)[0] * max(0, len(steps) - 1))
    assert (ask["fact"], ask["since"]) == (name, stamp(since)), ask
    assert "a person was asked" in said[-1]["reason"], said[-1]


def test_c9_the_first_wait_counts_from_when_the_fact_says():
    mod = table()
    facts = item(mod, ISSUE, {})
    minutes = limit("continue_asked")[0]
    for ago, step in ((minutes - 1, "wait"), (minutes, "start")):
        facts["continue_asked"] = fact("yes", "ann", NOW - datetime.timedelta(minutes=ago))
        assert mod.decide(facts, longest(), {}, NOW)["step"] == step


@pytest.mark.parametrize("name", ["needs_human", "claimed", "asked", "held", "blocked", "parts_open", "core", "closed_by_person"])
def test_c9_what_has_no_longest_time_is_waited_for_and_asked_of_nobody(name):
    mod = table()
    assert longest()["facts"][name] == "none"
    facts = item(mod, ISSUE, {})
    facts[name] = fact("yes", "x", LONG_AGO)
    for steps in ({}, written(mod, facts, "wait", LONG_AGO)):
        got = mod.decide(facts, longest(), steps, NOW)
        assert (got["step"], got["fact"], got["since"]) == ("wait", name, stamp(LONG_AGO)), got
    facts = item(mod, ISSUE, {"accepted_by_decider": {"state": "unknown", "value": "HTTP 502"}})
    got = mod.decide(facts, longest(), written(mod, facts, "wait", LONG_AGO), NOW)
    assert (got["step"], got["fact"]) == ("wait", "accepted_by_decider"), got


def test_a_main_red_that_could_not_be_told_is_waited_for_only_so_long():
    """#2117: a check red on the default branch too, or that runs there, is
    waited for as long as it takes; one nobody could tell, for its `unread`
    time, then a person is asked, once."""
    mod, minutes = table(), longest().get("unread", {}).get("main_red")
    assert longest()["facts"]["main_red"] == "none" and minutes == longest()["default"]
    red = {"checks_green": {"state": "no", "value": ["unit"]}, "failure": {"state": "yes", "value": {"why": "own", "checks": ["unit"]}}}
    for state in ("yes", "pending"):
        facts = item(mod, PULL, {**red, "main_red": {"state": state, "value": ["unit"], "since": stamp(LONG_AGO)}})
        got = mod.decide(facts, longest(), {}, NOW)
        assert (got["step"], got["fact"]) == ("wait", "main_red") and "no longest time" in got["reason"], got
    facts = item(mod, PULL, {**red, "main_red": {"state": "unknown", "value": "HTTP 502"}})
    # It says no since: the wait the board wrote is what it counts from.
    for ago, want in ((0, "wait"), (minutes - 1, "wait"), (minutes, "ask")):
        got = mod.decide(facts, longest(), written(mod, facts, "wait", NOW - datetime.timedelta(minutes=ago)), NOW)
        assert (got["step"], got["fact"]) == (want, "main_red"), (ago, got)
    got = mod.decide(facts, longest(), written(mod, facts, "ask", LONG_AGO), NOW)
    assert got["step"] == "wait" and "a person was asked" in got["reason"], got
    # A file that lacks it, or says a state there is not, tells no more.
    for one in (None, {"state": "perhaps", "since": stamp(LONG_AGO)}):
        facts["main_red"] = one
        assert mod.decide(facts, longest(), written(mod, facts, "wait", LONG_AGO), NOW)["step"] == "ask", one
    # A policy with no `unread` is one where it waits as before.
    facts["main_red"] = fact("unknown", "HTTP 502", LONG_AGO)
    assert mod.decide(facts, {k: v for k, v in longest().items() if k != "unread"}, {}, NOW)["step"] == "wait"


def test_a_decision_that_ended_in_a_wait_is_taken_again_at_once_and_only_once():
    """#2113: what it waited for is over once the rows before its own are
    passed, and only another decision changes it."""
    mod, minutes = table(), limit("decision", tried=True)[0]
    waited = {"decision": {"state": "pending", "value": "wait"}}
    facts = item(mod, PULL, waited)
    got = mod.decide(facts, longest(), {}, NOW)
    assert got["step"] == "decide" and "waited" in got["reason"], got
    # A wait the board wrote a minute ago, as the table gave before, holds nothing.
    assert mod.decide(facts, longest(), written(mod, facts, "wait", NOW), NOW)["step"] == "decide"
    # Taken, with the same answer: its time, then a person, once.
    for ago, want in ((0, "wait"), (minutes - 1, "wait"), (minutes, "ask")):
        got = mod.decide(facts, longest(), written(mod, facts, "decide", NOW - datetime.timedelta(minutes=ago)), NOW)
        assert (got["step"], got["fact"]) == (want, "decision"), (ago, got)
    got = mod.decide(facts, longest(), written(mod, facts, "ask", LONG_AGO), NOW)
    assert got["step"] == "wait" and "a person was asked" in got["reason"], got


@pytest.mark.parametrize("state,value", [("pending", None), ("pending", "elsewhere"), ("pending", ["wait"]), ("unknown", "wait")], ids=str)
def test_a_decision_that_did_not_end_in_a_wait_is_waited_for(state, value):
    """Not made yet, made to wait on another repository, or not read: no
    answer that a decision ended with here."""
    mod, minutes = table(), limit("decision")[0]
    for ago, want in ((0, "wait"), (minutes - 1, "wait"), (minutes, "decide")):
        facts = item(mod, PULL, {"decision": {"state": state, "value": value, "since": stamp(NOW - datetime.timedelta(minutes=ago))}})
        got = mod.decide(facts, longest(), {}, NOW)
        assert (got["step"], got["fact"]) == (want, "decision" if want == "wait" else None), (ago, got)


@pytest.mark.parametrize("name,now,step,why", [
    ("checks_finished", fact("pending", ["unit"]), "wait", None), ("required_started", fact("pending", ["pipeline"]), "wait", None),
    ("review", fact("pending"), "wait", None), ("verdict", fact("pending"), "wait", None), ("round_running", fact("yes", "https://x/actions/runs/1"), "wait", None),
    ("checks_green", fact("no", ["unit"]), "round", "checks")])
def test_a_decision_that_ended_in_a_wait_comes_after_what_it_may_wait_for(name, now, step, why):
    """A check that still runs, or a round, is waited for by its own name, and
    a red check is for a round: none of them is decided over."""
    mod = table()
    got = mod.decide({**item(mod, PULL, {"decision": {"state": "pending", "value": "wait"}}), name: now}, longest(), {}, NOW)
    assert (got["step"], got["why"], got["fact"]) == (step, why, name if step == "wait" else None), got


@pytest.mark.parametrize("name", ["model_limited", "rate_limited"])
@pytest.mark.parametrize("job,step", [("review", "review"), ("decision", "decide"), ("fix", "start"), (None, "start")])
def test_c9_a_limit_counts_from_its_reset_and_runs_the_job_it_stopped(name, job, step):
    mod = table()
    minutes, from_reset = limit(name)
    assert from_reset
    facts = item(mod, PULL, {})
    for after, want in ((-600, "wait"), (minutes - 1, "wait"), (minutes, step)):
        # The board wrote the wait long ago: the reset is what counts.
        facts[name] = fact("yes", {"reset": stamp(NOW - datetime.timedelta(minutes=after)), "job": job})
        got = mod.decide(facts, longest(), written(mod, facts, "wait", LONG_AGO), NOW)
        assert (got["step"], got["fact"]) == (want, name if want == "wait" else None), (after, got)
    # Tried since: its own longest time, from the try, then a person.
    tried = NOW - datetime.timedelta(minutes=minutes)
    assert mod.decide(facts, longest(), written(mod, facts, step, NOW - datetime.timedelta(minutes=5)), NOW)["step"] == "wait"
    got = mod.decide(facts, longest(), written(mod, facts, step, tried), NOW)
    assert (got["step"], got["fact"], got["since"]) == ("ask", name, stamp(tried)), got


def test_c9_what_changed_since_starts_again():
    """A step tried at another head, or with facts that said something else,
    is not one tried: nor is a person who was asked about that."""
    mod = table()
    facts = item(mod, PULL, {"review": {"state": "no", "value": {"risk": "low"}}})
    tried, asked = written(mod, facts, "round", LONG_AGO), written(mod, facts, "ask", LONG_AGO)
    assert mod.decide(facts, longest(), tried, NOW)["step"] == "review"
    assert mod.decide(facts, longest(), asked, NOW)["step"] == "wait"
    moved = {**facts, "head": {**facts["head"], "value": "f" * 40}}
    other = {**facts, "review": {**facts["review"], "value": {"risk": "high"}}}
    for now in (moved, other):
        for steps in (tried, asked):
            got = mod.decide(now, longest(), steps, NOW)
            assert (got["step"], got["why"]) == ("round", "review"), got


@pytest.mark.parametrize("name,state,step", [("review", "unknown", "review"), ("decision", "unknown", "decide"), ("decision", "pending", "decide"),
                                             ("checks_green", "unknown", "run-check"), ("merge_state", "unknown", "update")])
def test_c9_an_answer_missing_only_now_does_not_count_from_a_step_tried_before(name, state, step):
    """The step was taken at this head long ago and changed something: the
    facts say another thing now. An answer that first fails to come after that
    has its own longest time, whole, before the step is taken again; and so
    has one that was missing then, when any other fact changed."""
    mod = table()
    before = [item(mod, PULL, {}), item(mod, PULL, {name: {"state": state}, "fork": {"state": "yes"}})]
    facts = item(mod, PULL, {name: {"state": state}})
    for then in before:
        got = mod.decide(facts, longest(), written(mod, then, step, LONG_AGO), NOW)
        assert (got["step"], got["fact"], got["since"]) == ("wait", name, stamp(NOW)), got
        steps, minutes = written(mod, facts, "wait", NOW), limit(name)[0]
        for after, want in ((minutes - 1, "wait"), (minutes, step)):
            assert mod.decide(facts, longest(), steps, NOW + datetime.timedelta(minutes=after))["step"] == want, after


@pytest.mark.parametrize("name,value,step", [("decision", ("no", "person"), "decide"), ("review", ("pending",), "review"), ("checks_green", ("no", ["unit"]), "round"),
                                             ("merge_state", ("no", "behind"), "update")])
def test_c5_a_step_an_older_engine_tried_is_tried_again_under_a_newer_one(name, value, step):
    """The same head, the same facts: with the engine that tried it nothing
    more is done until its time is over; a newer one may mend it, and tries."""
    mod = table()
    facts = item(mod, PULL, {name: dict(zip(("state", "value"), value), since=stamp(LONG_AGO))})
    tried = written(mod, facts, step, NOW - datetime.timedelta(minutes=5))
    assert tried["engine"] == "e"
    assert mod.decide(facts, longest(), tried, NOW, "e")["step"] == "wait"
    assert mod.decide(facts, longest(), tried, NOW)["step"] == "wait", "with no engine told, a step tried is one tried"
    assert mod.decide(facts, longest(), tried, NOW, "newer")["step"] == step
    # Written by the newer one now: tried once under it too.
    assert mod.decide(facts, longest(), {**tried, "engine": "newer"}, NOW, "newer")["step"] == "wait"


def test_c5_a_newer_engine_asks_nobody_the_same_again():
    """A person asked about the same facts is not asked for each release: the
    newer engine's step is tried, and then it waits."""
    mod = table()
    for changed, step in (({"decision": {"state": "no", "value": "person"}}, "decide"), ({"decision": {"state": "pending", "since": stamp(LONG_AGO)}}, "decide"),
                          ({"dropped": {"state": "yes", "value": {"reason": "manual", "by": "ann"}, "since": stamp(LONG_AGO)}}, None)):
        facts = item(mod, PULL, changed)
        asked = written(mod, facts, "ask", LONG_AGO)
        assert mod.decide(facts, longest(), asked, NOW, "e")["step"] == "wait"
        got = mod.decide(facts, longest(), asked, NOW, "newer")
        assert got["step"] == (step or "wait"), got
        if step:
            again = {**written(mod, facts, step, LONG_AGO, asked), "engine": "newer"}
            got = mod.decide(facts, longest(), again, NOW, "newer")
        assert got["step"] == "wait" and "a person was asked" in got["reason"], got


def test_c7_a_round_for_a_conflict_has_the_time_a_round_takes():
    """GitHub has 15 minutes to say whether it merges; a round that resolves
    a conflict has as long as any round, and nobody is asked meanwhile."""
    mod, minutes = table(), longest()["tried"]["merge_state"]
    facts = item(mod, PULL, {"merge_state": {"state": "no", "value": "dirty"}})
    assert (mod.decide(facts, longest(), {}, NOW)["step"], mod.decide(facts, longest(), {}, NOW)["why"]) == ("round", "conflict")
    assert limit("merge_state")[0] == 15 and minutes == limit("round_running")[0]
    for ago, want in ((20, "wait"), (minutes - 1, "wait"), (minutes, "start")):
        began = NOW - datetime.timedelta(minutes=ago)
        got = mod.decide(facts, longest(), written(mod, facts, "round", began), NOW, "e")
        assert (got["step"], got["fact"]) == (want, "merge_state" if want == "wait" else None), (ago, got)
        assert "a person" not in got["reason"], got
        # While the board says that it runs, it is the round that is waited for.
        running = {**facts, "round_running": fact("yes", "https://x/actions/runs/1", began)}
        assert ago == minutes or (mod.decide(running, longest(), {}, NOW)["step"], mod.decide(running, longest(), {}, NOW)["fact"]) == ("wait", "round_running")
    # A state GitHub does not give is not waited for three hours.
    facts = item(mod, PULL, {"merge_state": {"state": "pending", "value": "unknown", "since": stamp(NOW - datetime.timedelta(minutes=15))}})
    assert mod.decide(facts, longest(), {}, NOW)["step"] == "update"


def test_c9_a_stop_holds_the_item_only_while_it_stands():
    """A person's label, or a stop of the engine's that stands: nobody is
    asked twice. One that is over lets the rows below answer."""
    mod = table()
    label = {"needs_human": {"state": "yes", "value": "x", "since": stamp(LONG_AGO)}}
    for state, value in (("no", None), ("no", "a person added it"), ("unknown", "HTTP 502"), ("yes", "what"), ("yes", None)):
        got = mod.decide(item(mod, PULL, {**label, "stop_over": {"state": state, "value": value, "since": stamp(NOW)}}), longest(), {}, NOW)
        assert (got["step"], got["fact"]) == ("wait", "needs_human" if state == "no" else "stop_over"), (state, value, got)
    for value in ("older", "limit", "setup"):
        assert mod.decide(item(mod, PULL, {**label, "stop_over": {"state": "yes", "value": value}}), longest(), {}, NOW)["step"] == "enqueue", value
    # Without the label, what could not be told of a stop holds nothing.
    assert mod.decide(item(mod, PULL, {"stop_over": {"state": "unknown", "value": "HTTP 502"}}), longest(), {}, NOW)["step"] == "enqueue"


def test_c5_the_command_asks_as_the_engine_it_is_of(tmp_path, monkeypatch):
    mod = table()
    # Its checkout's commit, or nothing where the tree is no checkout.
    assert re.fullmatch("([0-9a-f]{40})?", mod.facts_mod.engine_commit())
    monkeypatch.setattr(mod.facts_mod, "engine_commit", lambda: "here")
    facts = item(mod, PULL, {"decision": {"state": "no", "value": "person"}})
    (tmp_path / "facts.json").write_text(json.dumps(facts), encoding="utf-8")

    def step(by, *more):
        (tmp_path / "steps.json").write_text(json.dumps({**written(mod, facts, "decide", NOW), "engine": by}), encoding="utf-8")
        code, said = mod.decide_command([str(tmp_path / "facts.json"), "--steps", str(tmp_path / "steps.json"), "--now", stamp(NOW), *more], None)
        return code, json.loads(said)["step"]
    assert [step("here"), step("0ld"), step("0ld", "--engine", "0ld")] == [(0, "wait"), (0, "decide"), (0, "wait")]


def test_c9_how_many_rounds_are_done_starts_nothing_again():
    """A round counts itself: only whether one is left is in the digest, or
    the round after it would look like the first."""
    mod = table()
    facts = item(mod, PULL, {"review": {"state": "no", "value": {"risk": "low"}}, "rounds": {"state": "yes", "value": {"done": 1, "cap": 5}}})
    after = {**facts, "rounds": fact("yes", {"done": 2, "cap": 5}), "runs": fact("yes", {"done": 4, "cap": 5})}
    assert mod.decide(after, longest(), written(mod, facts, "round", LONG_AGO), NOW)["step"] == "review"
    assert mod.digest({**after, "rounds": fact("no", {"done": 5, "cap": 5})}) != mod.digest(after)


def test_c9_when_it_was_read_and_why_a_read_failed_start_nothing_again():
    mod = table()
    facts = item(mod, PULL, {"review": {"state": "unknown", "value": "HTTP 502"}})
    steps = written(mod, facts, "wait", NOW - datetime.timedelta(minutes=limit("review")[0]))
    later = {name: {**one, "at": "2027-01-01T00:00:00Z"} for name, one in facts.items()}
    later["review"]["value"] = "HTTP 504"
    assert mod.digest(later) == mod.digest(facts)
    assert mod.decide(later, longest(), steps, NOW)["step"] == "review"


def test_c9_nothing_is_pushed_to_a_branch_that_is_not_the_autopilots():
    mod = table()
    facts = item(mod, PULL, {"autopilots": {"state": "no"}, "infra_failed": {"state": "yes", "since": stamp(LONG_AGO)}})
    assert mod.decide(facts, longest(), {}, NOW)["step"] == "ask"
    facts["autopilots"] = fact("yes")
    assert mod.decide(facts, longest(), {}, NOW)["step"] == "start"


@pytest.mark.parametrize("draft", ["yes", "no"])
@pytest.mark.parametrize("state", ["dirty", "behind"])
def test_c9_nothing_is_pushed_to_a_branch_a_round_works_on(state, draft):
    """Behind its base or in conflict, a draft or ready: with a round on it,
    or none that could be read, it waits for the round. A draft only behind,
    with no round, is brought in step, as the sweep does (#563)."""
    mod = table()
    changed = {"merge_state": {"state": "no", "value": state}, "draft": {"state": draft}}
    for running in ("yes", "pending", "unknown"):
        got = mod.decide(item(mod, PULL, {**changed, "round_running": {"state": running}}), longest(), {}, NOW)
        assert (got["step"], got["fact"]) == ("wait", "round_running"), (running, got)
    if state == "behind":
        assert mod.decide(item(mod, PULL, changed), longest(), {}, NOW)["step"] == "update"


def test_c9_a_pull_request_of_somebody_else_asks_only_for_a_workflow_that_did_not_start():
    """One that is not the autopilot's has one step of the engine's: a workflow
    its base requires and GitHub did not start runs again, and then a person
    finds why, as nothing is pushed to its branch. Its merge state, its checks,
    its review and its decision, unread, are neither a wait nor a question."""
    mod = table()
    others = {"autopilots": {"state": "no"}}
    for name in ("merge_state", "checks_finished", "checks_green", "review", "decision", "queued", "dropped"):
        facts = item(mod, PULL, {**others, name: {"state": "unknown", "value": "HTTP 502", "since": stamp(LONG_AGO)}})
        assert mod.decide(facts, longest(), {}, NOW)["step"] == "none", name
    for state in ("no", "pending", "unknown"):
        facts = item(mod, PULL, {**others, "required_started": {"state": state}})
        assert [got["step"] for got in climb(mod, facts, "required_started")] == ["run-check", "ask", "wait"], state


@pytest.mark.parametrize("now", [None, "", "soon", 3], ids=repr)
def test_c9_a_now_that_is_no_time_is_refused_whatever_the_step(now):
    """Said at once and by name, not only where a wait would count from it."""
    mod = table()
    for changed in ({}, {"review": {"state": "pending"}}):
        with pytest.raises(ValueError, match="`now` is no time"):
            mod.decide(item(mod, PULL, changed), longest(), {}, now)


def test_c9_a_key_with_no_time_or_nothing_known_in_it_counts_from_now():
    mod = table()
    facts = item(mod, PULL, {"review": {"state": "pending"}})
    good = written(mod, facts, "review", LONG_AGO)
    assert mod.decide(facts, longest(), good, NOW)["step"] == "ask"
    for steps in (None, [], {"step": "review"}, {**good, "at": "soon"}, {**good, "at": None}):
        got = mod.decide(facts, longest(), steps, NOW)
        assert (got["step"], got["fact"], got["since"]) == ("wait", "review", stamp(NOW)), (steps, got)
