"""#2092 C5: a second review answers for a workflow's access, in the place of
the test that an unauthorised user is refused, only when `no-widening.py`
read from git a widening of that workflow. One the second review alone names,
or one git could not tell, keeps the test: no model's reading stands for it."""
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


autonomy = load("autonomy_2092_git", "autonomy.py")
ap = load("autopilot_2092_git", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
THERE = autonomy.merge(ORG, {}, "DiluxOne/diluxone-fm")
HEAD = "d" * 40
WORKFLOW = ".github/workflows/plugin-checks.yml"
OTHER = ".github/workflows/release.yml"
SECRET = f"{WORKFLOW}: job checks reads or passes secrets.X"
OWN = f"{WORKFLOW}: job checks sends the key to another job"
ELSEWHERE = f"{OTHER}: job publish gets contents: write it did not have"
UNKNOWN = autonomy.ENGINE_UNKNOWN
NO_TEST = "no test that an unauthorised user is refused"
TEST = "tests/unit/key.test.js"
CHECK = "Unit tests"
SPEC = f"""### Problem

The checks cannot read the licence key.

### Scope

- The secret X in `{WORKFLOW}`.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given the checks, when they run, then they read the key.

### Criticality

Normal

### Spec: approach

Pass the secret by name.

### Spec: files

- {WORKFLOW}

### Spec: tests

- C1 → {TEST}
"""


def second(*asked, widens=()):
    """A second review at the head that does not block and answers `yes` to
    each widening of ASKED; WIDENS is its own reading."""
    return {"sha": HEAD, "blocking": False, "proves": {}, "tests": {}, "widens": list(widens),
            "asked": {f"Widens: {w}": "yes" for w in asked}, "summary": "read it"}


def decide(record, widening, files=(WORKFLOW,)):
    """Gate G7 on a product's pull request whose first review answers `yes`
    for Access on WORKFLOW, where git reads WIDENING."""
    files = sorted([*files, TEST])
    first = {"reasons": {"security": {"answer": "no"}, "rules": {"answer": "no"}, "no-way-back": {"answer": "no"},
                         "access": {"answer": "yes", "file": WORKFLOW, "line": 12, "why": "a secret is passed"}}}
    return ap.decide(THERE, SPEC, "medium", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                     issue_type="Bug", criteria_verdict={"C1": True}, sensitive=[], widening=widening,
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl={"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}, pr_type="fix", head_sha=HEAD,
                     review_reasons=autonomy.review_reasons(first), second_review=record)


@pytest.mark.parametrize("widening, record", [
    ([], second(OWN, widens=[OWN])),
    ([], second(OWN)),
    (["unknown"], second(UNKNOWN, OWN, widens=[OWN])),
    (["could not tell: git diff failed"], second(UNKNOWN, OWN, widens=[OWN])),
    (None, second(UNKNOWN, OWN, widens=[OWN])),
], ids=["its own reading", "an answer nobody asked", "unknown", "could not tell", "not read"])
def test_a_widening_git_does_not_name_keeps_the_test(widening, record):
    ok, why = decide(record, widening)
    assert not ok and NO_TEST in why, why


def test_a_widening_git_reads_in_another_workflow_keeps_the_test():
    ok, why = decide(second(ELSEWHERE, OWN, widens=[OWN]), [ELSEWHERE], files=(WORKFLOW, OTHER))
    assert not ok and NO_TEST in why and WORKFLOW in why, why
    # Nor one of a workflow whose name only starts the same.
    longer = f"{WORKFLOW}.yml: job checks reads or passes secrets.X"
    ok, why = decide(second(longer, OWN), [longer])
    assert not ok and NO_TEST in why, why


def test_a_widening_git_reads_in_that_workflow_is_answered_by_the_second_review():
    for widening, record in (([SECRET], second(SECRET)),
                             ([SECRET], second(SECRET, OWN, widens=[OWN])),
                             ([ELSEWHERE, SECRET], second(ELSEWHERE, SECRET))):
        ok, why = decide(record, widening)
        assert ok, why
    # Its own reading, unanswered, still keeps the test beside git's.
    ok, why = decide(second(SECRET, widens=[OWN]), [SECRET])
    assert not ok and NO_TEST in why, why
