"""#1445 C1: given a sweep that reads no pull request, when the release
scenarios run, then the release lane fails.

The scenario `sweep-in-step` (`gate: true`) leaves an accepted issue's
autopilot draft behind main and expects what only the sweep does: the draft
brought in step (`expect.pull.behind: false`) and the sweep's run for the
test repository in the central repository concluding success
(`expect.sweep: success`). A sweep that reads no pull request fails its
"items it could not read" step (#1437) or leaves the draft behind, so the
scenario fails; being a gate, the lane releases nothing. The coverage fails
when no gating scenario expects the sweep, so it cannot be dropped silently.
`gh` is a stub: no call reaches GitHub, nothing sleeps."""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("release_scenarios_1445", ROOT / "scripts/release-scenarios.py")
scen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scen)

CONF = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text())
REPO = "DiluxOne/test-repo"
SINCE = "2026-12-20T10:00:00Z"


def by_id(sid):
    found = [s for s in CONF["scenarios"] if s.get("id") == sid]
    assert found, f"no scenario {sid} in tests/release/scenarios.yml"
    return found[0]

def need(mod, name):
    """`mod.name`, asserted there: before the change it is not."""
    fn = getattr(mod, name, None)
    assert fn is not None, f"{name} is missing"
    return fn



def sweep_run(conclusion, title=f"Autopilot in step with main · {REPO} 12", created="2026-12-20T10:05:00Z", status="completed"):
    return {"displayTitle": title, "status": status, "conclusion": conclusion, "createdAt": created,
            "url": "https://github.com/DiluxOne/.github/actions/runs/1"}


def test_the_scenario_is_a_gate_that_expects_the_sweep():
    s = by_id("sweep-in-step")
    # A gate, or set aside in the open while #1652 repairs it (#1621).
    assert s.get("gate") is True or "sweep-in-step" in [q.get("id") for q in CONF.get("quarantine") or []]
    assert s["expect"].get("sweep") == "success"
    assert s["expect"]["pull"].get("behind") is False
    # The draft is left behind main by a pull request of the scenario that
    # merges, which makes the test repository ask for the sweep.
    assert any(isinstance(st, dict) and st.get("push") == "behind" for st in s.get("steps") or [])


def test_the_sweeps_conclusion_is_read_from_its_runs_for_the_test_repository():
    assert need(scen, "sweep_conclusion")([sweep_run("success")], REPO, SINCE) == "success"
    # #1437: the sweep that reads no pull request fails its read step.
    assert need(scen, "sweep_conclusion")([sweep_run("success"), sweep_run("failure", created="2026-12-20T10:07:00Z")], REPO, SINCE) == "failure"
    assert need(scen, "sweep_conclusion")([sweep_run("startup_failure")], REPO, SINCE) == "failure"
    # Not yet: none, one still running, one before the scenario, another repository's.
    assert need(scen, "sweep_conclusion")([], REPO, SINCE) == ""
    assert need(scen, "sweep_conclusion")([sweep_run("", status="in_progress")], REPO, SINCE) == ""
    assert need(scen, "sweep_conclusion")([sweep_run("failure", created="2026-12-20T09:00:00Z")], REPO, SINCE) == ""
    assert need(scen, "sweep_conclusion")([sweep_run("failure", title="Autopilot in step with main · DiluxOne/other 3")], REPO, SINCE) == ""
    # A name GitHub trimmed of its number is still the repository's.
    assert need(scen, "sweep_conclusion")([sweep_run("failure", title=f"Autopilot in step with main · {REPO}")], REPO, SINCE) == "failure"
    # The scheduled sweep of every repository names none.
    assert need(scen, "sweep_conclusion")([sweep_run("failure", title="Autopilot in step with main")], REPO, SINCE) == ""


def test_a_sweep_that_reads_no_pull_request_fails_the_expectation():
    expect = by_id("sweep-in-step")["expect"]
    ok = {"pull": {"behind": False, "body": "Closes #5", "number": "7"}, "number": "5", "sweep": "success"}
    assert scen.holds(expect, ok) == []
    failed = scen.holds(expect, {**ok, "sweep": "failure"})
    assert failed and any("sweep" in w for w in failed)
    assert scen.hopeless(expect, {**ok, "sweep": "failure"})
    behind = scen.holds(expect, {**ok, "pull": {**ok["pull"], "behind": True}})
    assert behind and any("behind" in w for w in behind)
    assert scen.holds(expect, {**ok, "sweep": ""})


def test_the_coverage_fails_with_no_gating_scenario_that_expects_the_sweep():
    scenarios = [dict(s) for s in CONF["scenarios"]]
    gated = [{**s, "gate": True} if s.get("id") == "sweep-in-step" else s for s in scenarios]
    assert not [p for p in need(scen, "sweep_problems")(gated)]
    dropped = [s for s in scenarios if s.get("id") != "sweep-in-step"]
    assert need(scen, "sweep_problems")(dropped)
    ungated = [{**s, "gate": False} if s.get("id") == "sweep-in-step" else s for s in scenarios]
    assert need(scen, "sweep_problems")(ungated)
    # The real coverage (`release-scenarios.py coverage`) names it.
    assert not [p for p in scen.problems(CONF) if "sweep" in p]
    assert any("expects the sweep" in p for p in scen.problems({**CONF, "scenarios": ungated, "quarantine": []}))


class Gh:
    """A stub `gh`: the issue the scenario opens, its accepted draft that
    closes it, behind main or not, and the central repository's sweep runs."""

    def __init__(self, sweep, behind_by):
        self.sweep, self.behind_by, self.calls = sweep, behind_by, []

    def __call__(self, *args, input=None, token=None):
        self.calls.append(args)
        if args[:2] == ("issue", "create"):
            return f"https://github.com/{REPO}/issues/5\n"
        if args[:2] == ("pr", "create"):
            return f"https://github.com/{REPO}/pull/6\n"
        if args[:2] == ("issue", "view"):
            return json.dumps({"labels": [{"name": "accepted"}], "comments": [{"body": "<!-- dx-prd-seal -->", "author": {"login": "dilux-bot"}}],
                               "state": "OPEN", "closedByPullRequestsReferences": [{"number": 7, "url": f"https://github.com/{REPO}/pull/7"}]})
        if args[:2] == ("pr", "view"):
            if "mergedAt" in " ".join(args):
                return json.dumps({"labels": [], "comments": [], "state": "MERGED", "mergedAt": "2026-12-20T10:03:00Z"})
            return json.dumps({"number": 7, "body": "- [x] **C1**\n\nCloses #5", "headRefName": "feat/5-a-greeting", "headRefOid": "abc" * 13 + "d",
                               "title": "feat: a greeting", "isDraft": True, "comments": []})
        if args[:2] == ("run", "list") and "--workflow" in args:
            return json.dumps(self.sweep)
        if args[:1] == ("api",) and "/compare/" in args[1]:
            return f"{self.behind_by}\n"
        return "[]"


def played(sweep, behind_by):
    # Its setup (the acceptance, the draft, the landing that leaves it
    # behind) is played by the scenarios it shares with ready-behind-main;
    # here, its `expect` against what the sweep left.
    s = {**by_id("sweep-in-step"), "steps": []}
    stub = Gh(sweep, behind_by)
    when = "2026-12-20T10:00:00Z"
    real = scen.now_iso
    scen.now_iso = lambda: when
    try:
        row = scen._play(s, REPO, "v7-next", CONF.get("bodies") or {}, stub, lambda _s: None, minutes=1, run_id="r1")
    finally:
        scen.now_iso = real
    return row, stub


def test_the_scenario_fails_when_the_sweep_reads_no_pull_request():
    row, stub = played([sweep_run("failure")], 0)
    assert row["ok"] is False
    assert any("sweep" in w for w in row["why"])
    assert any(a[:2] == ("run", "list") and "--workflow" in a for a in stub.calls)


def test_the_scenario_fails_when_the_draft_stays_behind_main():
    row, _ = played([sweep_run("success")], 3)
    assert row["ok"] is False
    assert any("behind" in w for w in row["why"])


def test_the_scenario_passes_when_the_sweep_brought_the_draft_in_step():
    row, _ = played([sweep_run("success")], 0)
    assert row["ok"] is True, row["why"]


def test_a_failing_gate_releases_nothing():
    # The lane's merge of the results: a gating scenario that fails is
    # never released past, quarantined or not.
    gated = [{**s, "gate": True} if s.get("id") == "sweep-in-step" else s for s in CONF["scenarios"]]
    assert scen.quarantine_problems(gated, [{"id": "sweep-in-step", "issue": 1, "since": "2026-12-20", "until": "2026-12-21"}])
