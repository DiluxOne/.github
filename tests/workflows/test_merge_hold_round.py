"""#1377 C4, C5: while a round of the autopilot works on a pull request
(`round_running` on its board, younger than a round can run), or a round was
lost and not made up for (`lost_round`), the merge decision neither merges it
(merge-method.py merge does not turn auto-merge on) nor asks a person to
(merge-method.py person writes no `person_merges`), and the board says what
it waits for (waiting.py). A board that cannot be read holds the merge."""
import datetime
import importlib.util
import inspect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime.datetime(2026, 12, 19, 8, 31, tzinfo=datetime.timezone.utc)
RUN = "https://github.com/o/r/actions/runs/50457568650"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, *names, params=()):
    """The change's functions are there: at the base, an assertion that
    says which is missing, never an AttributeError or a TypeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"
    for fn, p in params:
        assert p in inspect.signature(getattr(mod, fn)).parameters, f"{fn} has no {p}"


def at(minutes_ago):
    return (NOW - datetime.timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def running(minutes_ago=30):
    return {"run": "50457568650", "url": RUN, "at": at(minutes_ago), "since": ""}


LOST = {"run": "41", "url": "https://github.com/o/r/actions/runs/41", "artifact": "dx-lost-41", "mode": "fix", "since": "", "count": 1}


def merge_method(board, ok=True):
    """merge-method.py with its board read as BOARD and gh recorded."""
    mm = load("merge_method_hold", "merge-method.py")
    need(mm, "read_board", "held", "merge_hold", "now")
    calls, written = [], []
    mm.read_board = lambda repo, pr: (board, ok)
    mm.gh = lambda *a: (calls.append(a), (0, "", ""))[1]
    mm.board = lambda repo, pr, *pairs: (written.append(pairs), (True, ""))[1]
    mm.method = lambda repo, base: ("squash", "the rules allow it")
    mm.now = lambda: NOW
    return mm, calls, written


def merge_env(monkeypatch):
    for k, v in {"GITHUB_REPOSITORY": "o/r", "PR": "326", "HEAD": "7c6e4ec7", "BODY": "b", "BASE_REF": "main"}.items():
        monkeypatch.setenv(k, v)


def waiting_blocker(board, labels=("autopilot",), state="SUCCESS", draft=False):
    w = load("waiting_hold", "waiting.py")
    need(w, "ROUND_UNDER_WAY", "LOST_MAKEUP", "LOST_TWICE", "now_")
    w.board_of = lambda item, read_all=None: (board, True)
    w.now_ = lambda: NOW
    pr = {"number": 326, "isDraft": draft, "author": {"login": "dilux-bot"}, "labels": {"nodes": [{"name": l} for l in labels]},
          "closingIssuesReferences": {"nodes": []},
          "commits": {"nodes": [{"commit": {"oid": "7c6e4ec7", "statusCheckRollup": {"state": state}}}]}}
    return w, w.blocker_of(pr, rounds=3, deciders=[])


# --- C4 ---------------------------------------------------------------------

def test_c4_the_hold_reads_a_round_under_way():
    rc = load("merge_method_rule", "merge-method.py")
    need(rc, "merge_hold", "ROUND_HOLD_MINUTES")
    held = rc.merge_hold({"round_running": running()}, NOW)
    assert "round" in held and RUN in held
    # A round older than a round can run (it died before its end) holds no more.
    assert rc.merge_hold({"round_running": running(rc.ROUND_HOLD_MINUTES + 1)}, NOW) == ""
    # A round_running whose time cannot be read holds (fails closed).
    assert rc.merge_hold({"round_running": {"run": "1", "at": "x"}}, NOW) != ""
    assert rc.merge_hold({}, NOW) == ""


def test_c4_no_merge_while_a_round_works(monkeypatch, capsys):
    merge_env(monkeypatch)
    mm, calls, written = merge_method({"round_running": running()})
    assert mm.merge() == 0
    assert not any(a[:2] == ("pr", "merge") for a in calls), calls
    out = capsys.readouterr().out
    assert "auto-merge is not turned on" in out and RUN in out
    # The head it held, so the sweep decides it again once the round is over.
    assert ('merge_held_head="7c6e4ec7"', "decision_rerun_head=") in written


def test_c4_nobody_is_asked_to_merge_while_a_round_works(monkeypatch, capsys):
    merge_env(monkeypatch)
    mm, calls, written = merge_method({"round_running": running()})
    assert mm.person("o/r", "326", "7c6e4ec7", "the risk is high") == 0
    assert not any(any(str(p).startswith("person_merges=") for p in pairs) for pairs in written), written
    out = capsys.readouterr().out
    assert "A human merges this one" not in out and RUN in out


def test_c4_an_unread_board_holds_the_merge(monkeypatch):
    merge_env(monkeypatch)
    mm, calls, written = merge_method(None, ok=False)
    assert mm.merge() == 0
    assert not any(a[:2] == ("pr", "merge") for a in calls)


def test_c4_no_round_merges_as_before(monkeypatch):
    merge_env(monkeypatch)
    mm, calls, written = merge_method({"round_running": running(10_000)})
    assert mm.merge() == 0
    assert any(a[:2] == ("pr", "merge") for a in calls)


def test_c4_the_board_says_a_round_is_under_way():
    w, (what, who) = waiting_blocker({"round_running": running()})
    assert what.startswith(w.ROUND_UNDER_WAY) and RUN in what and who == w.AUTOPILOT
    # Ahead of a person's merge the decision wrote earlier at this head.
    w, (what, who) = waiting_blocker({"round_running": running(), "person_merges": "x", "person_merges_head": "7c6e4ec7"})
    assert who == w.AUTOPILOT
    # And ahead of "checks running".
    w, (what, who) = waiting_blocker({"round_running": running()}, state="PENDING")
    assert what.startswith(w.ROUND_UNDER_WAY)
    # Over: the merge, as before.
    w, (what, who) = waiting_blocker({"round_running": running(10_000)})
    assert (what, who) == ("a person's merge", w.MAINTAINER)


def test_c4_next_step_waits_on_the_autopilot():
    ap = load("autopilot_hold", "autopilot.py")
    pr = {"author_is_bot": True, "draft": False, "head": "h", "record": {"sha": "h", "blocking": False, "findings": []}, "round_running": running()}
    step = ap.next_step({"issue": {}, "lane": "x", "pr": pr, "now": NOW.strftime("%Y-%m-%dT%H:%M:%SZ")})
    assert step["action"] == "wait" and step["who"] == "the autopilot"


def test_c4_the_sweep_decides_it_again_once_the_round_is_over():
    ap = load("autopilot_hold_rerun", "autopilot.py")
    need(ap, params=[("decision_rerun", "now")])
    node = {"isDraft": False, "headRefOid": "h1",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": [
                {"__typename": "CheckRun", "name": "x", "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}
    assert ap.decision_rerun(node, {"merge_held_head": "h1"}, "r", now=NOW)[0] == "rerun"
    # Still held: nothing yet; already re-run at this head: nothing again.
    assert ap.decision_rerun(node, {"merge_held_head": "h1", "round_running": running()}, "r", now=NOW)[0] == ""
    assert ap.decision_rerun(node, {"merge_held_head": "h1", "decision_rerun_head": "h1"}, "r", now=NOW)[0] == ""


# --- C5 ---------------------------------------------------------------------

def test_c5_no_merge_while_a_lost_round_is_not_made_up(monkeypatch, capsys):
    merge_env(monkeypatch)
    # The incident's shape: every check green, the round over, its work lost.
    mm, calls, written = merge_method({"lost_round": LOST})
    assert mm.merge() == 0
    assert not any(a[:2] == ("pr", "merge") for a in calls), calls
    out = capsys.readouterr().out
    assert "auto-merge is not turned on" in out and LOST["url"] in out


def test_c5_nobody_is_asked_to_merge_it(monkeypatch, capsys):
    merge_env(monkeypatch)
    for lost in (LOST, dict(LOST, count=2)):
        mm, calls, written = merge_method({"lost_round": lost})
        assert mm.person("o/r", "326", "7c6e4ec7", "the risk is high") == 0
        assert not any(any(str(p).startswith("person_merges=") for p in pairs) for pairs in written), written
        assert "A human merges this one" not in capsys.readouterr().out


def test_c5_the_board_says_what_it_waits_for():
    w, (what, who) = waiting_blocker({"lost_round": LOST, "person_merges": "x", "person_merges_head": "7c6e4ec7"})
    assert (what, who) == (w.LOST_MAKEUP, w.AUTOPILOT)
    # Two in a row: a person's, and still no merge.
    w, (what, who) = waiting_blocker({"lost_round": dict(LOST, count=2)})
    assert (what, who) == (w.LOST_TWICE, w.MAINTAINER)


def test_c5_the_sweep_does_not_decide_it_again_while_lost():
    ap = load("autopilot_hold_lost", "autopilot.py")
    need(ap, params=[("decision_rerun", "now")])
    node = {"isDraft": False, "headRefOid": "h1",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": [
                {"__typename": "CheckRun", "name": "x", "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}
    assert ap.decision_rerun(node, {"merge_held_head": "h1", "lost_round": LOST}, "r", now=NOW)[0] == ""
    # And next_step never waits on a maintainer's merge while it stands.
    pr = {"author_is_bot": True, "draft": False, "head": "h", "record": {"sha": "h", "blocking": False, "findings": []}, "lost_round": 2}
    step = ap.next_step({"issue": {}, "lane": "x", "pr": pr})
    assert step["action"] == "wait" and step["who"] == "the autopilot"
