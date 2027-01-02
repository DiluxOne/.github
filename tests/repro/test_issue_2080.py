"""#2080: a round that pushed nothing is taken for one still to come.

refusal_fix_apply answers `asked` (and adds no label) while the board names
the head and kind and its `rounds` is not above `refusal_fix_rounds`. A round
that pushes nothing spends no `rounds`, so after it ran the board reads the
same and the decision takes the round that ended for one still to come.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location("autopilot_2080", ROOT / "scripts" / "autopilot.py")
AP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(AP)

HEAD = "2ab2d77" + "0" * 33
WHY = "the review does not find C5 met (G6)"
LABEL = "autopilot:continue"


def world(monkeypatch):
    """A fake GitHub: the issue's labels added so far, the board's keys set."""
    labels, board = [], {"rounds": 1}

    def fake_gh(*args, **kwargs):
        if "--add-label" in args:
            labels.append(args[args.index("--add-label") + 1])
        return ""

    def fake_set_board(repo, number, item="issue", body=None, **keys):
        for k, v in keys.items():
            if v is None:
                board.pop(k, None)
            else:
                board[k] = v

    monkeypatch.setattr(AP, "gh", fake_gh)
    monkeypatch.setattr(AP, "set_board", fake_set_board)
    return labels, board


def decide(board, labels):
    return AP.refusal_fix_apply("DiluxOne/diluxone-fm", 570, HEAD, WHY, dict(board), 569, list(labels), cap=3)


def test_a_round_that_ran_and_pushed_nothing_is_not_answered_as_still_asked(monkeypatch):
    labels, board = world(monkeypatch)
    assert decide(board, []) == "asked"
    assert labels == [LABEL]
    # The round runs at this head and ends with no commit: `rounds` does not grow,
    # the board keeps when the round started (receipts.py, `round_started`).
    board["round_started"] = "2099-01-01T00:00:00Z"
    assert board["rounds"] == board["refusal_fix_rounds"]
    assert decide(board, [LABEL]) != "asked"


def test_a_round_asked_and_not_started_yet_is_asked_once(monkeypatch):
    labels, board = world(monkeypatch)
    assert decide(board, []) == "asked"
    assert decide(board, [LABEL]) == "asked"
    assert labels == [LABEL]
