"""#1632: the release lane plays at most 8 groups of scenarios at a time.

The peak of the scenarios shared the API budget with the hourly sweep, and
the calls refused then failed scenarios for a reason that was not the
candidate's. The `play` matrix keeps every group, and GitHub queues those
past the eighth; a job's `timeout-minutes` counts from its start, so a
group that waits keeps all its time."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LANE = ROOT / ".github/workflows/release-lane.yml"


def jobs():
    return yaml.safe_load(LANE.read_text(encoding="utf-8"))["jobs"]


def strategy():
    return jobs()["play"].get("strategy") or {}


def test_c1_at_most_8_groups_at_once_and_every_group_plays():
    s = strategy()
    assert s.get("max-parallel") == 8
    # Every group: the matrix is still each group `move` printed, nothing cut.
    assert s["matrix"] == {"group": "${{ fromJSON(needs.move.outputs.groups) }}"}
    assert jobs()["play"]["name"] == "Scenarios ${{ matrix.group.id }}"


def test_c2_one_group_failing_cancels_none_waiting_or_playing():
    s = strategy()
    assert s.get("max-parallel") == 8
    assert s.get("fail-fast") is False


def test_c3_a_group_that_waits_keeps_its_time():
    j = jobs()
    assert strategy().get("max-parallel") == 8
    play = j["play"]
    assert play["timeout-minutes"] == 60
    step = next(st for st in play["steps"] if st.get("id") == "play")
    assert step["timeout-minutes"] == 50
    assert "--minutes 47" in step["run"]
    act_env = next(st["env"] for st in j["act"]["steps"] if "SCENARIOS_TIMEOUT" in (st.get("env") or {}))
    assert (act_env["SCENARIOS_TIMEOUT"], act_env["PLAY_TIMEOUT"]) == (60, 50)
    # The timeouts of `back` and `act` stay as they are.
    assert (j["back"]["timeout-minutes"], j["act"]["timeout-minutes"]) == (120, 90)
