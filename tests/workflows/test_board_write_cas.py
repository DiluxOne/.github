"""A board's state is written with a compare-and-swap (#1441): scripts/
receipts.py's `write_board` reads the board, applies the job's keys, reads it
again just before the PATCH and writes only when the comment did not change
(its `updated_at` and the hash of its body); on a change it reads again and
re-applies only the job's keys, counters as increments, up to 5 attempts.
Driven through its injected read and patch on an in-memory comment, and
through `receipts.py state set` on a RECEIPTS_FIXTURE board."""
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECEIPTS = ROOT / "scripts/receipts.py"


def load():
    spec = importlib.util.spec_from_file_location("receipts_cas", RECEIPTS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rc = load()


def need(name):
    """receipts.py's `name`: asserted to be there, so a receipts.py without
    the compare-and-swap fails the test on an assertion."""
    got = getattr(rc, name, None)
    assert got is not None, f"scripts/receipts.py has no {name}: a board's write has no compare-and-swap"
    return got


def render(st):
    return rc.BOARD + "\n" + rc.state_block(st)


class Comment:
    """One board comment in memory: read() gives (id, body, updated_at);
    patch() writes it and moves updated_at. `before` runs on each read, by
    its index, to let another writer in at a chosen moment."""

    def __init__(self, state=None):
        self.body = render(state or {})
        self.at = 0
        self.reads = 0
        self.patches = []
        self.before = {}
        self.after_patch = None

    def read(self, check=False):
        self.reads += 1
        hook = self.before.get(self.reads)
        if hook:
            hook()
        return 1, self.body, self.at

    def patch(self, cid, text):
        self.patches.append(text)
        self.body = text
        self.at += 1
        if self.after_patch:
            hook, self.after_patch = self.after_patch, None
            hook()

    def state(self):
        st, ok = rc.parse_state(self.body)
        assert ok
        return st

    def other_writes(self, changes):
        """Another job's write, straight onto the comment."""
        return lambda: self.patch(1, render(rc.set_keys(self.state(), changes)))


def write(c, changes, **kw):
    return need("write_board")(c.read, c.patch, render, changes, nap=lambda s: None, rand=lambda: 0.5, **kw)


# C1: two jobs that write different keys of one board at once: both keys stay.
def test_c1_two_writers_of_different_keys_both_stay():
    c = Comment({"asked": True})
    # The other job writes `catchup` between this job's first read and its
    # check: the check sees the change, reads again and writes on top of it.
    c.before[2] = c.other_writes({"catchup": True})
    write(c, {"swept_start": "2026-12-21T00:00:00Z"})
    st = c.state()
    assert st["catchup"] is True and st["swept_start"] == "2026-12-21T00:00:00Z" and st["asked"] is True
    # The stale state (with no catchup) was never written by this job.
    mine = [p for p in c.patches if "swept_start" in p]
    assert len(mine) == 1 and "catchup" in mine[0]


def test_c1_a_lost_write_is_written_again():
    c = Comment({})
    # Another writer that passed its own check at the same moment writes its
    # stale state over this job's PATCH: the read-back sees the key missing.
    c.after_patch = lambda: c.patch(1, render({"catchup": True}))
    write(c, {"swept_start": "x"})
    st = c.state()
    assert st == {"catchup": True, "swept_start": "x"}


def test_c1_two_rounds_increments_add():
    c = Comment({"rounds": 2})
    # Both jobs read rounds=2 and each wants 3: the other's lands first.
    c.before[2] = c.other_writes({"rounds": 3})
    write(c, {"rounds": 3})
    assert c.state()["rounds"] == 4


def test_c1_merge_changes_counters_runs_and_the_rest():
    first = {"rounds": 1, "runs": [{"n": 1, "free": False}], "asked": True}
    fresh = {"rounds": 2, "runs": [{"n": 1, "free": False}, {"n": 2, "free": True}], "asked": True, "catchup": True}
    got = need("merge_changes")(fresh, first, {"rounds": 2, "runs": [{"n": 1, "free": False}, {"n": 3, "free": False}], "asked": None})
    assert got["rounds"] == 3
    assert sorted(r["n"] for r in got["runs"]) == [1, 2, 3]
    assert "asked" not in got and got["catchup"] is True
    # A counter reset is applied as written.
    assert need("merge_changes")({"rounds": 5}, {"rounds": 4}, {"rounds": 0})["rounds"] == 0


# C2: a write whose comment changed since it was read reads again and retries.
def stale_patch_free(c, changes):
    """Write `changes` and return the patches this job made."""
    before = len(c.patches)
    write(c, changes)
    return c.patches[before:]


def test_c2_updated_at_changed_reads_again_and_retries():
    c = Comment({"asked": True})
    # Only `updated_at` moves (an edit that left the body the same).
    c.before[2] = lambda: setattr(c, "at", c.at + 1)
    mine = stale_patch_free(c, {"catchup": True})
    # Reads: the first, the check that saw the change, the fresh read, its
    # check, then the read-back after the one PATCH.
    assert c.reads == 5 and len(mine) == 1
    assert c.state() == {"asked": True, "catchup": True}


def test_c2_body_changed_reads_again_and_patches_the_fresh_state():
    c = Comment({"asked": True})
    c.before[2] = c.other_writes({"asked": None, "core_wait": 9})
    # The same updated_at, so only the body's hash shows the change.
    c.before[2] = (lambda w: lambda: (w(), setattr(c, "at", 0)))(c.before[2])
    mine = [p for p in stale_patch_free(c, {"catchup": True}) if "catchup" in p]
    assert len(mine) == 1 and c.reads == 5
    # No PATCH of the stale state (asked still there): the fresh one.
    assert c.state() == {"core_wait": 9, "catchup": True}


def fixture(tmp_path, state):
    fx = tmp_path / "fx"
    (fx / "comments" / "8").mkdir(parents=True)
    (fx / "comments" / "8" / "board.md").write_text(rc.pr_board_text(state), encoding="utf-8")
    return fx


def board_state(fx):
    st, ok = rc.parse_state((fx / "comments" / "8" / "board.md").read_text(encoding="utf-8"))
    assert ok
    return st


def test_c2_state_set_on_a_fixture_board_changed_under_it(tmp_path, monkeypatch):
    fx = fixture(tmp_path, {"rounds": 1})
    for k, v in {"RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "o/r", "NUMBER": "8", "ITEM": "pr"}.items():
        monkeypatch.setenv(k, v)
    real, calls = need("board_read"), []

    def board_read(repo, number, *a, **kw):
        calls.append(1)
        if len(calls) == 2:
            # Another job writes its key between this job's read and its check.
            path = fx / "comments" / "8" / "board.md"
            path.write_text(rc.pr_board_text(dict(board_state(fx), catchup=True)), encoding="utf-8")
        return real(repo, number, *a, **kw)
    monkeypatch.setattr(rc, "board_read", board_read)
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    assert rc.main(["state", "set", "swept_start=\"2026-12-21\"", "rounds=2"]) == 0
    assert board_state(fx) == {"rounds": 2, "catchup": True, "swept_start": "2026-12-21"}
    assert len(calls) == 5


def test_c2_state_set_through_the_cli_still_writes(tmp_path):
    fx = fixture(tmp_path, {"asked": True})
    env = dict(os.environ, RECEIPTS_FIXTURE=str(fx), GITHUB_REPOSITORY="o/r", NUMBER="8", ITEM="pr")
    r = subprocess.run([sys.executable, str(RECEIPTS), "state", "set", "catchup=true"], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert board_state(fx) == {"asked": True, "catchup": True}


# C3: a retry that keeps failing stops at its limit, and the job fails saying so.
def test_c3_five_attempts_then_not_written():
    c = Comment({})
    naps = []
    for i in range(2, 40, 2):
        c.before[i] = (lambda: setattr(c, "at", c.at + 1))
    try:
        need("write_board")(c.read, c.patch, render, {"swept_start": "x", "catchup": True}, nap=naps.append, rand=lambda: 1.0)
        raise AssertionError("written")
    except need("NotWritten") as e:
        assert e.keys == ["catchup", "swept_start"] and e.attempts == 5
    assert c.patches == [] and c.reads == 10
    assert len(naps) == 4 and all(0 <= s <= 5 for s in naps)


def test_c3_state_set_exits_1_with_the_error_line(tmp_path, monkeypatch, capsys):
    fx = fixture(tmp_path, {"rounds": 1})
    for k, v in {"RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "DiluxOne/x", "NUMBER": "8", "ITEM": "pr"}.items():
        monkeypatch.setenv(k, v)
    real, calls = need("board_read"), []

    def board_read(repo, number, *a, **kw):
        calls.append(1)
        got = real(repo, number, *a, **kw)
        if len(calls) % 2 == 0:
            # Changed before every PATCH: the check never matches.
            return got[0], got[1], (got[2] or 0) + len(calls)
        return got
    monkeypatch.setattr(rc, "board_read", board_read)
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    before = (fx / "comments" / "8" / "board.md").read_text(encoding="utf-8")
    assert rc.main(["state", "set", "swept_start=\"x\"", "catchup=true"]) == 1
    out = capsys.readouterr()
    line = "::error::DiluxOne/x#8's board: catchup, swept_start not written after 5 attempts, the comment kept changing"
    assert line in out.out.splitlines() and line in out.err
    assert len(calls) == 10
    assert (fx / "comments" / "8" / "board.md").read_text(encoding="utf-8") == before
    assert '"x"' not in out.out and "true" not in out.out
