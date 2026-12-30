"""#1922: `autopilot.py capacity-gate` takes the line `set_board` prints when
it clears an earlier `capacity_wait` for a wait: autopilot.yml reads anything
on stdout as the reason to wait, so an issue that may start (a place is free)
loses its turn. Its stdout must be empty when the issue may start."""
import importlib.util
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAP = {"per-repo": 2, "org": 6, "busy-queue": 5, "verify-timeout-minutes": 180}
EARLIER_WAIT = "Waits for capacity: 2 of 2 autopilot runs in use"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1922", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_capacity_gate_prints_nothing_on_stdout_when_it_clears_an_earlier_wait(monkeypatch, capsys):
    mod = load()
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/a")
    monkeypatch.setenv("NUMBER", "9")
    monkeypatch.setenv("OWN_RUN", "99")
    monkeypatch.setattr(mod, "capacity_applies", lambda conf, repo: True)
    monkeypatch.setattr(mod.org, "load", lambda *a, **k: {})
    monkeypatch.setattr(mod, "capacity_in_force", lambda *a, **k: (dict(CAP), []))
    # A place is free: no autopilot run of the repository is in use.
    monkeypatch.setattr(mod, "autopilot_runs_in_use", lambda *a, **k: 0)

    board = {"capacity_wait": EARLIER_WAIT}
    sets = []

    def fake_run(cmd, *a, **k):
        # receipts.py `state get` / `state set`, as it answers: `set` prints
        # the board's line on stdout (and stderr), as the real one does.
        args = [str(c) for c in cmd]
        assert args[1].endswith("receipts.py") and args[2] == "state", args
        if args[3] == "get":
            return subprocess.CompletedProcess(cmd, 0, json.dumps(board), "")
        sets.append(args[4:])
        board.pop("capacity_wait", None)
        line = "#9's board: " + json.dumps({"capacity_wait": None})
        return subprocess.CompletedProcess(cmd, 0, line + "\n", line + "\n")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)

    assert mod.main(["capacity-gate"]) == 0
    out = capsys.readouterr().out
    # The earlier wait did come off the board (C1) ...
    assert sets == [["capacity_wait="]]
    assert "capacity_wait" not in board
    # ... and the issue may start, so stdout, which autopilot.yml reads as a
    # reason to wait, holds nothing.
    assert out == "", f"stdout of an issue that may start: {out!r}"
