"""#1062 C5: every stop that adds `needs-human` quotes the log line that
caused it (`> Log: ...`: the failing job's first `##[error]`/`::error::`
line, or the line the engine printed for the stop) and names one action
(one `**Next:**` line). Every comment builder used where the autopilot adds
`needs-human` goes through one formatter, autopilot.py's `stop_body`, and a
static check finds no `needs-human` added in autopilot.py, autopilot.yml or
claude-review.yml without a comment built that way."""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import outputs  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LOG = re.compile(r"^> Log: `(.+)`$", re.M)


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_stop_log_line", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def quoted(body):
    found = LOG.findall(body)
    assert len(found) == 1, body
    assert body.count("**Next:**") == 1, body
    return found[0]


def test_every_stop_builder_quotes_a_line_and_names_one_action():
    ap = autopilot()
    tail = "make: *** [Makefile:2: pre-pr] Error 127\nbash: msgcat: command not found\n"
    bodies = {
        "stop": ap.stop_comment("It could not go on."),
        "silent": ap.silent_comment("The agent ended without a result.", "https://r/1"),
        "last-resort": ap.last_resort_comment("https://r/1"),
        "cap": ap.cap_comment("its runs cap is 5"),
        "rounds": ap.rounds_spent(3),
        "rounds-checks": ap.rounds_spent(3, True),
        "engine": ap.prepr_comment(ap.ENGINE, tail, "https://r/1", False),
        "repeated": ap.prepr_comment("fail", tail, "https://r/1", False, repeated=True),
        "unrunnable": ap.unrunnable_comment({"reasons": ["no verdict"], "lines": ["E   ImportError: x"]}),
    }
    for name, body in bodies.items():
        assert quoted(body), name
    # The markers the board, next_step and unread_said read stay first.
    assert bodies["stop"].startswith(ap.STOP) and bodies["silent"].startswith(ap.SILENT)
    assert bodies["last-resort"].startswith(ap.SILENT) and bodies["cap"].startswith(ap.CAP) and bodies["rounds"].startswith(ap.CAP)
    assert bodies["engine"].startswith(ap.STOP) and bodies["repeated"].startswith(ap.STOP)
    # Without a line from the job's log, the engine's own `::error::` line.
    assert quoted(bodies["stop"]) == "::error::It could not go on."
    # From the job's output, its first error line.
    assert "msgcat: command not found" in quoted(bodies["engine"]) or "Error 127" in quoted(bodies["engine"])


def test_a_stop_quotes_the_line_it_is_given():
    ap = autopilot()
    body = ap.stop_comment("It broke.", "2026-12-13T00:00:00Z ##[error]Process completed with exit code 2.")
    assert quoted(body) == "2026-12-13T00:00:00Z ##[error]Process completed with exit code 2."
    body = ap.silent_comment("It ended.", "https://r/1", "::error::boom ghp_" + "a" * 36)
    assert "[redacted]" in quoted(body) and "ghp_" not in body


def test_a_capped_review_check_quotes_the_review_line():
    ap = autopilot()
    line = "::warning::5 automatic reviews already ran on this pull request; the verdict from abc1234 stands and auto-merge is off."
    job = {"name": f"{ap.REVIEW_JOB} / review", "html_url": "https://r/j/1"}
    body = ap.checks_stop([(job, f"x\n{line}\ny", "")])
    assert body and "automatic reviews already ran" in quoted(body)


class World:
    """Issue #7 and its draft #8, whose work job failed with the agent's
    own outcome and left no result: the end's silent stop."""

    def __init__(self, tmp_path, monkeypatch, log):
        fx = tmp_path / "fx"
        fx.mkdir()
        self.calls = []
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                     ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("NUMBER", "7"), ("PR", "8"), ("MODE", "continue"), ("RUNS", "5"),
                     ("RUN_URL", "https://github.com/o/r/actions/runs/55"), ("RUNNER_TEMP", str(tmp_path)), ("GITHUB_RUN_ID", "55"),
                     ("GITHUB_RUN_ATTEMPT", "1"), ("WORK_RESULT", "failure"), ("AGENT_OUTCOME", "failure"), ("FAILED", "work"),
                     ("GITHUB_OUTPUT", str(tmp_path / "out.txt"))):
            monkeypatch.setenv(k, v)
        for k in ("DX_IO", "REPO_AUTONOMY", "PREPR", "WHY", "HELD", "CORE", "REFUSED", "WORK_LOG", "BRANCH", "HEAD_BEFORE",
                  "STARTED", "WORK_OUTCOME", "PREPR_PASSED", "SPEC_RESULT", "SPEC_AGENT", "VERIFY_RESULT", "VERIFY_VERDICT"):
            monkeypatch.delenv(k, raising=False)
        self.ap = ap = autopilot()
        ap.set_board("o/r", 8, "pr", runs=[{"n": i, "free": False} for i in range(1, 6)])

        def fake_gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            if a[:2] == ["pr", "view"] and "comments" in a:
                return json.dumps({"comments": []})
            if a[:2] == ["issue", "view"]:
                return json.dumps({"body": "", "labels": [{"name": "accepted"}], "comments": []})
            if a[:2] == ["pr", "view"]:
                return json.dumps({"body": "- [ ] **C1** x\n", "isDraft": True, "headRefOid": "a" * 40})
            if a[:2] == ["api", "repos/o/r/actions/runs/55/attempts/1/jobs"]:
                return json.dumps({"jobs": [{"id": 900, "name": "Autopilot / Autopilot (continue) · the work", "conclusion": "failure"}]})
            if a[:2] == ["api", "repos/o/r/actions/jobs/900/logs"]:
                return log
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
        self.tmp = tmp_path

    def stop(self):
        bodies = [a[a.index("--body") + 1] for a in self.calls if a[:2] == ["pr", "comment"]]
        assert len(bodies) == 1, self.calls
        assert ["pr", "edit", "8", "--repo", "o/r", "--add-label", "needs-human"] in self.calls
        return bodies[0]


def test_the_ends_silent_stop_quotes_the_failed_jobs_first_error(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, "2026-12-13T01:00:00Z setup\n2026-12-13T01:00:01Z ##[error]Credit balance is too low\n##[error]later")
    w.ap.main(["end"])
    assert outputs((tmp_path / "out.txt").read_text(encoding="utf-8")).get("verdict") == "silent"
    assert "Credit balance is too low" in quoted(w.stop())


def test_without_an_error_line_it_quotes_the_engines_own(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, "nothing marked here\n")
    w.ap.main(["end"])
    assert quoted(w.stop()).startswith("::error::")


BUILDERS = re.compile(r"\b(stop_body|stop_comment|silent_comment|last_resort_comment|cap_comment|rounds_spent|prepr_comment|"
                      r"unrunnable_comment|checks_stop|conflict_stop_body)\(|autopilot\.py (?:stop-body|cap-comment|rounds-spent|checks-stop|last-resort)\b"
                      r"|#1062 C5: the stop already posted")
# In Python, gh's arguments as a list; in a workflow, the shell's words.
ADDS = {".py": re.compile(r"""["']--add-label["'],\s*["']needs-human["']"""), ".yml": re.compile(r"--add-label needs-human\b")}


def unbuilt(path, before=14, after=8):
    lines = path.read_text(encoding="utf-8").splitlines()
    adds = ADDS[path.suffix]
    out = []
    for i, line in enumerate(lines):
        if adds.search(line) and not line.lstrip().startswith("#"):
            window = "\n".join(lines[max(0, i - before):i + after])
            if not BUILDERS.search(window):
                out.append(f"{path.relative_to(ROOT)}:{i + 1}")
    return out


def test_no_needs_human_goes_out_without_a_stop_built_by_the_formatter():
    found = []
    for rel in ("scripts/autopilot.py", ".github/workflows/autopilot.yml", ".github/workflows/claude-review.yml"):
        found += unbuilt(ROOT / rel)
    assert not found, found


def test_the_builders_go_through_stop_body():
    ap = autopilot()
    import inspect
    for name in ("stop_comment", "silent_comment", "last_resort_comment", "cap_comment", "rounds_spent", "prepr_comment", "conflict_stop_body", "evidence_stop_text",
                 "widening_stop_text"):
        assert hasattr(ap, name), name
        assert "stop_body(" in inspect.getsource(getattr(ap, name)), name
