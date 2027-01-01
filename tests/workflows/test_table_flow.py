"""#2030 C6, and the whole flow across the parts of #1984: the real reader
(scripts/facts.py), table (step_table.py) and carrier (step_run.py) over one
GitHub in memory. An open pull request whose board was written before the
switch has its step from its facts: what today's passes remembered on it holds
nothing, and nobody is asked again for something already answered. And an
issue goes from its acceptance to the merge queue, out of it and back, each
step once, with nobody asked."""
import datetime
import functools
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_github import board_comment, comment, issue, pull, review_comment, seals, sha  # noqa: E402
from test_table_one_step import BODY, MARK, MERGES, REPO, START, Item, running  # noqa: E402
import test_table_switch as switch  # noqa: E402

FIELDS = yaml.safe_load((ROOT / "tests/table/retired.yml").read_text(encoding="utf-8"))["fields"]
ENGINE_OF_THEN = "d" * 40
ASKED = "asks a person"


def old_board(head, **more):
    """A pull request's board as today's code leaves it: each memory of a try
    at this head and engine, a stop's record, the counts, and MORE."""
    tried = {one: ENGINE_OF_THEN if one.endswith("_ref") else head for one in FIELDS}
    return {**tried, "rereview": f"{head}:text", "rereview_ran": f"{head}:text", "rate_limited_rerun": "1767225600", "conflict_rounds": 2, "rounds": 2, "runs": [{"n": 1, "free": False}],
            "waits": {"role": "a maintainer", "what": "merge it", "step": "a merge@x"}, "mentioned": ["a merge@x"], **more}


def old(monkeypatch, board=None, comments=(), one=None, **more):
    """That pull request, #2, of an accepted issue, #1."""
    head = sha(2)
    world = pull(2, **{"labels": ["autopilot"], "closes": [1], "comments": [review_comment(head), *comments, board_comment(old_board(head, **(board or {})), "PullRequest")], **more})
    item = Item(monkeypatch, one or issue(1, labels=["accepted"], body=BODY), [world], seals=seals(1, BODY))
    item.number = 2
    return item


def bodies(item, number=2):
    return [c["body"] for c in item.fake.item(REPO, number)["comments"]]


DECIDED = {"decision": "merge", "decision_head": sha(2), "decision_ref": ENGINE_OF_THEN}
RED = [{"name": "unit", "status": "COMPLETED", "conclusion": "FAILURE", "suite": {"created": "2026-12-31T11:00:00Z"}}]
OLD_RED = [{**RED[0], "suite": {"created": "2026-11-01T00:00:00Z"}}]
# What the pull request is, its board from before, and what its facts ask for.
BEFORE = {
    "decided, and green": ({}, DECIDED, "enqueue", lambda item: item.done == MERGES),
    "its decision asked a person": ({}, {"decision": "person", "decision_head": sha(2), "person_merges": "x", "person_merges_head": sha(2)}, "decide", lambda item: item.done == [("decide", 2)]),
    # A board older than the key that names the head a decision ended at.
    "the same, with no `decision_head`": ({}, {"decision": "person", "person_merges": "x", "person_merges_head": sha(2)}, "decide", lambda item: item.done == [("decide", 2)]),
    "its merge failed": ({}, {"decision": "failed", "merge_failed": "x", "merge_failed_head": sha(2)}, "decide", lambda item: item.done == [("decide", 2)]),
    "behind": ({"merge_state": "BEHIND"}, DECIDED, "update", lambda item: item.acts == [f"expected_head_sha={sha(2)}"]),
    "in conflict": ({"merge_state": "DIRTY"}, DECIDED, "round", lambda item: item.asked == [(1, {"catchup": True})]),
    "a red check": ({"checks": RED}, DECIDED, "round", lambda item: item.asked[0][1]["red_checks"] == [{"check": "unit"}]),
    # GitHub runs nothing again past 30 days, and the branch is up to date.
    "a red check too old to run again": ({"checks": OLD_RED}, DECIDED, "update", lambda item: item.done == [("a new head", 2)] and item.acts == []),
}


@pytest.mark.parametrize("what", BEFORE)
def test_c6_its_step_comes_from_its_facts_whatever_was_tried_before(monkeypatch, what):
    more, board, step, acted = BEFORE[what]
    item = old(monkeypatch, board, **more)
    was = item.fake.board(REPO, 2)
    assert item.sweep() == 0
    assert item.key["step"] == step and acted(item), (item.key, item.acts, item.asked, item.done)
    # The rest of the board is as it was, and nobody is asked.
    now = item.fake.board(REPO, 2)
    assert {k: v for k, v in now.items() if k not in ("steps", "sha256")} == {k: v for k, v in was.items() if k != "sha256"}
    assert item.questions == [] and "needs-human" not in item.fake.labels(REPO, 2)


def test_c6_a_wait_of_then_is_a_wait_of_now(monkeypatch):
    item = old(monkeypatch, {"decision": "wait", "check_wait": ["unit"], "check_wait_head": sha(2)}, checks=running("unit"))
    assert item.sweep() == 0 and item.key["step"] == "wait" and item.done == item.asked == item.questions == []


STOPPED = comment("<!-- dx-autopilot-stop -->\nIt stopped: which of the two?")
ANSWERED = comment("The first one.", by="boss")


def test_c6_what_a_person_has_stays_theirs_and_is_asked_once(monkeypatch):
    """Stopped before the switch, its question not answered yet."""
    item = old(monkeypatch, {"stop_kind": "agent", "stop_head": sha(2)}, comments=[STOPPED], merge_state="DIRTY")
    item.fake.set_label(REPO, 2, "needs-human")
    before = len(bodies(item))
    for after in (0, 300, 50000):
        assert item.sweep(after) == 0
    assert len(bodies(item)) == before and item.asked == [], "it was asked already: no second question, no round over it"


def test_c6_once_answered_it_goes_on_and_nobody_is_asked_again(monkeypatch):
    item = old(monkeypatch, {"stop_kind": "agent", "stop_head": sha(2)}, comments=[STOPPED, ANSWERED], merge_state="DIRTY")
    assert item.sweep() == 0 and item.asked == [(1, {"catchup": True})]
    assert not [b for b in bodies(item) if ASKED in b]


def stopped(monkeypatch, board, *comments, **more):
    """One the engine stopped at 09:00, before the switch."""
    item = old(monkeypatch, {"stop_head": sha(2), **board}, comments=comments, **more)
    item.stop(2)
    return item


PERSON = {"decision": "person", "decision_head": sha(2)}


def test_c6_a_stop_of_an_older_engine_is_decided_again_with_its_label_off(monkeypatch):
    """With `needs-human` on, the run or the decision the step asks for stays out."""
    item = stopped(monkeypatch, {"stop_kind": "g7", "stop_ref": ENGINE_OF_THEN, **PERSON}, comment("<!-- dx-autopilot-stop -->\nG7 refused it."))
    item.ap.decision_redo = lambda repo, n, head: item.done.append(("decide", list(item.fake.labels(repo, n)))) or ("rerun", "7")
    assert item.sweep() == 0 and item.done == [("decide", ["autopilot"])]
    assert "stop_kind" not in item.fake.board(REPO, 2) and item.questions == []


def test_c6_that_step_fails_and_the_stop_is_as_it_was(monkeypatch):
    item = stopped(monkeypatch, {"stop_kind": "g7", "stop_ref": ENGINE_OF_THEN, **PERSON}, comment("<!-- dx-autopilot-stop -->\nG7 refused it."))
    redo, item.ap.decision_redo = item.ap.decision_redo, lambda *args: ("refused", "HTTP 403")
    assert item.sweep() == 0 and "needs-human" in item.fake.labels(REPO, 2) and item.fake.board(REPO, 2)["stop_ref"] == ENGINE_OF_THEN
    item.ap.decision_redo = redo
    assert item.sweep(60) == 0 and item.done == [("decide", 2)] and "needs-human" not in item.fake.labels(REPO, 2)


REPLY = comment("The first one.", by="boss", when="2026-12-31T11:00:00Z")


def refused_once(item):
    """The next continue is refused, and only that one."""
    real = item.ap.ask_continue

    def refused(*args, **more):
        item.ap.ask_continue = real
        raise RuntimeError("HTTP 502")
    item.ap.ask_continue = refused


@pytest.mark.parametrize("fails", [False, True])
def test_c6_an_answer_whose_event_was_lost_gets_its_round(monkeypatch, fails):
    """The round reads it from the board (#1009), even one asked for an hour
    later: the label back on is newer than the answer."""
    item = stopped(monkeypatch, {"stop_kind": "agent", **DECIDED}, {**STOPPED, "at": "2026-12-31T09:00:00Z"}, REPLY)
    if fails:
        refused_once(item)
        assert item.sweep() == 0 and item.asked == [] and "needs-human" in item.fake.labels(REPO, 2)
    assert item.sweep(60) == 0 and item.asked == [(1, {})] and "needs-human" not in item.fake.labels(REPO, 2)
    assert item.fake.board(REPO, 2)["answered_stop"] == REPLY["at"] and item.questions == []


@pytest.mark.parametrize("fails", [False, True])
def test_c6_an_answer_on_an_issue_starts_it(monkeypatch, fails):
    item = Item(monkeypatch, issue(1, labels=["accepted"], body=BODY, comments=[{**STOPPED, "at": "2026-12-31T09:00:00Z"}, REPLY]), seals=seals(1, BODY))
    item.stop(1)
    if fails:
        refused_once(item)
        assert item.sweep() == 0 and item.asked == []
    assert item.sweep(60) == 0 and item.asked == [(1, {})] and "needs-human" not in item.fake.labels(REPO, 1)


def test_c6_an_answer_stays_said_while_another_step_is_taken(monkeypatch):
    """A workflow that did not start comes first, and reads no answer."""
    item = stopped(monkeypatch, {"stop_kind": "agent"}, {**STOPPED, "at": "2026-12-31T09:00:00Z"}, REPLY, suites=[{"path": "a.yml", "conclusion": "STARTUP_FAILURE"}])
    item.fake.world[REPO]["rules"] = [{"workflows": ["a.yml"]}]
    item.ap.sweep_required_start = lambda repo, only: item.done.append(("run-check", only)) or []
    assert item.sweep() == 0 and item.done == [("run-check", 2)] and "needs-human" in item.fake.labels(REPO, 2) and item.asked == []
    item.fake.item(REPO, 2)["suites"] = [{"path": "a.yml"}]
    assert item.sweep(60) == 0 and item.asked == [(1, {})]


def test_c6_a_question_over_a_stop_that_is_over_is_asked_once(monkeypatch):
    """Its label goes on anew: the answer to that stop is not this one's."""
    item = stopped(monkeypatch, {"stop_kind": "agent"}, {**STOPPED, "at": "2026-12-31T09:00:00Z"}, REPLY, queued="2026-12-31T12:00:00Z")
    # Answered, and in the queue for longer than it may be.
    real = item.ap.gh
    item.ap.gh = lambda *args, **more: item.stop(2, when=item.mod.facts_mod.stamp(item.now)) if "--add-label" in args else real(*args, **more)
    for after in (0, 200, 400, 50000):
        assert item.sweep(after) == 0
    assert len(item.questions) == 1 and item.asked == [] and "needs-human" in item.fake.labels(REPO, 2)
    # Answered in words, it goes on.
    item.fake.item(REPO, 2).update(queued=None)
    item.fake.item(REPO, 2)["comments"].append(item.fake._comment(comment("Go on.", by="boss", when="2027-02-10T00:00:00Z")))
    assert item.sweep(60000) == 0 and item.asked == [(1, {})]


def test_c6_a_question_holds_whatever_older_stops_left(monkeypatch):
    """Its last stop was for GitHub's limit, long over: the facts say that of
    the question's own label too, which no step takes off."""
    item = old(monkeypatch, PERSON, comments=[comment("<!-- dx-autopilot-stop -->\ngh: API rate limit exceeded (HTTP 403)")])
    for after in (0, 200, 400, 50000):
        assert item.sweep(after) == 0
    assert item.done == [("decide", 2)] and len(item.questions) == 1 and "needs-human" in item.fake.labels(REPO, 2)
    assert item.facts(50000)["stop_over"]["value"] in ("limit", "setup")


@pytest.mark.parametrize("why", ["second review missing: it is asked for x, and no second review read this head: it runs at the head", "the description changed after the review"])
def test_c6_a_decision_that_lacked_a_review_gets_it_once_and_nobody_is_asked_to_merge(monkeypatch, why):
    item = old(monkeypatch, {**PERSON, "person_merges": why, "person_merges_head": sha(2)})
    assert item.sweep() == 0 and item.done == [("review", 2)]
    # The review ran, and the decision merges it.
    item.fake.set_board(REPO, 2, decision="merge", person_merges=None, person_merges_head=None)
    assert item.sweep(60) == 0 and item.done == [("review", 2), *MERGES] and item.questions == []
    # Said of another head, it is the decision's again.
    item = old(monkeypatch, {**PERSON, "person_merges": why, "person_merges_head": sha(8)})
    assert item.sweep() == 0 and item.done == [("decide", 2)]


def test_c6_an_acceptance_it_waited_for_starts_it_once(monkeypatch):
    item = old(monkeypatch, {**PERSON, "waits": {"role": "a maintainer", "what": "add `accepted`", "step": "an acceptance@x"}})
    assert item.sweep() == 0 and item.asked == [(1, {})] and "waits" not in item.fake.board(REPO, 2)
    item.fake.set_label(REPO, 1, "autopilot:continue", on=False)
    assert item.sweep(60) == 0 and item.asked == [(1, {})] and item.done == [("decide", 2)], "then its own step"


def test_c6_a_question_still_open_on_its_issue_holds_it_and_one_answered_does_not(monkeypatch):
    for waiting in (True, False):
        one = issue(1, labels=["accepted"], body=BODY, comments=[board_comment({"asked": "2026-12-30T12:00:00Z"} if waiting else {"answered": True}), comment("<!-- dx-autopilot-ask -->\nWhich?")])
        item = old(monkeypatch, DECIDED, one=one, merge_state="DIRTY")
        for after in (0, 1000):
            assert item.sweep(after) == 0
        assert bool(item.asked) is not waiting
        assert not waiting or not [b for n in (1, 2) for b in bodies(item, n) if ASKED in b], "nobody is asked while it waits for the answer"


def test_c6_a_claimed_issue_keeps_the_engine_off_its_pull_request(monkeypatch):
    item = old(monkeypatch, DECIDED, one=issue(1, labels=["accepted", "claimed"], body=BODY))
    assert item.sweep() == 0 and item.done == [] and item.key == {}


# --- next-step, asked by the run that the step asked for -----------------------------------------

@functools.lru_cache(maxsize=1)
def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_flow", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def next_step(monkeypatch, capsys, item, state, engine="table", number=2):
    """`autopilot.py next-step` with STEP_ITEM, as prep and edit-start run it."""
    ap, mod = autopilot(), item.mod
    monkeypatch.setattr(mod.settings, "decision_engine", lambda repo: engine)
    monkeypatch.setattr(mod.facts_mod, "run_gh", item.gh)
    monkeypatch.setattr(mod, "clock", lambda: START)
    monkeypatch.setattr(ap, "_load", lambda name, path, real=ap._load: mod if name == "step_run" else real(name, path))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("STEP_ITEM", str(number))
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(state)))
    capsys.readouterr()
    assert ap.main(["next-step"]) == 0
    return json.loads(capsys.readouterr().out)


def prep_state(**pr):
    """What prep read of a ready pull request in which it found nothing."""
    return {"issue": {"state": "OPEN", "labels": []}, "lane": "checked below", "runs": 0,
            "pr": {"author_is_bot": True, "draft": False, "head": sha(2), "merge": "clean", "record": None, "labels": ["autopilot"], "body": "", "answered": False, **pr}}


@pytest.mark.parametrize("what,says", [
    ("in conflict", {"action": "merge-main", "how": "conflicted", "as": "fix"}), ("behind", {"action": "merge-main", "how": "clean", "as": "update"}),
    ("a red check", {"action": "fix", "as": "fix"}), ("a red check too old to run again", {"action": "wait", "for": "update", "who": "the engine"}), ("decided, and green", {"action": "wait", "for": "enqueue", "who": "the engine"})])
def test_c6_the_run_it_asked_for_is_told_the_same_step(monkeypatch, capsys, what, says):
    more, board, _, _ = BEFORE[what]
    item = old(monkeypatch, board, **more)
    item.sweep()
    # Its own key says the step was taken: the run is not told to wait for it.
    answer = next_step(monkeypatch, capsys, item, prep_state())
    assert answer.pop("why") and answer == says
    # In any other repository today's answer stands, and no fact is read.
    item.fake.fail("graphql", "failed")
    for engine in ("today", "compare"):
        assert next_step(monkeypatch, capsys, item, prep_state(merge="behind"), engine)["as"] == "update"


@pytest.mark.parametrize("state", [prep_state(answered=True), prep_state(lost_round=1), prep_state(silent_retry=sha(2)), prep_state(refusal_fix_head=sha(2)), prep_state(respec_head=sha(2)),
                                   prep_state(description_mismatch=True), prep_state(draft=True, body="- [ ] C1: x")])
def test_c6_what_no_fact_says_keeps_todays_answer(monkeypatch, capsys, state):
    item = old(monkeypatch, DECIDED)
    assert next_step(monkeypatch, capsys, item, state) == autopilot().next_step(state)


def test_c6_a_fact_the_runs_token_cannot_read_is_none_and_the_sweep_has_the_step(monkeypatch, capsys):
    """ASSUME-03: with no `statuses: read` a private repository's checks are
    unread, so the review's end leaves the step; the run asked for later reads
    the head itself."""
    item = old(monkeypatch, checks=RED)
    item.fake.fail("statusCheckRollup", "refused")
    said = item.run(at="review-end")
    assert (said["step"], said["done"]) == ("wait", False) and "left to the sweep" in said["reason"] and item.key == {}
    assert next_step(monkeypatch, capsys, item, prep_state(checks_failed=True))["as"] == "fix"
    item.fake.fail("statusCheckRollup", None)
    assert item.sweep(5) == 0 and len(item.asked) == 1


def edit_state(spec=False, may=True):
    return {"issue": {"state": "OPEN", "labels": [], "assignees": [], "blocked_by": []}, "repo": REPO, "lane": "human-issue", "may_start": [may, "off"], "seal": "match", "spec": spec, "prs": []}


def sealed(monkeypatch, *pulls):
    """An accepted issue with nothing in its way, and the PULLS there were."""
    return Item(monkeypatch, issue(1, labels=["accepted"], body=BODY), pulls, seals=seals(1, BODY))


def test_c6_an_edit_starts_an_issue_when_its_facts_do(monkeypatch, capsys):
    item = sealed(monkeypatch)
    ask = lambda state: next_step(monkeypatch, capsys, item, state, number=1)
    assert [ask(edit_state(spec))["action"] for spec in (False, True)] == ["spec", "draft"]
    assert "as" not in ask(edit_state(may=False)), "what the policy says is no fact"
    item.fake.fail("collaborators", "refused")
    assert ask(edit_state())["action"] == "wait", "who accepted it could not be read: nothing starts"


def test_c6_an_edit_starts_nothing_whose_pull_request_was_closed_unmerged(monkeypatch, capsys):
    item = sealed(monkeypatch, pull(2, labels=["autopilot"], closes=[1], closed="2026-12-31T00:00:00Z"))
    said = next_step(monkeypatch, capsys, item, edit_state(), number=1)
    assert (said["action"], said.get("for")) == ("wait", "closed_by_person")


def test_c6_an_edit_starts_nothing_over_a_dependency_no_fact_says(monkeypatch, capsys):
    """The relation is not the sealed one: `blocked` says no, today's reader says it."""
    item = sealed(monkeypatch)
    state = edit_state()
    state["issue"]["blocked_by"] = [{"ref": "", "why": "changed", "name": "its dependencies"}]
    said = next_step(monkeypatch, capsys, item, state, number=1)
    assert (said["action"], said.get("for")) == ("wait", "dependency")


def test_c6_a_run_that_a_start_asked_for_does_what_today_says(monkeypatch, capsys):
    """Of a pull request `start` says no more than that a run goes on."""
    item = old(monkeypatch, {**PERSON, "waits": {"step": "an acceptance@x"}})
    state = prep_state(checks_failed=True)
    assert next_step(monkeypatch, capsys, item, state) == autopilot().next_step(state)


def test_c6_the_two_callers_name_the_item():
    import steps
    assert 'STEP_ITEM="$PR" python3 .dx-central/scripts/autopilot.py next-step' in steps.step("autopilot.yml", "what", job="prep")["run"]
    assert 'STEP_ITEM="$NUMBER" python3 .dx-central/scripts/autopilot.py next-step' in steps.step("issue-triage.yml", "step", job="edit-start")["run"]


# --- a start and its dependencies -----------------------------------------------------------------

def test_a_relation_that_could_not_be_written_starts_nothing_in_the_same_sweep(tmp_path, monkeypatch, capsys):
    """The sweep's two steps, one after the other, on an accepted issue whose
    blocker is only a mark of #1347 in its G1 comment (#1363 C9)."""
    item = Item(monkeypatch, issue(1, labels=["accepted"], body=BODY, comments=[comment(MARK)]), [issue(7)], seals=seals(1, BODY))
    # "Start a missed one": GitHub refuses the link, and the mark stays.
    ran = switch.start(tmp_path / "refused", monkeypatch, "table", G1=MARK, EXIT="2")
    assert ran.code == 0 and [c[0] for c in ran.of("depends.py")] == ["migrate"] and switch.writes(ran) == [], ran.stdout + ran.stderr
    assert "its #1347 marks could not be written as its relation; it is not started" in ran.stdout
    # "Carry out the table's step": what the warning says is so, hour after hour.
    for after in (0, 60, 50000):
        assert item.sweep(after) == 0
        assert f"{REPO}#1: start, not carried out: not now: " in capsys.readouterr().out
    assert item.asked == item.questions == [] and item.key == {}
    # Written by a later sweep: the relation holds it, until #7 is done.
    one = item.fake.item(REPO, 1)
    one["comments"][0]["body"] = MARK.replace("<!-- dx-depends: #7 -->\n", "")
    one["blocked_by"] = [{"number": 7}]
    assert item.sweep(50060) == 0 and item.asked == [] and item.key["step"] == "wait"
    one["blocked_by"] = [{"number": 7, "closed": True, "reason": "COMPLETED"}]
    assert item.sweep(50120) == 0 and item.asked == [(1, {})]


def test_a_relation_that_could_not_be_guarded_starts_nothing_in_the_same_sweep(tmp_path, monkeypatch):
    item = Item(monkeypatch, issue(1, labels=["accepted"], body=BODY), seals=seals(1, BODY))
    ran = switch.start(tmp_path, monkeypatch, "table", EXIT="2")
    assert ran.code == 0 and [c[0] for c in ran.of("depends.py")] == ["guard"] and "could not be guarded; its start waits" in ran.stdout, ran.stdout + ran.stderr
    # Somebody who does not decide here took a blocker off, and it could not be put back.
    item.ap.blockers = lambda repo, number: [{"ref": "", "why": "changed", "name": "its dependencies"}]
    for after in (0, 60):
        assert item.sweep(after) == 0 and item.asked == item.questions == [] and item.key == {}
    item.ap.blockers = lambda repo, number: []
    assert item.sweep(120) == 0 and item.asked == [(1, {})]


# --- the whole flow -------------------------------------------------------------------------------

def test_the_whole_flow_from_the_acceptance_to_the_queue_out_of_it_and_back(monkeypatch):
    """An hourly sweep, and between two of them what GitHub and the runs do."""
    item = Item(monkeypatch, issue(1, labels=["accepted"], body=BODY, events=[{"on": True, "label": "accepted", "by": "boss", "at": "2026-12-31T10:00:00Z"}]))
    world, pulls = item.fake.world[REPO], {}
    item.ap.queue_answer = lambda repo, number, one, bot: item.ask_continue(repo, one, queue=True) or (True, "asked")
    clock = [0]

    def now(*names, **done):
        """The checks, those that run begun this hour."""
        return [{**c, "startedAt": item.mod.facts_mod.stamp(START + datetime.timedelta(minutes=clock[0]))} for c in running(*names, **done)]

    def hour():
        clock[0] += 60
        before = len(item.asked), len(item.done), len(item.acts)
        assert item.sweep(clock[0]) == 0
        return item.asked[before[0]:], item.done[before[1]:], item.acts[before[2]:]
    nothing = ([], [], [])
    # Accepted two hours ago, and its job never wrote the seal: the engine does.
    assert hour() == ([], [("seal", 1)], [])
    world["seals"].update(seals(1, BODY))
    # Sealed: it starts, once. Its run takes the continue, and opens the draft.
    assert hour() == ([(1, {})], [], [])
    item.busy = ["77"]
    assert hour() == nothing
    item.fake.set_label(REPO, 1, "autopilot:continue", on=False)
    pulls[2] = world["items"][2] = pull(2, labels=["autopilot"], closes=[1], draft=True)
    pulls[2]["comments"] = [item.fake._comment(board_comment({"runs": [{"n": 1}]}, "PullRequest"))]
    assert hour() == nothing
    # Ready, and the review blocks it: the review's end asks for the round.
    item.busy = []
    pulls[2].update(draft=False, checks=now("review / Claude review", tests="SUCCESS"))
    assert hour() == nothing
    pulls[2]["checks"] = now("autopilot-fix / Autopilot (fix) · may it run · #2", tests="SUCCESS")
    pulls[2]["comments"].append(item.fake._comment(review_comment(sha(2), blocking=True)))
    assert item.run(clock[0] + 5, number=2, at="review-end")["done"] is True and item.asked[-1] == (1, {})
    assert hour() == nothing, "it is not asked twice"
    # The round pushed, and main moved on: the branch is brought up to it.
    item.fake.set_label(REPO, 1, "autopilot:continue", on=False)
    pulls[2].update(head=sha(20), checks=None, merge_state="BEHIND")
    assert hour() == ([], [], [f"expected_head_sha={sha(20)}"])
    # The review passes the new head, and the decision merges it there.
    pulls[2].update(head=sha(21), merge_state="CLEAN", checks=now("auto-merge / Auto-merge decision", tests="SUCCESS"))
    pulls[2]["comments"].append(item.fake._comment(review_comment(sha(21))))
    item.fake.set_board(REPO, 2, decision="merge", decision_head=sha(21))
    assert item.run(clock[0] + 5, number=2, at="merge-decision")["done"] is True and item.done[-2:] == MERGES
    pulls[2].update(queued="2026-12-31T22:00:00Z", checks=now(tests="SUCCESS"))
    assert hour() == nothing
    # The queue drops it for a check of its group: the queue's round.
    pulls[2].update(queued=None, queue=[{"type": "RemovedFromMergeQueueEvent", "reason": "failed_checks", "by": "github-merge-queue[bot]", "at": "2026-12-31T22:30:00Z"}])
    assert hour() == ([(1, {"queue": True})], [], [])
    # It is fixed, decided again, and merged.
    item.fake.set_label(REPO, 1, "autopilot:continue", on=False)
    pulls[2].update(head=sha(22), queue=[], comments=[*pulls[2]["comments"], item.fake._comment(review_comment(sha(22)))])
    item.fake.set_board(REPO, 2, decision="merge", decision_head=sha(22))
    assert hour() == ([], MERGES, [])
    pulls[2].update(closed="2027-01-01T02:00:00Z", merged=True)
    item.fake.item(REPO, 1)["closed"] = "2027-01-01T02:00:00Z"
    assert hour() == nothing
    assert not [b for n in (1, 2) for b in bodies(item, n) if ASKED in b] and "needs-human" not in item.fake.labels(REPO, 2), "nobody was asked"
    assert not set(FIELDS) & (set(item.fake.board(REPO, 1)) | set(item.fake.board(REPO, 2)))
