"""An issue's board keeps the seal's mark when the seal lands while another
job writes the board (#1792). A person's `accepted` starts the seal job
(issue-accepted.yml: it seals, then PATCHes the board with SEAL_MARK) and
the autopilot's start at once; the start writes its line with
`receipts.py state set`, which read the seal (none yet) before its
compare-and-swap. When the seal job's PATCH lands between that read and the
start's write, the compare-and-swap sees the board change and draws it
again: it must draw it with the seal read again, never from the old read
with no seal, or the mark is gone until the hourly sweep (the release
scenario `decision-sub-issues` waits for it). Driven through receipts.py's
`board_render` with an in-memory board, and through `receipts.py state set`
on a RECEIPTS_FIXTURE board."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECEIPTS = ROOT / "scripts/receipts.py"


def load():
    spec = importlib.util.spec_from_file_location("receipts_seal_race", RECEIPTS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rc = load()
BODY = "### Problem\n\nx\n"
SEAL = rc.seal(8, BODY, "boss", "abc123", "2026-12-27T00:00:00Z")


def need(name):
    """receipts.py's `name`, asserted to be there, so the code before the
    fix fails the test on an assertion."""
    got = getattr(rc, name, None)
    assert got is not None, f"scripts/receipts.py has no {name}: a board drawn again after a seal keeps the old read's"
    return got


def ctx_unsealed():
    # (ready, seal, merged, autopilot, labels, held, lane): read before the seal.
    return [(True, None, None, None, ["accepted"], "", None)]


def test_c1_render_reads_the_seal_again_while_none_was_read():
    render, sealed, reads = need("board_render"), [None], []

    def reseal():
        reads.append(1)
        return sealed[0]
    ctx = ctx_unsealed()
    first = render({}, ctx, reseal, number=8)
    assert rc.SEAL_MARK not in first and len(reads) == 1
    sealed[0] = SEAL
    second = render({"asked": True}, ctx, reseal, number=8)
    assert second.startswith(f"{rc.BOARD}\n{rc.SEAL_MARK}\n") and "PRD sealed" in second
    # The seal is kept: no further read once one was found.
    render({}, ctx, reseal, number=8)
    assert len(reads) == 2


def test_c1_a_sealed_read_is_never_read_again():
    ctx = [(True, SEAL, None, None, [], "", None)]
    out = need("board_render")({}, ctx, lambda: 1 / 0, number=8)
    assert out.startswith(f"{rc.BOARD}\n{rc.SEAL_MARK}\n")


def test_c1_the_seal_jobs_patch_between_read_and_write_keeps_the_mark():
    """write_board with board_render: the seal job seals and PATCHes the
    board between this job's first read and its check."""
    render, sealed = need("board_render"), [None]
    ctx = ctx_unsealed()
    board = {"body": rc.board_text(8, True, None, None, state={}), "at": 0, "reads": 0}

    def read(check=False):
        board["reads"] += 1
        if board["reads"] == 2:
            sealed[0] = SEAL
            board["body"] = rc.board_text(8, True, SEAL, None, state={})
            board["at"] += 1
        return 1, board["body"], board["at"]

    def patch(cid, text):
        board["body"], board["at"] = text, board["at"] + 1
    rc.write_board(read, patch, lambda st: render(st, ctx, lambda: sealed[0], number=8),
                   {"no_round": "unsealed"}, nap=lambda s: None, rand=lambda: 0.5)
    assert rc.SEAL_MARK in board["body"]
    assert rc.parse_state(board["body"]) == ({"no_round": "unsealed"}, True)


def test_c1_state_set_on_a_fixture_board_sealed_under_it(tmp_path, monkeypatch):
    """`receipts.py state set` on an issue's board: the seal lands, written
    by the seal job with its board, between the write's first read and its
    check. The board written last carries the mark."""
    fx = tmp_path / "fx"
    (fx / "comments" / "8").mkdir(parents=True)
    path = fx / "comments" / "8" / "board.md"
    path.write_text(rc.board_text(8, True, None, None, state={}), encoding="utf-8")
    (tmp_path / "body.md").write_text(BODY, encoding="utf-8")
    for k, v in {"RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "o/r", "NUMBER": "8", "BODY": str(tmp_path / "body.md"),
                 "LABELS_JSON": "[\"accepted\"]", "AUTOPILOT_JSON": "null", "HELD": ""}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("ITEM", raising=False)
    real, calls = rc.board_read, []

    def board_read(repo, number, *a, **kw):
        calls.append(1)
        if len(calls) == 2:
            rc.write("o/r", "issues/8/prd-2026-12-27T00:00:00Z.json", SEAL, "seal")
            st, _ = rc.parse_state(path.read_text(encoding="utf-8"))
            path.write_text(rc.board_text(8, True, SEAL, None, state=st), encoding="utf-8")
        return real(repo, number, *a, **kw)
    monkeypatch.setattr(rc, "board_read", board_read)
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    assert rc.main(["state", "set", "no_round=\"unsealed\""]) == 0
    body = path.read_text(encoding="utf-8")
    assert rc.parse_state(body) == ({"no_round": "unsealed"}, True)
    assert body.startswith(f"{rc.BOARD}\n{rc.SEAL_MARK}\n"), "the seal's mark was drawn away by a write from a read before the seal"
