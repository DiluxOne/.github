"""A gate of an autopilot pull request that its time limit cancelled gets
the fix round, as a failed one does (#1286): its job ends `cancelled`, not
`failure`, so the pipelines let a cancelled gate through to the round, and
autopilot.py tells a time limit (the job's annotations or its log say it
exceeded its maximum execution time) from a run superseded by a newer
commit or cancelled by a person, which start nothing. The round reads the
timed-out job's log as a failed one's, and its prompt names the job and the
time limit. Every new lookup goes through getattr, so that at the base,
where none of it exists, each test fails on an assertion (#845)."""
import importlib.util
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autopilot = load("autopilot_1286", "autopilot.py")

REPO = "DiluxOne/.github"
HEAD = "h" * 40
RUN = "4242"
# What GitHub writes on a job its timeout-minutes cancelled (its annotation,
# and the last lines of its log), on a run a newer push cancelled (the
# concurrency's annotation) and on one a person cancelled.
TIME_LIMIT = "The job running on runner GitHub Actions 12 has exceeded the maximum execution time of 20 minutes."
NEWER = "Canceling since a higher priority waiting request for 'pull-request-fix/1278' exists"
PERSON = "The run was canceled by @someone."
LOG = ("2026-12-01T10:00:00.0000000Z ##[group]Run python3 -m pytest tests\n2026-12-01T10:00:01.0000000Z ##[endgroup]\n"
       "2026-12-01T10:00:02.0000000Z tests/workflows/test_hangs.py::test_waits_forever\n"
       "2026-12-01T10:19:59.0000000Z ##[error]The operation was canceled.\n")


def jobs(conclusion="cancelled"):
    return [
        {"id": 11, "name": "Scripts (self-tests)", "conclusion": conclusion, "html_url": "https://github.com/DiluxOne/.github/actions/runs/4242/job/11"},
        {"id": 12, "name": "conventions / Conventions (branch, title, commits)", "conclusion": "success", "html_url": "https://x/12"},
        {"id": 13, "name": "actionlint", "conclusion": "success", "html_url": "https://x/13"},
        {"id": 14, "name": "review / Claude review", "conclusion": "skipped", "html_url": "https://x/14"},
        {"id": 15, "name": "test-first / Test first", "conclusion": "success", "html_url": "https://x/15"},
    ]


def stand_in(monkeypatch, annotation, head=HEAD, conclusion="cancelled"):
    """The run's jobs, the scripts job's annotation and log, the pull
    request's head and comments, as gh would give them."""
    calls = []

    def fake_gh(*args, input_text=None):
        calls.append(args)
        path = args[1] if len(args) > 1 and args[0] == "api" else ""
        if args[:2] == ("pr", "view"):
            return json.dumps({"headRefOid": head})
        if path.startswith(f"repos/{REPO}/actions/runs/{RUN}/jobs"):
            return json.dumps([{"jobs": jobs(conclusion)}])
        if path == f"repos/{REPO}/check-runs/11/annotations":
            return json.dumps([{"message": annotation, "annotation_level": "failure"}])
        if path == f"repos/{REPO}/actions/jobs/11/logs":
            return LOG
        if path.startswith(f"repos/{REPO}/issues/8/comments"):
            return "[[]]"
        if path == f"repos/{REPO}/actions/runs/{RUN}":
            return json.dumps({"head_branch": "fix/1278-x", "workflow_id": 7, "event": "pull_request"})
        if path.startswith(f"repos/{REPO}/actions/workflows/7/runs"):
            return json.dumps({"workflow_runs": []})
        raise RuntimeError(f"unexpected gh call {args}")

    monkeypatch.setattr(autopilot, "gh", fake_gh)
    monkeypatch.setenv("GITHUB_RUN_ID", RUN)
    monkeypatch.setenv("RUN_HEAD", HEAD)
    return calls


def triggers(path):
    """The clause of the pipeline's autopilot-fix condition that starts the round."""
    cond = " ".join(str(yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["jobs"]["autopilot-fix"]["if"]).split())
    return cond


def test_c1_a_timed_out_gate_starts_the_round(monkeypatch):
    # The pipelines let a cancelled gate through to the round: here the
    # scripts, everywhere the gates every repository runs.
    # #1610: here the round runs in pull-request-engine.yml, whose `read`
    # (scripts/pr-run.py accept) says a gate of the run failed or was
    # cancelled (`gate-failed`).
    here = triggers(".github/workflows/pull-request-engine.yml")
    assert "needs.read.outputs.gate-failed == 'true'" in here
    from engine import read_outputs
    ok = {f"needs.{g}.result": "success" for g in ("conventions", "actionlint", "scripts", "security-gate", "test-first")}
    for gate in ("conventions", "actionlint", "scripts", "security-gate", "test-first"):
        assert read_outputs({**ok, f"needs.{gate}.result": "cancelled"})["gate-failed"] == "true", gate
    assert read_outputs(ok)["gate-failed"] == "false"
    for path in (".github/workflows/org-pull-request.yml", "workflow-templates/test-pull-request.yml"):
        cond = triggers(path)
        for gate in ("conventions", "security-gate", "test-first"):
            assert f"needs.{gate}.result == 'cancelled'" in cond, (path, gate)
    # The review is no gate: its cancellation is a newer run's (#820).
    assert "needs.review.result == 'cancelled'" not in here

    # The rule: a cancelled gate whose annotation says it ran out of time
    # counts as failed.
    with_timeouts = getattr(autopilot, "with_timeouts", None)
    assert callable(with_timeouts), "autopilot.with_timeouts is missing"
    marked = with_timeouts(jobs(), {11: TIME_LIMIT})
    failed = autopilot.checks_failed(marked, [], HEAD)
    assert [j["name"] for j in failed] == ["Scripts (self-tests)"]

    # When the pipeline ends: the run, read as the round reads it, is not
    # superseded, and its failed checks are the timed-out scripts.
    stand_in(monkeypatch, TIME_LIMIT)
    assert autopilot.superseded_of(REPO, "8") == ""
    failed = autopilot.failed_checks_of(REPO, "8")
    assert [j["name"] for j in failed] == ["Scripts (self-tests)"]

    # The round reads its log as a failed one's, and its prompt names the
    # job and the time limit.
    text = autopilot.checks_log_text("8", [(j, autopilot.failed_steps(LOG)) for j in failed])
    assert "test_waits_forever" in text and "20 minutes" in text
    prompt = autopilot.prompt_fix(REPO, "8", 1, 3, checks=True, failed=text)
    assert "Scripts (self-tests)" in prompt and "time limit" in prompt and "20 minutes" in prompt
    assert "time limit" not in autopilot.prompt_fix(REPO, "8", 1, 3, checks=True,
                                                    failed=autopilot.checks_log_text("8", [({"name": "actionlint", "html_url": "u"}, "boom")]))


def test_c2_a_superseded_run_starts_nothing(monkeypatch):
    cancelled_why = getattr(autopilot, "cancelled_why", None)
    assert callable(cancelled_why), "autopilot.cancelled_why is missing"
    with_timeouts = getattr(autopilot, "with_timeouts", None)
    assert callable(with_timeouts), "autopilot.with_timeouts is missing"
    # The rule: a gate a newer push's run cancelled is not failed, and
    # with nothing else to fix the run starts no round.
    marked = with_timeouts(jobs(), {11: NEWER})
    assert autopilot.checks_failed(marked, [], HEAD) == []
    assert "Scripts (self-tests)" in cancelled_why(marked)

    # When the pipeline ends at the same head (the newer run's cancellation
    # said only on the job), `superseded` stops the round.
    stand_in(monkeypatch, NEWER)
    assert autopilot.superseded_of(REPO, "8")
    assert autopilot.failed_checks_of(REPO, "8") == []

    # And when the head moved past the run, even a timed-out gate's run
    # starts nothing: the newer commit's run decides.
    stand_in(monkeypatch, TIME_LIMIT, head="n" * 40)
    assert "moved" in autopilot.superseded_of(REPO, "8")


def test_c3_a_person_cancelling_starts_nothing(monkeypatch):
    cancelled_why = getattr(autopilot, "cancelled_why", None)
    assert callable(cancelled_why), "autopilot.cancelled_why is missing"
    # A person cancelled the run while the scripts ran: they end cancelled,
    # the review is skipped; GitHub's annotation names the person, not a
    # time limit.
    stand_in(monkeypatch, PERSON)
    why = autopilot.superseded_of(REPO, "8")
    assert why and "not by its time limit" in why
    assert autopilot.failed_checks_of(REPO, "8") == []
    # Nor does a log that only says the operation was canceled count: the
    # time limit must be said.
    marked = autopilot.with_timeouts(jobs(), {11: PERSON + "\n" + LOG})
    assert autopilot.checks_failed(marked, [], HEAD) == [] and cancelled_why(marked)
    # A gate that failed in the same run still gets its round.
    failing = marked + [{"id": 16, "name": "security-gate / Security gate", "conclusion": "failure", "html_url": "u"}]
    assert cancelled_why(failing) == ""
