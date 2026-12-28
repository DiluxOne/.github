"""#1782: a head the verdict refused for a widening, whose fix round ended
without a push, and that it refuses again for another reason (the second
review blocks), gets one fix round for that reason: refusal_fix_apply must not
answer `asked` for it while writing nothing, which leaves the board saying the
autopilot has it and no round started."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
HEAD = "9" * 40
WIDENING = "widening not asked: a permission, a secret or a limit the issue does not ask for"
BLOCKS = "evidence missing: the second review blocks"


def load_autopilot(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", "dilux-bot[bot]")
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    spec = importlib.util.spec_from_file_location("autopilot_1782", ROOT / "scripts" / "autopilot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_second_refusal_of_the_same_head_for_a_new_reason_starts_one_fix_round(monkeypatch):
    ap = load_autopilot(monkeypatch)
    calls, boards = [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: boards.append(k))
    # The first refusal asked a round (rounds: 1 then); it ended with no push,
    # so the board's rounds did not grow and the issue's continue label is gone.
    board = {"rounds": 1, "refusal_fix_head": HEAD, "refusal_fix_kind": "widening",
             "refusal_fix_why": WIDENING, "refusal_fix_rounds": 1}

    got = ap.refusal_fix_apply(REPO, 9, HEAD, BLOCKS, board, 7, [], cap=3)

    asked_again = [c for c in calls if c[:2] == ("issue", "edit") and "autopilot:continue" in c]
    assert got == "asked"
    assert asked_again, "the board says a fix round is asked for, and nothing asks it: no autopilot:continue on the issue"
    assert boards and boards[-1].get("refusal_fix_kind") == "evidence", "the new reason is not on the board"
