"""#1709: the hourly sweep started a round on a pull request whose question
waited for a maintainer's answer (a red check at its head, an idle draft, a
draft behind main), and the round's end marked the draft ready as if nobody
had been asked. The sweep now reads whether the question is still open
(`question_open`: the issue's board and the comments of the issue and of its
pull request, waiting.py's `asked`) and starts nothing while it is; the
round's end keeps the draft and names the question again.

`gh`, `board_state` and `set_board` are stood in by functions on the loaded
module; every call is logged."""
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
HEAD = "a" * 40
ASKED = "2026-12-20T10:00:00Z"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1709", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap():
    return load()


def pull(ap, draft=False, merge="CLEAN"):
    return {"number": 9, "isDraft": draft, "mergeStateStatus": merge, "headRefOid": HEAD, "body": "",
            "labels": [{"name": "autopilot"}], "author": {"login": ap.BOT_LOGINS[0]},
            "closingIssuesReferences": [{"number": 7, "url": f"https://github.com/{REPO}/issues/7"}]}


def stub(ap, monkeypatch, board, issue_comments=(), pr_comments=()):
    """The issue's board (`board`), the comments of issue #7 and of pull
    request #9; returns the log of every call that reads or writes."""
    log = []

    def gh(*args, input_text=None):
        log.append(("gh",) + tuple(str(a) for a in args))
        if args[:2] == ("issue", "view"):
            return json.dumps({"comments": list(issue_comments), "labels": [{"name": "accepted"}], "body": "", "state": "OPEN"})
        if args[:2] == ("pr", "view"):
            return json.dumps({"comments": list(pr_comments), "body": "", "headRefOid": HEAD})
        return "[]"

    def board_state(repo, number, item="issue"):
        log.append(("board", repo, str(number), item))
        return (dict(board) if item == "issue" else {}), True

    def set_board(repo, number, item="issue", body=None, **keys):
        log.append(("set_board", repo, str(number), item, tuple(sorted(keys))))

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", board_state)
    monkeypatch.setattr(ap, "set_board", set_board)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    return log


def sweep(ap, monkeypatch, capsys, got):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(got)))
    assert ap.main(["sweep"]) == 0
    return capsys.readouterr().out


def step_of(out):
    """The step the sweep printed: its line's first field."""
    what, _, _ = out.rstrip("\n").partition("\t")
    return what


FIX = [{"step": "fix", "check": "tests", "why": "tests failed after its re-runs"}]


def test_c1_an_open_question_holds_the_sweep(ap, monkeypatch, capsys):
    """C1: the last question has no answer and a check failed at the head:
    no round, no re-run, no update, and nothing is written."""
    log = stub(ap, monkeypatch, {"asked": ASKED})
    out = sweep(ap, monkeypatch, capsys, {"pr": pull(ap), "issue_labels": ["accepted"], "head_steps": FIX})
    what, _, why = out.rstrip("\n").partition("\t")
    assert what not in ("continue", "rerun", "update"), out
    assert what == "", out
    assert "question" in why, out
    assert not [c for c in log if c[0] == "set_board"], log
    assert not [c for c in log if c[0] == "gh" and c[1:3] in (("issue", "edit"), ("pr", "edit"), ("pr", "comment"), ("issue", "comment"))], log


def test_c1_an_unreadable_board_holds_the_sweep(ap, monkeypatch, capsys):
    """C1, failing closed: the board cannot be read, nothing starts."""
    stub(ap, monkeypatch, {})

    def broken(repo, number, item="issue"):
        raise RuntimeError("#7's board could not be read: edited by hand")

    monkeypatch.setattr(ap, "board_state", broken)
    out = sweep(ap, monkeypatch, capsys, {"pr": pull(ap), "issue_labels": ["accepted"], "head_steps": FIX})
    assert step_of(out) == "", out


def decider(ap):
    return next(m for m in ap.org.MAINTAINERS if not m.endswith("[bot]"))


@pytest.mark.parametrize("where", ["issue", "pr"])
def test_c2_a_decider_s_answer_in_words_lets_the_round_start(ap, monkeypatch, capsys, where):
    """C2: a maintainer answered in words after `asked`, on the issue or on
    its pull request: the round starts as today."""
    answer = [{"author": {"login": decider(ap)}, "createdAt": "2026-12-21T09:00:00Z", "body": "Option 2."}]
    stub(ap, monkeypatch, {"asked": ASKED}, **({"issue_comments": answer} if where == "issue" else {"pr_comments": answer}))
    out = sweep(ap, monkeypatch, capsys, {"pr": pull(ap), "issue_labels": ["accepted"], "head_steps": FIX})
    assert step_of(out) == "continue", out


def test_c2_a_comment_that_does_not_answer_holds(ap, monkeypatch, capsys):
    """C2's other side: a comment by someone who does not decide, or one
    before the question, is no answer."""
    early = [{"author": {"login": decider(ap)}, "createdAt": "2026-12-19T09:00:00Z", "body": "Earlier."},
             {"author": {"login": "someone-else"}, "createdAt": "2026-12-21T09:00:00Z", "body": "Go on."},
             {"author": {"login": ap.BOT_LOGINS[0]}, "createdAt": "2026-12-21T09:00:00Z", "body": "A bot."}]
    stub(ap, monkeypatch, {"asked": ASKED}, issue_comments=early)
    out = sweep(ap, monkeypatch, capsys, {"pr": pull(ap), "issue_labels": ["accepted"], "head_steps": FIX})
    assert step_of(out) == "", out


def test_c3_the_round_s_end_keeps_the_draft_and_names_the_question(ap, monkeypatch):
    """C3: a round ends while the question has no answer: mark_ready (the
    end's path, agent false) refuses before anything else, no `gh pr
    ready`, and the question is named again for the pull request and the
    issue; the end's verdict is `asked`, never ready, continue or retry."""
    log = stub(ap, monkeypatch, {"asked": ASKED})
    waits = []
    monkeypatch.setattr(ap, "ask_waits", lambda repo, numbers: waits.append((repo, tuple(str(n) for n in numbers))))
    why = ap.mark_ready(REPO, "9", "7", "Tested it.", agent=False)
    assert why and "question" in why, why
    assert not [c for c in log if c[0] == "gh" and c[1:3] == ("pr", "ready")], log
    assert not [c for c in log if c[0] == "set_board"], log
    assert waits == [(REPO, ("9", "7"))], waits
    assert [ap.question_verdict(v, True) for v in ("ready", "continue", "retry")] == ["asked"] * 3
    # The run's own stop or question keeps its verdict; answered, nothing changes.
    assert ap.question_verdict("stopped", True, stopped=True) == "stopped"
    assert ap.question_verdict("ready", True, asked=True) == "ready"
    assert ap.question_verdict("ready", False) == "ready"
    assert ap.question_verdict("ready", None) == "ready"


def test_c3_an_unreadable_question_refuses_ready(ap, monkeypatch):
    """C3, failing closed: whether it was answered cannot be read: still a draft."""
    stub(ap, monkeypatch, {})
    monkeypatch.setattr(ap, "ask_waits", lambda repo, numbers: None)

    def broken(repo, number, item="issue"):
        raise RuntimeError("#7's board could not be read")

    monkeypatch.setattr(ap, "board_state", broken)
    why = ap.mark_ready(REPO, "9", "7", "Tested it.", agent=False)
    assert why and "question" in why, why


OLD = "2020-01-01T00:00:00Z"
CHECKLIST = "<!-- dx-checklist -->\n- [ ] **C1** a\n<!-- /dx-checklist -->\n"


@pytest.mark.parametrize("case, want", [
    ("fix", "continue"),
    ("idle", "continue"),
    ("behind", "update"),
])
def test_c4_with_no_question_the_sweep_does_what_it_did(ap, monkeypatch, capsys, case, want):
    """C4: no `asked` on the board: the sweep prints what it printed before,
    for a red check at the head, an idle draft and a draft behind main, and
    reads no comment to say so."""
    log = stub(ap, monkeypatch, {})
    got = {"pr": pull(ap), "issue_labels": ["accepted"]}
    if case == "fix":
        got["head_steps"] = FIX
    elif case == "idle":
        got.update(pr=dict(pull(ap, draft=True), body=CHECKLIST), head_at=OLD, board_at=OLD, issue_board_at=OLD)
    else:
        got["pr"] = pull(ap, draft=True, merge="BEHIND")
    out = sweep(ap, monkeypatch, capsys, got)
    assert step_of(out) == want, out
    before = ap.sweep_step(got["pr"], got["issue_labels"], head_steps=got.get("head_steps"),
                           idle_hours=ap.idle_hours([got.get("head_at"), got.get("board_at"), got.get("issue_board_at")]), pr_board={})
    assert out.rstrip("\n") == "\t".join(before), (out, before)
    assert not [c for c in log if c[0] == "gh" and c[1:3] in (("issue", "view"), ("pr", "view"))], log


def test_c4_a_pull_request_that_closes_no_issue_reads_no_board(ap, monkeypatch, capsys):
    """C4: with no closing issue nobody was asked: nothing is read for it."""
    log = stub(ap, monkeypatch, {"asked": ASKED})
    out = sweep(ap, monkeypatch, capsys, {"pr": dict(pull(ap), closingIssuesReferences=[]), "issue_labels": ["accepted"], "head_steps": FIX})
    assert step_of(out) == "continue", out
    assert not [c for c in log if c[0] == "board"], log
