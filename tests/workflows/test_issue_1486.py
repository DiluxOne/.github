"""#1486: a pull request that waits on a person, or whose issue is no
longer accepted, does not hold the engine's core (C2), and the silent-end
retries are counted from the pull request's own comments (C3). Uses
`core_others`, `core_busy` and the run end's pure helpers, with gh stood in."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = [".github/workflows/"]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_issue_1486", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pull(n, issue, draft, labels=()):
    return {"number": n, "isDraft": draft, "files": [{"path": ".github/workflows/autopilot.yml"}],
            "labels": [{"name": l} for l in labels],
            "closingIssuesReferences": [{"number": issue}], "author": {"login": "dilux-bot"}}


def weigh(ap, monkeypatch, prs, issue_labels=("accepted",)):
    monkeypatch.setattr(ap.org, "core_key", lambda f, core: "core" if str(f).startswith(".github/workflows/") else None)
    written = []

    def read(*args):
        return json.dumps({"labels": [{"name": l} for l in issue_labels], "state": "OPEN"})

    got = ap.core_others("o/r", prs, read=read, blocked_of=lambda repo, n: [],
                         board_of=lambda repo, n: ({}, True), write=lambda repo, n, **k: written.append((n, k)),
                         lanes=["lane:adopt"])
    return got, ap.core_busy([".github/workflows/x.yml"], CORE, got), written


def test_c2_the_oldest_core_pull_request_labelled_needs_human_does_not_hold_it(monkeypatch):
    ap = autopilot()
    for draft in (True, False):
        got, busy, written = weigh(ap, monkeypatch, [pull(1473, 1400, draft, ["autopilot", "needs-human"])])
        # The waiting issue starts: nothing holds the core.
        assert busy == 0, (draft, got)
        # Nothing is written on its board: once a person answers and
        # needs-human comes off, it takes its old place again.
        assert written == [] and got[0]["released"] is False, (draft, got, written)


def test_c2_without_needs_human_it_still_holds_it(monkeypatch):
    ap = autopilot()
    for draft in (True, False):
        got, busy, _ = weigh(ap, monkeypatch, [pull(1473, 1400, draft, ["autopilot"])])
        assert busy == 1473, (draft, got)


def test_c2_a_newer_one_still_holds_it_when_the_oldest_waits_on_a_person(monkeypatch):
    ap = autopilot()
    got, busy, _ = weigh(ap, monkeypatch, [pull(1473, 1400, True, ["needs-human"]), pull(1480, 1477, True)])
    assert busy == 1480, got


def test_c2_a_ready_pull_request_whose_issue_is_not_accepted_lets_go(monkeypatch):
    # The maintainer's answer on #1486: draft or not, an open pull request
    # whose issue is no longer accepted does not hold the core.
    ap = autopilot()
    got, busy, written = weigh(ap, monkeypatch, [pull(1473, 1400, False)], issue_labels=())
    assert busy == 0, got
    assert written == [(1400, {"core_released": True})]
    # Its issue accepted again, or a lane's: it holds as before.
    for labels in (("accepted",), ("lane:adopt",)):
        assert weigh(ap, monkeypatch, [pull(1473, 1400, False)], issue_labels=labels)[1] == 1473
