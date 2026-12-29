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


def test_c3_a_red_test_first_refuses_naming_the_test_and_goes_back_as_a_fix_round():
    for state, said in (("failure", "concluded failure"), (None, "did not run")):
        checks = {SCRIPTS: "success", **({TEST_FIRST: state} if state else {})}
        ok, why = decide(checks)
        assert ok is False
        assert why == f"C1: `{TEST}` did not pass in `{TEST_FIRST}` ({said} at {SHA}) (G6)", why
        assert ap.fixable_refusal(why) == "test-red"
        assert "test-red" in ap.G7_OWN_REFUSALS
        assert ap.g7_refused({"refusal_fix_head": "h", "refusal_fix_kind": "test-red", "refusal_fix_why": why}, "h") is True
        note = ap.refusal_note({"kind": "test-red", "why": why})
        assert TEST in note and "at the head" in note and "log" in note


def test_c3_a_pending_test_first_still_waits_and_asks_nobody():
    mm = load("merge-method")
    ok, why = decide({SCRIPTS: "success", TEST_FIRST: "pending"})
    assert ok is False
    assert mm.pending_names(why) == [TEST_FIRST], why
    assert ap.fixable_refusal(why) == ""


def test_c3_another_check_s_red_keeps_today_s_reason():
    decl = {**DECL, "tests": [{"paths": ["tests/unit/test_*.py"], "way": "python", "check": SCRIPTS}]}
    ok, why = decide({SCRIPTS: "failure", TEST_FIRST: "success"}, decl=decl)
    assert ok is False and why == f"C1: `{SCRIPTS}` concluded failure at {SHA} (G6)"
    assert ap.fixable_refusal(why) == ""


BASE_POLICY = """test-first:
  tests:
    - paths: ["tests/unit/test_*.py"]
      way: python
"""
# What the pull request writes: a `check:` its base does not have.
HEAD_POLICY = BASE_POLICY + '      check: "Scripts (self-tests)"\n'


def test_c4_the_check_a_chore_adds_is_not_read_and_test_first_is_its_proof(tmp_path):
    base_file, head_file = tmp_path / "base.yml", tmp_path / "head.yml"
    base_file.write_text(BASE_POLICY)
    head_file.write_text(HEAD_POLICY)
    # G7 reads the declaration from TEST_FIRST_POLICY, the base's file.
    got = ap.check_evidence({"TEST_FIRST_POLICY": str(base_file), "TITLE": "chore: name the check", "HEAD": SHA}, "Acme/none-such")
    assert got["pr_type"] == "chore"
    entry = ap.entry_of(got["decl"], TEST)
    assert entry is not None and "check" not in entry
    assert ap.check_names(got["decl"], TEST, "chore", REQUIRED) == [TEST_FIRST]
    ok, why = decide({TEST_FIRST: "success", SCRIPTS: "failure"}, decl=got["decl"])
    assert ok is True, why
    ok, why = decide({TEST_FIRST: "failure", SCRIPTS: "success"}, decl=got["decl"])
    assert ok is False and f"`{TEST}` did not pass in `{TEST_FIRST}`" in why
    # Read at the head, the added line would have made the other check the proof.
    head = ap.check_evidence({"TEST_FIRST_POLICY": str(head_file), "TITLE": "chore: x", "HEAD": SHA}, "Acme/none-such")
    assert ap.check_names(head["decl"], TEST, "chore", REQUIRED) == [SCRIPTS]


def test_c4_the_decision_reads_the_policy_at_the_base_commit():
    flow = (ROOT / ".github" / "workflows" / "auto-merge.yml").read_text(encoding="utf-8")
    assert 'contents/.github/review-policy.yml?ref=$BASE" -H "Accept: application/vnd.github.raw" > "$RUNNER_TEMP/test-first-policy.yml"' in flow
    assert 'TEST_FIRST_POLICY="$RUNNER_TEMP/test-first-policy.yml"' in flow
    assert "BASE: ${{ (inputs.base-sha || github.event.pull_request.base.sha) }}" in flow


def test_c5_an_entry_that_names_a_check_is_proved_by_that_check_alone_on_a_chore():
    checked = SPEC.replace(TEST, "tests/workflows/test_gate.py")
    files = {"scripts/x.py", "tests/workflows/test_gate.py"}
    assert ap.check_names(DECL, "tests/workflows/test_gate.py", "chore", REQUIRED) == [SCRIPTS]
    # "Test first" green proves nothing of it.
    ok, why = decide({TEST_FIRST: "success", SCRIPTS: "failure"}, body=checked, head=files)
    assert ok is False and why == f"C1: `{SCRIPTS}` concluded failure at {SHA} (G6)"
    assert ap.fixable_refusal(why) == ""
    ok, why = decide({TEST_FIRST: "success"}, body=checked, head=files)
    assert ok is False and why == f"C1: `{SCRIPTS}` did not run at {SHA} (G6)"
    # Its own check green proves it, whatever "Test first" says.
    ok, why = decide({TEST_FIRST: "failure", SCRIPTS: "success"}, body=checked, head=files)
    assert ok is True, why


def test_c5_a_kept_test_is_never_proved_by_test_first():
    assert ap.kept_problem(DECL, TEST, "chore", REQUIRED, {TEST_FIRST: "success"}, f" at {SHA}").startswith(f"`{TEST_FIRST}` runs only")
