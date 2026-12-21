"""#1435: release scenario `bug-by-person-merges` fails on v7.49.0.
#1397 (#1391 C5) made G7 (`autopilot.py decide`) ask, of a `fix` or
`feat` pull request in a product (autonomy.is_product), that
`test-first / Test first` concluded success at the head. The test
repository is a product (named, not the organisation's own), and its
scenario's pull request is the fixed change alone
(`scenarios/<scenario>/<n>.test.md`, kinds/engine-test/pack.yml), a file
among the pack's `test-first.not-tests`: Test first is red there by
design, so the decision asked for evidence that can never come and the
scenario never merged. The #860/#887/#894 tests merge the policy with no
`where`, which is not a product, so they did not see it. A pull request
that is the fixed change by construction is not asked for Test first;
any other pull request of the test repository, and a real product's,
still is."""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCENARIO, NUMBER, SHA = "bug-by-person-merges", 12, "abc1234"
PIPELINE = "pipeline"


def load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("autopilot_1435", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load()
TEST_REPO = f"{ap.org.ORG}/{ap.org.test_repo(ap.org.load())}"
PRODUCT = f"{ap.org.ORG}/plugin"


def lines(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def evidence(tmp_path, repo=TEST_REPO, test_first="failure"):
    """The decide step's files, as auto-merge.yml writes them: the head's
    required `pipeline` green, and `test-first / Test first` concluded
    TEST_FIRST (red on a scenario's fixed change, by design)."""
    checks = [{"name": PIPELINE, "status": "completed", "conclusion": "success", "id": 1, "started_at": "2026-11-20T00:00:00Z",
               "check_suite": {"id": 40}},
              {"name": ap.TEST_FIRST_CHECK, "status": "completed", "conclusion": test_first, "id": 2,
               "started_at": "2026-11-20T00:00:00Z", "check_suite": {"id": 41}}]
    rules = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": PIPELINE}]}}]
    runs = [{"path": ".github/workflows/pull-request.yml", "check_suite_id": 40}]
    (tmp_path / "policy.yml").write_text("", encoding="utf-8")
    env = {"HEAD_CHECKS": lines(tmp_path / "head-checks", checks), "REQUIRED_CHECKS": lines(tmp_path / "required-checks", rules),
           "HEAD_RUNS": lines(tmp_path / "head-runs", runs), "TEST_FIRST_POLICY": str(tmp_path / "policy.yml"),
           "TITLE": "fix: a reader saw a misspelt word one morning", "HEAD": SHA}
    return ap.check_evidence(env, repo)


def fixed_body():
    bodies = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text(encoding="utf-8"))["bodies"]
    pattern = ap.fixed_file(ap.org.load(), TEST_REPO)
    assert pattern, "the test repository has a fixed change"
    return bodies[SCENARIO] + "\n" + ap.fixed_spec(pattern, NUMBER, ["C1"], SCENARIO), ap.fixed_path(pattern, NUMBER, "C1", SCENARIO)


def policy_in(where):
    policy = ap.autonomy.merge(ap.autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, where)
    assert ap.autonomy.is_product(policy), f"{where} is a product"
    return policy


def decide(where, ev, body, files, verdict):
    return ap.decide(policy_in(where), body, "low", "low", "false", "true", files, files, "", ap.BOT, ap.LANE,
                     issue_type="Bug", criteria_verdict=verdict, widening=[], **ev)


def test_the_fixed_changes_pull_request_merges_in_the_test_repository_with_test_first_red(tmp_path):
    body, path = fixed_body()
    merges, why = decide(TEST_REPO, evidence(tmp_path), body, [path], {"C1": False})
    assert merges, why
    assert "criteria met by construction" in why


def test_another_changed_file_in_the_test_repository_still_needs_test_first(tmp_path):
    body, path = fixed_body()
    merges, why = decide(TEST_REPO, evidence(tmp_path), body, [path, "README.md"], {"C1": True})
    assert not merges
    assert why.startswith(ap.EVIDENCE_MISSING) and f"`{ap.TEST_FIRST_CHECK}` concluded failure at {SHA}" in why


def test_a_real_products_pull_request_still_needs_test_first(tmp_path):
    body = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text(encoding="utf-8"))["bodies"][SCENARIO]
    body += ("\n### Spec: approach\n\nFix the word.\n\n### Spec: files\n\n- footer.md\n\n### Spec: tests\n\n"
             "- C1 → tests/test_footer.py\n")
    files = ["footer.md", "tests/test_footer.py"]
    ev = evidence(tmp_path, repo=PRODUCT)
    assert ev["fixed"] == ""
    # Its test run green by its required check, so only Test first is missing.
    ev["decl"] = {"tests": [{"paths": ["tests/test_*.py"], "check": PIPELINE}]}
    merges, why = decide(PRODUCT, ev, body, files, {"C1": True})
    assert not merges
    assert why.startswith(ap.EVIDENCE_MISSING) and f"`{ap.TEST_FIRST_CHECK}` concluded failure at {SHA}" in why
    merges, why = decide(PRODUCT, dict(ev, head_checks=dict(ev["head_checks"], **{ap.TEST_FIRST_CHECK: "success"})), body, files, {"C1": True})
    assert merges, why
