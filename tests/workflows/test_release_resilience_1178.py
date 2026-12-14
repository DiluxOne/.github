"""#1178: the release lane retries flaky scenarios three times, sets a
scenario aside while its flakiness is fixed (never a gate), plans from the
merge queue's run, reads `previous` from the tags, moves `vN` with a lease,
and watches a release in a workflow of its own. Both scripts are loaded with
importlib and driven with a fake `run`, as their `--test` does."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scen = load("release_scenarios_1178", "scripts/release-scenarios.py")
lane = load("release_lane_1178", "scripts/release-lane.py")


def attempts(outcomes):
    """A stand-in for one attempt of a scenario: each call's row, in order
    ((ok, class) each), and the minutes each call had."""
    calls = []

    def attempt(minutes):
        calls.append(minutes)
        ok, cls = outcomes[len(calls) - 1]
        row = {"id": "k", "ok": ok, "why": [] if ok else [f"{cls} failed {len(calls)}"], "run": ""}
        if cls:
            row["class"] = cls
        return row
    return attempt, calls


# C1

def test_c1_a_scenario_that_fails_twice_and_passes_on_its_third_attempt_is_ok_and_flaky():
    attempt, calls = attempts([(False, "engine"), (False, "infrastructure"), (True, None)])
    row = scen.retried({"id": "k"}, attempt, 20)
    assert len(calls) == 3
    assert (row["ok"], row.get("flaky"), row.get("attempts")) == (True, True, 3)
    assert "class" not in row
    assert row["first_why"] == ["engine failed 1"]
    # The lane goes on: decide releases over it.
    nxt = {"last": "7.10.0", "next": "7.10.1", "bump": "patch", "pending": True}
    p = dict(lane.plan(nxt, ["fix(autopilot): a stuck draft goes on (#600)"]), sha="p1")
    assert lane.decide(p, [row])["do"] == "release"


def test_c1_a_scenario_that_fails_three_times_keeps_its_first_failures_class():
    attempt, calls = attempts([(False, "infrastructure"), (False, "engine"), (False, "harness")])
    row = scen.retried({"id": "k"}, attempt, 20)
    assert len(calls) == 3
    assert (row["ok"], row.get("attempts"), row.get("class")) == (False, 3, "infrastructure")
    assert not row.get("flaky")


def test_c1_three_attempts():
    assert scen.ATTEMPTS == 3
