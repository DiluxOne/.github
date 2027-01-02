"""#2136: a cut of GitHub's network in one engine job must not move `v7` back.

A run of the test repository failed in "Set up job" of an engine job because
codeload.github.com could not serve the archive of an action ("Resource
temporarily unavailable"). The watch reads only the names of the failed steps,
so it took that for the release's failure and `rollback` moved `v7` back. The
watch is expected to read the job's log first: a network error on a download
is not the release's; an action that cannot be resolved still is.
"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release_lane_2136", ROOT / "scripts" / "release-lane.py")
lane = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane)

CENTRAL = "O/.github"
SINCE = "2027-01-02T08:00:00Z"
P = {"version": "v7.82.3", "previous": "v7.82.2", "major": "v7"}
RUN_ID = 53272342245
PROPS = json.dumps([{"repository_full_name": "O/a", "properties": [{"property_name": "dx-adopted", "value": "true"}]}])
RUN = {"id": RUN_ID, "workflow_id": 5, "created_at": "2027-01-02T08:20:00Z", "conclusion": "failure", "event": "pull_request_target",
       "html_url": f"https://github.com/O/a/actions/runs/{RUN_ID}",
       "referenced_workflows": [{"path": "O/.github/.github/workflows/conventions.yml@v7"}]}
SETUP_JOB = {"id": 9001, "name": "conventions / Conventions (branch, title, commits)", "steps": ["Set up job"]}
OTHER_JOB = {"id": 9002, "name": "test-first / Test first (plan)", "steps": ["Plan"]}
ACTION = "https://codeload.github.com/actions/setup-node/tar.gz/8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce"
NETWORK_LOG = (f"2027-01-02T08:19:01.1000000Z ##[warning]Failed to download action '{ACTION}'. "
               "Error: Resource temporarily unavailable (codeload.github.com:443)\n"
               f"2027-01-02T08:19:11.2000000Z ##[warning]Back off 12.5 seconds before retry.\n"
               f"2027-01-02T08:19:30.3000000Z ##[error]Failed to download archive '{ACTION}' after 3 attempts.\n")
UNRESOLVED_LOG = ("2027-01-02T08:19:01.1000000Z ##[error]Can't find 'action.yml', 'action.yaml' or 'Dockerfile' under "
                  "'/home/runner/work/_actions/actions/nope/8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce'. "
                  "Did you forget to run actions/checkout before running your local action?\n"
                  "2027-01-02T08:19:02.1000000Z ##[error]An action could not be found at the URI "
                  f"'{ACTION}' (404: Not Found)\n")


def watched(jobs, log, tmp_path):
    """The watch over O/a's one failed run, whose log `log` answers for any way of reading it."""
    def answer_log(argv):
        if log is None:
            raise RuntimeError("HTTP 404: logs are gone")
        return log
    fake = lane.Fake({"/logs": answer_log, "--log": answer_log, "run view": answer_log,
                      "properties/values": PROPS,
                      "repos/O/a/actions/runs?": json.dumps([RUN]),
                      f"repos/{CENTRAL}/actions/runs?": "[]",
                      f"runs/{RUN_ID}/jobs": json.dumps(jobs),
                      "rev-parse --verify -q refs/tags/v7.82.3^{commit}": "c1\n",
                      "rev-parse --verify -q refs/tags/v7^{commit}": "c1\n",
                      "gh release view": json.dumps({"body": "notes"})})
    bad = lane.watch(P, CENTRAL, CENTRAL, "O", "dx-adopted", SINCE, run=fake, read=fake, sleep=lambda s: None,
                     every=1800, root=str(tmp_path))
    moved_back = any(c[:5] == ("git", "-C", str(tmp_path), "tag", "-f") for c in fake.calls)
    return bad, moved_back


def test_a_network_cut_while_downloading_an_action_does_not_move_v7_back(tmp_path):
    bad, moved_back = watched([SETUP_JOB, OTHER_JOB], NETWORK_LOG, tmp_path)
    assert bad is None and not moved_back


def test_an_action_that_cannot_be_resolved_or_an_unreadable_log_still_moves_v7_back(tmp_path):
    for log in (UNRESOLVED_LOG, None):
        bad, moved_back = watched([SETUP_JOB, OTHER_JOB], log, tmp_path)
        assert bad and bad["id"] == RUN_ID and moved_back
