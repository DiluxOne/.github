"""#1391 C2: a product's pull request that removes or loosens a permission
check merges with its evidence: a test that an unauthorised user is
refused (named in the Spec's tests, `- Access → <path>`, which a required
check ran green at the head) and a second review, by another model, that
does not block and finds that test proves it. No person's step."""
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


autonomy = load("autonomy_1391_c2", "autonomy.py")
ap = load("autopilot_1391_c2", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-users-wordpress"
THERE = autonomy.merge(ORG, {}, PRODUCT)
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
- Access → tests/unit/ScreenRefusedTest.php
"""
CRIT = "tests/unit/ScreenTest.php"
REFUSED = "tests/unit/ScreenRefusedTest.php"
CHECK = "Unit tests"
DECL = {"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}
LOOSENED = ["access: a permission check removed or loosened (current_user_can, permission_callback) "
            "(includes/screen.php: if ( ! current_user_can( 'manage_options' ) ) {)"]
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}
SECOND = {"sha": HEAD, "blocking": False, "proves": {"access": True}}


def decide(files=("includes/screen.php", CRIT, REFUSED), checks=None, second=SECOND, lane="human-issue", sensitive=LOOSENED,
           body=SPEC, policy=THERE, first=FIRST):
    files = sorted(files)
    return ap.decide(policy, body, "high", "medium", "false", "true", files, files, "", ap.BOT, lane,
                     issue_type="Bug", criteria_verdict={"C1": True}, sensitive=list(sensitive), widening=[],
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"} if checks is None else checks,
                     required_checks=[CHECK, ap.TEST_FIRST_CHECK], decl=DECL, pr_type="fix", head_sha=HEAD,
                     review_reasons=autonomy.review_reasons(first), second_review=second)


def test_c2_the_asks_of_access():
    reasons = autonomy.person_reasons(THERE, ["includes/screen.php"], [], [], LOOSENED)
    asks = autonomy.evidence_asked(reasons, FIRST)
    assert asks and all(a["second"] for a in asks), asks
    assert {a["test"] for a in asks} == {"Access"}, asks


def test_c2_access_with_its_test_and_a_second_review_merges():
    for lane in ("human-issue", "delegated"):
        ok, why = decide(lane=lane)
        assert ok, why
        assert "a person" not in why, why


def test_c2_the_reason_test_is_read_from_the_spec():
    assert ap.reason_tests(SPEC) == {"Access": [REFUSED]}


def test_c2_a_second_review_that_blocks_does_not_merge():
    ok, why = decide(second={**SECOND, "blocking": True})
    assert not ok and why.startswith("evidence missing: ") and "second review" in why, why
    assert "a person merges" not in why


def test_c2_a_second_review_that_does_not_find_the_test_proves_it_does_not_merge():
    ok, why = decide(second={**SECOND, "proves": {"access": False}})
    assert not ok and "evidence missing: " in why and "Access" in why, why


def test_c2_a_second_review_of_another_head_does_not_count():
    ok, why = decide(second={**SECOND, "sha": "c" * 40})
    assert not ok and "second review" in why, why


def test_c2_its_test_red_at_the_head_does_not_merge():
    ok, why = decide(checks={CHECK: "failure", ap.TEST_FIRST_CHECK: "success"})
    assert not ok, why
