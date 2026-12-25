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
