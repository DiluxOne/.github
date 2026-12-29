"""#1847: gate G7 takes "Test first" as the proof of a test whose
`test-first:` entry (read at the base) names no `check:`, for the
autopilot's pull request of any type, not only `fix` and `feat`
(scripts/autopilot.py check_of, check_names, check_problem)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = "Scripts (self-tests)"
TEST_FIRST = "test-first / Test first"
REQUIRED = [SCRIPTS, TEST_FIRST]
SHA = "abc1234"


def load(name):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot")

SPEC = """### Problem

A chore's test waits for a person.

### Scope

- The gate.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a chore, when it is ready, then it merges.

### Criticality

Normal

### Spec: approach

The proof.

### Spec: files

- scripts/x.py

### Spec: tests

- C1 → tests/unit/test_gate.py
"""
TEST = "tests/unit/test_gate.py"
HEAD = {"scripts/x.py", TEST}
# The declaration as G7 reads it, at the base: `tests/unit/` names no check.
DECL = {"setup": [], "not-tests": ["tests/**/fixtures/**"],
        "tests": [{"paths": ["tests/workflows/test_*.py"], "way": "python", "check": SCRIPTS},
                  {"paths": ["tests/unit/test_*.py"], "way": "python"}]}
POLICY = {"autopilot": True, "lanes": {ap.LANE: {"enabled": True, "merge": {"max-risk": "high", "max-complexity": "high"}}}}


def decide(checks, pr_type="chore", decl=DECL, body=SPEC, head=HEAD):
    return ap.decide(POLICY, body, "low", "low", "false", "true", sorted(head), sorted(head), "",
                     head_checks=checks, required_checks=REQUIRED, decl=decl, pr_type=pr_type, head_sha=SHA)


def test_c2_a_chore_s_check_less_test_is_proved_by_test_first_green_and_merges():
    assert ap.check_of(DECL, TEST, "chore") == TEST_FIRST
    assert ap.check_names(DECL, TEST, "chore", REQUIRED) == [TEST_FIRST]
    assert ap.check_problem(DECL, TEST, "chore", REQUIRED, {TEST_FIRST: "success"}, f" at {SHA}") == ""
    assert ap.criteria_unmet(SPEC, HEAD, HEAD, {TEST_FIRST: "success"}, REQUIRED, DECL, "chore", SHA) == []
    ok, why = decide({TEST_FIRST: "success", SCRIPTS: "success"})
    assert ok is True, why
    assert "names no `check:`" not in why


def test_c2_any_type_of_the_autopilot_s_pull_request_is_proved_the_same_way():
    for kind in ("ci", "refactor", "docs", "test", "perf", "build", "style"):
        assert decide({TEST_FIRST: "success", SCRIPTS: "success"}, pr_type=kind)[0] is True, kind
