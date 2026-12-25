"""#1639: a criterion of behaviour that already exists, whose test the
change has no reason to touch, was held by G6 ("no test at the head") until
someone edited the test for nothing. The sealed Spec may now mark it on its
own tests line, `- C1 → <test> (existing behaviour)`: such a test, present
at the head and not changed by the pull request, is met only when a required
check that runs it concluded success at the head. The mark is read from the
issue's sealed Spec alone (criteria_unmet's BODY)."""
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


ap = load("autopilot_1639", "autopilot.py")
HEAD = "6" * 40
CHECK = "checks / Unit tests"
OLD = "tests/unit/test_export.py"
NEW = "tests/unit/test_import.py"
DECL = {"tests": [{"paths": ["tests/**"], "check": CHECK}], "not-tests": []}


def spec(c1_line, c2_line=f"- C2 → {NEW}"):
    return f"""### Problem

The import drops empty rows.

### Scope

- The import.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given the export, when it runs, then it still writes every row.
- C2: Given the import, when a row is empty, then it is kept.

### Criticality

Normal

### Spec: approach

Keep the empty rows.

### Spec: files

- scripts/import.py
- {NEW}

### Spec: tests

{c1_line}
{c2_line}
"""


MARKED = spec(f"- C1 → {OLD} (existing behaviour)")
UNMARKED = spec(f"- C1 → {OLD}")
HEAD_FILES = {OLD, NEW, "scripts/import.py"}
CHANGED = {NEW, "scripts/import.py"}


def unmet(body, checks, required=(CHECK,), changed=CHANGED, head_files=HEAD_FILES):
    return dict(ap.criteria_unmet(body, set(head_files), set(changed), checks, list(required), DECL, "fix", HEAD))


def test_c1_a_marked_unchanged_test_run_green_by_its_required_check_is_met():
    assert unmet(MARKED, {CHECK: "success"}) == {}
    # The American spelling is read the same.
    assert unmet(spec(f"- C1 → {OLD} (existing behavior)"), {CHECK: "success"}) == {}


def test_c2_a_marked_test_whose_check_is_not_required_pending_skipped_or_red_is_not_met():
    cases = [
        ({CHECK: "success"}, (), "is not a required check"),
        ({CHECK: "pending"}, (CHECK,), "is pending"),
        ({CHECK: "skipped"}, (CHECK,), "concluded skipped"),
        ({CHECK: "failure"}, (CHECK,), "concluded failure"),
        ({}, (CHECK,), "did not run"),
    ]
    for checks, required, why in cases:
        got = unmet(MARKED, checks, required)
        assert "C1" in got and why in got["C1"], (checks, required, got)
    # No checks known (the old callers): nothing proves the kept test.
    assert [i for i, _ in ap.criteria_unmet(MARKED, HEAD_FILES, CHANGED)] == ["C1"]
    # A marked test that is not at the head is no test.
    assert unmet(MARKED, {CHECK: "success"}, head_files=HEAD_FILES - {OLD}) == {"C1": "no test at the head for C1"}
    # The check is read per test: a green check for another test proves nothing.
    other = {"tests": [{"paths": ["tests/unit/test_export.py"], "check": "checks / Export"}, *DECL["tests"]], "not-tests": []}
    got = dict(ap.criteria_unmet(MARKED, HEAD_FILES, CHANGED, {CHECK: "success"}, [CHECK, "checks / Export"], other, "fix", HEAD))
    assert set(got) == {"C1"} and "`checks / Export` did not run" in got["C1"], got


def test_c3_an_unmarked_criterion_whose_test_is_not_added_or_changed_has_no_test():
    assert unmet(UNMARKED, {CHECK: "success"}) == {"C1": "no test at the head for C1"}
    # The mark is one criterion's: C2's line, unmarked, is read as before.
    both = spec(f"- C1 → {OLD} (existing behaviour)", f"- C2 → {OLD}")
    assert unmet(both, {CHECK: "success"}) == {"C2": "no test at the head for C2"}
    # The mark has to follow the test on the criterion's own line.
    assert unmet(spec(f"- C1 (existing behaviour) → {OLD}"), {CHECK: "success"}) == {"C1": "no test at the head for C1"}
