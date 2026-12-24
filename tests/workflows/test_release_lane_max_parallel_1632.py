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
