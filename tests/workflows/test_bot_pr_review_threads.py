"""#1469: a pull request written by a bot other than dilux-bot (Dependabot,
an app) with the review's threads open never waits on its author, who
cannot answer: while a check of its head runs, the review at that head
resolves what it no longer raises (the engine's step); after it, a thread
still open is a finding the review still raises, whoever decides. A
person's pull request is asked as today. waiting.py's `blocker`,
`people` and `action`, review-verify.py's `stale` and `apply`, and
claude-review.yml's verdict step run through tests/workflows/steps.py."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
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


# The bot's open threads as the workflow reads them (claude-review.yml,
# "The bot's threads from earlier reviews"): the first comment is the
# inline one, `**<severity>**: <title>`.
FIXED = {"id": "T_fixed", "path": "composer.json", "line": 4, "finding": "**major**: the lock file is out of step\n\nd\n\n<sub>🤖 AI review</sub>", "replies": []}
RAISED = {"id": "T_raised", "path": "src/a.php", "line": 9, "finding": "**major**: the new API is called the old way\n\nd", "replies": []}
STILL = {"severity": "major", "file": "src/a.php", "line": 9, "title": "the new API is called the old way", "earlier": True}


def stale_cli(tmp_path, threads, review):
    import subprocess
    path = tmp_path / "open-threads.json"
    path.write_text(json.dumps(threads), encoding="utf-8")
    return subprocess.run([sys.executable, str(ROOT / "scripts/review-verify.py"), "stale", str(path)], input=json.dumps(review),
                          capture_output=True, text=True, timeout=60)


GH = """
case "$*" in
  *"--json files"*) echo '[]' ;;
  *"--json title"*) echo 'build(deps): bump x' ;;
  *"--json labels"*) echo '' ;;
  api*) echo '[]' ;;
esac
"""


def verdict(tmp_path, login, user_type, findings):
    from steps import run, step
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "open-threads.json").write_text(json.dumps([FIXED, RAISED]), encoding="utf-8")
    out = {"risk": "low", "complexity": "low", "blocking": False, "type": "build", "description_matches": True, "summary": "s",
           "findings": findings, "lessons": [], "resolved_threads": []}
    env = {"OUT": json.dumps(out), "MODE": "incremental", "PR": "8", "BOT": "dilux-bot[bot]", "SHA": HEAD, "FLOOR": "low",
           "REASONS": "none", "TRUSTED": "true", "COUNT": "1", "LAST": "b" * 40, "MODEL": "claude-opus-5-5", "MAX_AUTO": "5",
           "KIND": "", "BASE": "c" * 40, "BODY": "bump", "EXECUTION_FILE": "", "VERIFY_EXECUTION_FILE": "",
           "AUTHOR": login, "AUTHOR_TYPE": user_type}
    ran = run(step("claude-review.yml", "verdict"), tmp_path, env=env, stubs={"gh": GH})
    resolve = temp / "resolve.txt"
    assert resolve.exists(), ran.stderr[-2000:]
    return ran, resolve.read_text().split()


def test_c2_stale_prints_the_threads_the_latest_review_no_longer_raises(tmp_path):
    ran = stale_cli(tmp_path, [FIXED, RAISED], {"findings": [STILL]})
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.split() == ["T_fixed"]
    # A pre-existing or minor finding raises its thread too; the same title
    # on another file does not.
    assert stale_cli(tmp_path, [RAISED], {"findings": [dict(STILL, severity="minor", earlier=False, pre_existing=True)]}).stdout.split() == []
    assert stale_cli(tmp_path, [RAISED], {"findings": [dict(STILL, file="src/b.php")]}).stdout.split() == ["T_raised"]
    # No findings: every open thread is stale; no threads: nothing.
    assert stale_cli(tmp_path, [FIXED, RAISED], {"findings": []}).stdout.split() == ["T_fixed", "T_raised"]
    assert stale_cli(tmp_path, [], {"findings": [STILL]}).stdout == ""


def test_c2_an_earlier_finding_re_worded_keeps_its_thread(tmp_path):
    # Review of #1470: an `earlier` finding is not posted again, and the
    # model may re-word its title; its thread stays open, while a thread of
    # another file nothing raises is still stale.
    reworded = dict(STILL, title="the API is still called as before", line=12)
    assert stale_cli(tmp_path, [FIXED, RAISED], {"findings": [reworded]}).stdout.split() == ["T_fixed"]
    # A new (not `earlier`) finding re-worded is posted as a new thread, so
    # the old one is stale.
    assert stale_cli(tmp_path, [RAISED], {"findings": [dict(reworded, earlier=False)]}).stdout.split() == ["T_raised"]


def test_c2_the_verdict_resolves_stale_threads_only_on_a_bot_authors_pull_request(tmp_path):
    minor_still = dict(STILL, severity="minor")
    ran, ids = verdict(tmp_path / "bot", "dependabot[bot]", "Bot", [minor_still])
    assert ids == ["T_fixed"], (ids, ran.stdout[-1500:], ran.stderr[-1500:])
    assert "no longer raises" in ran.stdout
    # A person's pull request, and the autopilot's own: the review's own
    # `resolved_threads` only, as today.
    assert verdict(tmp_path / "person", "alice", "User", [minor_still])[1] == []
    assert verdict(tmp_path / "own", "dilux-bot[bot]", "Bot", [minor_still])[1] == []
    # The workflow passes the author through `env:`, never `${{ }}` in `run:`.
    from steps import step
    s = step("claude-review.yml", "verdict")
    assert s["env"]["AUTHOR"] == "${{ (inputs.author || github.event.pull_request.user.login) }}"
    assert s["env"]["AUTHOR_TYPE"] == "${{ (inputs.author-type || github.event.pull_request.user.type) }}"
    assert "pull_request.user" not in s["run"]


def apply_of(review):
    spec = importlib.util.spec_from_file_location("review_verify_bot_threads", ROOT / "scripts/review-verify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.apply(review, None)


def test_c3_a_still_raised_major_blocks_and_the_board_names_who_decides(monkeypatch, tmp_path):
    # The merge decision: an `earlier` major the review still raises keeps
    # it blocking, and its thread is not stale.
    review = {"blocking": True, "findings": [STILL]}
    assert apply_of(review)["blocking"] is True
    assert stale_cli(tmp_path, [RAISED], review).stdout.split() == []
    # The board: no check running, the open thread is the review's finding,
    # whoever decides (the maintainer's role), never the bot.
    wt = load()
    quiet(wt, monkeypatch)
    item = pr("dependabot", "Bot", DONE, "SUCCESS")
    what, who = wt.blocker(item, rounds=5, deciders=("alice",))
    assert who == wt.MAINTAINER, what
    assert what == "1 unresolved thread the review still raises"
    assert wt.people(item, who, ("alice",)) == ["alice"]
    assert wt.action(what).startswith("decide on the review's findings still raised (1 unresolved thread the review still raises)")
    two = pr("dependabot", "Bot", DONE, "SUCCESS", threads=2)
    assert wt.blocker(two, rounds=5)[0] == "2 unresolved threads the review still raises"
    # While a check of its head runs, the review at that head settles them.
    what, who = wt.blocker(pr("dependabot", "Bot", RUNNING, "PENDING"), rounds=5)
    assert (what, who) == ("1 unresolved thread, which the review at this head settles", wt.AUTOPILOT)
    assert wt.action(what) == "wait for the review at this head, which resolves what it no longer raises"


def test_c4_a_persons_pull_request_with_an_open_thread_still_asks_that_person(monkeypatch):
    wt = load()
    quiet(wt, monkeypatch)
    for contexts, state in ((DONE, "SUCCESS"), (RUNNING, "PENDING")):
        item = pr("alice", "User", contexts, state)
        what, who = wt.blocker(item, rounds=5, deciders=("bob",))
        assert (what, who) == ("1 unresolved thread", wt.AUTHOR)
        assert wt.people(item, who, ("bob",)) == ["alice"]
        assert wt.action(what) == "resolve the review's open conversations (1 unresolved thread)"
    # The autopilot's own keeps waiting on the autopilot.
    own = dict(pr("dilux-bot", "Bot"), labels={"nodes": [{"name": "autopilot"}]})
    monkeypatch.setattr(wt, "BOT_LOGINS", ("dilux-bot",))
    assert wt.blocker(own, rounds=5) == ("1 unresolved thread", wt.AUTOPILOT)
