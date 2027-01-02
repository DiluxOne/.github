"""The release watch and a network cut of an action's download.

A job of the engine that failed in "Set up job" because the network cut the
download of an action is not the release's: the watch reads the job's log
before it moves `v7` back, and passes the run over only when the log shows
nothing else. Whatever it cannot tell apart still moves `v7` back."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release_lane_network_cut", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane)

CENTRAL = "O/.github"
SINCE = "2027-01-02T08:00:00Z"
P = {"version": "v7.82.3", "previous": "v7.82.2", "major": "v7"}
PROPS = json.dumps([{"repository_full_name": "O/a", "properties": [{"property_name": "dx-adopted", "value": "true"}]}])
URL = "https://codeload.github.com/actions/setup-node/tar.gz/8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce"
SUMMARY = f"2027-01-02T08:19:30.3000000Z ##[error]Failed to download archive '{URL}' after 3 attempts.\n"


def warning(cause):
    return f"2027-01-02T08:19:01.1000000Z ##[warning]Failed to download action '{URL}'. Error: {cause}\n"


CUT = warning("Resource temporarily unavailable (codeload.github.com:443)") + SUMMARY
NOT_FOUND = f"2027-01-02T08:19:02.1000000Z ##[error]An action could not be found at the URI '{URL}' (404: Not Found)\n"


def a_run(number, minute):
    return {"id": number, "workflow_id": 5, "created_at": f"2027-01-02T08:{minute}:00Z", "conclusion": "failure", "event": "push",
            "html_url": f"https://github.com/O/a/actions/runs/{number}",
            "referenced_workflows": [{"path": "O/.github/.github/workflows/conventions.yml@v7"}]}


def a_job(number, *steps, name="conventions / Conventions"):
    return {"id": number, "name": name, "steps": list(steps or ["Set up job"])}


def watched(tmp_path, jobs, logs, every=1800):
    """The watch over O/a: JOBS, {run id: its failed jobs}, in order of their
    start, and LOGS, {job id: its log, or the error its reading raises}."""
    def log_of(argv):
        said = logs[int(re.search(r"/jobs/(\d+)/logs$", argv[-1]).group(1))]
        if isinstance(said, Exception):
            raise said
        return said
    answers = {"/logs": log_of, "properties/values": PROPS,
               "repos/O/a/actions/runs?": json.dumps([a_run(n, 10 + i) for i, n in enumerate(jobs)]),
               f"repos/{CENTRAL}/actions/runs?": "[]"}
    answers.update({f"actions/runs/{n}/jobs": json.dumps(j) for n, j in jobs.items()})
    read = lane.Fake(answers)
    write = lane.Fake({"gh release view": json.dumps({"body": "notes"})})
    bad = lane.watch(P, CENTRAL, CENTRAL, "O", "dx-adopted", SINCE, run=write, read=read, sleep=lambda s: None, every=every, root=str(tmp_path))
    moved_back = write.has("git", "-C", str(tmp_path), "tag", "-f")
    assert bool(bad) == moved_back
    return bad and bad["id"], read.named("/logs")


@pytest.mark.parametrize("cause", [
    "Resource temporarily unavailable (codeload.github.com:443)",
    "Connection refused (codeload.github.com:443)",
    "Network is unreachable (codeload.github.com:443)",
    "Name or service not known (codeload.github.com:443)",
    "Unable to read data from the transport connection: Connection reset by peer.",
    "Connection timed out (codeload.github.com:443)",
    "Response status code does not indicate success: 502 (Bad Gateway).",
    "Response status code does not indicate success: 500 (Internal Server Error).",
])
def test_a_network_failure_of_a_download_is_a_cut(cause):
    assert lane.network_cut(warning(cause) + SUMMARY)
    assert lane.network_cut(f"2027-01-02T08:19:30.3000000Z ##[error]{cause}\r\n")


@pytest.mark.parametrize("log", [
    None, "", "2027-01-02T08:19:01.1000000Z Download action repository 'actions/setup-node@v4'\n",
    SUMMARY,
    NOT_FOUND,
    "##[error]Can't find 'action.yml', 'action.yaml' or 'Dockerfile' under '/home/runner/work/_actions/actions/nope/v1'.\n",
    "##[error]Unable to resolve action `actions/nope@v1`, unable to find version `v1`\n",
    warning("Response status code does not indicate success: 404 (Not Found).") + SUMMARY,
    warning("Response status code does not indicate success: 429 (Too Many Requests).") + SUMMARY,
    "##[error]Connection reset by peer (404: Not Found)\n",
    "##[error]An error this file does not know\n",
    # A try that failed and was made again, with no error that ends the set-up:
    # what failed the job is not in the log.
    warning("Resource temporarily unavailable (codeload.github.com:443)"),
    warning("Resource temporarily unavailable (codeload.github.com:443)") + "2027-01-02T08:19:12.1000000Z Download action repository 'actions/cache@v4'\n",
    # The cause is only in a line that is not the runner's word on it.
    "Resource temporarily unavailable (codeload.github.com:443)\n" + SUMMARY,
])
def test_any_other_log_is_not_a_cut(log):
    assert not lane.network_cut(log)


def test_a_cut_beside_another_error_is_not_a_cut():
    assert lane.network_cut(CUT)
    assert not lane.network_cut(CUT + NOT_FOUND)
    assert not lane.network_cut(NOT_FOUND + CUT)


def test_a_cut_run_is_passed_over_named_and_read_once(tmp_path, capsys):
    bad, read = watched(tmp_path, {1: [a_job(11)]}, {11: CUT}, every=600)
    assert bad is None
    # Four polls, one read, with the job's own id.
    assert read == [("gh", "api", "--allow-escape-sequences", "repos/O/a/actions/jobs/11/logs")]
    said = capsys.readouterr().err
    assert said.count("https://github.com/O/a/actions/runs/1 ") == 1
    assert "codeload" not in said, "nothing of the log is printed"


def test_the_run_after_a_cut_one_still_moves_v7_back(tmp_path):
    bad, _ = watched(tmp_path, {1: [a_job(11)], 2: [a_job(21)]}, {11: CUT, 21: NOT_FOUND})
    assert bad == 2


def test_every_engine_job_of_the_run_must_be_a_cut(tmp_path):
    assert watched(tmp_path, {1: [a_job(11), a_job(12)]}, {11: CUT, 12: CUT})[0] is None
    assert watched(tmp_path, {1: [a_job(11), a_job(12)]}, {11: CUT, 12: NOT_FOUND})[0] == 1


def test_another_failed_engine_step_moves_v7_back_with_no_log_read(tmp_path):
    for jobs in ([a_job(11), a_job(12, "The scripts")], [a_job(11, "Set up job", "The scripts")],
                 [a_job(11), a_job(12, "The items it could not read (#1437)")]):
        assert watched(tmp_path, {1: jobs}, {}) == (1, [])


@pytest.mark.parametrize("log", [RuntimeError("HTTP 404: logs are gone"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"), ""])
def test_a_log_that_cannot_be_read_or_is_empty_moves_v7_back(tmp_path, log):
    assert watched(tmp_path, {1: [a_job(11)]}, {11: log})[0] == 1


def test_a_job_with_no_id_moves_v7_back(tmp_path):
    for job in (a_job(None), a_job("11/../12")):
        assert watched(tmp_path, {1: [job]}, {}) == (1, [])


def test_the_failed_jobs_are_read_with_their_id():
    read = lane.Fake({"actions/runs?": json.dumps([a_run(1, 10)]), "runs/1/jobs": "[]"})
    lane.runs_since("O/a", SINCE, read)
    assert "{id, name, steps:" in read.named("runs/1/jobs")[0][-1]
