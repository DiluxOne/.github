"""#1629: the release scenario `sweep-in-step` can pass.

Two faults kept it red whatever the engine did. Its draft, the autopilot's
fixed change of a complete Feature, merged on its own before its row was
read (C1), and it compared the draft's head against `main`'s tip, which
another scenario's merge moves after the sweep ran (C2). Its draft's path
was made high risk in the test repository's kind so that G7 would leave its
merge to a person (C1 still holds that floor; #1652 found the draft merges on
its own all the same, in the `human-issue` lane, and reads it merged or not),
and the comparison's base is the commit the
scenario's own `push: behind` landed (C3 names it when the draft is still
behind it). C4: it stays a gate, or in the quarantine of #1621 while #1652
repairs it. `gh` is a stub: no call reaches GitHub, nothing sleeps."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("release_scenarios_1629", ROOT / "scripts/release-scenarios.py")
scen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scen)

CONF = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text())
PACK = yaml.safe_load((ROOT / "kinds/engine-test/pack.yml").read_text())
REPO = "DiluxOne/test-repo"
COMPARE = re.compile(r"/compare/(?P<base>[^/]+?)\.\.\.(?P<head>[^/]+)$")


def by_id(sid):
    found = [s for s in CONF["scenarios"] if s.get("id") == sid]
    assert found, f"no scenario {sid} in tests/release/scenarios.yml"
    return found[0]


def floor(path):
    high, low = scen.risk_patterns()
    return scen.path_floor(path, high, low)


# C1 ---------------------------------------------------------------------

def test_the_scenarios_draft_is_high_risk_from_its_path():
    # The draft is the autopilot's fixed change alone (pack.yml
    # `fixed-change`): its one file gets the high floor from its path.
    draft = PACK["fixed-change"]["file"].format(scenario="sweep-in-step", n=1)
    assert draft == "scenarios/sweep-in-step/1.test.md"
    assert floor(draft) == "high"
    assert floor("scenarios/sweep-in-step/12.test.md") == "high"


def test_the_landing_that_leaves_it_behind_still_merges_on_its_own():
    # `push: behind` lands scenarios/sweep-in-step/behind.md on main through
    # a docs pull request that must merge: it is not high risk.
    assert floor("scenarios/sweep-in-step/behind.md") != "high"
    # Another scenario's fixed change is not touched.
    assert floor("scenarios/ready-behind-main/1.test.md") != "high"


def test_the_kinds_high_risk_names_exactly_the_drafts_pattern():
    surface = yaml.safe_load((ROOT / "kinds/engine-test/surface.yml").read_text())
    assert "scenarios/sweep-in-step/*.test.md" in surface["high-risk"]
    assert not scen.risk_problems(CONF["scenarios"], *scen.risk_patterns())


# C2 ---------------------------------------------------------------------

LANDED = "a" * 40  # the commit the scenario's `push: behind` landed on main
HEAD = "b" * 40    # the draft's head


class Gh:
    """A stub `gh`: the scenario's issue 5, closed by the autopilot's draft
    7 (head HEAD); its landing issue 13 and its pull request 14 to main,
    merged as LANDED; the central repository's sweep runs, green. `behind`
    maps a comparison's base to its `behind_by`: main's tip has moved on
    past LANDED when another scenario merged after the sweep."""

    def __init__(self, behind):
        self.behind, self.calls, self.issues = behind, [], 0

    def __call__(self, *a, input=None, token=None):
        self.calls.append(a)
        if a[:2] == ("issue", "create"):
            self.issues += 1
            return f"https://github.com/{REPO}/issues/{5 if self.issues == 1 else 13}\n"
        if a[:2] == ("pr", "create"):
            return f"https://github.com/{REPO}/pull/14\n"
        if a[:2] == ("issue", "view"):
            return json.dumps({"labels": [{"name": "accepted"}], "comments": [], "state": "OPEN",
                               "closedByPullRequestsReferences": [{"number": 7, "repository": {"nameWithOwner": REPO}}]})
        if a[:3] == ("pr", "view", "14"):
            return json.dumps({"labels": [], "comments": [], "state": "MERGED", "mergedAt": "2026-12-20T10:03:00Z",
                               "body": "Closes #13", "mergeCommit": {"oid": LANDED}})
        if a[:2] == ("pr", "view"):
            return json.dumps({"number": 7, "body": "- [x] **C1**\n\nCloses #5", "headRefName": "feat/5-a-greeting", "headRefOid": HEAD,
                               "title": "feat: a greeting", "isDraft": True, "comments": []})
        if a[:2] == ("run", "list") and "--workflow" in a:
            return json.dumps([{"displayTitle": f"Autopilot in step with main · {REPO} 12", "status": "completed", "conclusion": "success",
                                "createdAt": "2026-12-20T10:05:00Z", "url": "https://github.com/DiluxOne/.github/actions/runs/1"}])
        cmp = COMPARE.search(a[1]) if a[:1] == ("api",) else None
        if cmp:
            return f"{self.behind.get(cmp['base'], 0)}\n"
        if a[:1] == ("api",) and "/contents/" in a[1] and "?ref=" in a[1]:
            raise scen.GhError("gh api: HTTP 404: Not Found", 1, "", "HTTP 404")
        if a[-1:] == (".sha",):
            return "s\n"
        return "[]"


def compared(stub):
    found = [COMPARE.search(a[1]) for a in stub.calls if a[:1] == ("api",)]
    return [f"{m['base']}...{m['head']}" for m in found if m]


def play(behind):
    """The scenario whole from its landing on: its `push: behind`, then its
    `expect`, against what the stub says."""
    s = {**by_id("sweep-in-step"), "steps": [{"push": "behind"}]}
    stub = Gh(behind)
    real = scen.now_iso
    scen.now_iso = lambda: "2026-12-20T10:00:00Z"
    try:
        row = scen._play(s, REPO, "v7-next", CONF.get("bodies") or {}, stub, lambda _s: None, minutes=1, run_id="r1")
    finally:
        scen.now_iso = real
    return row, stub


def test_the_landing_keeps_the_commit_it_merged():
    seen = scen.observe(REPO, "pr", "14", Gh({}), False)
    assert seen["merged"] is True
    assert seen.get("merge_commit") == LANDED


def test_a_later_commit_on_main_does_not_make_it_fail():
    # Main's tip is 2 commits past the draft (another scenario merged after
    # the sweep), but the draft has the commit its own landing merged.
    row, stub = play({"main": 2, LANDED: 0})
    assert row["ok"] is True, row["why"]
    assert compared(stub) and all(c == f"{LANDED}...{HEAD}" for c in compared(stub))


def test_the_comparison_reads_the_base_it_is_given():
    seen = scen.observe(REPO, "issue", "5", Gh({"main": 2, LANDED: 0}), False, behind=LANDED)
    assert seen["pull"]["behind"] is False
    assert seen["pull"].get("behind_of") == LANDED


def test_with_no_landed_commit_it_compares_against_main():
    stub = Gh({"main": 2})
    seen = scen.observe(REPO, "issue", "5", stub, False, behind="main")
    assert seen["pull"]["behind"] is True and seen["pull"].get("behind_of") == "main"
    # A base that is no commit oid never goes into the API path.
    stub = Gh({"main": 0})
    seen = scen.observe(REPO, "issue", "5", stub, False, behind="x/../../evil")
    assert compared(stub) == [f"main...{HEAD}"] and seen["pull"].get("behind_of") == "main"


# C3 ---------------------------------------------------------------------

def test_a_sweep_that_does_not_bring_it_in_step_fails_naming_the_commit():
    row, _ = play({"main": 3, LANDED: 1})
    assert row["ok"] is False
    assert any(f"still behind {LANDED}" in w and "push behind" in w for w in row["why"]), row["why"]


def test_holds_names_the_base_it_read():
    expect = {"pull": {"behind": False}}
    assert scen.holds(expect, {"pull": {"behind": True, "behind_of": LANDED}})[0] == \
        f"the pull request is still behind {LANDED}, the commit `push behind` landed on main"
    assert scen.holds(expect, {"pull": {"behind": True, "behind_of": "main"}})[0] == "the pull request is still behind main"
    assert scen.holds(expect, {"pull": {"behind": True}})[0] == "the pull request is still behind main"
    assert scen.holds(expect, {"pull": {"behind": False, "behind_of": LANDED}}) == []


# C4 ---------------------------------------------------------------------

def test_the_scenario_is_a_gate_or_in_the_quarantine_never_both():
    s = by_id("sweep-in-step")
    aside = "sweep-in-step" in [q.get("id") for q in CONF.get("quarantine") or []]
    assert (s.get("gate") is True) is not aside
    # What `release-scenarios.py coverage` runs passes with it: the sweep,
    # the risk floors and the quarantine.
    assert scen.problems(CONF) == []
    assert not scen.sweep_problems(CONF["scenarios"], CONF.get("quarantine") or [])
    assert not scen.quarantine_problems(CONF["scenarios"], CONF.get("quarantine") or [])


def test_the_coverage_command_passes():
    import subprocess
    got = subprocess.run([sys.executable, str(ROOT / "scripts/release-scenarios.py"), "coverage"], capture_output=True, text=True, cwd=ROOT)
    assert got.returncode == 0, got.stdout + got.stderr
