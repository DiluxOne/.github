"""#1391 C5: evidence takes the person's place only when each criterion's
test fails at the base and passes at the head. "Test first" (test-first.yml)
fails a `fix` or `feat` pull request whose criterion's test also passes at
the base; G7 asks that check concluded success at the head for a product's
pull request, besides each test's own required check, so such a pull
request does not merge (and goes back to the autopilot, never a person)."""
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


autonomy = load("autonomy_1391_c5", "autonomy.py")
ap = load("autopilot_1391_c5", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
THERE = autonomy.merge(ORG, {}, "DiluxOne/diluxone-fm")
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "e" * 40

SPEC = """### Problem

The player skips.

### Scope

- The player.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a track, when it ends, then the next one plays.

### Criticality

Normal

### Spec: approach

A queue.

### Spec: files

- src/player.php

### Spec: tests

- C1 → tests/unit/PlayerTest.php
"""
TEST = "tests/unit/PlayerTest.php"
CHECK = "Unit tests"
DECL = {"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def decide(test_first="success", pr_type="fix", policy=THERE, files=("src/player.php", TEST)):
    files = sorted(files)
    checks = {CHECK: "success"}
    if test_first is not None:
        checks[ap.TEST_FIRST_CHECK] = test_first
    return ap.decide(policy, SPEC, "medium", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                     issue_type="Bug", criteria_verdict={"C1": True}, sensitive=[], widening=[], head_checks=checks,
                     required_checks=[CHECK], decl=DECL, pr_type=pr_type, head_sha=HEAD,
                     review_reasons=autonomy.review_reasons(FIRST), second_review=None)


def test_c5_a_test_that_also_passes_at_the_base_does_not_merge():
    ok, why = decide(test_first="failure")
    assert not ok, why
    assert "Test first" in why and "concluded failure" in why, why
    assert ap.fixable_refusal(why) == "evidence", why


def test_c5_test_first_not_run_or_pending_does_not_merge():
    for state in (None, "pending", "skipped", "cancelled"):
        ok, why = decide(test_first=state)
        assert not ok and "Test first" in why, (state, why)


def test_c5_test_first_green_merges():
    for pr_type in ("fix", "feat"):
        ok, why = decide(pr_type=pr_type)
        assert ok, why


def test_c5_a_type_that_test_first_does_not_test_is_not_asked():
    ok, why = decide(test_first=None, pr_type="refactor")
    assert ok, why
