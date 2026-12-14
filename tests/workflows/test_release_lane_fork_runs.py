"""A fork's run cannot roll back the release (#1172): the watch leaves out
`pull_request` runs whose head repository is not the repository itself."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_lane", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)

RUNS = [{"id": 7, "event": "pull_request", "conclusion": "failure", "head_repository": {"full_name": "stranger/a"}},
        {"id": 8, "event": "pull_request_target", "conclusion": "failure", "head_repository": {"full_name": "stranger/a"}},
        {"id": 9, "event": "pull_request", "conclusion": "failure", "head_repository": {"full_name": "O/a"}},
        {"id": 10, "event": "pull_request", "conclusion": "failure", "head_repository": None}]


def fake(*argv):
    url = " ".join(argv)
    return json.dumps(RUNS) if "actions/runs?" in url else "[]"


def test_c1_a_forks_pull_request_run_is_left_out():
    ids = [r["id"] for r in lane.runs_since("O/a", "2026-12-14T00:00:00Z", fake)]
    assert 7 not in ids and 10 not in ids, "a deleted fork's run (no head repository) fails closed"
    assert 7 not in [r["id"] for r in lane.runs_since("O/a", "2026-12-14T00:00:00Z", fake)]


def test_c2_pull_request_target_and_the_repositorys_own_branch_count():
    assert [r["id"] for r in lane.runs_since("O/a", "2026-12-14T00:00:00Z", fake)] == [8, 9]
