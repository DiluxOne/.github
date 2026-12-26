"""#1421 C1: in DiluxOne/.github, the autopilot's pull request of an issue
a person accepted, green, approved and touching a `person-only` path,
merges with no person's step once the second review (another model, blind
to the first) does not block and finds the accepted issue asks for each
control it changes. `accepted` is the person's only step."""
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


autonomy = load("autonomy_1421_c1", "autonomy.py")
ap = load("autopilot_1421_c1", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "e" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = """### Problem

The board says nothing about a stale pull request.

### Scope

- The board, and the policy key that sets its days.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a stale pull request, when the board is written, then it says so.

### Criticality

Normal

### Spec: approach

A key in policy/autonomy.yml.

### Spec: files

- policy/autonomy.yml
- scripts/waiting.py

### Spec: tests

- C1 → tests/workflows/test_waiting_board.py
"""
FILES = sorted(["policy/autonomy.yml", "scripts/waiting.py", TEST])


def second(asks, answer="yes", blocking=False, sha=HEAD):
    return {"sha": sha, "blocking": blocking, "proves": {}, "widens": [], "asked": {a: answer for a in asks}, "summary": ""}


def decide(files=FILES, widening=(), second_review=None, lane="human-issue"):
    return ap.decide(HERE, SPEC, "high", "medium", "false", "true", list(files), list(files), "", ap.BOT, lane,
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=list(widening),
                     head_sha=HEAD, review_reasons=[], second_review=second_review)


def engine_asks(*args):
    fn = getattr(autonomy, "engine_asks", None)
    assert fn is not None, "autonomy.engine_asks is missing"
    return fn(*args)


def test_c1_a_control_asks_the_second_review():
    assert engine_asks(HERE, FILES, []) == ["Controls: policy/autonomy.yml"]


def test_c1_a_control_merges_with_a_second_review_that_does_not_block():
    asks = engine_asks(HERE, FILES, [])
    for lane in ("human-issue", "delegated"):
        ok, why = decide(second_review=second(asks), lane=lane)
        assert ok, why
        assert "a person" not in why, why
        assert "second review" in why, why


def test_c1_no_text_of_the_decision_asks_a_person_to_merge():
    asks = engine_asks(HERE, FILES, [])
    for rec in (None, second(asks, blocking=True), second(asks, answer="no")):
        ok, why = decide(second_review=rec)
        assert not ok
        assert "a person merges it" not in why, why


def test_c1_the_caps_still_hold():
    asks = engine_asks(HERE, FILES, [])
    ok, why = ap.decide(HERE, SPEC, "high", "medium", "true", "true", FILES, FILES, "", ap.BOT, "human-issue",
                        issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[], head_sha=HEAD,
                        review_reasons=[], second_review=second(asks))
    assert not ok and why == "the review is blocking", why
    ok, why = ap.decide(HERE, SPEC, "high", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                        issue_type="Task", criteria_verdict={"C1": False}, sensitive=[], widening=[], head_sha=HEAD,
                        review_reasons=[], second_review=second(asks))
    assert not ok and "(G6)" in why, why


def test_c1_the_golden_rule_still_holds_without_the_second_review_flag():
    # constitution_merge refuses a person-only path for every caller that
    # does not bring the second review (the old callers, the self-test).
    may, why = autonomy.constitution_merge(HERE, "human-issue", ["policy/autonomy.yml"], [])
    assert not may and "a person merges it" in why
    may, caps = autonomy.constitution_merge(HERE, "human-issue", ["policy/autonomy.yml"], [], second=True)
    assert may and caps == HERE["lanes"]["human-issue"]["constitution-merge"], caps
    # Never for a lane a person did not accept, nor in a product.
    may, _ = autonomy.constitution_merge(HERE, "platform", ["policy/autonomy.yml"], [], second=True)
    assert not may
