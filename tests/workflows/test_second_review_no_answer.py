"""#1624: a second review with no answer is no review. The job records
nothing for it and does not end green (C1); an old record with no answer
counts as missing when the job runs again (C2) and in the merge decision
(C3); a second review that answered and blocks still blocks (C4).
#2089: no second review and no verification has a limit of turns, which
would drop an answer that came; what else bounds them, and the first
review's own turns, stay as they were."""
import importlib.util
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from steps import run, step

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
SCRIPT = ROOT / "scripts" / "autopilot.py"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1624", "autopilot.py")
HEAD = "3" * 40


def cli(*argv, **env):
    return subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, text=True,
                          env={**os.environ, "HEAD": HEAD, **env}, cwd=str(ROOT))


def test_c1_no_answer_leaves_no_record_and_fails(tmp_path):
    assert ap.second_record(None, HEAD) is None
    assert ap.second_record({"summary": "x"}, HEAD) is None
    assert ap.second_record({"blocking": "yes"}, HEAD) is None
    for text in ("null", ""):
        answer = tmp_path / "answer.json"
        answer.write_text(text, encoding="utf-8")
        run = cli("second-comment", ANSWER=str(answer))
        assert run.returncode != 0, run.stdout
        assert ap.SECOND_MARK not in run.stdout and "dx-second-review-record" not in run.stdout, run.stdout
        assert "no answer" in run.stderr, run.stderr


def record_step(tmp_path, out):
    return run(step("claude-review.yml", "Its record"), tmp_path, stubs={"gh": ":"},
               env={"PR": "8", "HEAD": HEAD, "OUT": out, "GITHUB_SERVER_URL": "https://github.com"})


def test_c1_the_workflow_fails_the_record_step_on_no_answer(tmp_path):
    for i, out in enumerate(("", "null")):
        ran = record_step(tmp_path / str(i), out)
        assert ran.code == 1, ran.stdout + ran.stderr
        assert "::error::" in ran.stdout and "actions/runs/100" in ran.stdout, ran.stdout
        assert not any(c[:2] == ["pr", "comment"] for c in ran.of("gh")), ran.calls
    answer = {"blocking": False, "summary": "fine", "proves": {"access": True, "no-way-back": True},
              "tests": {"access": [], "no-way-back": []}}
    ran = record_step(tmp_path / "answered", __import__("json").dumps(answer))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert any(c[:2] == ["pr", "comment"] for c in ran.of("gh")), ran.calls


# #2089: the steps whose whole answer is lost when it is dropped: the second
# review, here, on main and of a workflow patch, and the verification. With
# no limit of turns, this bounds each: dollars, its minutes, its tools.
READ_ONLY = "Read,Glob,Grep"
NO_TURNS = {
    ("claude-review.yml", "second-model"): ("3", 25, READ_ONLY),
    ("claude-review.yml", "second-model-next"): ("3", "${{ fromJSON(steps.second-model-switch.outputs.minutes || '1') }}", READ_ONLY),
    ("claude-review.yml", "verify"): ("2", 15, READ_ONLY),
    ("claude-review.yml", "verify-next"): ("2", "${{ fromJSON(steps.verify-switch.outputs.minutes || '1') }}", READ_ONLY),
    ("merge-verdict.yml", "second"): ("3", 25, READ_ONLY),
    ("autopilot.yml", "model"): ("3", 20, READ_ONLY),
}


def claude_args(model):
    """The words of a step's `claude_args`, each `${{ }}` one word."""
    return shlex.split(re.sub(r"\$\{\{\s*(.*?)\s*\}\}", lambda m: shlex.quote(f"<{m.group(1)}>"), model["with"]["claude_args"]))


def test_no_limit_of_turns_can_lose_its_answer():
    """#2090, #2089 C1: the action drops the answer of a run that finished in
    more turns than --max-turns."""
    limited = [f"{wf} {name}" for wf, name in NO_TURNS
               if [a for a in claude_args(step(wf, name)) if a.startswith("--max-turns")]]
    assert not limited, limited


def given(args, flag):
    """What ARGS pass for FLAG, each time: a flag given twice is not the one."""
    return [args[i + 1] for i, a in enumerate(args) if a == flag]


def test_c2_money_minutes_and_read_only_tools_still_bound_it():
    for (wf, name), (budget, minutes, tools) in NO_TURNS.items():
        model = step(wf, name)
        args = claude_args(model)
        assert given(args, "--max-budget-usd") == [budget], f"{wf} {name}"
        assert model.get("timeout-minutes") == minutes, f"{wf} {name}"
        assert given(args, "--allowedTools") == [tools], f"{wf} {name}"
        assert given(args, "--permission-mode") == ["dontAsk"], f"{wf} {name}"


# The first review's continuations count its turns (review-examined.py), so
# its limit stays.
FIRST_REVIEW_TURNS = {
    "claude": "60", "claude-next": "60",
    "more1": "<steps.more1-task.outputs.turns>", "more1-next": "<steps.more1-task.outputs.turns>",
    "more2": "<steps.more2-task.outputs.turns>", "more2-next": "<steps.more2-task.outputs.turns>",
    "more3": "<steps.more3-task.outputs.turns>", "more3-next": "<steps.more3-task.outputs.turns>",
}


def test_c3_the_first_review_and_its_continuations_keep_their_turns():
    for name, turns in FIRST_REVIEW_TURNS.items():
        assert given(claude_args(step("claude-review.yml", name)), "--max-turns") == [turns], name


# Today's engine wrote this record for a missing answer.
NO_ANSWER = {"sha": HEAD, "blocking": True, "proves": {"access": False, "no-way-back": False},
             "tests": {"access": [], "no-way-back": []}, "summary": ""}
ANSWERED = {"sha": HEAD, "blocking": True, "proves": {"access": False, "no-way-back": False},
            "tests": {"access": [], "no-way-back": []}, "summary": "a hole"}


def body_of(record):
    return f"{ap.SECOND_MARK}\n### Second review\n<!-- dx-second-review-record {__import__('json').dumps(record)} -->\n"


def second_done(tmp_path, *records):
    bodies = tmp_path / "bodies.txt"
    bodies.write_text("\n".join(body_of(r) for r in records), encoding="utf-8")
    run = cli("second-done", BODIES=str(bodies))
    assert run.returncode == 0, run.stderr
    return run.stdout.strip()


def test_c2_a_head_whose_only_record_has_no_answer_is_asked_again(tmp_path):
    assert second_done(tmp_path, NO_ANSWER) == "false"
    assert second_done(tmp_path, NO_ANSWER, ANSWERED) == "true"
    assert second_done(tmp_path, dict(ANSWERED, sha="4" * 40)) == "false"
    assert second_done(tmp_path) == "false"


def brief_step(tmp_path, comments):
    listing = tmp_path / "comments.json"
    listing.parent.mkdir(parents=True, exist_ok=True)
    listing.write_text(__import__("json").dumps(comments), encoding="utf-8")
    gh = f'if [ "$1" = api ]; then cat "{listing}"; fi'
    return run(step("claude-review.yml", "second-brief"), tmp_path, stubs={"gh": gh},
               env={"PR": "8", "HEAD": HEAD, "BASE": "2" * 40, "DX_BOT_LOGIN": "dilux-bot[bot]"})


def test_c2_the_workflow_asks_second_done(tmp_path):
    bot, other = {"login": "dilux-bot[bot]"}, {"login": "someone"}
    ran = brief_step(tmp_path / "answered", [{"user": bot, "body": body_of(ANSWERED)}])
    assert ran.code == 0 and ran.output.get("done") == "true", ran.stdout + ran.stderr
    ran = brief_step(tmp_path / "no-answer", [{"user": bot, "body": body_of(NO_ANSWER)}])
    assert ran.output.get("done") == "false", ran.stdout + ran.stderr
    ran = brief_step(tmp_path / "not-the-bot", [{"user": other, "body": body_of(ANSWERED)}])
    assert ran.output.get("done") == "false", ran.stdout + ran.stderr


autonomy = load("autonomy_1624", "autonomy.py")
THERE = autonomy.merge(autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, "DiluxOne/diluxone-users-wordpress")
CHECK = "Unit tests"
DECL = {"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}
LOOSENED = ["access: a permission check removed or loosened (current_user_can, permission_callback) (includes/screen.php: x)"]
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}
ASKS = [{"reason": "Critical", "file": "", "why": "the issue is marked Critical", "second": True, "test": None}]
SPEC = """### Problem

Editors cannot open the users screen.

### Scope

- The users screen.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given an editor, when they open the users screen, then they see it.

### Criticality

Normal

### Spec: approach

Ask for edit_users instead of manage_options.

### Spec: files

- includes/screen.php

### Spec: tests

- C1 → tests/unit/ScreenTest.php
- Access → tests/unit/ScreenTest.php
"""


def decide(second):
    files = sorted(("includes/screen.php", "tests/unit/ScreenTest.php"))
    return ap.decide(THERE, SPEC, "low", "low", "false", "true", files, files, "", ap.BOT, "human-issue",
                     issue_type="Bug", criteria_verdict={"C1": True}, sensitive=LOOSENED, widening=[],
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl=DECL, pr_type="fix", head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=second)


def evidence(second):
    return ap.evidence_missing(ASKS, "", set(), set(), {}, [], {}, "fix", HEAD, second)


def test_c3_a_record_with_no_answer_counts_as_missing_not_blocking():
    missing = evidence(NO_ANSWER)
    assert missing and "has not judged it" in missing[0] and not any("blocks" in m for m in missing), missing
    ok, why = decide(NO_ANSWER)
    assert not ok and "has not judged it" in why and "blocks it" not in why, why


def test_c4_a_second_review_that_answered_and_blocks_still_blocks():
    record = ap.second_record({"blocking": True, "summary": "a hole", "proves": {"access": False, "no-way-back": False},
                               "tests": {"access": [], "no-way-back": []}}, HEAD)
    assert record is not None and record["blocking"] is True and record["summary"] == "a hole", record
    assert evidence(record) == ["the second review blocks it"]
    ok, why = decide(record)
    assert not ok and "the second review blocks it" in why and "has not judged it" not in why, why
