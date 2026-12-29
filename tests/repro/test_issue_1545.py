"""#1545: green pull requests whose criteria were proven stopped for a person:
G7 looked for the pack's one `check:` name ("checks / Unit tests", "tests /
E2E (Playwright)") while the repository required other names for the same
tests (one per PHP version, one per E2E suite). A `check:` is now a name or
a list of alternatives, globs where `*` is any run of characters but `/`,
resolved against the repository's own required checks (check_names)."""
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


ap = load("autopilot_1545", "autopilot.py")
HEAD = "5" * 40
PHP = ["checks / PHP 8.3 unit tests", "checks / PHP 8.4 unit tests", "checks / PHP 8.5 unit tests"]
UNIT_TEST = "tests/Unit/ExportTest.php"


def spec(test):
    return f"""### Problem

The export has no test.

### Scope

- The export's test.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given the export, when its test runs, then it covers an empty list.

### Criticality

Normal

### Spec: approach

A test.

### Spec: files

- {test}

### Spec: tests

- C1 → {test}
"""


def decl():
    tf = yaml.safe_load((ROOT / "kinds" / "wordpress-plugin" / "pack.yml").read_text(encoding="utf-8"))["test-first"]
    return {"tests": tf["tests"], "not-tests": tf["not-tests"]}


def unmet(test, checks, required, pr_type="fix"):
    return ap.criteria_unmet(spec(test), {test}, {test}, checks, required, decl(), pr_type, HEAD)


def test_c1_the_per_version_unit_checks_meet_g7_when_all_pass():
    required = PHP + ["Claude review"]
    assert unmet(UNIT_TEST, {c: "success" for c in PHP}, required) == []


def test_c2_one_red_per_version_check_is_not_met_and_named():
    required = PHP + ["Claude review"]
    checks = {PHP[0]: "success", PHP[1]: "failure", PHP[2]: "success"}
    assert unmet(UNIT_TEST, checks, required) == [("C1", f"C1: `{PHP[1]}` concluded failure at {HEAD}")]
    checks = {PHP[0]: "success", PHP[2]: "success"}
    assert unmet(UNIT_TEST, checks, required) == [("C1", f"C1: `{PHP[1]}` did not run at {HEAD}")]


def test_c3_a_required_suite_runs_the_default_browser_specs():
    test = "tests/e2e/specs/front-layout.spec.ts"
    required = [PHP[0], "tests / E2E (single)", "tests / E2E (single) shard 1/3", "Claude review"]
    assert unmet(test, {"tests / E2E (single)": "success", PHP[0]: "success"}, required) == []
    assert unmet(test, {"tests / E2E (single)": "failure"}, required) == [("C1", f"C1: `tests / E2E (single)` concluded failure at {HEAD}")]


def test_c4_a_refactor_whose_test_a_required_check_ran_is_met():
    required = PHP + ["Claude review"]
    assert unmet(UNIT_TEST, {c: "success" for c in PHP}, required, "refactor") == []
    bare = {"tests": [{"paths": ["tests/**"], "way": "unit"}]}
    why = ap.criteria_unmet(spec(UNIT_TEST), {UNIT_TEST}, {UNIT_TEST}, {}, required, bare, "refactor", HEAD)
    # #1847: an entry with no `check:` is "Test first"'s, whatever the type;
    # not required, it is named as such.
    assert why == [("C1", "C1: `test-first / Test first` is not a required check")], why


def test_c5_a_spec_under_tests_E2E_gets_the_browser_way_and_its_check():
    tf = load("test_first_1545", "test-first.py")
    d = tf.merged(yaml.safe_load((ROOT / "kinds" / "wordpress-plugin" / "pack.yml").read_text(encoding="utf-8"))["test-first"])
    specs = ["tests/E2E/specs/login.spec.ts", "tests/E2E/network/sites.spec.ts", "tests/E2E/single/site.spec.ts"]
    assert tf.tests_of(d, specs) == [(specs[0], "browser"), (specs[1], "browser-network"), (specs[2], "browser-single")]
    required = ["tests / E2E (Playwright)", "tests / E2E (network)", "tests / E2E (single)"]
    assert [ap.check_names(d, s, "fix", required) for s in specs] == [[r] for r in required]
    for name in ("playwright.dx-repro.config.ts", "playwright.dx-repro-network.config.ts", "playwright.dx-repro-single.config.ts"):
        assert "./tests/E2E" in (ROOT / "kinds" / "wordpress-plugin" / name).read_text(encoding="utf-8"), name


def test_c6_the_sync_reports_a_check_required_under_none_of_its_names(capsys, monkeypatch):
    sync = load("sync_repos_1545", "sync-repos.py")
    d = decl()
    # #1517: the integration entry's check is required beside these.
    PHP_ = PHP + ["tests / Integration (single site)"]
    assert sync.pack_checks_unrequired(d, PHP_ + ["tests / E2E (single)", "tests / E2E (network)"]) == []
    assert sync.pack_checks_unrequired(d, PHP_ + ["tests / E2E (network)"]) == ["tests / E2E (single)"]
    assert sync.pack_checks_unrequired(d, PHP_ + ["tests / E2E (network) shard 1/3"]) == ["tests / E2E (Playwright)", "tests / E2E (network)", "tests / E2E (single)"]
    assert sync.pack_checks_unrequired(d, ["checks / Unit tests", "tests / E2E (Playwright)"]) == ["tests / E2E (network)", "tests / E2E (single)", "tests / Integration (single site)"]
    monkeypatch.setattr(sync, "required_checks", lambda r: r["checks"])
    sync.report_pack_checks("DiluxOne/diluxone-users-wordpress", "diluxone-users-wordpress",
                            [{"enforcement": "active", "checks": PHP + ["tests / E2E (network)", "tests / E2E (single)"]}])
    out = capsys.readouterr().out
    assert "\"tests / E2E (Playwright)\" is not a required check of diluxone-users-wordpress" not in out, out
    assert "PHP" not in out and "Unit tests" not in out, out
    sync.report_pack_checks("DiluxOne/diluxone-users-wordpress", "diluxone-users-wordpress",
                            [{"enforcement": "active", "checks": ["tests / E2E (single)", "tests / E2E (network)"]}])
    out = capsys.readouterr().out
    assert "\"checks / Unit tests\" is not a required check of diluxone-users-wordpress" in out, out
