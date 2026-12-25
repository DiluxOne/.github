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
    assert out.split("\t")[0] == "", out
