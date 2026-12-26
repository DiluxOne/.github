"""#1330: the model's own usage limit is a wait, never a failed review or
round. A model call refused with "You've hit your weekly limit · resets 7am
(UTC)" is recognised by that answer (`model_limit`): the review's verdict
step writes `model_limited` on the pull request's board and fails with no
`risk:high`, the fix round that failure starts ends in `may` with no round,
no `needs-human` and no comment, a round or run so refused ends uncounted
(`end`), the board waits on the model's limit (`next_step`), and the hourly
sweep runs the refused job again once, after the reset
(`model_limit_step`). Any other failure goes as before. The workflow's steps
run as written (tests/workflows/steps.py), the board stood in by
RECEIPTS_FIXTURE and gh by a stub."""
import datetime
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import evaluate, outputs, run, step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REFUSAL = "You've hit your weekly limit · resets 7am (UTC)"
SHA = "a" * 40
BOT = "dilux-bot[bot]"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1330", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, *names):
    """The change's names are there: at the base, an assertion that says
    which is missing, never an AttributeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def next_seven_utc(now=None):
    now = time.time() if now is None else now
    day = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
    at = day.replace(hour=7, minute=0, second=0, microsecond=0)
    if at.timestamp() <= now:
        at += datetime.timedelta(days=1)
    return int(at.timestamp())


def execution_file(path, text=REFUSAL, is_error=True, subtype="success"):
    """An execution file as claude-code-action writes it: the session's
    events, its `result` last."""
    path.write_text(json.dumps([
        {"type": "system", "subtype": "init", "session_id": "s"},
        {"type": "result", "subtype": subtype, "is_error": is_error, "duration_ms": 412, "num_turns": 1,
         "result": text, "total_cost_usd": 0, "session_id": "s"},
    ]), encoding="utf-8")
    return path


@pytest.fixture()
def fx(tmp_path, monkeypatch):
    board = tmp_path / "fx"
    board.mkdir()
    for k, v in (("RECEIPTS_FIXTURE", str(board)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"), ("DX_BOT_LOGIN", BOT)):
        monkeypatch.setenv(k, v)
    return board


def verdict_step(tmp_path, fx, log, own=True):
    """claude-review.yml's verdict step, as a full review that ran and
    ended with no answer, on pull request #9 at SHA."""
    s = step("claude-review.yml", "verdict")
    (tmp_path / "temp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "temp" / "previous.json").write_text("{}", encoding="utf-8")
    gh = 'case "$*" in *"/comments --paginate"*) echo "[]" ;; *"--json labels"*) echo "" ;; esac'
    exprs = {"steps.scope.outputs.mode": "full", "github.event.pull_request.number": "9", "github.event.pull_request.head.sha": SHA,
             "steps.claude.outputs.execution_file": str(log), "steps.bot.outputs.app-slug": "dilux-bot", "steps.scope.outputs.count": "1",
             "inputs.max-auto-reviews": "5", "steps.policy.outputs.floor": "low", "steps.scope.outputs.model": "claude-opus-5-5",
             "steps.scope.outputs.own": "true" if own else "false"}
    return run(s, tmp_path, stubs={"gh": gh}, exprs=exprs,
               env={"RECEIPTS_FIXTURE": str(fx), "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot", "GITHUB_SERVER_URL": "https://github.com"})


HELPER = """import json, os, subprocess, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *sys.argv[1:]]) + "\\n")
{body}
"""
# The `may` step's helpers stood in, but for the model's wait and the
# board's reason, which run as written. The marker below is what the step
# greps for before it writes a reason on the board.
AUTOPILOT = ("# def no_round_waits\n"
             "cmd = sys.argv[1]\n"
             "REAL = " + repr(str(ROOT / "scripts" / "autopilot.py")) + "\n"
             "if cmd in ('model-wait', 'no-round'): sys.exit(subprocess.run([sys.executable, REAL, *sys.argv[1:]]).returncode)\n"
             "elif cmd == 'lane': print('human-issue')\n"
             "elif cmd == 'main-red': sys.exit(1)\n"
             "elif cmd == 'superseded': sys.exit(1)\n"
             "elif cmd == 'checks-failed': sys.exit(0)\n"
             "elif cmd == 'checks-stop': sys.exit(1)\n"
             "elif cmd == 'rounds-spent': print('The rounds are spent.')\n")


def may_step(tmp_path, fx, round_=2):
    s = next(x for x in yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())["jobs"]["prep"]["steps"] if x.get("id") == "may")
    text = (ROOT / ".github/workflows/autopilot.yml").read_text()
    assert "^def no_round_waits" in text
    queue_expr = s["env"]["QUEUE"].strip()[3:-2].strip()
    files = {".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=AUTOPILOT).replace(
                 "# def no_round_waits", "def no_round_waits(): pass\ndef model_limit(): pass"),
             ".dx-central/scripts/autonomy.py": HELPER.format(name="autonomy.py", body="print(json.dumps({'autopilot-rounds': 3}))"),
             ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body="print('match' if sys.argv[1] == 'verify-prd' else '')")}
    return run(s, tmp_path, central=False, files=files, stubs={"gh": 'case "$*" in *"--json labels"*) echo false ;; esac'},
               exprs={queue_expr: str(evaluate(queue_expr, {"github.event_name": "pull_request", "github.event.action": "synchronize", "steps.what.outputs.queue": ""})).lower(),
                      "inputs.mode": "fix", "steps.what.outputs.mode": "fix", "steps.what.outputs.issue": "7", "steps.what.outputs.pr": "9",
                      "steps.what.outputs.round": str(round_), "github.event.pull_request.head.sha": SHA},
               env={"RECEIPTS_FIXTURE": str(fx), "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot"})


def test_c1_a_review_refused_for_the_limit_waits_with_no_round_and_no_needs_human(tmp_path, fx):
    ap = load()
    need(ap, "model_limit", "BOT_WAITS")
    reset = next_seven_utc()
    ran = verdict_step(tmp_path / "review", fx, execution_file(tmp_path / "review-log.json"))
    assert ran.code == 1, "nothing merges on a review that never ran"
    assert "no structured verdict" not in ran.stdout + ran.stderr, ran.stdout
    assert not [c for c in ran.calls if any("risk:high" in str(a) or "complexity:high" in str(a) for a in c)], ran.calls
    board, intact = ap.board_state("o/r", 9, "pr")
    assert intact
    limited = board.get("model_limited")
    assert isinstance(limited, dict), board
    assert (limited.get("reset"), limited.get("job"), str(limited.get("run")), limited.get("head")) == (reset, "review", "100", SHA)
    comments = [c for c in ran.calls if c[:3] == ["gh", "pr", "comment"]]
    assert len(comments) == 1, ran.calls
    body = comments[0][comments[0].index("--body") + 1]
    when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(reset))
    assert "waits for the model's usage limit until " + when in body and "@" not in body.replace(BOT, ""), body

    # The fix round that failed review starts: no round, nothing for a person.
    for n, round_ in enumerate((2, 9)):
        gate = may_step(tmp_path / f"may{n}", fx, round_)
        assert gate.code == 0, gate.stdout + gate.stderr
        assert gate.output.get("go") == "false"
        assert ["autopilot.py", "model-wait"] in gate.calls, gate.calls
        assert ["autopilot.py", "rounds-spent"] not in gate.calls
        assert not [c for c in gate.calls if c[0] == "gh" and ("needs-human" in c or "comment" in c)], gate.calls
    board, _ = ap.board_state("o/r", 9, "pr")
    assert "model" in json.dumps(board.get("waits") or {}), board

    # The board says it waits for the model's limit, until when, mentioning nobody.
    got = ap.next_step({"issue": {"state": "OPEN", "labels": ["accepted"]}, "lane": "human-issue",
                        "pr": {"number": 9, "author_is_bot": True, "draft": False, "labels": ["autopilot"], "head": SHA,
                               "model_limited": limited}})
    assert (got["action"], got["for"]) == ("wait", "model"), got
    assert when in got["why"] and "@" not in got["why"] + str(got.get("who")), got
    assert "model" in ap.BOT_WAITS
    # A push since the refused review: its key names the old head, so the
    # board waits on the new head's own review, not on the model.
    assert limited.get("head") == SHA, limited
    moved = ap.next_step({"issue": {"state": "OPEN", "labels": ["accepted"]}, "lane": "human-issue",
                          "pr": {"number": 9, "author_is_bot": True, "draft": False, "labels": ["autopilot"], "head": "b" * 40,
                                 "model_limited": limited}})
    assert moved.get("for") != "model", moved


def test_c1_on_a_person_s_pull_request_the_comment_asks_for_a_re_run_and_the_board_is_untouched(tmp_path, fx):
    """The sweep re-runs the autopilot's own pull requests only: on any
    other, the comment says to re-run the job after the reset."""
    ap = load()
    need(ap, "model_limit")
    ran = verdict_step(tmp_path / "review", fx, execution_file(tmp_path / "review-log.json"), own=False)
    assert ran.code == 1 and "no structured verdict" not in ran.stdout
    body = next(c for c in ran.calls if c[:3] == ["gh", "pr", "comment"])
    body = body[body.index("--body") + 1]
    assert "waits for the model's usage limit until " in body and "reviewed again on its next push" in body, body
    assert not ap.board_state("o/r", 9, "pr")[0].get("model_limited")


class End:
    """Issue #7 of o/r and its autopilot pull request #8, at the end of a
    run (MODE) whose agent the model refused for its usage limit: the
    board stood in, gh stood in and logging its calls."""

    def __init__(self, tmp_path, monkeypatch, mode, log_text=REFUSAL, is_error=True):
        self.tmp = tmp_path
        fx = tmp_path / "fx"
        fx.mkdir(parents=True)
        log = execution_file(tmp_path / "2-work.json", log_text, is_error)
        for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"), ("DX_BOT_LOGIN", BOT),
                     ("NUMBER", "7"), ("PR", "8"), ("MODE", mode), ("ROUND", "2"), ("RUNS", "2"), ("WORK_LOG", str(log)),
                     ("RUN_URL", "https://github.com/o/r/actions/runs/55"), ("RUNNER_TEMP", str(tmp_path)), ("GITHUB_RUN_ID", "55"),
                     ("GITHUB_RUN_ATTEMPT", "1"), ("WORK_RESULT", "failure"), ("AGENT_OUTCOME", "failure"), ("WORK_OUTCOME", "failure"),
                     ("FAILED", "work"), ("GITHUB_OUTPUT", str(tmp_path / "out.txt")), ("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))):
            monkeypatch.setenv(k, v)
        for k in ("DX_IO", "REPO_AUTONOMY", "PREPR", "WHY", "HELD", "CORE", "REFUSED", "BRANCH", "HEAD_BEFORE", "STARTED", "PREPR_PASSED",
                  "SPEC_RESULT", "SPEC_AGENT", "VERIFY_RESULT", "VERIFY_VERDICT", "SPEC_LOG", "CONFLICTED"):
            monkeypatch.delenv(k, raising=False)
        self.ap = ap = load()
        self.calls = []
        # What `count` wrote before the agent: the round, or the run.
        if mode == "fix":
            ap.set_board("o/r", 8, "pr", runs=[{"n": 1, "free": False}], rounds=2)
        else:
            ap.set_board("o/r", 8, "pr", runs=[{"n": 1, "free": False}, {"n": 2, "free": False}], rounds=0)
        self.before = ap.board_state("o/r", 8, "pr")[0]

        def fake_gh(*args, input_text=None):
            a = [str(x) for x in args]
            self.calls.append(a)
            if a[:2] in (["pr", "view"], ["issue", "view"]) and "comments" in a:
                return json.dumps({"comments": []})
            if a[:2] == ["pr", "view"]:
                return json.dumps({"body": "", "isDraft": mode != "fix", "headRefOid": SHA})
            if a[:2] == ["issue", "view"]:
                return json.dumps({"body": "", "labels": [{"name": "accepted"}], "comments": []})
            if a[:1] == ["api"] and "/jobs" in a[1]:
                return json.dumps({"jobs": []})
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)

    def verdict(self):
        out = self.tmp / "out.txt"
        return outputs(out.read_text(encoding="utf-8")).get("verdict") if out.exists() else None

    def for_a_person(self):
        return [a for a in self.calls if "needs-human" in a or a[1:2] == ["comment"]]


def test_c2_a_round_refused_for_the_limit_counts_nothing_and_adds_no_needs_human(tmp_path, monkeypatch):
    ap = load()
    need(ap, "model_limit")
    assert ap.end_verdict("fix", "8", False, False, 1, 3, False, 2, 5, model_limited=True) == "model_limited"
    assert ap.end_verdict("continue", "8", True, True, 1, 3, True, 2, 5, model_limited=True) == "model_limited"
    assert ap.free_end("fix", False, False, False, False, False, model_limited=True) is True
    assert ap.free_end("continue", False, False, False, False, False, model_limited=True) is True
    assert ap.free_end("continue", False, False, False, False, False) is False

    w = End(tmp_path / "fix", monkeypatch, "fix")
    assert w.ap.main(["end"]) == 0
    assert w.verdict() == "model_limited"
    after, intact = w.ap.board_state("o/r", 8, "pr")
    assert intact
    assert after.get("rounds") == 1, "the round is not counted against the cap"
    assert after.get("runs") == w.before.get("runs")
    assert w.ap.model_reset(after.get("model_limited")) == next_seven_utc() and after["model_limited"].get("job") == "fix"
    assert not w.for_a_person(), w.calls
    assert not [a for a in w.calls if "autopilot:continue" in a], w.calls

    # A run of the draft refused the same way: free, and nothing for a person.
    w = End(tmp_path / "continue", monkeypatch, "continue")
    assert w.ap.main(["end"]) == 0
    assert w.verdict() == "model_limited"
    after, _ = w.ap.board_state("o/r", 8, "pr")
    assert [r for r in after["runs"] if r["n"] == 2] == [{"n": 2, "free": True}], after
    assert w.ap.run_numbers(after)[1] == 1, "its runs count as before the run"
    assert not w.for_a_person(), w.calls


def test_c3_after_the_reset_the_sweep_runs_the_refused_job_again_once(tmp_path, fx, monkeypatch):
    ap = load()
    need(ap, "model_limit_step")
    now = time.time()
    review = {"model_limited": {"reset": int(now) + 600, "job": "review", "run": 55, "head": SHA}}
    round_ = {"model_limited": {"reset": int(now) + 600, "job": "fix"}}
    assert ap.model_limit_step(review, now)[0] == ""
    assert ap.model_limit_step(round_, now)[0] == ""
    assert ap.model_limit_step(review, now + 601)[0] == "rerun"
    assert ap.model_limit_step(round_, now + 601)[0] == "continue"
    assert ap.model_limit_step({}, now + 601)[0] == ""
    assert "model_limited" in ap.SWEEP_HELD_KEYS, "an issue that waits is never taken for a missed start"

    # A review's key written for a head the pull request has left is
    # cleared with nothing run: its run is the old head's.
    assert ap.model_limit_step(review, now + 601, "b" * 40)[0] == "clear"
    assert ap.model_limit_step(review, now, "b" * 40)[0] == "clear"
    assert ap.model_limit_step(review, now + 601, SHA)[0] == "rerun"
    assert ap.model_limit_step(round_, now + 601, "b" * 40)[0] == "continue"

    # The labels an accepted issue carries: a person's and each policy
    # lane's with no parent, as the sweep's core pass searches (#1231).
    labels = ap.accepting_labels(ap.autonomy.policy_in_force())
    assert labels[0] == "accepted" and "lane:bugfix-reproduced" in labels, labels
    assert "lane:human-issue" not in labels and "lane:delegated" not in labels, labels

    # The sweep's pass: pull request #8 (its review refused, reset passed),
    # #9 (a round refused, not yet), #10 (a review refused at an old head),
    # issue #7 (its Spec refused, passed) and issue #4, accepted by a
    # policy lane alone (`lane:bugfix-reproduced`, its Spec refused).
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    ap.set_board("o/r", 8, "pr", model_limited={"reset": int(now) - 60, "job": "review", "run": 55, "head": SHA})
    ap.set_board("o/r", 9, "pr", model_limited={"reset": int(now) + 600, "job": "fix"})
    ap.set_board("o/r", 10, "pr", model_limited={"reset": int(now) + 600, "job": "review", "run": 56, "head": SHA})
    ap.set_board("o/r", 7, model_limited={"reset": int(now) - 60, "job": "start"})
    ap.set_board("o/r", 4, model_limited={"reset": int(now) - 60, "job": "start"})
    calls = []

    def fake_gh(*args, input_text=None):
        a = [str(x) for x in args]
        calls.append(a)
        if a[:2] == ["pr", "list"]:
            return json.dumps([{"number": 8, "closingIssuesReferences": [{"number": 6}], "headRefOid": SHA},
                               {"number": 9, "closingIssuesReferences": [{"number": 5}], "headRefOid": SHA},
                               {"number": 10, "closingIssuesReferences": [{"number": 3}], "headRefOid": "b" * 40}])
        if a[:2] == ["issue", "list"]:
            label = a[a.index("--label") + 1]
            return json.dumps({"accepted": [{"number": 7}], "lane:bugfix-reproduced": [{"number": 4}, {"number": 7}]}.get(label, []))
        return ""

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
    assert ap.main(["sweep", "model-limited"]) == 0
    assert ["api", "-X", "POST", "repos/o/r/actions/runs/55/rerun-failed-jobs"] in calls, calls
    continues = [a for a in calls if a[:2] == ["issue", "edit"] and "autopilot:continue" in a]
    assert sorted(a[2] for a in continues) == ["4", "7"], calls
    assert not [a for a in calls if "runs/56/rerun-failed-jobs" in " ".join(a)], calls
    assert not ap.board_state("o/r", 8, "pr")[0].get("model_limited")
    assert not ap.board_state("o/r", 10, "pr")[0].get("model_limited"), "an old head's review waits for nothing"
    assert not ap.board_state("o/r", 7)[0].get("model_limited")
    assert not ap.board_state("o/r", 4)[0].get("model_limited"), "an issue a policy lane accepted is reached"
    assert ap.board_state("o/r", 9, "pr")[0].get("model_limited"), "before its reset, it still waits"
    # Once: the key is gone, so the next pass does nothing more.
    calls.clear()
    assert ap.main(["sweep", "model-limited"]) == 0
    assert not [a for a in calls if a[:1] == ["api"] or (a[:2] == ["issue", "edit"])], calls
    text = (ROOT / ".github/workflows/autopilot-sweep.yml").read_text()
    assert "autopilot.py sweep model-limited" in text


@pytest.mark.parametrize("case", ["api-error", "max-turns", "empty", "broken", "quoted", "not-an-error", "tool-output"])
def test_c4_any_other_failure_is_handled_as_today(tmp_path, fx, case):
    ap = load()
    need(ap, "model_limit")
    log = tmp_path / "log.json"
    if case == "api-error":
        execution_file(log, "API Error: 529 {\"type\":\"error\",\"error\":{\"type\":\"overloaded_error\",\"message\":\"Overloaded\"}}")
    elif case == "max-turns":
        execution_file(log, "", is_error=True, subtype="error_max_turns")
    elif case == "empty":
        log.write_text("", encoding="utf-8")
    elif case == "broken":
        log.write_text('[{"type": "result", "is_error": true, "result": "You', encoding="utf-8")
    elif case == "quoted":
        execution_file(log, "The reviewer said: " + REFUSAL + ", and stopped at the limit of its turns.")
    elif case == "not-an-error":
        execution_file(log, REFUSAL, is_error=False)
    else:
        # The refusal only in a tool's output the agent read: never the answer's.
        log.write_text(json.dumps([{"type": "user", "message": {"content": [{"type": "tool_result", "content": REFUSAL}]}},
                                   {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": ""}]), encoding="utf-8")
    assert ap.model_limit(log.read_text(encoding="utf-8")) == 0
    assert ap.model_limit_files([str(log), str(tmp_path / "missing.json")]) == 0
    ran = verdict_step(tmp_path / "review", fx, log)
    assert ran.code == 1
    assert "The reviewer returned no structured verdict" in ran.stdout, ran.stdout + ran.stderr
    assert [c for c in ran.calls if any("risk:high" in str(a) for a in c)], "as today: the risk:high label"
    board, _ = ap.board_state("o/r", 9, "pr")
    assert not board.get("model_limited")
