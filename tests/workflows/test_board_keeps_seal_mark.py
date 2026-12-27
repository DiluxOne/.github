"""#1791: the release scenario `prd-edited-after-acceptance` never saw the
seal's mark (`dx-prd-seal`) on the issue's board. A board write
(`receipts.py state set` / `waits`) rendered the board from a context it
gathered once, before its first read of the comment; a writer that gathered
before the acceptance's seal was committed and wrote after the seal job had
put the sealed board passed the compare-and-swap (the comment did not change
between its two reads) and wrote the board back without the seal's mark and
its G2 row. The capacity gate (#1439) is such a writer at acceptance.

C1: a board write whose context was gathered before the seal, landing on a
board that carries the seal's mark, gathers again and keeps the mark and the
G2 row; a write with no such race reads nothing more; a mark with no seal
on the receipts branch is not taken for a seal."""
import importlib.util
import inspect
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECEIPTS = ROOT / "scripts/receipts.py"

BODY = """### Problem

Something is wrong.

### Acceptance criteria

- C1: Given a thing, when it runs, then it works.
"""


def load():
    spec = importlib.util.spec_from_file_location("receipts_seal_mark", RECEIPTS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rc = load()

SEAL = {"accepted_by": "boss", "at": "2026-12-27T10:00:00Z", "prd_sha256": rc.prd_hash(BODY), "prd": BODY}


def setup(tmp_path, monkeypatch):
    fx = tmp_path / "fx"
    (fx / "comments" / "8").mkdir(parents=True)
    (fx / "issues" / "8").mkdir(parents=True)
    unsealed = rc.board_text(8, True, None, None, None, ["accepted"], "", {}, True, "", None)
    (fx / "comments" / "8" / "board.md").write_text(unsealed, encoding="utf-8")
    (tmp_path / "body.md").write_text(BODY, encoding="utf-8")
    for k, v in {"RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "o/r", "NUMBER": "8", "BODY": str(tmp_path / "body.md"),
                 "LABELS_JSON": json.dumps(["accepted"]), "AUTOPILOT_JSON": "null", "HELD": ""}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("ITEM", raising=False)
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    return fx


def board(fx):
    return (fx / "comments" / "8" / "board.md").read_text(encoding="utf-8")


def seal_lands(fx, mark=True, receipt=True):
    """The seal job of issue-accepted.yml: the seal committed on the
    receipts branch, then the sealed board written."""
    if receipt:
        (fx / "issues" / "8" / "prd-2026-12-27T10-00-00Z.json").write_text(json.dumps(SEAL), encoding="utf-8")
    sealed = rc.board_text(8, True, SEAL if mark else None, None, None, ["accepted"], "", {}, True, "", None)
    (fx / "comments" / "8" / "board.md").write_text(sealed, encoding="utf-8")


def test_c1_a_write_gathered_before_the_seal_keeps_the_seal_mark(tmp_path, monkeypatch):
    fx = setup(tmp_path, monkeypatch)
    real, calls = rc.board_read, []

    def board_read(repo, number, *a, **kw):
        calls.append(1)
        if len(calls) == 1:
            # The seal lands after this writer gathered its context and
            # before its first read of the comment.
            seal_lands(fx)
        return real(repo, number, *a, **kw)
    monkeypatch.setattr(rc, "board_read", board_read)
    assert rc.main(["state", "set", "capacity_wait=\"2026-12-27T10:00:05Z\""]) == 0
    text = board(fx)
    assert rc.SEAL_MARK in text, "the write took the seal's mark off the board"
    assert "G2 Accepted" in text and "✓ by boss" in text
    st, ok = rc.parse_state(text)
    assert ok and st["capacity_wait"] == "2026-12-27T10:00:05Z"


def test_c1_a_write_with_no_race_reads_the_receipts_no_more(tmp_path, monkeypatch):
    fx = setup(tmp_path, monkeypatch)
    seen = []
    real = rc.last_seal
    monkeypatch.setattr(rc, "last_seal", lambda repo, n: seen.append(n) or real(repo, n))
    assert rc.main(["state", "set", "capacity_wait=\"x\""]) == 0
    assert len(seen) == 1
    assert rc.SEAL_MARK not in board(fx)


def test_c1_a_mark_with_no_seal_on_the_receipts_branch_is_not_a_seal(tmp_path, monkeypatch):
    fx = setup(tmp_path, monkeypatch)
    # Someone typed the mark into the board; no seal was ever committed.
    (fx / "comments" / "8" / "board.md").write_text(board(fx).replace(rc.BOARD, f"{rc.BOARD}\n{rc.SEAL_MARK}", 1), encoding="utf-8")
    assert rc.main(["state", "set", "capacity_wait=\"x\""]) == 0
    assert rc.SEAL_MARK not in board(fx) and "✓ by" not in board(fx)


def test_c1_stale_seal_is_a_mark_on_the_board_with_no_seal_gathered():
    stale = getattr(rc, "stale_seal", None)
    assert stale is not None, "scripts/receipts.py has no stale_seal: a board write may drop the seal's mark"
    assert stale(f"{rc.BOARD}\n{rc.SEAL_MARK}\n", None) is True
    assert stale(f"{rc.BOARD}\n{rc.SEAL_MARK}\n", SEAL) is False
    assert stale(f"{rc.BOARD}\n", None) is False
    assert stale("", None) is False and stale(None, None) is False


def test_c1_write_board_calls_fresh_before_render_on_each_attempt():
    body = {"text": rc.BOARD + "\n" + rc.state_block({})}
    order = []

    def read(check=False):
        return 1, body["text"], 0

    def patch(cid, text):
        body["text"] = text

    def fresh(b):
        order.append(("fresh", b))

    def render(st):
        order.append(("render",))
        return rc.BOARD + "\n" + rc.state_block(st)
    assert "fresh" in inspect.signature(rc.write_board).parameters, "write_board has no fresh hook"
    rc.write_board(read, patch, render, {"a": 1}, nap=lambda s: None, fresh=fresh)
    assert order[0] == ("fresh", rc.BOARD + "\n" + rc.state_block({})) and order[1] == ("render",)
