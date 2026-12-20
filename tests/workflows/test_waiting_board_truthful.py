"""#1392 C9: the board says what is true. "checks running" only while a
check of the head is queued or in progress, and "the autopilot's fix round"
only while one is queued or running (its issue carries
`autopilot:continue`, its board has the sweep's `red_checks` at this head,
or an autopilot run of the issue is queued or in progress); otherwise an
autopilot pull request waits on the autopilot's next sweep. No text of the
bot asks a person to run a check again. waiting.py's `blocker`, `update`
with its reads stood in, and the texts of the bot."""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
HEAD = "a" * 40
BOT = "dilux-bot"


def load():
    spec = importlib.util.spec_from_file_location("waiting_truthful", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def item(wt, contexts, state="FAILURE", issue_labels=("accepted",)):
    return {"__typename": "PullRequest", "number": 9, "url": f"https://github.com/{REPO}/pull/9", "state": "OPEN", "isDraft": False,
            "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "repository": {"nameWithOwner": REPO},
            "reviewThreads": {"nodes": []},
            "closingIssuesReferences": {"nodes": [{"number": 7, "repository": {"nameWithOwner": REPO},
                                                   "labels": {"nodes": [{"name": l} for l in issue_labels]}}]},
            "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": state, "contexts": {"nodes": contexts}}}}]}}


GATE_FAILED = [{"__typename": "CheckRun", "name": "review / Claude review", "status": "COMPLETED", "conclusion": "FAILURE"}]
EXPECTED = [{"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"}]
RUNNING = [{"__typename": "CheckRun", "name": "unit", "status": "IN_PROGRESS", "conclusion": None}]


def boards(wt, monkeypatch, issue_board=None):
    monkeypatch.setattr(wt, "BOT_LOGINS", (BOT,))
    monkeypatch.setattr(wt, "board_of", lambda it, read_all=None: ((issue_board or {}) if "url" not in it else {}, True))


def test_c9_no_round_queued_or_running_is_not_called_a_fix_round(monkeypatch):
    wt = load()
    boards(wt, monkeypatch)
    pr = item(wt, GATE_FAILED)
    # Unknown whether a run is busy: today's answer stays.
    assert wt.blocker(pr, rounds=5) == (wt.FIX_ROUND, wt.AUTOPILOT)
    assert wt.blocker(dict(pr, busy=False), rounds=5) == (wt.NEXT_SWEEP, wt.AUTOPILOT)
    assert wt.blocker(dict(pr, busy=True), rounds=5) == (wt.FIX_ROUND, wt.AUTOPILOT)
    assert wt.blocker(dict(item(wt, GATE_FAILED, issue_labels=("accepted", "autopilot:continue")), busy=False), rounds=5) == (wt.FIX_ROUND, wt.AUTOPILOT)
    boards(wt, monkeypatch, {"red_checks_head": HEAD})
    assert wt.blocker(dict(pr, busy=False), rounds=5) == (wt.FIX_ROUND, wt.AUTOPILOT)


def test_c9_update_reads_whether_a_run_is_busy_and_writes_the_truth(monkeypatch):
    wt = load()
    boards(wt, monkeypatch)
    written = []
    waits = wt.update(REPO, 9, ["boss"], read=lambda: item(wt, GATE_FAILED), put=lambda r, n, it, w: written.append(w),
                      busy=lambda repo, it: False)
    assert written == [waits] and waits["what"] == wt.action(wt.NEXT_SWEEP) and waits["what"].startswith("nothing runs for it now")
    assert waits["role"] == wt.AUTOPILOT and "who" not in waits
    waits = wt.update(REPO, 9, ["boss"], read=lambda: item(wt, GATE_FAILED), put=lambda *a: None, busy=lambda repo, it: True)
    assert waits["role"] == wt.AUTOPILOT and waits["what"] == wt.action(wt.FIX_ROUND)


def test_c9_checks_running_only_while_one_runs(monkeypatch):
    wt = load()
    boards(wt, monkeypatch)
    # GitHub expects a check (its rollup PENDING) that nothing runs.
    assert wt.blocker(item(wt, EXPECTED, state="PENDING")) == (wt.NEXT_SWEEP, wt.AUTOPILOT)
    assert wt.blocker(item(wt, EXPECTED + RUNNING, state="PENDING")) == ("checks running", wt.CHECKS)
    # Someone else's: its author, never "checks running".
    other = dict(item(wt, EXPECTED, state="PENDING"), author={"login": "alice"}, labels={"nodes": []})
    assert wt.blocker(other)[0] != "checks running"


NO_RERUN = re.compile(r"\bre-?run (?:the|its|it)\b|\brun (?:it|them|the \w+) again\b", re.I)


def test_c9_no_text_asks_a_person_to_run_a_check_again():
    wt = load()
    asks = [t for t in wt.ACTIONS.values() if NO_RERUN.search(t)]
    assert asks == [], asks
    review = (ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8")
    assert not re.search(r"Re-run the job|re-run the job then", review)
    autopilot = (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")
    assert "Re-run the run's failed jobs" not in autopilot
