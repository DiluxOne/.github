"""#2095: a Spec step cut by its own time limit is run again, as a job the
infrastructure failed is, before a person is asked anything. The step has an
outcome (`failure`), so lost_jobs never read its log and the run ended
silent, with `needs-human`. The runner's own line in the Spec job's log,
and only that line whole (`spec_timeout`), now sends it to infra_plan. `end`
runs here with gh stood in."""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import outputs  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CUT = "##[error]The action has timed out."
AT = "2027-01-01T10:20:00.1234567Z "
LOG = f"{AT}the agent reads the code\n{AT}{CUT}\n{AT}Cleaning up orphan processes\n"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_2095", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class World:
    """Issue #7 of o/r, accepted, in a start run whose Spec step failed at
    ATTEMPT with LOG in its job's log (an exception: the read fails). No
    draft yet, nothing else ran."""

    def __init__(self, tmp_path, monkeypatch, attempt=1, log=LOG, comments=(), **env):
        tmp_path.mkdir(exist_ok=True)
        fx = tmp_path / "fx"
        fx.mkdir()
        self.tmp, self.calls = tmp_path, []
        for k in ("PR", "DX_IO", "REPO_AUTONOMY", "PREPR", "WHY", "HELD", "CORE", "REFUSED", "WORK_LOG", "SPEC_LOG", "BRANCH", "HEAD_BEFORE",
                  "WORK_OUTCOME", "PREPR_PASSED", "VERIFY_RESULT", "VERIFY_VERDICT", "AGENT_TIMED_OUT", "CONFLICTED", "SPLIT", "PREPR_TAIL",
                  "CHECK_LOG", "PUSH_REFUSED", "WORKFLOWS", "ORG_TOKEN", "ROUND", "AGENT_OUTCOME"):
            monkeypatch.delenv(k, raising=False)
        for k, v in dict({"RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "o/r", "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]",
                          "NUMBER": "7", "MODE": "start", "RUNS": "1", "STARTED": "2027-01-01T10:00:00Z",
                          "RUN_URL": "https://github.com/o/r/actions/runs/55", "RUNNER_TEMP": str(tmp_path), "GITHUB_RUN_ID": "55",
                          "GITHUB_RUN_ATTEMPT": str(attempt), "WORK_RESULT": "skipped", "SPEC_RESULT": "failure", "SPEC_AGENT": "failure",
                          "SPEC_OUTCOME": "failure", "FAILED": "spec", "GITHUB_OUTPUT": str(tmp_path / "out.txt"),
                          "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md")}, **env).items():
            monkeypatch.setenv(k, v)
        self.ap = ap = autopilot()

        def fake_gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            if a[:2] == ["issue", "view"]:
                return json.dumps({"body": "", "labels": [{"name": "accepted"}], "comments": list(comments)})
            if a[:1] == ["api"] and a[1] == f"repos/o/r/actions/runs/55/attempts/{attempt}/jobs":
                return json.dumps({"jobs": [{"id": 900, "name": "autopilot-start / Autopilot · the Spec", "conclusion": "failure"},
                                            {"id": 901, "name": "autopilot-start / Autopilot (start) · the work", "conclusion": "skipped"}]})
            if a[:2] == ["api", "repos/o/r/actions/jobs/900/logs"]:
                if isinstance(log, Exception):
                    raise log
                return log
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)

    def end(self):
        return self.ap.main(["end"])

    def verdict(self):
        out = self.tmp / "out.txt"
        return outputs(out.read_text(encoding="utf-8")).get("verdict") if out.exists() else None

    def board(self):
        state, intact = self.ap.board_state("o/r", 7)
        assert intact
        return state

    def said(self):
        return [a[a.index("--body") + 1] for a in self.calls if a[:2] == ["issue", "comment"]]

    def labelled(self, label):
        return [a for a in self.calls if a[1:2] == ["edit"] and label in a]

    def summary(self):
        return (self.tmp / "summary.md").read_text(encoding="utf-8")


def test_c1_a_spec_step_cut_by_its_limit_is_run_again_twice(tmp_path, monkeypatch):
    for attempt in (1, 2):
        w = World(tmp_path / str(attempt), monkeypatch, attempt)
        code = w.end()
        assert not w.labelled("needs-human"), w.calls
        assert w.board().get("infra_rerun") == 55
        assert code == 0 and w.verdict() == "rerun"
        assert not w.said(), w.said()
        assert f"The Spec's step ran out of its time (attempt {attempt}): {AT}{CUT} The hourly sweep" in w.summary()
        # The sweep runs its failed jobs again once the run has completed.
        assert w.ap.infra_rerun_step(w.board(), {"status": "completed", "conclusion": "failure"})[0] == "rerun"


def test_c1_a_stop_or_a_question_of_the_run_comes_first(tmp_path, monkeypatch):
    """The Spec asked, or stopped, before its step was cut: that is the end."""
    for name, mark in (("stop", "STOP"), ("ask", "ASK")):
        body = f"{getattr(autopilot(), mark)}\nWhich one?"
        said = [{"author": {"login": "dilux-bot"}, "createdAt": "2027-01-01T10:10:00Z", "body": body}]
        w = World(tmp_path / name, monkeypatch, comments=said)
        w.end()
        assert not w.board().get("infra_rerun"), name
        assert w.verdict() != "rerun", name


def test_c2_past_its_re_runs_it_waits_for_a_retry_with_nobody_asked(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, 3)
    w.ap.set_board("o/r", 7, infra_retries=2)
    assert w.end() == 0
    assert not w.labelled("needs-human"), w.calls
    retry = w.board().get("infra_retry")
    assert retry and retry["run"] == "55" and retry["why"]
    assert len(w.said()) == 1 and w.said()[0].startswith("The Spec's step ran out of its time on attempt 3, after two re-runs."), w.said()


def test_c2_once_its_retries_are_spent_a_person_has_it_and_reads_why(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, 3)
    w.ap.set_board("o/r", 7, infra_retries=3)
    w.end()
    assert w.labelled("needs-human"), w.calls
    assert w.verdict() == "stopped"
    assert len(w.said()) == 1, w.said()
    body = w.said()[0]
    assert "The Spec's step ran out of its time on attempt 3, after two re-runs." in body
    assert f"> Log: `{AT}{CUT}`" in body
    # What to do is about the Spec: there is no outage to wait for.
    assert body.count("**Next:**") == 1 and "outage" not in body and "the Spec shorter" in body
    assert "The Spec's step ran out of its time" in w.summary()
    assert not w.board().get("infra_rerun") and not w.board().get("infra_retry")


def ends_as_before(w):
    """The silent end of a Spec that failed: a person has it, nothing is
    run again and the board remembers no run."""
    w.end()
    assert w.verdict() == "silent"
    assert w.labelled("needs-human"), w.calls
    assert not w.board().get("infra_rerun") and not w.board().get("infra_retry")
    assert len(w.said()) == 1 and "The spec job failed before the run could end on its own" in w.said()[0], w.said()
    assert "ran out of its time" not in w.said()[0]


def test_c3_with_no_line_of_the_runner_it_ends_as_before(tmp_path, monkeypatch):
    for name, log in (("failed", f"{AT}the agent reads the code\n{AT}##[error]Process completed with exit code 1.\n"), ("empty", ""),
                      ("unread", RuntimeError("gh: HTTP 404: Not Found"))):
        ends_as_before(World(tmp_path / name, monkeypatch, log=log))


def test_c3_a_spec_step_that_did_not_fail_is_not_read(tmp_path, monkeypatch):
    """The step ended well and a later one of its job failed: not its limit."""
    w = World(tmp_path, monkeypatch, SPEC_AGENT="success")
    ends_as_before(w)


# What an agent or a command prints with the same words: never the runner.
PRINTED = (
    "curl: (28) Operation timed out after 30001 milliseconds with 0 bytes received",
    "##[error]curl: (28) Connection timed out after 20 minutes.",
    "The action has timed out.",
    '{"type":"text","text":"##[error]The action has timed out."}',
    '{"type":"text","text":"the log\\u2028##[error]The action has timed out.\\u2028says it"}',
    "the log ##[error]The action has timed out.",
    "> ##[error]The action has timed out.",
    "  ##[error]The action has timed out.",
    "`##[error]The action has timed out.`",
    "##[error]The action has timed out. So says the issue",
    "##[error]The test says: The action has timed out.",
    "scripts/x.py:3: ##[error]The action 'Claude writes the Spec' has timed out after 20 minutes.",
)


def test_c4_the_words_printed_by_the_agent_ask_no_re_run(tmp_path, monkeypatch):
    log = "".join(f"{AT}{line}\n" for line in PRINTED) + f"{AT}##[error]Process completed with exit code 1.\n"
    ends_as_before(World(tmp_path, monkeypatch, log=log))


def test_c4_only_the_runners_whole_line_counts():
    ap = autopilot()
    assert hasattr(ap, "spec_timeout"), "missing: spec_timeout"
    for line in PRINTED:
        assert ap.spec_timeout(line) == "" and ap.spec_timeout(AT + line) == "", line
    for line in (CUT, "##[error]The action 'Claude writes the Spec' has timed out after 20 minutes."):
        for own in (line, AT + line):
            assert ap.spec_timeout(f"before\r\n{own}\r\nafter") == own, own
    assert ap.spec_timeout("") == "" and ap.spec_timeout(None) == ""


def test_c5_infra_class_knows_the_runners_line_with_and_without_a_name():
    ap = autopilot()
    for line in (CUT, AT + CUT, "##[error]The action 'Claude works' has timed out after 120 minutes."):
        assert ap.infra_class(line) == "step timeout", line
    assert ap.infra_class("##[error]curl: (28) Operation timed out") == ""


def test_c5_the_retry_keeps_the_class_on_the_board(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, 3)
    w.end()
    assert (w.board().get("infra_retry") or {}).get("why") == "step timeout"
