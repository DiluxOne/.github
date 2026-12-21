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

    def read(self):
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
    return rc.write_board(c.read, c.patch, render, changes, nap=lambda s: None, rand=lambda: 0.5, **kw)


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
    got = rc.merge_changes(fresh, first, {"rounds": 2, "runs": [{"n": 1, "free": False}, {"n": 3, "free": False}], "asked": None})
    assert got["rounds"] == 3
    assert sorted(r["n"] for r in got["runs"]) == [1, 2, 3]
    assert "asked" not in got and got["catchup"] is True
    # A counter reset is applied as written.
    assert rc.merge_changes({"rounds": 5}, {"rounds": 4}, {"rounds": 0})["rounds"] == 0
