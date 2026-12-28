"""#1812: an open autopilot pull request whose issue is closed holds nothing
of the core, draft or ready, so an accepted issue that shares a part of the
core starts. Uses `core_others` and `core_busy` with gh stood in."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = [".github/workflows/"]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_issue_1812", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def weigh(ap, monkeypatch, is_draft, state):
    monkeypatch.setattr(ap.org, "core_key", lambda f, core: "core" if str(f).startswith(".github/workflows/") else None)
    pr = {"number": 1806, "isDraft": is_draft, "files": [{"path": ".github/workflows/autopilot.yml"}],
          "closingIssuesReferences": [{"number": 1796}], "author": {"login": "dilux-bot"}}

    def read(*args):
        return json.dumps({"labels": [{"name": "accepted"}], "state": state})

    got = ap.core_others("o/r", [pr], read=read, blocked_of=lambda repo, n: [],
                         board_of=lambda repo, n: ({}, True), write=lambda repo, n, **k: None,
                         lanes=["lane:adopt"])
    return got, ap.core_busy([".github/workflows/x.yml"], CORE, got)


def test_a_draft_whose_issue_is_closed_does_not_hold_the_core(monkeypatch):
    got, busy = weigh(autopilot(), monkeypatch, True, "CLOSED")
    assert busy == 0, got


def test_a_ready_pull_request_whose_issue_is_closed_does_not_hold_the_core(monkeypatch):
    got, busy = weigh(autopilot(), monkeypatch, False, "CLOSED")
    assert busy == 0, got
