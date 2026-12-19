"""#1346: the mention of the autopilot's question.

C3: `finish ask` posts the question, then, in the same run, runs the "whom
it waits on" step (waiting.py `update` → receipts.py `waits`, which makes
the one mention) for the pull request and for its issue: the mention is
there as the run that asks ends, not on the next event (on
DiluxOne/diluxone-users-wordpress#326 that event was the answer). A failure
there is a warning, never an undone question.
C4: a question a maintainer already answered (their comment after the
board's `asked`, or `answered` on the board) waits on nobody, so the board
written next adds no mention of it."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASKED = "2026-12-19T02:16:30Z"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def board_comment(wt, state):
    rc = wt._receipts()
    return {"author": {"login": wt.org.APP}, "body": f"{rc.BOARD}\nrows\n" + rc.state_block(state)}


def issue(wt, state, extra=()):
    nodes = [board_comment(wt, state)] + list(extra)
    return {"__typename": "Issue", "number": 7, "url": "https://github.com/o/r/issues/7", "state": "OPEN",
            "author": {"login": "alice"}, "repository": {"nameWithOwner": "o/r"},
            "labels": {"nodes": [{"name": "accepted"}]}, "comments": {"totalCount": len(nodes), "nodes": nodes},
            "timelineItems": {"nodes": []}}


# --- C3 ----------------------------------------------------------------------

class FakeWaiting:
    def __init__(self, calls, fail=False):
        self.calls, self.fail = calls, fail

    def update(self, repo, number, maintainers):
        self.calls.append(("waits", repo, number))
        if self.fail:
            raise RuntimeError("the board could not be written")


def test_c3_finish_ask_makes_the_mention_before_the_run_ends(monkeypatch, capsys):
    ap = load("autopilot_1346_c3", "scripts/autopilot.py")
    calls = []
    real_load = ap._load
    monkeypatch.setattr(ap, "_load", lambda name, file: FakeWaiting(calls) if file == "waiting.py" else real_load(name, file))
    monkeypatch.setattr(ap, "gh", lambda *a, input_text=None: calls.append(("gh",) + tuple(a)) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, number, **keys: calls.append(("board", number, keys)))
    monkeypatch.setattr(ap, "refresh_board", lambda repo, number: calls.append(("refresh", number)))
    for k, v in {"GITHUB_REPOSITORY": "o/r", "NUMBER": "7", "PR": "8"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("DX_IO", raising=False)
    assert ap.main(["finish", "ask", "1. this, 2. that; I recommend 1."]) == 0
    kinds = [c[0] for c in calls]
    asked_at = kinds.index("board")
    # A new question is not answered yet: a stale `answered` (one no run
    # counted) is cleared with it, so the question waits on the maintainers.
    keys = calls[asked_at][2]
    assert keys["asked"] and "answered" in keys and keys["answered"] is None
    commented = next(i for i, c in enumerate(calls) if c[0] == "gh" and "comment" in c)
    waits = [c for c in calls if c[0] == "waits"]
    # The pull request's and the issue's waits, after the question is posted.
    assert waits == [("waits", "o/r", 8), ("waits", "o/r", 7)]
    assert asked_at < commented < kinds.index("waits")

    # A failed waits update is a warning: the question stands.
    calls.clear()
    monkeypatch.setattr(ap, "_load", lambda name, file: FakeWaiting(calls, fail=True) if file == "waiting.py" else real_load(name, file))
    assert ap.main(["finish", "ask", "1. this, 2. that; I recommend 1."]) == 0
    assert "::warning::" in capsys.readouterr().out
    assert any(c[0] == "gh" and "comment" in c for c in calls)


def test_c3_the_waits_of_an_asked_issue_mention_the_maintainers_at_its_step():
    wt = load("waiting_1346_c3", "scripts/waiting.py")
    put = []
    waits = wt.update("o/r", 7, ["boss"], read=lambda: issue(wt, {"asked": ASKED}), put=lambda r, n, item, w: put.append(w))
    assert waits == put[0]
    assert waits["who"] == ["boss"] and waits["what"] == "answer the autopilot's question"
    assert waits["step"] == f"its question@{ASKED}"


# --- C4 ----------------------------------------------------------------------

def comment(login, at, body="Go on."):
    return {"author": {"login": login}, "body": body, "createdAt": at}


def pr_of(wt, issue_node, extra=()):
    return {"__typename": "PullRequest", "number": 8, "url": "https://github.com/o/r/pull/8", "state": "OPEN", "isDraft": True,
            "author": {"login": wt.org.APP}, "repository": {"nameWithOwner": "o/r"},
            "labels": {"nodes": [{"name": "autopilot"}]}, "comments": {"totalCount": len(extra), "nodes": list(extra)},
            "commits": {"nodes": [{"commit": {"oid": "abc", "statusCheckRollup": None}}]},
            "closingIssuesReferences": {"nodes": [issue_node]}}


def test_c4_a_question_answered_adds_no_mention():
    wt = load("waiting_1346_c4", "scripts/waiting.py")
    put = []
    record = lambda r, n, item, w: put.append(w)
    # Answered on the issue, after the question, by a maintainer: nothing
    # waits on the maintainer for it.
    answered = issue(wt, {"asked": ASKED}, [comment("boss", "2026-12-19T02:52:00Z")])
    waits = wt.update("o/r", 7, ["boss"], read=lambda: answered, put=record)
    assert waits and waits["what"] == "the autopilot's work" and "who" not in waits
    # Answered on the pull request (#326): its board adds no mention either.
    asked_issue = issue(wt, {"asked": ASKED})
    on_pr = pr_of(wt, asked_issue, [comment("boss", "2026-12-19T02:52:00Z")])
    waits = wt.update("o/r", 8, ["boss"], read=lambda: on_pr, put=record)
    assert waits and waits["what"] == "the autopilot's work" and "who" not in waits
    # The same pull request with no answer still waits on the maintainer.
    unanswered = pr_of(wt, asked_issue)
    waits = wt.update("o/r", 8, ["boss"], read=lambda: unanswered, put=record)
    assert waits["what"] == "answer the autopilot's question" and waits["who"] == ["boss"]
    # `answered` on the board, as review-reply writes it.
    done = issue(wt, {"asked": ASKED, "answered": True})
    assert not wt.asked(done, wt.board_of(done)[0])


def test_c4_only_a_maintainers_later_comment_answers_it():
    wt = load("waiting_1346_c4b", "scripts/waiting.py")
    for others in ([comment("boss", "2026-12-19T02:00:00Z")],           # before the question
                   [comment("mallory", "2026-12-19T02:52:00Z")],        # not someone who decides
                   [comment("alice", "2026-12-19T02:52:00Z")],          # its author
                   [comment(wt.org.APP, "2026-12-19T02:52:00Z")]):      # the bot itself
        item = issue(wt, {"asked": ASKED}, others)
        waits = wt.update("o/r", 7, ["boss"], read=lambda: item, put=lambda *a: None)
        assert waits["what"] == "answer the autopilot's question" and waits["who"] == ["boss"]
