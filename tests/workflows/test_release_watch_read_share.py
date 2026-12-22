"""#1437 C3: a release after which the sweep fails is rolled back. The sweep
runs in DiluxOne/.github itself, and its job now fails in "The items it
could not read (#1437)" when most of what it tried went unread; the watch
read only the adopted repositories' runs until now, so it never saw it. It
reads the central repository's own runs too, and counts there only a failed
job in one of READ_STEPS; `rollback` moves `v7` back to `previous`."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_lane_1437", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)

CENTRAL = "O/.github"
SINCE = "2026-11-02T10:00:00Z"
P = {"version": "v7.10.1", "previous": "v7.10.0", "major": "v7"}
LINK = "https://github.com/O/.github/actions/runs/40"
PROPS = json.dumps([{"repository_full_name": "O/a", "properties": [{"property_name": "dx-adopted", "value": "true"}]}])


def reader(central_runs, jobs):
    return lane.Fake({"properties/values": PROPS,
                      "repos/O/a/actions/runs?": json.dumps([{"id": 1, "created_at": "2026-11-02T10:05:00Z", "conclusion": "success"}]),
                      f"repos/{CENTRAL}/actions/runs?": json.dumps(central_runs),
                      "runs/40/jobs": json.dumps(jobs)})


def watch(read, tmp_path):
    fake = lane.Fake({"rev-parse --verify -q refs/tags/v7.10.1^{commit}": "c101\n",
                      "rev-parse --verify -q refs/tags/v7^{commit}": "c101\n",
                      "gh release view": json.dumps({"body": "notes"})})
    bad = lane.watch(P, CENTRAL, CENTRAL, "O", "dx-adopted", SINCE, run=fake, read=read, sleep=lambda s: None,
                     every=1800, root=str(tmp_path))
    return bad, fake


SWEEP_FAILED = {"id": 40, "created_at": "2026-11-02T10:20:00Z", "conclusion": "failure", "html_url": LINK, "event": "schedule"}


def test_the_sweep_failing_its_read_check_after_a_release_rolls_v7_back(tmp_path):
    read = reader([SWEEP_FAILED], [{"name": "Autopilot pull requests in step with main (O/a)",
                                     "steps": ["The items it could not read (#1437)"]}])
    bad, fake = watch(read, tmp_path)
    assert read.named(f"repos/{CENTRAL}/actions/runs?"), "the central repository's runs are read"
    assert bad and bad["id"] == 40 and bad["html_url"] == LINK
    assert fake.has("git", "-C", str(tmp_path), "tag", "-f", "v7", "v7.10.0^{commit}")
    assert any(c[:4] == ("git", "-C", str(tmp_path), "push") and c[-1] == "refs/tags/v7" for c in fake.calls)
    assert bad["rolled_back"] is True


def test_another_failure_of_the_central_repository_moves_nothing(tmp_path):
    read = reader([SWEEP_FAILED], [{"name": "tests", "steps": ["tests/ (pytest)"]}])
    bad, fake = watch(read, tmp_path)
    assert bad is None and not fake.has("git")


def test_a_caller_s_engine_job_failing_its_read_check_counts():
    run_ = {"conclusion": "failure", "repository": {"full_name": "O/a"},
            "referenced_workflows": [{"path": "O/.github/.github/workflows/issue-triage.yml@v7"}],
            "failed_jobs": [{"name": "triage / stale", "steps": ["The items it could not read (#1437)"]}]}
    assert lane.engine_failure(run_, CENTRAL) is True
    assert getattr(lane, "READ_STEPS", None) == ("The items it could not read (#1437)",)


def test_in_the_central_repository_s_own_runs_only_the_read_check_counts():
    never = {"conclusion": "startup_failure", "central_own": True, "repository": {"full_name": CENTRAL}}
    other = dict(SWEEP_FAILED, central_own=True, failed_jobs=[{"name": "x / y", "steps": ["Set up job"]}])
    read = dict(SWEEP_FAILED, central_own=True, failed_jobs=[{"name": "sweep", "steps": ["The items it could not read (#1437)"]}])
    assert [lane.engine_failure(r, CENTRAL) for r in (never, other, read)] == [False, False, True]
