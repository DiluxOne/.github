"""#1486: a pull request that waits on a person, or whose issue is no
longer accepted, does not hold the engine's core (C2), and the silent-end
retries are counted from the pull request's own comments (C3). Uses
`core_others`, `core_busy` and the run end's pure helpers, with gh stood in."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = [".github/workflows/"]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_issue_1486", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pull(n, issue, draft, labels=()):
    return {"number": n, "isDraft": draft, "files": [{"path": ".github/workflows/autopilot.yml"}],
            "labels": [{"name": l} for l in labels],
            "closingIssuesReferences": [{"number": issue}], "author": {"login": "dilux-bot"}}


def weigh(ap, monkeypatch, prs, issue_labels=("accepted",)):
    monkeypatch.setattr(ap.org, "core_key", lambda f, core: "core" if str(f).startswith(".github/workflows/") else None)
    written = []

    def read(*args):
        return json.dumps({"labels": [{"name": l} for l in issue_labels], "state": "OPEN"})

    got = ap.core_others("o/r", prs, read=read, blocked_of=lambda repo, n: [],
                         board_of=lambda repo, n: ({}, True), write=lambda repo, n, **k: written.append((n, k)),
                         lanes=["lane:adopt"])
    return got, ap.core_busy([".github/workflows/x.yml"], CORE, got), written


def test_c2_the_oldest_core_pull_request_labelled_needs_human_does_not_hold_it(monkeypatch):
    ap = autopilot()
    for draft in (True, False):
        got, busy, written = weigh(ap, monkeypatch, [pull(1473, 1400, draft, ["autopilot", "needs-human"])])
        # The waiting issue starts: nothing holds the core.
        assert busy == 0, (draft, got)
        # Nothing is written on its board: once a person answers and
        # needs-human comes off, it takes its old place again.
        assert written == [] and got[0]["released"] is False, (draft, got, written)


def test_c2_without_needs_human_it_still_holds_it(monkeypatch):
    ap = autopilot()
    for draft in (True, False):
        got, busy, _ = weigh(ap, monkeypatch, [pull(1473, 1400, draft, ["autopilot"])])
        assert busy == 1473, (draft, got)


def test_c2_a_newer_one_still_holds_it_when_the_oldest_waits_on_a_person(monkeypatch):
    ap = autopilot()
    got, busy, _ = weigh(ap, monkeypatch, [pull(1473, 1400, True, ["needs-human"]), pull(1480, 1477, True)])
    assert busy == 1480, got


def test_c2_a_ready_pull_request_whose_issue_is_not_accepted_lets_go(monkeypatch):
    # The maintainer's answer on #1486: draft or not, an open pull request
    # whose issue is no longer accepted does not hold the core.
    ap = autopilot()
    got, busy, written = weigh(ap, monkeypatch, [pull(1473, 1400, False)], issue_labels=())
    assert busy == 0, got
    assert written == [(1400, {"core_released": True})]
    # Its issue accepted again, or a lane's: it holds as before.
    for labels in (("accepted",), ("lane:adopt",)):
        assert weigh(ap, monkeypatch, [pull(1473, 1400, False)], issue_labels=labels)[1] == 1473


def streak_of(ap, board, comments):
    """The run end's count of silent ends in a row: the board's and the
    pull request's own retries, the higher."""
    assert hasattr(ap, "silent_streak"), "the run end does not count the retries already made on the pull request"
    return ap.silent_streak(board, comments)


def comment(ap, body, at, login="dilux-bot"):
    return {"author": {"login": login}, "body": body, "createdAt": at}


def retried_twice(ap):
    """Two silent ends retried, with an unfinished draft's end and a
    pre-pr round's between them: neither went to a person, and both
    cleared the board's streak."""
    return [comment(ap, ap.retry_comment("It ended once.", "https://github.com/o/r/actions/runs/1", n=1), "2026-12-21T10:00:00Z"),
            comment(ap, ap.UNFINISHED + "\nThe draft is not finished.", "2026-12-21T11:00:00Z"),
            comment(ap, ap.retry_comment("It ended twice.", "https://github.com/o/r/actions/runs/2", n=1), "2026-12-21T12:00:00Z"),
            comment(ap, ap.PREPR_MARK + "\nmake pre-pr failed.", "2026-12-21T13:00:00Z")]


def test_c3_two_retries_already_made_stop_the_third_and_the_comment_says_so():
    ap = autopilot()
    comments = retried_twice(ap)
    # The board's streak was cleared by the ends between them.
    streak = streak_of(ap, {}, comments)
    assert streak == 2
    v = ap.end_verdict("fix", 1840, True, False, 0, 3, False, 1, 10, silent_streak=streak, rounds_left=True)
    assert v == "silent"
    tried = ap.retries_tried(comments, streak)
    assert [t["run"] for t in tried] == ["https://github.com/o/r/actions/runs/1", "https://github.com/o/r/actions/runs/2"]
    body = ap.silent_comment("It ended a third time.", "https://github.com/o/r/actions/runs/3", tried=tried)
    assert "retried it 2 times" in body and "no other retry starts" in body
    assert "runs/1" in body and "runs/2" in body and "runs/3" in body


def test_c3_one_retry_made_still_retries():
    ap = autopilot()
    comments = retried_twice(ap)[:2]
    streak = streak_of(ap, {}, comments)
    assert streak == 1
    assert ap.end_verdict("fix", 1840, True, False, 0, 3, False, 1, 10, silent_streak=streak, rounds_left=True) == "retry"


def test_c3_an_end_that_went_to_a_person_starts_the_count_again():
    ap = autopilot()
    for mark in ("STOP", "SILENT", "CAP", "ASK"):
        comments = retried_twice(ap) + [comment(ap, getattr(ap, mark) + "\nA person has it.", "2026-12-21T14:00:00Z")]
        assert streak_of(ap, {}, comments) == 0, mark
        assert ap.retries_tried(comments) == [], mark


def test_c3_only_the_bots_retries_count_and_the_higher_count_wins():
    ap = autopilot()
    forged = [comment(ap, ap.retry_comment("x", "", n=1), "2026-12-21T10:00:00Z", login="someone")] * 3
    assert streak_of(ap, {}, forged) == 0
    # The board's count, when higher, still holds.
    assert streak_of(ap, {"silent_streak": 2}, []) == 2
    assert streak_of(ap, {"silent_streak": "x"}, []) == ap.SILENT_RETRIES
