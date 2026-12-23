"""#1538 C3: while an autopilot pull request a person closed unmerged holds
its accepted issue (`closed_hold` on the board, written by the hourly sweep),
the board waits on the maintainer and says what lifts the hold, never on the
autopilot. scripts/waiting.py, no GitHub."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import receipts  # noqa: E402

HOLD = {"pr": 12, "at": "2026-12-20T01:21:00Z"}


def load():
    spec = importlib.util.spec_from_file_location("waiting_closed_hold", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def issue(state, labels=("accepted",), opened=0):
    body = "<!-- dx-board -->\nboard\n" + receipts.state_block(state)
    return {"__typename": "Issue", "number": 9, "url": "https://github.com/o/r/issues/9", "state": "OPEN",
            "repository": {"nameWithOwner": "o/r"}, "labels": {"nodes": [{"name": l} for l in labels]},
            "comments": {"totalCount": 1, "nodes": [{"author": {"login": "dilux-bot"}, "body": body, "createdAt": "2026-12-20T02:00:00Z"}]},
            "lastComments": {"nodes": []}, "timelineItems": {"nodes": []}, "closedByPullRequestsReferences": {"totalCount": opened}}


def test_c3_the_board_names_the_person_and_what_lifts_the_hold():
    waits = load().waits_of(issue({"closed_hold": HOLD}), ["boss"])
    assert waits.get("who") == ["boss"] and waits["role"] == "the maintainer"
    assert waits["url"] == "https://github.com/o/r/pull/12"
    assert "closed its autopilot pull request #12" in waits["what"]
    assert "`accepted`" in waits["what"] and "answer on this issue" in waits["what"]


def test_c3_a_person_is_asked_once_per_closed_pull_request():
    step = lambda hold: load().waits_of(issue({"closed_hold": hold}), ["boss"])["step"]
    assert step(HOLD) == step(dict(HOLD)) != step({"pr": 15, "at": "2026-12-23T00:00:00Z"})


def test_c3_it_comes_before_a_dependency():
    assert load().waits_of(issue({"closed_hold": HOLD, "dependency": "#7"}), ["boss"])["role"] == "the maintainer"


def test_what_is_not_held_waits_on_the_autopilot_as_before():
    w = load()
    for state, opened in (({}, 0), ({"closed_hold": HOLD}, 1), ({"closed_hold": "x"}, 0), ({"closed_hold": {"pr": "12"}}, 0)):
        assert w.waits_of(issue(state, opened=opened), ["boss"])["role"] == "the autopilot", (state, opened)
    # Not accepted: its acceptance is what it waits on.
    assert "accept it" in w.waits_of(issue({"closed_hold": HOLD}, labels=("awaiting-acceptance",)), ["boss"])["what"]


# #1563: the order of the question and the closed pull request's hold.
ASKED_BEFORE = "2026-12-19T02:16:30Z"
ASKED_AFTER = "2026-12-21T09:00:00Z"


def test_1563_c1_a_question_asked_before_the_close_gives_way_to_the_hold():
    w = load()
    for labels in (("accepted",), ("accepted", "autopilot:waiting")):
        waits = w.waits_of(issue({"asked": ASKED_BEFORE, "closed_hold": HOLD}, labels=labels), ["boss"])
        assert "closed its autopilot pull request #12" in waits["what"], labels
        assert "`accepted`" in waits["what"] and "answer on this issue" in waits["what"]
        assert waits["url"] == "https://github.com/o/r/pull/12"
        assert waits.get("who") == ["boss"] and waits["role"] == "the maintainer"
        assert waits["step"] == f"{w.CLOSED_HOLD}@{HOLD['at']}"
    assert w.hold_after_question({"asked": ASKED_BEFORE, "closed_hold": HOLD}) is True


def test_1563_c2_a_question_asked_after_the_close_still_waits_on_its_answer():
    w = load()
    after = getattr(w, "hold_after_question", None)
    assert after is not None, "the order lives in one helper"
    no_time = dict(HOLD)
    del no_time["at"]
    for state, labels in (({"asked": ASKED_AFTER, "closed_hold": HOLD}, ("accepted",)),
                          ({"asked": ASKED_BEFORE, "closed_hold": no_time}, ("accepted",)),
                          ({"asked": True, "closed_hold": HOLD}, ("accepted",)),
                          ({"closed_hold": HOLD}, ("accepted", "autopilot:waiting"))):
        assert after(state) is False, state
        waits = w.waits_of(issue(state, labels=labels), ["boss"])
        assert waits["what"] == "answer the autopilot's question", (state, labels)
        assert waits["role"] == "the maintainer" and waits["url"] == "https://github.com/o/r/issues/9"
    # Answered, the question no longer waits: the hold does.
    answered = w.waits_of(issue({"asked": ASKED_AFTER, "answered": True, "closed_hold": HOLD}), ["boss"])
    assert "closed its autopilot pull request #12" in answered["what"]
    # Not accepted, or a pull request already open: the question, as today.
    assert w.waits_of(issue({"asked": ASKED_BEFORE, "closed_hold": HOLD}, labels=("awaiting-acceptance",)), ["boss"])["what"] == "answer the autopilot's question"
    assert w.waits_of(issue({"asked": ASKED_BEFORE, "closed_hold": HOLD}, opened=1), ["boss"])["what"] == "answer the autopilot's question"
