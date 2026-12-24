"""#1621: the release goes on without `sweep-in-step` for seven days at most.

The scenario still plays; while its quarantine is in force its failure is
named in the lane's summary and holds nothing, and the coverage check takes
it for the gate that expects the sweep. Past the last day both say no
again. No call reaches GitHub."""
import datetime
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scen = load("release_scenarios_1621", "release-scenarios.py")
lane = load("release_lane_1621", "release-lane.py")
CONF = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text())
SID = "sweep-in-step"
DAY = datetime.timedelta(days=1)
PLAN = {"release": True, "version": "v9.9.9", "tag": "v9.9.9", "major": "v9", "sha": "a" * 40, "why": ""}


def entry():
    found = [q for q in CONF.get("quarantine") or [] if q.get("id") == SID]
    assert len(found) == 1, f"{SID} is in no quarantine"
    return found[0]


def results(today):
    """The lane's rows on `today`: another scenario passed, this one failed."""
    rows = {"move": [], "back": [],
            "g": [{"id": "ok", "ok": True, "why": [], "run": ""}, {"id": SID, "ok": False, "why": ["still behind"], "run": ""}]}
    return scen.merge([{"id": "g", "scenarios": ["ok", SID]}], rows, {"move": "success", "play": "failure", "back": "success"},
                      quarantine=CONF["quarantine"], today=today)


def test_c1_inside_its_dates_its_failure_is_named_and_releases():
    q = entry()
    for today in (scen.as_date(q["since"]), scen.as_date(q["until"])):
        rows = results(today)
        assert lane.decide(PLAN, rows)["do"] == "release"
        said = lane.quarantined_line(rows)
        assert SID in said and f"#{q['issue']}" in said


def test_c2_past_its_last_day_its_failure_releases_nothing():
    rows = results(scen.as_date(entry()["until"]) + DAY)
    assert lane.decide(PLAN, rows)["do"] != "release"
    assert lane.quarantined_line(rows) == ""


def test_c3_the_coverage_wants_the_gate_or_a_quarantine_in_force():
    q, scenarios = entry(), CONF["scenarios"]
    assert scen.sweep_problems(scenarios, [q], scen.as_date(q["until"])) == []
    assert scen.sweep_problems(scenarios, [q], scen.as_date(q["until"]) + DAY)
    assert scen.sweep_problems(scenarios, [], scen.as_date(q["since"]))
    # Another scenario's quarantine stands in for nothing.
    assert scen.sweep_problems(scenarios, [dict(q, id="ready-behind-main")], scen.as_date(q["since"]))


def test_c4_a_gate_is_still_refused_in_the_quarantine():
    q = entry()
    assert scen.quarantine_problems(CONF["scenarios"], CONF["quarantine"]) == []
    for gate in scen.GATES:
        assert any("is a gate" in p for p in scen.quarantine_problems(CONF["scenarios"], [dict(q, id=gate)]))
