"""#1391 C9: a green `test` pull request of a wordpress-plugin repository,
whose tests a required check ran, merges: every `test-first.tests` entry of
the plugin packs names the check that runs it (`check:`), so G7 finds it.
The PHP unit tests report one check whatever the PHP versions ("checks /
Unit tests", plugin-checks-wp.yml's aggregator job), and the sync reports a
pack's check that is not a required check of the repository."""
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


autonomy = load("autonomy_1391_c9", "autonomy.py")
ap = load("autopilot_1391_c9", "autopilot.py")
sync = load("sync_repos_1391_c9", "sync-repos.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-users-wordpress"
THERE = autonomy.merge(ORG, {}, PRODUCT)
HEAD = "9" * 40
UNIT = "checks / Unit tests"
TEST = "tests/Unit/ExportTest.php"
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}

SPEC = f"""### Problem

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

A unit test.

### Spec: files

- {TEST}

### Spec: tests

- C1 → {TEST}
"""


def pack(kind):
    return yaml.safe_load((ROOT / "kinds" / kind / "pack.yml").read_text(encoding="utf-8"))


def test_c9_every_plugin_pack_entry_names_its_check():
    for kind in ("wordpress-plugin", "ai-agent-plugin"):
        for entry in pack(kind)["test-first"]["tests"]:
            check = entry.get("check")
            assert (isinstance(check, str) and check.strip()) or (isinstance(check, list) and check), (kind, entry)
    unit = next(e for e in pack("wordpress-plugin")["test-first"]["tests"] if e.get("way") == "unit")
    assert (unit["check"] if isinstance(unit["check"], list) else [unit["check"]])[0] == UNIT


def test_c9_a_green_test_pull_request_merges():
    decl = {"tests": pack("wordpress-plugin")["test-first"]["tests"], "not-tests": pack("wordpress-plugin")["test-first"]["not-tests"]}
    assert ap.check_of(decl, TEST, "test") == UNIT
    ok, why = ap.decide(THERE, SPEC, "low", "low", "false", "true", [TEST], [TEST, "plugin.php"], "", ap.BOT, "human-issue",
                        issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                        head_checks={UNIT: "success"}, required_checks=[UNIT, "Claude review"], decl=decl, pr_type="test",
                        head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=None)
    assert ok, why


def test_c9_the_unit_check_does_not_change_with_the_php_version():
    wf = yaml.safe_load((ROOT / ".github/workflows/plugin-checks-wp.yml").read_text(encoding="utf-8"))
    jobs = wf["jobs"]
    agg = next((j for j in jobs.values() if j.get("name") == "Unit tests"), None)
    assert agg is not None, "no Unit tests job"
    needs = agg["needs"] if isinstance(agg["needs"], list) else [agg["needs"]]
    assert "unit" in needs and "${{" not in agg["name"]
    assert "always()" in str(agg.get("if", "")) or "!cancelled()" in str(agg.get("if", ""))


def test_c9_the_sync_reports_a_check_that_is_not_required():
    decl = {"tests": [{"paths": ["tests/Unit/**"], "check": UNIT}, {"paths": ["tests/e2e/**"], "check": "tests / E2E (Playwright)"}]}
    assert sync.pack_checks_unrequired(decl, [UNIT]) == ["tests / E2E (Playwright)"]
    assert sync.pack_checks_unrequired(decl, [UNIT, "tests / E2E (Playwright)"]) == []
