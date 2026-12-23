"""The required tests check leaves the suite room (#852, #1509, #1510): each
shard of "Scripts (self-tests)" has a timeout of at least 15 minutes and
below the merge queue's 60, so it is never cancelled by its own timeout as
the suite grows, and the queue never drops it first."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/pull-request.yml"
JOB_NAME = "Scripts (self-tests)"
FLOOR = 15
# The merge queue's check_response_timeout_minutes, as sync-repos.py writes
# it into the ruleset (QUEUE_RULE): read, never copied, so it cannot drift.
QUEUE_LIMIT = int(re.search(r'"check_response_timeout_minutes":\s*(\d+)', (ROOT / "scripts/sync-repos.py").read_text(encoding="utf-8")).group(1))


def shards():
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8")).get("jobs") or {}
    return {key: job for key, job in jobs.items() if isinstance(job, dict) and str(job.get("name") or "").startswith(JOB_NAME + " / ")}


def test_there_are_at_least_four_shards():
    assert len(shards()) >= 4, f"{WORKFLOW.name} runs its tests in {len(shards())} shards"


def test_every_shards_timeout_leaves_room_and_stays_below_the_queue():
    assert shards(), "no shard"
    for key, job in shards().items():
        timeout = job.get("timeout-minutes")
        assert isinstance(timeout, int) and not isinstance(timeout, bool), f"{key}: timeout-minutes is {timeout!r}, not a number"
        assert FLOOR <= timeout < QUEUE_LIMIT, f"{key}: timeout-minutes is {timeout}, not in {FLOOR}..{QUEUE_LIMIT - 1}"
