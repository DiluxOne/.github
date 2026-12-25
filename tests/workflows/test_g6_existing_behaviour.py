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


def test_c4_a_claim_of_the_mark_outside_the_sealed_spec_changes_nothing():
    import inspect
    claim = f"- C1 → {OLD} (existing behaviour)"
    # G6 is given no text but the issue's sealed Spec (BODY): the pull
    # request's description and files are not among its inputs.
    params = list(inspect.signature(ap.criteria_unmet).parameters)
    assert params == ["body", "head_files", "changed", "checks", "required", "decl", "pr_type", "head_sha", "fixed"], params
    # A file the pull request adds that claims it: its name and text are no mark.
    claimed = f"docs/{claim.replace(' ', '_')}.md"
    assert unmet(UNMARKED, {CHECK: "success"}, changed=CHANGED | {claimed},
                 head_files=HEAD_FILES | {claimed}) == {"C1": "no test at the head for C1"}
    # The claim written anywhere but the criterion's own tests line of the
    # sealed Spec (a description pasted under the approach, after the tests
    # section) is no mark either.
    pasted = UNMARKED.replace("Keep the empty rows.", f"Keep the empty rows.\n\n{claim}")
    assert unmet(pasted, {CHECK: "success"}) == {"C1": "no test at the head for C1"}
    pasted = UNMARKED + f"\n## 📝 What changes\n\n{claim}\n"
    assert unmet(pasted, {CHECK: "success"}) == {"C1": "no test at the head for C1"}


def test_the_spec_author_is_told_of_the_mark_and_the_rule_is_documented():
    assert "(existing behaviour)" in ap.TESTS_LINE and "never carries the mark" in ap.TESTS_LINE
    for doc in ("docs/pull-requests.md", "docs/workflows.md", "policy/issue-schema.yml"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        assert "(existing behaviour)" in text and "#1639" in text, doc


def test_c1_a_kept_test_is_not_proved_by_test_first_which_runs_only_changed_files():
    # An entry with no `check:` resolves to "Test first", which runs only the
    # files the pull request changes: it never ran the kept test, so its
    # success proves nothing of it.
    tf = ap.TEST_FIRST_CHECK
    bare = {"tests": [{"paths": ["tests/**"]}], "not-tests": []}
    for pr_type in ("fix", "feat"):
        got = dict(ap.criteria_unmet(MARKED, HEAD_FILES, CHANGED, {tf: "success"}, [tf], bare, pr_type, HEAD))
        assert set(got) == {"C1"} and "runs only the files the pull request changes" in got["C1"], got
    # Naming "Test first" as the entry's `check:` proves nothing either.
    named = {"tests": [{"paths": ["tests/**"], "check": tf}], "not-tests": []}
    got = dict(ap.criteria_unmet(MARKED, HEAD_FILES, CHANGED, {tf: "success"}, [tf], named, "fix", HEAD))
    assert set(got) == {"C1"} and "runs only the files the pull request changes" in got["C1"], got
    # A test the pull request changes is still proved by "Test first", as before.
    changed = CHANGED | {OLD}
    assert dict(ap.criteria_unmet(UNMARKED, HEAD_FILES, changed, {tf: "success"}, [tf], bare, "fix", HEAD)) == {}


def test_the_spec_author_and_the_docs_say_test_first_does_not_prove_a_kept_test():
    assert "never \"Test first\"" in ap.TESTS_LINE
    for doc in ("docs/pull-requests.md", "docs/workflows.md", "policy/issue-schema.yml"):
        text = " ".join((ROOT / doc).read_text(encoding="utf-8").split())
        assert ("Test first, which runs only the changed files" in text
                or "Test first\", which runs only the files the pull request changes" in text), doc
