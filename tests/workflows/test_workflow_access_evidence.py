"""#2093: a first review's `yes` for Access on a workflow file is judged by
the second review's answer for that file's widenings, since no test that an
unauthorised user is refused can show a workflow's secret or permission.
What must not change: anything short of that answer, any other file and any
other reason still lacks its evidence."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_2093", "autonomy.py")
ap = load("autopilot_2093", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
THERE = autonomy.merge(ORG, {}, "DiluxOne/diluxone-fm")
HEAD = "d" * 40
WORKFLOW = ".github/workflows/plugin-checks.yml"
OTHER = ".github/workflows/release.yml"
SECRET = f"{WORKFLOW}: job checks reads or passes secrets.X"
WRITE = f"{WORKFLOW}: job checks gets contents: write it did not have"
NO_TEST = "no test that an unauthorised user is refused"


def asks(file=WORKFLOW, answer="yes", reason="access", git=()):
    reasons = {k: {"answer": "no"} for k in ("security", "access", "rules", "no-way-back")}
    reasons[reason] = {"answer": answer, "file": file, "line": 12, "why": "a secret is passed by name to a job"}
    return autonomy.asks_of(list(git), autonomy.review_reasons({"reasons": reasons}))


def second(asked=None, **over):
    asked = {f"Widens: {SECRET}": "yes"} if asked is None else asked
    return {"sha": HEAD, "blocking": False, "proves": {}, "tests": {}, "widens": [], "asked": asked, "summary": "read it", **over}


def missing(record, of=None):
    return ap.evidence_missing(asks() if of is None else of, "", set(), set(), {}, [], None, "fix", HEAD, record)


def lacks_test(out):
    return any(NO_TEST in m for m in out)


def test_the_second_reviews_yes_for_that_file_takes_the_tests_place():
    assert missing(second()) == []
    assert missing(second({f"Widens: {SECRET}": "yes", f"Widens: {WRITE}": "yes"})) == []
    # The same widening written with other quotes, spaces or case is one.
    assert missing(second({f"widens:  {WORKFLOW}: job `checks` gets X": "yes"}, widens=[f"{WORKFLOW}: job 'checks' gets X"])) == []


def test_another_files_answer_changes_nothing_for_this_one():
    assert missing(second({f"Widens: {SECRET}": "yes", f"Widens: {OTHER}: job a gets Y": "no"})) == []
    assert lacks_test(missing(second({f"Widens: {OTHER}: job a gets Y": "yes"})))


@pytest.mark.parametrize("record, also", [
    (None, "has not judged it"),
    (second(sha="e" * 40), "has not judged it"),
    (second(blocking=True), ap.SECOND_BLOCKS),
    (second(blocking=None), "gave no verdict"),
], ids=["none", "another head", "blocks", "no verdict"])
def test_a_second_review_missing_or_blocking_still_lacks_the_test(record, also):
    out = missing(record)
    assert lacks_test(out) and any(also in m for m in out), out


@pytest.mark.parametrize("record", [
    second({f"Widens: {SECRET}": "no"}),
    second({f"Widens: {SECRET}": "unsure"}),
    second({f"Widens: {SECRET}": "yes", f"Widens: {WRITE}": "no"}),
    second({f"Widens: {SECRET}": "yes", f"Widens: {WRITE}": "unsure"}),
    second({f"Widens: {SECRET}": "yes", f"widens: {SECRET}": "no"}),
    second(widens=[WRITE]),
], ids=["no", "unsure", "one no", "one unsure", "two answers that disagree", "its own reading unanswered"])
def test_a_widening_not_answered_yes_still_lacks_the_test(record):
    assert lacks_test(missing(record))


@pytest.mark.parametrize("record", [
    second({}),
    second({f"Widens: {autonomy.ENGINE_UNKNOWN}": "yes"}),
    second({f"Controls: {WORKFLOW}": "yes"}),
    second({f"Access: {WORKFLOW}:12: the review says so": "yes"}),
], ids=["nothing asked", "a widening with no name", "a control", "the access itself"])
def test_a_workflow_with_no_widening_named_still_lacks_the_test(record):
    assert lacks_test(missing(record))


@pytest.mark.parametrize("record", [
    second(["Widens"]),
    second({f"Widens: {SECRET}": ["yes"]}),
    second({f"Widens: {SECRET}": True}),
    second(sha=None),
], ids=["asked is a list", "an answer is a list", "an answer is true", "no head"])
def test_a_malformed_record_is_no_answer_and_stops_nothing(record):
    assert lacks_test(missing(record))


def test_a_malformed_reading_of_its_own_stops_nothing():
    assert missing(second(widens="all of it")) == []
    assert missing(second(widens=[None, 3])) == []


@pytest.mark.parametrize("file", ["includes/screen.php", "workflow-templates/ci.yml", ".github/workflows/run.sh", ".github/workflows/deep/ci.yml", ""])
def test_a_file_that_is_no_workflow_still_lacks_the_test(file):
    assert lacks_test(missing(second({f"Widens: {file}: job a gets X": "yes"}), asks(file)))


def test_the_products_own_file_beside_the_workflow_still_lacks_the_test():
    git = [("Access", "includes/screen.php", "a permission check removed")]
    for of in (asks(git=git), list(reversed(asks(git=git)))):
        out = missing(second(), of)
        assert len(out) == 1 and NO_TEST in out[0] and "includes/screen.php" in out[0], out


def test_an_access_git_reads_still_lacks_the_test():
    assert lacks_test(missing(second(), asks(answer="no", git=[("Access", WORKFLOW, "a credential")])))


def test_a_security_yes_on_the_workflow_still_lacks_the_test():
    assert lacks_test(missing(second(), asks(reason="security")))


def test_the_same_access_unsure_asks_the_second_review_alone():
    assert missing(second({}), asks(answer="unsure")) == []


SPEC = """### Problem

The checks cannot read the licence key.

### Scope

- The secret X in `.github/workflows/plugin-checks.yml`.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given the checks, when they run, then they read the key.

### Criticality

Normal

### Spec: approach

Pass the secret by name.

### Spec: files

- .github/workflows/plugin-checks.yml

### Spec: tests

- C1 → tests/unit/key.test.js
"""
TEST = "tests/unit/key.test.js"
CHECK = "Unit tests"


def decide(record, widening=(SECRET,)):
    files = sorted([WORKFLOW, TEST])
    first = {"reasons": {"security": {"answer": "no"}, "rules": {"answer": "no"}, "no-way-back": {"answer": "no"},
                         "access": {"answer": "yes", "file": WORKFLOW, "line": 12, "why": "a secret is passed"}}}
    return ap.decide(THERE, SPEC, "medium", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                     issue_type="Bug", criteria_verdict={"C1": True}, sensitive=[], widening=list(widening),
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl={"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}, pr_type="fix", head_sha=HEAD,
                     review_reasons=autonomy.review_reasons(first), second_review=record)


def test_the_merge_decision_takes_it_and_refuses_a_widening_left_out():
    ok, why = decide(second())
    assert ok, why
    # A widening git reads that the record does not answer is refused by name.
    ok, why = decide(second(), widening=(SECRET, WRITE))
    assert not ok and why.startswith(ap.WIDENING_NOT_ASKED) and WRITE in why, why
    # One it says the issue does not ask for never merges.
    ok, why = decide(second({f"Widens: {SECRET}": "no"}))
    assert not ok, why
    # A workflow in which git reads no widening keeps the test.
    ok, why = decide(second({}), widening=())
    assert not ok and NO_TEST in why, why
