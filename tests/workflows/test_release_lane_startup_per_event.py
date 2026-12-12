"""#1094: the lane's startup-failure exception (#1043) compares a run with
the same workflow's last run before the move for the same event."""
import importlib.util
import json
import pathlib
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release_lane", ROOT / "scripts" / "release-lane.py")
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)

SINCE = "2026-12-12T11:30:00Z"
RUN = {"id": 9, "created_at": "2026-12-12T11:49:29Z", "conclusion": "startup_failure",
       "workflow_id": 7, "event": "pull_request_target", "html_url": "u"}


def fake(last_by_event):
    """A `gh` that lists RUN after the move and, for the earlier read, the
    last run of the event the query asks for."""
    calls = []

    def run(*argv):
        calls.append(argv)
        url = argv[-3] if argv[-2] == "--jq" else argv[-1]
        if "/workflows/" in url:
            event = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("event", [None])[0]
            return json.dumps([last_by_event[event]] if event in last_by_event else [])
        return json.dumps([RUN])
    return run, calls


def test_c1_a_startup_failure_already_there_for_its_event_is_not_the_release_s():
    run, _ = fake({"pull_request_target": "startup_failure", "issues": "failure", None: "failure"})
    before = {}
    runs = lane.runs_since("O/a", SINCE, run, before)
    assert lane.first_failure(runs, "O/.github", SINCE, before=before) is None


def test_c1_one_new_for_its_event_still_is():
    run, _ = fake({"pull_request_target": "success", "issues": "startup_failure"})
    before = {}
    runs = lane.runs_since("O/a", SINCE, run, before)
    assert lane.first_failure(runs, "O/.github", SINCE, before=before)["id"] == 9


def test_c2_the_earlier_run_is_read_for_the_same_event():
    run, calls = fake({"pull_request_target": "startup_failure"})
    lane.runs_since("O/a", SINCE, run, {})
    earlier = [" ".join(c) for c in calls if any("/workflows/" in a for a in c)]
    assert earlier and all("event=pull_request_target" in c for c in earlier)
