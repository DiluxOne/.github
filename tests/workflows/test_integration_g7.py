"""#1517 C1: a wordpress-plugin pull request whose sealed Spec names a test
under tests/Integration/ meets G7 when its integration checks pass at the
head: the pack's `test-first:` entry for those tests names the check that
runs them ("tests / Integration (single site)"), so no person is asked
which checks main requires."""
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1517_g7", "autopilot.py")
HEAD = "7" * 40
TEST = "tests/Integration/Repro/Issue1517Test.php"
SINGLE = "tests / Integration (single site)"
NETWORK = "tests / Integration (network)"


def spec(test):
    return f"""### Problem

The sync loses a user on a network.

### Scope

- The sync's integration test.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a network, when a user is synced, then every site has them.

### Criticality

Normal

### Spec: approach

An integration test.

### Spec: files

- {test}

### Spec: tests

- C1 → {test}
"""


def decl():
    tf = yaml.safe_load((ROOT / "kinds" / "wordpress-plugin" / "pack.yml").read_text(encoding="utf-8"))["test-first"]
    return {"tests": tf["tests"], "not-tests": tf["not-tests"]}


def unmet(checks, required, pr_type="fix", test=TEST):
    return ap.criteria_unmet(spec(test), {test}, {test}, checks, required, decl(), pr_type, HEAD)


def test_an_integration_test_has_the_single_site_check():
    assert ap.check_of(decl(), TEST, "fix") == SINGLE
    assert ap.check_of(decl(), "tests/Integration/Sync/NetworkTest.php", "test") == SINGLE


def test_green_integration_checks_meet_g7_for_a_fix_a_feat_and_a_test():
    required = ["checks / Unit tests", SINGLE, NETWORK, "Claude review"]
    green = {SINGLE: "success", NETWORK: "success"}
    for pr_type in ("fix", "feat", "test"):
        assert unmet(green, required, pr_type) == [], pr_type


def test_a_red_or_missing_integration_check_is_named_not_asked():
    required = [SINGLE, NETWORK]
    assert unmet({SINGLE: "failure"}, required) == [("C1", f"C1: `{SINGLE}` concluded failure at {HEAD}")]
    assert unmet({}, required) == [("C1", f"C1: `{SINGLE}` did not run at {HEAD}")]


def test_the_entry_does_not_take_unit_tests_or_e2e_specs():
    d = decl()
    assert ap.check_of(d, "tests/Unit/ExportTest.php", "fix") == "checks / Unit tests"
    assert ap.check_of(d, "tests/e2e/specs/login.spec.ts", "fix") == "tests / E2E (Playwright)"
