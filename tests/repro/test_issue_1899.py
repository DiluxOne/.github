"""#1899: a plugin's green pull request, proven by "Test first", waited for a
person when its repository did not require the one check the wordpress-plugin
pack names for a network E2E, a single-site E2E or an integration test."""
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location("autopilot_1899", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

HEAD = "9" * 40
TEST_FIRST = "test-first / Test first"
REQUIRED = ["tests / E2E (Playwright)", "tests / Integration tests (wp-env)", TEST_FIRST]
TESTS = [
    "tests/e2e/network/membership-rules.spec.ts",
    "tests/e2e/single/membership-rules.spec.ts",
    "tests/Integration/SpamChecksTest.php",
]


def decl():
    tf = yaml.safe_load((ROOT / "kinds" / "wordpress-plugin" / "pack.yml").read_text(encoding="utf-8"))["test-first"]
    return {"tests": tf["tests"], "not-tests": tf["not-tests"]}


def test_test_first_passing_at_the_head_proves_a_test_whose_own_check_is_not_required():
    checks = {name: "success" for name in REQUIRED}
    problems = {t: ap.check_problem(decl(), t, "fix", REQUIRED, checks, f" at {HEAD}") for t in TESTS}
    assert problems == {t: "" for t in TESTS}


def test_test_first_failing_at_the_head_is_named_when_no_own_check_is_required():
    required = [TEST_FIRST]
    checks = {TEST_FIRST: "failure"}
    for t in TESTS:
        why = ap.check_problem(decl(), t, "fix", required, checks, f" at {HEAD}")
        assert "Test first" in why, (t, why)
