"""#1666: the release scenario `sweep-in-step` lands `push: behind` before
the autopilot's work ends.

v7.55.1's candidate failed `sweep-in-step`: the row waited until the
autopilot had ticked C1 (an `until` on the pull request's body) before it
landed its `push: behind`. By then the draft was ready, and, its issue
accepted by a person, the `human-issue` lane merged it on its own (#1344)
while the landing still waited in its queue: the draft merged before the
landing, and `hopeless` stopped the row (#1652), its expect could no longer
hold. C1: the scenario now lands the commit as soon as the draft exists, and
a pure check, `behind_order_problems`, part of `problems`, names any
scenario of the autopilot's that waits on its criteria before its
`push: behind`. Nothing here reaches GitHub."""
import importlib.util
import inspect
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("release_scenarios_1666", ROOT / "scripts/release-scenarios.py")
scen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scen)

CONF = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text())
TICKED = {"until": {"pull": {"closes": True, "body": "\\[x\\] \\*\\*C1\\*\\*"}}}
DRAFT = {"until": {"pull": {"closes": True}}}


def by_id(sid):
    found = [s for s in CONF["scenarios"] if s.get("id") == sid]
    assert found, f"no scenario {sid} in tests/release/scenarios.yml"
    return found[0]


def check():
    fn = getattr(scen, "behind_order_problems", None)
    assert fn is not None, "scripts/release-scenarios.py has no behind_order_problems"
    return fn


def row(steps, expect=None, opens=None):
    return {"id": "r", "opens": opens or {"issue": {"title": "feat: x", "body": "complete-feature"}},
            "steps": steps, "expect": expect or {"pull": {"closes": True, "behind": False}, "sweep": "success"}}


def test_sweep_in_step_lands_behind_before_the_work_ends():
    s = by_id("sweep-in-step")
    steps = s["steps"]
    at = [i for i, st in enumerate(steps) if isinstance(st, dict) and st.get("push") == "behind"]
    assert at, steps
    before = steps[:at[0]]
    assert not any("body" in ((st.get("until") or {}).get("pull") or {}) for st in before if isinstance(st, dict)), steps
    # The draft exists before the landing: it is what the sweep brings in step.
    assert DRAFT in before, steps
    assert s["expect"] == {"pull": {"closes": True, "behind": False}, "sweep": "success"}
    assert s.get("gate") is True and s.get("minutes") == 15


def test_the_check_names_a_landing_after_the_criteria_ticked():
    fn = check()
    old = row([{"label": "accepted"}, TICKED, {"push": "behind"}])
    assert any("r" in p and "push: behind" in p for p in fn([old])), fn([old])
    assert fn([row([{"label": "accepted"}, DRAFT, {"push": "behind"}, TICKED])]) == []


def test_the_check_leaves_other_scenarios_alone():
    fn = check()
    # No `push: behind`, no `behind` expected, or a pull request it opens itself.
    assert fn([row([TICKED])]) == []
    assert fn([row([TICKED, {"push": "behind"}], expect={"pull": {"closes": True}})]) == []
    assert fn([row([TICKED, {"push": "behind"}], opens={"pull": {"title": "docs: x", "body": "pull"}})]) == []


def test_the_real_scenarios_pass_and_problems_runs_the_check():
    fn = check()
    assert fn(CONF["scenarios"]) == []
    assert "behind_order_problems(" in inspect.getsource(scen.problems)
