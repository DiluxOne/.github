"""#1391 C3: a product's pull request that removes or loosens a permission
check, without its test that an unauthorised user is refused, does not
merge and is not left to a person: G7's refusal names the missing test,
and refusal-fix starts the autopilot's fix round with it (`evidence`)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1391_c3", "autonomy.py")
ap = load("autopilot_1391_c3", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
THERE = autonomy.merge(ORG, {}, "DiluxOne/diluxone-users-wordpress")
HEAD = "b" * 40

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
"""
CRIT = "tests/unit/ScreenTest.php"
CHECK = "Unit tests"
DECL = {"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}
LOOSENED = ["access: a permission check removed or loosened (current_user_can, permission_callback) "
            "(includes/screen.php: if ( ! current_user_can( 'manage_options' ) ) {)"]
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}
SECOND = {"sha": HEAD, "blocking": False, "proves": {"access": True}}


def decide(second=SECOND):
    files = sorted(["includes/screen.php", CRIT])
    return ap.decide(THERE, SPEC, "high", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                     issue_type="Bug", criteria_verdict={"C1": True}, sensitive=LOOSENED, widening=[],
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl=DECL, pr_type="fix", head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=second)


ASKS_A_PERSON = ("a person merges", "merge it", "review it", "maintainer")


def test_c3_the_refusal_names_the_missing_test_and_asks_nobody():
    ok, why = decide()
    assert not ok, why
    assert why.startswith("evidence missing: ") and "Access (includes/screen.php" in why and "no test that an unauthorised user is refused" in why, why
    assert not any(p in why.lower() for p in ASKS_A_PERSON), why


def test_c3_a_test_the_second_review_names_is_the_evidence_once_a_required_check_ran_it():
    files = sorted(["includes/screen.php", CRIT, "tests/unit/ScreenRefusedTest.php"])
    second = {**SECOND, "tests": {"access": ["tests/unit/ScreenRefusedTest.php"]}}
    ok, why = ap.decide(THERE, SPEC, "high", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                        issue_type="Bug", criteria_verdict={"C1": True}, sensitive=LOOSENED, widening=[],
                        head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                        decl=DECL, pr_type="fix", head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=second)
    assert ok, why
    ok, why = decide(second={**SECOND, "tests": {"access": ["tests/unit/NotThere.php"]}})
    assert not ok and "is not a test the pull request adds or changes" in why, why


def test_c3_it_is_a_fix_round():
    _, why = decide()
    assert ap.fixable_refusal(why) == "evidence"
    for person in ("the issue is marked Critical: a person merges it", "Rules: .github/autonomy.yml: it changes a rule: a person merges it"):
        assert ap.fixable_refusal(person) == "", person


def test_c3_refusal_fix_starts_the_round(monkeypatch):
    _, why = decide()
    calls, boards = [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, num, kind, **kw: boards.append(kw))
    got = ap.refusal_fix_apply("DiluxOne/diluxone-users-wordpress", 7, HEAD, why, {"rounds": 1}, 3, [], cap=5)
    assert got == "asked"
    assert any("autopilot:continue" in c for c in calls), calls
    assert boards and boards[0]["refusal_fix_kind"] == "evidence" and "unauthorised user is refused" in boards[0]["refusal_fix_why"]


def test_c3_the_rounds_prompt_names_the_missing_evidence():
    _, why = decide()
    note = ap.refusal_note({"kind": "evidence", "why": why})
    assert "no test that an unauthorised user is refused" in note and "Access → " in note, note
    assert "A criterion is met only when" not in note and "Spec: tests" in note and "required check" in note, note
    # decide never reads the description for a reason's test: the note
    # must not send the round to name it there.
    assert "description's Tests" not in note and "description is not read" in note, note
    assert not any(p in note.lower() for p in ("a person merges", "ask a maintainer to merge")), note
