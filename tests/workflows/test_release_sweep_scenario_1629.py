"""#1629: the release scenario `sweep-in-step` can pass.

Two faults kept it red whatever the engine did. Its draft, the autopilot's
fixed change of a complete Feature, merged on its own before its row was
read (C1), and it compared the draft's head against `main`'s tip, which
another scenario's merge moves after the sweep ran (C2). Now the draft's
path is high risk in the test repository's kind, so G7 leaves its merge to a
person and it stays open, and the comparison's base is the commit the
scenario's own `push: behind` landed (C3 names it when the draft is still
behind it). C4: it stays a gate, out of the quarantine. `gh` is a stub: no
call reaches GitHub, nothing sleeps."""
import importlib.util
import json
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


def by_id(sid):
    found = [s for s in CONF["scenarios"] if s.get("id") == sid]
    assert found, f"no scenario {sid} in tests/release/scenarios.yml"
    return found[0]


def floor(path):
    high, low = scen.risk_patterns()
    return scen.path_floor(path, high, low)


# C1 ---------------------------------------------------------------------

def test_the_scenarios_draft_is_high_risk_so_it_waits_for_a_person():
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
