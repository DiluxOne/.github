"""#1392 C6, C7: the engine's core is held only by a pull request that can
move: a ready one (#1770: test_core_ready_lets_go.py says when it is not),
or a draft whose issue is accepted (or a lane's) and that no open issue
blocks (#1347). Any other draft lets go of it and keeps
its branch, so the oldest accepted issue that waits for the core starts;
when it can move again it waits its turn after the others. Pure
`core_can_move` and `core_busy`, and `core_others` with gh stood in."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = [".github/workflows/"]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_core_movable", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def draft(n, issue):
    return {"number": n, "isDraft": True, "files": [{"path": ".github/workflows/autopilot.yml"}],
            "closingIssuesReferences": [{"number": issue}], "author": {"login": "dilux-bot"}}


def others(ap, labels, blocked, board=None):
    calls, written = [], []

    def read(*args):
        calls.append(args)
        return json.dumps({"labels": [{"name": l} for l in labels], "state": "OPEN"})

    got = ap.core_others("o/r", [draft(1359, 1357)], read=read, blocked_of=lambda repo, n: blocked,
                         board_of=lambda repo, n: (dict(board or {}), True), write=lambda repo, n, **k: written.append((n, k)),
                         lanes=["lane:adopt"])
    return got, calls, written


def test_c6_a_draft_whose_issue_is_not_accepted_or_is_blocked_lets_go(monkeypatch):
    ap = autopilot()
    monkeypatch.setattr(ap.org, "core_key", lambda f, core: "core" if str(f).startswith(".github/workflows/") else None)
    for labels, blocked in (([], []), (["accepted"], [1363])):
        got, calls, written = others(ap, labels, blocked)
        assert [(o["number"], o["holds"], o["released"]) for o in got] == [(1359, False, True)], (labels, blocked)
        # Released once, on its issue's board; its branch is kept: nothing
        # but the issue's own read goes to GitHub, no close, no delete.
        assert written == [(1357, {"core_released": True})]
        assert all(c[:2] == ("issue", "view") for c in calls)
        # So the waiter (#1363's) is not held by it: it starts.
        assert ap.core_busy([".github/workflows/x.yml"], CORE, got) == 0
    # Released already: not written again.
    assert others(ap, [], [], {"core_released": True})[2] == []


def test_c7_a_draft_whose_issue_is_accepted_and_not_blocked_holds(monkeypatch):
    ap = autopilot()
    monkeypatch.setattr(ap.org, "core_key", lambda f, core: "core" if str(f).startswith(".github/workflows/") else None)
    for labels in (["accepted"], ["lane:adopt"]):
        got, _, written = others(ap, labels, [])
        assert [(o["holds"], o["released"]) for o in got] == [(True, False)] and written == []
        assert ap.core_busy([".github/workflows/x.yml"], CORE, got) == 1359
    # A dependency that cannot be read keeps it holding, never released.
    got, _, written = others(ap, ["accepted"], None)
    assert got[0]["holds"] is True and written == []


def test_the_rule_itself():
    ap = autopilot()
    # A ready one, whatever its issue's labels, while nothing blocks it (#1770).
    assert ap.core_can_move(False, [], [], []) is True
    assert ap.core_can_move(False, [], [], [5]) is False
    assert ap.core_can_move(True, ["accepted"], [], []) is True
    assert ap.core_can_move(True, ["lane:adopt"], ["lane:adopt"], None) is True
    assert ap.core_can_move(True, [], ["lane:adopt"], []) is False
    assert ap.core_can_move(True, ["accepted"], [], [1363]) is False


def test_a_released_draft_waits_its_turn_after_the_others(monkeypatch):
    ap = autopilot()
    monkeypatch.setattr(ap.org, "core_key", lambda f, core: "core" if str(f).startswith(".github/workflows/") else None)
    files = [".github/workflows/a.yml"]
    held = [{"number": 1359, "files": files, "holds": True, "released": True}, {"number": 1400, "files": files, "holds": True, "released": False}]
    # The newer one that started while it let go goes first ...
    assert ap.core_busy(files, CORE, held, mine=1359, mine_released=True) == 1400
    # ... and is not held by the older one that let go.
    assert ap.core_busy(files, CORE, held, mine=1400) == 0
