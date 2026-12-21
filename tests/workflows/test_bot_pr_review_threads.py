"""#1469: a pull request written by a bot other than dilux-bot (Dependabot,
an app) with the review's threads open never waits on its author, who
cannot answer: while a check of its head runs, the review at that head
resolves what it no longer raises (the engine's step); after it, a thread
still open is a finding the review still raises, whoever decides. A
person's pull request is asked as today. waiting.py's `blocker`,
`people` and `action`, review-verify.py's `stale` and `apply`, and
claude-review.yml's verdict step run through tests/workflows/steps.py."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/product"
HEAD = "a" * 40

DONE = [{"__typename": "CheckRun", "name": "review / Claude review", "status": "COMPLETED", "conclusion": "SUCCESS"}]
RUNNING = [{"__typename": "CheckRun", "name": "review / Claude review", "status": "IN_PROGRESS", "conclusion": None}]


def load():
    spec = importlib.util.spec_from_file_location("waiting_bot_threads", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pr(author, typename, contexts=DONE, state="SUCCESS", threads=1):
    return {"__typename": "PullRequest", "number": 9, "url": f"https://github.com/{REPO}/pull/9", "state": "OPEN", "isDraft": False,
            "author": {"login": author, "__typename": typename}, "labels": {"nodes": [{"name": "dependencies"}]},
            "repository": {"nameWithOwner": REPO}, "reviewThreads": {"nodes": [{"isResolved": False}] * threads + [{"isResolved": True}]},
            "closingIssuesReferences": {"nodes": []},
            "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": state, "contexts": {"nodes": contexts}}}}]}}


def quiet(wt, monkeypatch):
    monkeypatch.setattr(wt, "board_of", lambda it, read_all=None: ({}, True))


def test_c1_a_dependabot_pull_request_with_an_open_thread_does_not_wait_on_dependabot(monkeypatch):
    wt = load()
    quiet(wt, monkeypatch)
    for login in ("dependabot", "dependabot[bot]", "app/dependabot"):
        for contexts, state in ((DONE, "SUCCESS"), (RUNNING, "PENDING")):
            item = pr(login, "Bot", contexts, state)
            what, who = wt.blocker(item, rounds=5, deciders=("alice",))
            assert who != wt.AUTHOR, (login, state, what)
            assert "dependabot" not in " ".join(wt.people(item, who, ("alice",))), (login, who)
            assert "resolve the review's open conversations" not in wt.action(what), what
            # No step mentions the bot, even one that waits on the author.
            assert wt.people(item, wt.AUTHOR, ("alice",)) == []
    # Another app's pull request too (`__typename` Bot, or an `app/` login).
    what, who = wt.blocker(pr("renovate", "Bot"), rounds=5)
    assert who != wt.AUTHOR and wt.other_bot({"login": "renovate", "__typename": "Bot"})
    assert wt.other_bot({"login": "app/renovate"}) and not wt.other_bot({"login": "dilux-bot", "__typename": "Bot"})
    assert not wt.other_bot({"login": "alice", "__typename": "User"})
    # The query reads whether the author is a bot.
    assert "author { login __typename }" in wt.FIELDS
