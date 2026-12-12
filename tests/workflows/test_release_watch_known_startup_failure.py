"""The release lane's watch and a `startup_failure` it did not cause (#1043 C4).

A workflow whose last run before `v7` moved already ended in
`startup_failure` (GitHub's block of `pull_request_target`, #1041) fails
the same way after the move: that is not the release's, and `v7` stays
(#1042 moved it back for it). The same `startup_failure` of a workflow
whose last earlier run succeeded, or whose earlier run cannot be read, is
still the release's and moves `v7` back."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release_lane_1043", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane)

CENTRAL = "O/.github"
SINCE = "2026-12-01T10:00:00Z"
FAILED = {"id": 2, "workflow_id": 77, "created_at": "2026-12-01T10:12:00Z", "conclusion": "startup_failure", "event": "pull_request_target",
          "html_url": "https://github.com/O/a/actions/runs/2", "repository": {"full_name": "O/a"}}
PROPS = json.dumps([{"repository_full_name": "O/a", "properties": [{"property_name": "dx-adopted", "value": "true"}]}])


def first(before):
    return lane.first_failure([FAILED], CENTRAL, SINCE, before=before)


def test_first_failure_excuses_a_workflow_that_already_failed_to_start():
    assert first({("O/a", 77, "pull_request_target"): "startup_failure"}) is None


def test_first_failure_still_counts_a_new_startup_failure():
    assert first({("O/a", 77, "pull_request_target"): "success"})["id"] == 2
    # Its earlier run could not be read: counted, never hidden.
    assert first({})["id"] == 2
    assert first(None)["id"] == 2
    # Another workflow's earlier startup_failure excuses nothing here.
    assert first({("O/a", 78, "pull_request_target"): "startup_failure"})["id"] == 2
    assert first({("O/b", 77, "pull_request_target"): "startup_failure"})["id"] == 2
    # Nor the same workflow's on another event (#1094).
    assert first({("O/a", 77, "issues"): "startup_failure"})["id"] == 2


def reader(earlier):
    """The runs of O/a since the move (FAILED), and what reading the
    workflow's last run before it answers: a conclusion, or an error."""
    def answer(argv):
        if callable(earlier):
            return earlier(argv)
        return json.dumps(earlier)
    listed = dict(FAILED)
    listed.pop("repository")
    return lane.Fake({"properties/values": PROPS, "actions/workflows/77/runs?created=<" + SINCE + "&event=pull_request_target": answer,
                      "repos/O/a/actions/runs?": json.dumps([listed])})


def watched(read, tmp_path):
    write = lane.Fake({"gh release view": json.dumps({"body": "notes"})})
    p = {"major": "v7", "version": "v7.23.4", "previous": "v7.23.3"}
    bad = lane.watch(p, "O/.github", CENTRAL, "O", "dx-adopted", SINCE, run=write, read=read, sleep=lambda s: None, every=1800, root=str(tmp_path))
    moved_back = any(c[:5] == ("git", "-C", str(tmp_path), "tag", "-f") for c in write.calls)
    return bad, moved_back


def test_the_watch_keeps_v7_when_the_workflow_already_failed_to_start(tmp_path):
    read = reader(["startup_failure"])
    bad, moved_back = watched(read, tmp_path)
    assert bad is None and not moved_back
    # It read the workflow's last run before the move, once.
    asked = [c for c in read.calls if "actions/workflows/77/runs" in " ".join(c)]
    assert len(asked) == 1 and any(f"repos/O/a/actions/workflows/77/runs?created=<{SINCE}&event=pull_request_target&per_page=1" in a for a in asked[0])


def test_the_watch_moves_v7_back_on_a_new_startup_failure(tmp_path):
    bad, moved_back = watched(reader(["success"]), tmp_path)
    assert bad and bad["id"] == 2 and moved_back


def test_the_watch_moves_v7_back_when_the_earlier_run_cannot_be_read(tmp_path):
    def broken(argv):
        raise RuntimeError("HTTP 502")
    bad, moved_back = watched(reader(broken), tmp_path)
    assert bad and bad["id"] == 2 and moved_back
    # And a workflow with no run before the move: counted.
    bad, moved_back = watched(reader([]), tmp_path)
    assert bad and bad["id"] == 2 and moved_back
