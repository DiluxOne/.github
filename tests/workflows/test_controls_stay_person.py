"""#1391 C11, as #1544 changes it: what defines the controls. In
DiluxOne/.github, a `person-only` path asks the second review (#1421).
Inside a product, the engine's controls (.github/autonomy.yml,
.github/review-policy.yml, CODEOWNERS and the agents' settings, the
organisation's block of AGENTS.md, a workflow that widens a permission or
a secret) ask the second review too, for a person's accepted issue, never
a person's merge; they stay a person's outside the person's lanes, with a
`security` label, and for a pull request the bot did not open."""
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


autonomy = load("autonomy_1391_c11", "autonomy.py")
ap = load("autopilot_1391_c11", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
THERE = autonomy.merge(ORG, {}, "DiluxOne/diluxone-fm")
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "1" * 40
TEST = "tests/unit/PlayerTest.php"
CHECK = "Unit tests"
DECL = {"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}
SECOND = {"sha": HEAD, "blocking": False, "proves": {"access": True, "no-way-back": True}}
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
- Access → tests/unit/PlayerTest.php
"""


def decide(policy, files, widening=()):
    files = sorted(set(files) | {TEST})
    return ap.decide(policy, SPEC, "medium", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                     issue_type="Bug", criteria_verdict={"C1": True}, sensitive=[], widening=list(widening),
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl=DECL, pr_type="fix", head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=SECOND)


def test_c11_a_person_only_path_here_asks_the_second_review_not_a_person():
    # #1421: in DiluxOne/.github a `person-only` path no longer waits for a
    # person's merge: it asks the second review whether the issue asks for it.
    for path in ("policy/autonomy.yml", "rules/test-first.md", "review-profiles/general.md"):
        ok, why = decide(HERE, [path, "scripts/waiting.py"])
        assert not ok and f"Controls: {path}" in why and "a person merges it" not in why, (path, why)


def test_c11_a_products_controls_ask_the_second_review_not_a_person():
    for path in (".github/autonomy.yml", ".github/review-policy.yml", ".github/CODEOWNERS", ".claude/settings.json"):
        ok, why = decide(THERE, [path, "src/player.php"])
        assert not ok and f"Controls: {path}" in why and "a person" not in why, (path, why)


def test_c11_the_organisations_block_and_a_widening_workflow_ask_it_too():
    line = "AGENTS.md: a line of the organisation's block (between its dx:org markers) changed"
    ok, why = decide(THERE, ["AGENTS.md", "src/player.php"], [line])
    assert not ok and f"Widens: {line}" in why and "a person" not in why, why
    ok, why = decide(THERE, [".github/workflows/ci.yml", "src/player.php"], [".github/workflows/ci.yml: job a gets contents: write"])
    assert not ok and "Widens: .github/workflows/ci.yml: job a gets contents: write" in why and "a person" not in why, why
    ok, why = decide(THERE, [".github/workflows/ci.yml", "src/player.php"], ["unknown"])
    assert not ok and "Widens: unknown" in why and "a person" not in why, why


def test_c11_a_products_control_stays_a_persons_with_a_security_label():
    files = sorted({".github/review-policy.yml", "src/player.php", TEST})
    ok, why = ap.decide(THERE, SPEC, "medium", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                        issue_type="Bug", criteria_verdict={"C1": True}, sensitive=[], widening=[], issue_labels=["security"],
                        head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                        decl=DECL, pr_type="fix", head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=SECOND)
    assert not ok and why.endswith("a person merges it") and "Rules: .github/review-policy.yml" in why, why


def test_c11_a_products_control_stays_a_persons_outside_the_persons_lanes():
    may, why = autonomy.constitution_merge(THERE, "platform", [".github/review-policy.yml"], [], second=True)
    assert not may and why.endswith("a person merges it"), why
    ok, why = ap.decide(THERE, SPEC, "medium", "medium", "false", "true", [".github/review-policy.yml", TEST],
                        [".github/review-policy.yml", TEST], "", "someone", "human-issue")
    assert not ok and "opened by" in why, why


def test_c11_the_controls_are_named():
    held = autonomy.controls(THERE, [".github/review-policy.yml", "src/player.php"], [])
    assert held == [("Rules", ".github/review-policy.yml", "it changes the engine's controls")]
    assert autonomy.controls(THERE, ["src/player.php"], []) == []


def test_c11_with_no_control_the_same_evidence_merges():
    ok, why = decide(THERE, ["src/player.php"])
    assert ok, why
