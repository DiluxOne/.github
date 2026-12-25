"""#1680: an autopilot pull request GitHub did not link to its issue leaves it
open when it merges, and what depends on it waits for ever. The sweep's
`close-unlinked` closes it, with the reading of the issue #1580 added."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("autopilot_1680", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

MERGED, LATER, EARLIER = "2026-12-24T23:45:41Z", "2026-12-24T23:59:00Z", "2026-12-20T10:00:00Z"


def pull(**over):
    return {"number": 600, "url": "https://github.com/o/r/pull/600", "mergedAt": MERGED, "baseRefName": "main", "closingIssuesReferences": [],
            "author": {"login": "app/dilux-bot"}, "labels": [{"name": "autopilot"}], "body": "## Why\n\nCloses #594. The autopilot works it here.",
            "headRefName": "feat/594-a-store", "isCrossRepository": False, **over}


def sweep(monkeypatch, prs, state="OPEN", events=(), board=None, intact=True, refused=()):
    """(exit code, the `gh issue close` calls) of `sweep close-unlinked`."""
    assert hasattr(ap, "close_unlinked"), "the sweep closes no issue its merge left open"
    closed = []

    def gh(*a, **k):
        if a[:2] == ("pr", "list"):
            if isinstance(prs, Exception):
                raise prs
            return json.dumps(prs)
        if a[:2] == ("issue", "view"):
            return json.dumps({"state": state})
        if a[:2] == ("issue", "close"):
            if a[2] in refused:
                raise RuntimeError("HTTP 403")
            closed.append(a)
            return ""
        if a[0] == "api" and a[1].endswith("/events"):
            return json.dumps([list(events)])
        if a[0] == "api":
            return "main\n"
        raise AssertionError(a)
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda *a, **k: (board or {}, intact))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    return ap.main(["sweep", "close-unlinked"]), closed


def test_c1_the_issue_its_merge_left_open_is_closed_with_the_link(monkeypatch):
    code, closed = sweep(monkeypatch, [pull()], events=[{"event": "reopened", "created_at": EARLIER}])
    assert code == 0 and len(closed) == 1, closed
    assert closed[0][2] == "594" and closed[0][closed[0].index("--reason") + 1] == "completed"
    assert "https://github.com/o/r/pull/600" in closed[0][closed[0].index("--comment") + 1]


def test_c1_a_closed_one_is_left_alone(monkeypatch):
    assert sweep(monkeypatch, [pull()], state="CLOSED") == (0, [])


@pytest.mark.parametrize("over", [{"headRefName": "feat/595-a-store"}, {"headRefName": "a-store"}, {"body": "No issue."},
                                  {"body": "Closes #594\nCloses #595"}], ids=["they differ", "the body alone", "the branch alone", "two"])
def test_c2_the_body_and_the_branch_must_name_the_same_one(monkeypatch, over):
    assert sweep(monkeypatch, [pull(**over)]) == (0, [])


@pytest.mark.parametrize("over", [{"author": {"login": "someone"}}, {"labels": []}, {"isCrossRepository": True}, {"baseRefName": "next"},
                                  {"closingIssuesReferences": [{"number": 594}]}],
                         ids=["not the bot's", "no autopilot", "a fork's", "another base", "linked"])
def test_c3_only_the_autopilots_own_on_the_default_branch(monkeypatch, over):
    assert sweep(monkeypatch, [pull(**over)]) == (0, [])


def test_c4_one_reopened_after_the_merge_stays_open(monkeypatch):
    assert sweep(monkeypatch, [pull()], events=[{"event": "reopened", "created_at": LATER}]) == (0, [])


@pytest.mark.parametrize("given", [{"over": {"labels": [{"name": "autopilot"}, {"name": "reverted"}]}}, {"board": {"split": {"parts": [{"key": "a"}]}}}, {"intact": False}],
                         ids=["reverted", "split into parts", "a board edited by hand"])
def test_one_that_closes_by_another_rule_stays_open(monkeypatch, given):
    over = given.get("over") or {}
    assert sweep(monkeypatch, [pull(**over)], **{k: v for k, v in given.items() if k != "over"}) == (0, [])


def test_c5_unread_merged_pull_requests_close_nothing_and_say_so(monkeypatch, capsys):
    code, closed = sweep(monkeypatch, RuntimeError("HTTP 500"))
    assert code == 1 and closed == [] and "::error::" in capsys.readouterr().out


def test_a_list_that_reaches_the_cap_says_so(monkeypatch, capsys):
    monkeypatch.setattr(ap, "OPEN_PRS_CAP", 1)
    assert sweep(monkeypatch, [pull(body="No issue.")]) == (0, [])
    assert "::warning::o/r: the autopilot's pull requests merged since" in capsys.readouterr().out


def test_one_that_cannot_be_closed_fails_the_pass_and_the_next_one_goes_on(monkeypatch, capsys):
    other = pull(number=601, body="Closes #595", headRefName="fix/595-a-store")
    code, closed = sweep(monkeypatch, [pull(), other], refused=("594",))
    assert code == 1 and [c[2] for c in closed] == ["595"], closed
    assert "::error::#594, which #600 did" in capsys.readouterr().out


def test_the_sweep_runs_it_before_it_starts_anything():
    steps = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))["jobs"]["sweep"]["steps"]
    names = [s.get("name") for s in steps]
    assert "Close an issue its merge left open" in names
    at = names.index("Close an issue its merge left open")
    assert at < names.index("Start a missed one")
    assert "sweep close-unlinked" in steps[at]["run"]
