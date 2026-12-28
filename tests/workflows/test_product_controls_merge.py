"""#1544 C1: in a product, the autopilot's pull request of an issue a
person accepted that changes one of the engine's controls inside it (here
a reproduction way added to `.github/review-policy.yml`), green and with a
review that does not block, merges with no person's step once the second
review (another model, blind to the first) does not block and finds the
accepted issue asks for each control it changes. `accepted` is the
person's only step, as #1421 decided for DiluxOne/.github."""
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


autonomy = load("autonomy_1544_c1", "autonomy.py")
ap = load("autopilot_1544_c1", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
THERE = autonomy.merge(ORG, {}, "DiluxOne/diluxone-fm")
HEAD = "c" * 40
TEST = "tests/e2e/player.spec.ts"
CHECK = "E2E tests"
DECL = {"tests": [{"paths": ["tests/e2e/**"], "check": CHECK}]}
CONTROL = ".github/review-policy.yml"
FILES = sorted([CONTROL, TEST])
SPEC = """### Problem

The review cannot run the Playwright specs of this repository.

### Scope

- A reproduction way for Playwright in `.github/review-policy.yml`.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a Playwright spec, when the review reproduces a bug, then it runs it.

### Criticality

Normal

### Spec: approach

A `reproduction` way in .github/review-policy.yml.

### Spec: files

- .github/review-policy.yml

### Spec: tests

- C1 → tests/e2e/player.spec.ts
"""


def second(asks, answer="yes", blocking=False, sha=HEAD):
    return {"sha": sha, "blocking": blocking, "proves": {"access": False, "no-way-back": False}, "tests": {},
            "widens": [], "asked": {a: answer for a in asks}, "summary": "read it"}


def decide(second_review=None, lane="human-issue", files=FILES, widening=(), labels=(), author=None):
    return ap.decide(THERE, SPEC, "medium", "medium", "false", "true", list(files), list(files), "", author or ap.BOT, lane,
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=list(widening),
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl=DECL, pr_type="feat", head_sha=HEAD, review_reasons=[], second_review=second_review,
                     issue_labels=list(labels))


def test_c1_a_products_control_is_an_ask_of_the_second_review():
    assert autonomy.engine_asks(THERE, FILES, []) == [f"Controls: {CONTROL}"]
    assert autonomy.engine_asks(THERE, ["src/player.php"], []) == []
    # In a product the controls are its own (CONTROLS_ELSEWHERE), never the
    # organisation's `person-only` list: a workflow that widens nothing and
    # AGENTS.md outside its dx:org block ask nothing.
    assert autonomy.engine_asks(THERE, [".github/workflows/ci.yml", "AGENTS.md", "src/player.php"], []) == []
    assert autonomy.engine_asks(THERE, [".github/autonomy.yml"], []) == ["Controls: .github/autonomy.yml"]


def test_c1_it_merges_with_a_second_review_that_does_not_block():
    asks = autonomy.engine_asks(THERE, FILES, [])
    for lane in ("human-issue", "delegated"):
        ok, why = decide(second(asks), lane=lane)
        assert ok, why
        assert "a person" not in why and "second review" in why, why


def test_c1_the_golden_rule_lets_it_through_only_with_the_second_review():
    may, why = autonomy.constitution_merge(THERE, "human-issue", [CONTROL], [])
    assert not may and "a person merges it" in why
    may, caps = autonomy.constitution_merge(THERE, "human-issue", [CONTROL], [], second=True)
    assert may and caps == THERE["lanes"]["human-issue"]["constitution-merge"], caps
    may, _ = autonomy.constitution_merge(THERE, "platform", [CONTROL], [], second=True)
    assert not may


def test_c1_what_stays_a_persons_still_does():
    asks = autonomy.engine_asks(THERE, FILES, [])
    # A person's or a fork's pull request.
    ok, why = decide(second(asks), author="someone")
    assert not ok and "opened by" in why, why
    # An issue labelled security.
    ok, why = decide(second(asks), labels=["security"])
    assert not ok and why.endswith("a person merges it"), why
    # A lane a person did not accept.
    ok, why = decide(second(asks), lane="platform")
    assert not ok, why
