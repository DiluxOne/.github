"""#1799: the release scenario `ready-behind-main` reads its pull request
whether or not it merged.

The scenario waits until its draft's criteria are ticked before its `push:
behind` lands. Its issue is accepted by a person, so its pull request is
worked in the `human-issue` lane, which no risk holds (#1344): once ready it
can merge on its own before the row is read, and the issue's closing
references then list it no more. #1652 read the pull request the scenario
saw only for the polls that read `behind`; `ready-behind-main`'s `expect`
reads `closes` alone, so the row failed with "does not say Closes". C1:
every poll of the issue reads the pull request an earlier poll saw closing
it. `gh` is a stub: no call reaches GitHub, nothing sleeps."""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("release_scenarios_1799", ROOT / "scripts/release-scenarios.py")
scen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scen)

CONF = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text())
REPO = "DiluxOne/test-repo"
LANDED = "a" * 40
HEAD = "b" * 40


def by_id(sid):
    found = [s for s in CONF["scenarios"] if s.get("id") == sid]
    assert found, f"no scenario {sid} in tests/release/scenarios.yml"
    return found[0]


class Gh:
    """A stub `gh`: the scenario's issue 5, closed by the autopilot's pull
    request 7 (criteria ticked); its landing issue 13 and its pull request
    14 to main, merged as LANDED. `listed`: how many reads of issue 5 still
    list 7 among its closing references (None: every one); after that, 7
    has merged and the issue is closed. `pull`: the pull request the issue
    lists (7, or None for none ever)."""

    def __init__(self, listed=None, pull=7):
        self.listed, self.pull = listed, pull
        self.calls, self.issues, self.views, self.reads = [], 0, 0, 0

    def __call__(self, *a, input=None, token=None):
        self.calls.append(a)
        if a[:2] == ("issue", "create"):
            self.issues += 1
            return f"https://github.com/{REPO}/issues/{5 if self.issues == 1 else 13}\n"
        if a[:2] == ("pr", "create"):
            return f"https://github.com/{REPO}/pull/14\n"
        if a[:3] == ("issue", "view", "5"):
            self.views += 1
            listed = self.pull is not None and (self.listed is None or self.views <= self.listed)
            return json.dumps({"labels": [{"name": "accepted"}], "comments": [], "state": "OPEN" if listed else "CLOSED",
                               "closedByPullRequestsReferences": [{"number": self.pull}] if listed else []})
        if a[:3] == ("pr", "view", "14"):
            return json.dumps({"labels": [], "comments": [], "state": "MERGED", "mergedAt": "2026-12-20T10:03:00Z",
                               "body": "Closes #13", "mergeCommit": {"oid": LANDED}})
        if a[:3] == ("pr", "view", "7"):
            self.reads += 1
            merged = self.listed is not None and self.views > self.listed
            return json.dumps({"number": 7, "body": "- [x] **C1**\n\nCloses #5", "headRefName": "feat/5-a-greeting", "headRefOid": HEAD,
                               "title": "feat: a greeting, behind", "isDraft": False, "comments": [],
                               "mergedAt": "2026-12-20T10:20:00Z" if merged else None})
        if a[:1] == ("api",) and "/contents/" in a[1] and "?ref=" in a[1]:
            raise scen.GhError("gh api: HTTP 404: Not Found", 1, "", "HTTP 404")
        if a[-1:] == (".sha",):
            return "s\n"
        return "[]"


def play(stub, minutes=1):
    """The scenario from its ticked criteria on: the `until` that waits on
    them, its `push: behind`, then its `expect`, as the file says."""
    s = by_id("ready-behind-main")
    steps = [st for st in s["steps"] if isinstance(st.get("until"), dict) and "pull" in st["until"] or "push" in st]
    assert [list(st) for st in steps] == [["until"], ["push"]], s["steps"]
    real = scen.now_iso
    scen.now_iso = lambda: "2026-12-20T10:00:00Z"
    try:
        return scen._play({**s, "steps": steps}, REPO, "v7-next", CONF.get("bodies") or {}, stub, lambda _s: None,
                          minutes=minutes, run_id="r1")
    finally:
        scen.now_iso = real


def test_the_scenario_still_expects_only_closes():
    s = by_id("ready-behind-main")
    assert s["expect"] == {"pull": {"closes": True}}
    assert scen.problems(CONF) == []


def test_a_ready_pull_request_that_merged_before_the_row_is_read_still_passes():
    # The `until` poll sees the draft, its criteria ticked; it merges while
    # `push: behind` lands, and the issue lists it no more.
    stub = Gh(listed=1)
    row = play(stub)
    assert row["ok"] is True, row["why"]
    assert stub.views >= 2 and stub.reads >= 2


def test_an_open_pull_request_is_read_as_before():
    row = play(Gh())
    assert row["ok"] is True, row["why"]


def test_a_pull_request_never_seen_closing_the_issue_still_fails():
    # No poll ever saw a pull request closing the issue: none is read, and
    # `closes` fails as before.
    stub = Gh(pull=None)
    row = play(stub)
    assert row["ok"] is False
    assert not any(a[:3] == ("pr", "view", "7") for a in stub.calls)
