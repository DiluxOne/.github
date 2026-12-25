"""#1500 C4: a pull request whose required workflow the sweep could not
start at its head (`required_unstarted_head` on its board, written by
autopilot.py `sweep required-start`) says on its board, through the waiting
view, that the required workflow did not start at its head: the
maintainer's for the autopilot's own pull request, its author's otherwise,
ahead of a person's merge and of "checks running". waiting.py's blocker
and its action line."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
HEAD = "a" * 40
BOT = "dilux-bot"
TEXT = "the required workflow did not start at its head"


def load():
    spec = importlib.util.spec_from_file_location("waiting_1500", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wt = load()


def item(author=BOT, labels=("autopilot",), state="SUCCESS", contexts=None):
    return {"__typename": "PullRequest", "number": 9, "url": f"https://github.com/{REPO}/pull/9", "state": "OPEN", "isDraft": False,
            "author": {"login": author}, "labels": {"nodes": [{"name": l} for l in labels]}, "repository": {"nameWithOwner": REPO},
            "reviewThreads": {"nodes": []},
            "closingIssuesReferences": {"nodes": [{"number": 7, "repository": {"nameWithOwner": REPO}, "labels": {"nodes": [{"name": "accepted"}]}}]},
            "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": state, "contexts": {"nodes": contexts or []}}}}]}}


def boards(monkeypatch, board):
    monkeypatch.setattr(wt, "BOT_LOGINS", (BOT,))
    monkeypatch.setattr(wt, "board_of", lambda it, read_all=None: ((board if "url" in it else {}), True))


def test_c4_the_text_is_the_one_the_criterion_names():
    assert getattr(wt, "REQUIRED_UNSTARTED", None) == TEXT


def test_c4_the_autopilots_pull_request_waits_on_the_maintainer(monkeypatch):
    boards(monkeypatch, {"required_unstarted_head": HEAD})
    assert wt.blocker(item(), rounds=5) == (TEXT, wt.MAINTAINER)


def test_c4_a_persons_pull_request_waits_on_its_author(monkeypatch):
    boards(monkeypatch, {"required_unstarted_head": HEAD})
    assert wt.blocker(item(author="someone", labels=()), rounds=5) == (TEXT, wt.AUTHOR)


def test_c4_it_comes_before_checks_running_and_a_persons_merge(monkeypatch):
    boards(monkeypatch, {"required_unstarted_head": HEAD, "person_merges": "risk high", "person_merges_head": HEAD})
    assert wt.blocker(item(), rounds=5)[0] == TEXT
    running = [{"__typename": "CheckRun", "name": "unit", "status": "IN_PROGRESS", "conclusion": None}]
    boards(monkeypatch, {"required_unstarted_head": HEAD})
    assert wt.blocker(item(state="PENDING", contexts=running), rounds=5)[0] == TEXT


def test_c4_another_head_is_not_named(monkeypatch):
    boards(monkeypatch, {"required_unstarted_head": "b" * 40})
    assert wt.blocker(item(), rounds=5)[0] != TEXT


def test_c4_the_action_says_to_find_why_it_did_not_start():
    line = wt.action(TEXT)
    assert line != TEXT and "why" in line and "start" in line
