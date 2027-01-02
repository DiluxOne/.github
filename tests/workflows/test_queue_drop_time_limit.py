"""A merge group's run a job's time limit cut (#2131): GitHub ends it
`cancelled`, not `failure`, even with other jobs red, so the drop read as
one with no failed check of its own. It counts as a failed run of the
group, the drop names the job that was cut and the fix round reads its log;
a group cancelled for anything else goes back to the queue, as before. The
commands run with gh, the jobs' logs and the board stood in."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"
HEAD = "a" * 40
GROUP = "gh-readonly-queue/main/pr-9-" + "b" * 40
OLDER = "gh-readonly-queue/main/pr-9-" + "c" * 40
LIMIT = "The job running on runner GitHub Actions 7 has exceeded the maximum execution time of 30 minutes."
PERSON = "The run was canceled by @someone."


def wf_run(id_, conclusion="cancelled", branch=GROUP, at="2027-01-02T06:00:00Z"):
    return {"id": id_, "name": "pipeline", "head_branch": branch, "created_at": at, "status": "completed", "conclusion": conclusion,
            "html_url": f"https://github.com/o/r/actions/runs/{id_}"}


def job(id_, name, conclusion):
    return {"id": id_, "name": name, "status": "completed", "conclusion": conclusion}


class World:
    """What GitHub answers, and what was asked of it. `said` is a job's
    annotation, `logs` its log; a job in neither cannot be read."""

    def __init__(self):
        self.runs = [wf_run(101)]
        self.jobs = {101: [[job(201, "unit", "cancelled"), job(202, "test", "failure")], [job(203, "lint", "success")]]}
        self.said = {201: LIMIT}
        self.logs = {201: "##[error]The operation was canceled.", 202: "##[error]Process completed with exit code 1."}
        self.calls, self.board = [], {}

    def gh(self, *args, **kw):
        path = args[1]
        self.calls.append(path)
        answers = {f"repos/{REPO}/actions/runs?event=merge_group&per_page=100": json.dumps({"workflow_runs": self.runs})}
        answers.update({f"repos/{REPO}/actions/runs/{i}/jobs?per_page=100": json.dumps([{"jobs": page} for page in pages]) for i, pages in self.jobs.items()})
        answers.update({f"repos/{REPO}/check-runs/{i}/annotations": json.dumps([{"message": said}]) for i, said in self.said.items()})
        answers.update({f"repos/{REPO}/actions/jobs/{i}/logs": log for i, log in self.logs.items()})
        if path in answers:
            return answers[path]
        raise RuntimeError(f"HTTP 403: {path}")


@pytest.fixture()
def world(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    monkeypatch.delenv("NUMBER", raising=False)
    monkeypatch.delenv("BODY", raising=False)
    spec = importlib.util.spec_from_file_location("autopilot_2131", ROOT / "scripts/autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    w = World()
    w.ap = ap
    monkeypatch.setattr(ap, "gh", w.gh)
    monkeypatch.setattr(ap, "board_state", lambda *a, **k: (dict(w.board), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **keys: w.board.update(keys))
    monkeypatch.setattr(ap, "job_log", lambda repo, id_: (w.logs[id_], "") if id_ in w.logs else ("", "HTTP 404"))
    monkeypatch.setattr(ap, "pr_json", lambda *a, **k: {"state": "OPEN", "isDraft": False, "labels": [{"name": "autopilot"}], "headRefOid": HEAD,
                                                        "mergeStateStatus": "CLEAN", "baseRefName": "main", "body": "", "title": "fix: it"})
    return w


def queue_out(world, monkeypatch):
    """What `queue-back` takes the drop for, its requeue's merge stood in:
    (exit code, out)."""
    class Done:
        returncode, stdout, stderr = 0, "", ""
    monkeypatch.setattr(world.ap.subprocess, "run", lambda *a, **k: Done())
    rc, step = world.ap.queue_back(REPO, 9, "CI_FAILURE", "github-merge-queue[bot]", HEAD, BOT)
    return rc, step["out"]


def test_a_group_its_time_limit_cut_is_answered_as_a_failed_check(world, monkeypatch, capsys):
    assert queue_out(world, monkeypatch) == (1, "failed")
    assert world.ap.main(["queue-failed"]) == 0
    assert "actions/runs/101" in capsys.readouterr().out


def test_the_drop_names_the_cut_job_whatever_its_page(world):
    world.jobs[101].reverse()
    assert world.ap.main(["queue-step"]) == 0
    assert [d["checks"] for d in world.board["queue_drops"]] == [["test", "unit"]]
    assert world.board["queue_drops"][0]["group"] == GROUP


def test_the_limit_is_read_from_the_log_when_the_annotations_cannot_be(world, monkeypatch):
    world.said, world.logs[201] = {}, f"2027-01-02T06:30:00.0Z ##[error]{LIMIT}"
    assert queue_out(world, monkeypatch) == (1, "failed")


@pytest.mark.parametrize("said,logs", [({201: PERSON}, {201: "##[error]The operation was canceled."}), ({}, {})])
def test_a_group_cancelled_otherwise_goes_back_to_the_queue(world, monkeypatch, capsys, said, logs):
    # A person's or the queue's own cancellation, and one nothing could be
    # read of, also with a red job beside the cancelled one.
    world.said, world.logs = said, logs
    assert queue_out(world, monkeypatch) == (0, "back")
    assert world.ap.main(["queue-failed"]) == 1
    world.board.clear()
    assert world.ap.main(["queue-step"]) == 1 and not world.board


def test_only_the_last_groups_cancelled_runs_are_read(world, monkeypatch):
    # The time limit cut an older group; the last one failed nothing.
    world.runs = [wf_run(102, "success", at="2027-01-02T08:00:00Z"), wf_run(101, branch=OLDER)]
    assert queue_out(world, monkeypatch) == (0, "back")
    assert not [c for c in world.calls if "/actions/runs/101/" in c]


def test_a_group_with_a_failed_run_and_a_cut_one_keeps_both(world):
    world.runs = [wf_run(101), wf_run(102, "failure")]
    world.jobs[102] = [[job(301, "e2e", "failure")]]
    assert world.ap.main(["queue-step"]) == 0
    assert world.board["queue_drops"][0]["checks"] == ["e2e", "test", "unit"]


def test_the_fix_round_reads_the_cut_jobs_log_with_what_github_said(world, monkeypatch, tmp_path):
    monkeypatch.setenv(world.ap.IO_ENV, str(tmp_path))
    monkeypatch.setenv("QUEUE", "true")
    assert world.ap.main(["inputs", "fix"]) == 0
    log = (tmp_path / world.ap.QUEUE_LOG).read_text(encoding="utf-8")
    assert "## pipeline (https://github.com/o/r/actions/runs/101)" in log
    assert f'=== unit ===\nCancelled by its time limit: "{LIMIT}"\n##[error]The operation was canceled.' in log
    assert "=== test ===\n##[error]Process completed with exit code 1." in log and "=== lint ===" not in log
