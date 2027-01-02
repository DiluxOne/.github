"""#1062 C4: a job of the autopilot's run that failed with no verdict (its
runner lost or killed: the work job, the Spec's or `make pre-pr`'s) has its
log read; when the log shows an infrastructure failure, the end adds no
`needs-human` and no stop: it writes `infra_rerun: <run id>` on the issue's
board, and the hourly sweep re-runs the run's failed jobs once the run has
completed (the maintainer's answer, B 1). Up to twice: the third attempt that
fails that way stops, with `needs-human`, quoting the log line. Pure
`infra_failure`, `infra_plan`, `lost_jobs` and `infra_rerun_step`; `end`
and `sweep infra-rerun` run here with gh stood in."""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import outputs  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BODY = """## 🎯 Acceptance criteria

<!-- dx-checklist -->
- [ ] **C1** Given a thing, when it runs, then it works.
  Test: tests/test_x.py
<!-- /dx-checklist -->
"""
SHUTDOWN = "2026-12-13T01:02:03.4567890Z ##[error]The runner has received a shutdown signal. This can happen when the runner service is stopped."
FAILED_TEST = "2026-12-13T01:02:03Z ##[error]Process completed with exit code 1.\nAssertionError: expected 3, got 2"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_infra_rerun", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_log_says_whether_the_infrastructure_failed():
    ap = autopilot()
    for log in (SHUTDOWN,
                "##[error]The self-hosted runner: r1 lost communication with the server.",
                "The hosted runner: GitHub Actions 12 lost communication with the server.",
                "OSError: [Errno 28] No space left on device",
                "##[error]Process completed with exit code 143.",
                "gh: HTTP 502: Bad Gateway (https://api.github.com/repos/o/r)",
                "fatal: unable to access 'https://github.com/o/r/': connection reset by peer"):
        assert ap.infra_failure("ok\n" + log + "\nmore") == log.strip(), log
    # A real failure, an agent's own failure, an empty log: not the infrastructure.
    assert ap.infra_failure(FAILED_TEST) == ""
    assert ap.infra_failure("") == "" and ap.infra_failure(None) == ""


def test_it_reruns_twice_then_stops():
    ap = autopilot()
    assert ap.infra_plan(1, SHUTDOWN) == "rerun"
    assert ap.infra_plan(2, SHUTDOWN) == "rerun"
    assert ap.infra_plan(3, SHUTDOWN) == "stop"
    assert ap.infra_plan("x", SHUTDOWN) == "rerun"
    # Not the infrastructure: today's way, unchanged.
    assert ap.infra_plan(1, "") == ""


def test_the_jobs_with_no_verdict():
    ap = autopilot()
    assert ap.lost_jobs({"WORK_RESULT": "failure", "AGENT_OUTCOME": ""}) == ["work"]
    assert ap.lost_jobs({"WORK_RESULT": "failure", "AGENT_OUTCOME": "failure"}) == []
    assert ap.lost_jobs({"SPEC_RESULT": "failure", "SPEC_AGENT": "", "VERIFY_RESULT": "failure", "VERIFY_VERDICT": ""}) == ["spec", "verify"]
    assert ap.lost_jobs({"VERIFY_RESULT": "failure", "VERIFY_VERDICT": "fail"}) == []
    assert ap.lost_jobs({"WORK_RESULT": "cancelled", "AGENT_OUTCOME": ""}) == []


def test_the_sweep_reruns_a_completed_run_only():
    ap = autopilot()
    assert ap.infra_rerun_step({}, None)[0] == ""
    assert ap.infra_rerun_step({"infra_rerun": 55}, {"status": "in_progress"})[0] == ""
    assert ap.infra_rerun_step({"infra_rerun": 55}, {"status": "completed", "conclusion": "failure"})[0] == "rerun"
    assert ap.infra_rerun_step({"infra_rerun": 55}, {"status": "completed", "conclusion": "success"})[0] == "clear"
    assert ap.infra_rerun_step({"infra_rerun": 55}, {"status": "completed", "conclusion": "cancelled"})[0] == "clear"
    # #1894: a run whose runner GitHub shut down ends cancelled; the end
    # marks it `infra_shutdown`, and only then does the sweep re-run it.
    assert ap.infra_rerun_step({"infra_rerun": 55, "infra_shutdown": True}, {"status": "completed", "conclusion": "cancelled"})[0] == "rerun"
    assert ap.infra_rerun_step({"infra_rerun": 55}, None)[0] == ""
    # While a re-run waits, the sweep does not start the issue anew.
    assert "infra_rerun" in ap.SWEEP_HELD_KEYS


class World:
    """Issue #7 of o/r and its autopilot draft #8, in a continue run whose
    work job lost its runner at ATTEMPT: gh stood in, logging the calls."""

    def __init__(self, tmp_path, monkeypatch, attempt, log=SHUTDOWN, conclusion="failure", comments=()):
        self.fx = tmp_path / "fx"
        self.fx.mkdir()
        self.calls = []
        for k, v in (("RECEIPTS_FIXTURE", str(self.fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("NUMBER", "7"), ("PR", "8"), ("MODE", "continue"),
                     ("RUNS", "1"), ("RUN_URL", "https://github.com/o/r/actions/runs/55"), ("RUNNER_TEMP", str(tmp_path)),
                     ("GITHUB_RUN_ID", "55"), ("GITHUB_RUN_ATTEMPT", str(attempt)), ("WORK_RESULT", "failure"), ("AGENT_OUTCOME", ""),
                     ("GITHUB_OUTPUT", str(tmp_path / "out.txt")), ("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))):
            monkeypatch.setenv(k, v)
        for k in ("DX_IO", "REPO_AUTONOMY", "PREPR", "WHY", "HELD", "CORE", "FAILED", "REFUSED", "WORK_LOG", "BRANCH",
                  "HEAD_BEFORE", "STARTED", "WORK_OUTCOME", "PREPR_PASSED", "SPEC_RESULT", "SPEC_AGENT", "VERIFY_RESULT", "VERIFY_VERDICT"):
            monkeypatch.delenv(k, raising=False)
        self.ap = ap = autopilot()
        ap.set_board("o/r", 8, "pr", runs=[{"n": 1, "free": False}])

        def fake_gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            if a[:2] == ["pr", "view"] and "comments" in a:
                return json.dumps({"comments": list(comments)})
            if a[:2] == ["issue", "view"]:
                return json.dumps({"body": "", "labels": [{"name": "accepted"}], "comments": []})
            if a[:2] == ["pr", "view"]:
                return json.dumps({"body": BODY, "isDraft": True, "headRefOid": "a" * 40})
            if a[:1] == ["api"] and a[1] == f"repos/o/r/actions/runs/55/attempts/{attempt}/jobs":
                return json.dumps({"jobs": [{"id": 900, "name": "Autopilot / Autopilot (continue) · the work", "conclusion": conclusion},
                                            {"id": 901, "name": "Autopilot / Autopilot · the Spec", "conclusion": "skipped"}]})
            if a[:2] == ["api", "repos/o/r/actions/jobs/900/logs"]:
                return log
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
        self.tmp = tmp_path

    def end(self):
        return self.ap.main(["end"])

    def verdict(self):
        out = self.tmp / "out.txt"
        return outputs(out.read_text(encoding="utf-8")).get("verdict") if out.exists() else None

    def said(self):
        return [a for a in self.calls if a[:2] in (["pr", "comment"], ["issue", "comment"])]

    def labelled(self, label):
        return [a for a in self.calls if a[1:2] == ["edit"] and label in a]


def test_the_first_and_second_failure_are_rerun_with_no_needs_human(tmp_path, monkeypatch):
    for attempt in (1, 2):
        (tmp_path / str(attempt)).mkdir()
        w = World(tmp_path / str(attempt), monkeypatch, attempt)
        assert w.end() == 0
        assert w.verdict() == "rerun"
        assert not w.labelled("needs-human") and not w.labelled("autopilot:continue"), w.calls
        assert not w.said(), w.said()
        st, intact = w.ap.board_state("o/r", 7)
        assert intact and st.get("infra_rerun") == 55
        assert "re-run" in (w.tmp / "summary.md").read_text(encoding="utf-8").lower()


def test_the_third_failure_stops_with_needs_human_and_the_line(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, 3)
    # #1439 C3: once its infrastructure retries are spent; before, it waits
    # for the runner pool (tests/workflows/test_autopilot_capacity.py).
    w.ap.set_board("o/r", 7, infra_retries=3)
    w.end()
    assert w.labelled("needs-human"), w.calls
    bodies = [a[a.index("--body") + 1] for a in w.said()]
    assert len(bodies) == 1, bodies
    assert "The runner has received a shutdown signal" in bodies[0]
    assert bodies[0].count("**Next:**") == 1
    st, _ = w.ap.board_state("o/r", 7)
    assert not st.get("infra_rerun")


def test_a_lost_runner_that_is_not_the_infrastructure_continues_as_before(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, 1, log=FAILED_TEST)
    w.end()
    assert w.verdict() == "continue"
    assert w.labelled("autopilot:continue") and not w.labelled("needs-human")


def test_a_runner_shut_down_marks_the_board_for_the_sweep(tmp_path, monkeypatch):
    # #1894: the work job and its agent's step cancelled, the log shows the
    # runner's shutdown: `infra_rerun` and `infra_shutdown`, so the sweep
    # re-runs the cancelled run; a person's cancel would leave no mark.
    w = World(tmp_path, monkeypatch, 1, conclusion="cancelled")
    monkeypatch.setenv("WORK_RESULT", "cancelled")
    monkeypatch.setenv("AGENT_OUTCOME", "cancelled")
    assert w.end() == 0
    assert w.verdict() == "rerun"
    st, intact = w.ap.board_state("o/r", 7)
    assert intact and st.get("infra_rerun") == 55 and st.get("infra_shutdown") is True
    assert w.ap.infra_rerun_step(st, {"status": "completed", "conclusion": "cancelled"})[0] == "rerun"


def cancelled_round(tmp_path, monkeypatch, log, mark):
    """A round whose work job and agent's step ended cancelled, with LOG in
    the job's log and a comment of MARK (STOP or ASK) written in the round."""
    said = {"author": {"login": "dilux-bot"}, "createdAt": "2026-12-31T08:16:20Z", "body": f"{getattr(autopilot(), mark)}\nWhy."}
    w = World(tmp_path, monkeypatch, 1, log=log, conclusion="cancelled", comments=[said])
    for k, v in (("WORK_RESULT", "cancelled"), ("AGENT_OUTCOME", "cancelled"), ("STARTED", "2026-12-31T08:12:10Z")):
        monkeypatch.setenv(k, v)
    return w


def test_a_persons_cancel_after_a_stop_stays_stopped(tmp_path, monkeypatch):
    # #2022: a stop does not keep the log from being read, and a log with no
    # shutdown line is still a person's cancel: it ends on its stop.
    w = cancelled_round(tmp_path, monkeypatch, "##[error]The operation was canceled.", "STOP")
    assert w.end() == 0
    assert w.verdict() == "stopped"
    st, intact = w.ap.board_state("o/r", 7)
    assert intact and not st.get("infra_rerun") and not st.get("infra_shutdown")


def test_a_question_asked_before_the_shutdown_still_waits(tmp_path, monkeypatch):
    # #2022: only a stop is passed over; a question waits for its answer.
    w = cancelled_round(tmp_path, monkeypatch, SHUTDOWN, "ASK")
    assert w.end() == 0
    assert w.verdict() == "asked"
    st, intact = w.ap.board_state("o/r", 7)
    assert intact and not st.get("infra_rerun") and not st.get("infra_shutdown")


def test_the_sweep_reruns_the_failed_jobs_and_clears_the_key(tmp_path, monkeypatch):
    fx = tmp_path / "fx"
    fx.mkdir()
    for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                 ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("NUMBER", "7")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("PR", raising=False)
    ap = autopilot()
    ap.set_board("o/r", 7, infra_rerun=55)
    calls = []

    def fake_gh(*args, input_text=None):
        a = [str(x) for x in args]
        calls.append(a)
        if a[:2] == ["api", "repos/o/r/actions/runs/55"]:
            return json.dumps({"status": "completed", "conclusion": "failure"})
        return ""

    monkeypatch.setattr(ap, "gh", fake_gh)
    assert ap.main(["sweep", "infra-rerun"]) == 0
    assert ["api", "-X", "POST", "repos/o/r/actions/runs/55/rerun-failed-jobs"] in calls, calls
    st, _ = ap.board_state("o/r", 7)
    assert not st.get("infra_rerun")
