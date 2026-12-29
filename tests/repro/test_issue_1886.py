"""#1886: a review record at the head that does not block but judged no
criterion (`"criteria": []`) leaves a finished autopilot pull request to a
person (G6), and the sweep's `kept_rereview` never asks the review again,
since the record's sha is the head. It must ask once per head."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1886", "autopilot.py")
HEAD = "9" * 40
BODY = "\n".join((ap.CHECKLIST_START, "- [x] **C1** a", "- [x] **C2** b", ap.CHECKLIST_END))
PR = {"author": {"login": "app/dilux-bot"}, "labels": [{"name": "autopilot"}], "isCrossRepository": False, "body": BODY}


def run(monkeypatch, record, passes=2):
    """kept_rereview on pull request #5, PASSES times: what it asked, its board and answers."""
    board = {"person_merges": ap.UNJUDGED, "person_merges_head": HEAD}
    rec = {"sha": HEAD, "blocking": False, "mode": "incremental", "count": 2, **record}
    comments = [{"user": {"login": ap.BOT}, "body": f"{ap.REVIEW_MARK}\n<!-- dx-review-record {json.dumps(rec)} -->"}]
    asked = []

    def gh(*args, input_text=None):
        if "/comments" in args[1]:
            return json.dumps([comments])
        return "{}"

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: PR)
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item, **keys: board.update(keys))
    monkeypatch.setattr(ap, "rereview_apply", lambda repo, n, head, body, b, force=False: asked.append((n, head)) or True)
    answers = [ap.kept_rereview("o/r", 5, HEAD, "main", dict(board)) for _ in range(passes)]
    return asked, board, answers


def test_a_record_at_the_head_with_no_criteria_judged_is_reviewed_again_once(monkeypatch):
    asked, board, answers = run(monkeypatch, {"criteria": []}, passes=1)
    assert asked == [(5, HEAD)] and board.get("kept_rereview_head") == HEAD and answers == [True]
    # Already asked at that head: not again.
    asked, _, _ = run(monkeypatch, {"criteria": []}, passes=1)
    board_asked = ap.kept_rereview("o/r", 5, HEAD, "main", {"person_merges": ap.UNJUDGED, "person_merges_head": HEAD, "kept_rereview_head": HEAD})
    assert board_asked is False


def test_a_record_at_the_head_that_blocks_or_judged_the_criteria_is_not_reviewed_again(monkeypatch):
    assert run(monkeypatch, {"criteria": [], "blocking": True}, passes=1)[0] == []
    verdicts = [{"id": "C1", "met": False, "evidence": "x"}, {"id": "C2", "met": True, "evidence": "y"}]
    assert run(monkeypatch, {"criteria": verdicts}, passes=1)[0] == []
