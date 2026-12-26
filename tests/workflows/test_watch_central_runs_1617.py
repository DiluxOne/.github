"""#1617: a pull request of the engine itself moves no release back.

The release watch (scripts/release-lane.py watch) moves `v7` back on the
first run that failed on the engine. The central repository is an adopted
one, so its open pull requests' runs counted as any product's, though they
take their workflows from the pull request's own commit: one that could not
start moved v7.54.1 back. Every command is a fake; nothing uses the network."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_lane_1617", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)

CENTRAL = "O/.github"
SINCE = "2026-11-02T10:00:00Z"
P = {"version": "v7.10.1", "previous": "v7.10.0", "major": "v7"}
ADOPTED = [{"repository_full_name": r, "properties": [{"property_name": "dx-adopted", "value": "true"}]} for r in ("O/a", CENTRAL)]
NEVER = {"id": 40, "created_at": "2026-11-02T10:05:00Z", "conclusion": "startup_failure", "event": "pull_request", "workflow_id": 7,
         "html_url": "https://github.com/O/x/actions/runs/40"}


def watch(tmp_path, central=(), other=(), jobs=()):
    read = lane.Fake({"properties/values": json.dumps(ADOPTED),
                      "actions/workflows/7/runs?": json.dumps(["success"]),
                      "repos/O/a/actions/runs?": json.dumps(list(other)),
                      f"repos/{CENTRAL}/actions/runs?": json.dumps(list(central)),
                      "runs/40/jobs": json.dumps(list(jobs))})
    fake = lane.Fake({"rev-parse --verify -q refs/tags/v7.10.1^{commit}": "c101\n",
                      "rev-parse --verify -q refs/tags/v7^{commit}": "c101\n",
                      "gh release view": json.dumps({"body": "notes"})})
    bad = lane.watch(P, CENTRAL, CENTRAL, "O", "dx-adopted", SINCE, run=fake, read=read, sleep=lambda s: None, every=1800, root=str(tmp_path))
    reads = [c for c in read.calls if any(f"repos/{CENTRAL}/actions/runs?" in str(a) for a in c)]
    return bad, fake, len(reads)


def moved_back(fake, tmp_path):
    return fake.has("git", "-C", str(tmp_path), "tag", "-f", "v7", "v7.10.0^{commit}")


def test_c1_a_pull_request_of_the_engine_that_never_starts_moves_nothing(tmp_path):
    bad, fake, reads = watch(tmp_path, central=[dict(NEVER, head_repository={"full_name": CENTRAL})])
    assert bad is None and not fake.has("git")
    assert reads == 2, "its runs are read once at each of the two polls"


def test_c2_the_engine_s_sweep_that_cannot_read_moves_v7_back(tmp_path):
    swept = dict(NEVER, conclusion="failure", event="schedule")
    bad, fake, _ = watch(tmp_path, central=[swept], jobs=[{"name": "sweep", "steps": ["The items it could not read (#1437)"]}])
    assert bad and bad["id"] == 40 and moved_back(fake, tmp_path)


def test_c3_another_repository_s_run_that_never_starts_moves_v7_back(tmp_path):
    bad, fake, _ = watch(tmp_path, other=[dict(NEVER, head_repository={"full_name": "O/a"})])
    assert bad and bad["id"] == 40 and moved_back(fake, tmp_path)
