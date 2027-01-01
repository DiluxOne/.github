"""#2075: a product's autopilot pull request decided while its one required
check is still pending, with its second review blocking at the head, was
refused with the pending check alone (the second review's block was dropped),
so no fix round was asked; and the board kept the reason cut at 300 characters,
which the sweep can no longer read as a wait for a check, so nothing decides
the pull request again once that check is green."""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
CHECK = "checks / PHP 8.0 unit tests"


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_2075", "autopilot.py")
mm = load("merge_method_2075", "merge-method.py")
PRODUCT = f"{ap.org.ORG}/plugin"
BODY = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text(encoding="utf-8"))["bodies"]["bug-by-person-merges"] + (
    "\n### Spec: approach\n\nFix the word.\n\n### Spec: files\n\n- footer.md\n\n### Spec: tests\n\n- C1 → tests/test_footer.py\n")
FILES = ["footer.md", "tests/test_footer.py"]


def test_a_pending_check_with_a_blocking_second_review_is_refused_as_evidence_missing_naming_the_block():
    policy = ap.autonomy.merge(ap.autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, PRODUCT)
    assert ap.autonomy.is_product(policy)
    merges, why = ap.decide(
        policy, BODY, "low", "low", "false", "true", FILES, FILES, "", ap.BOT, ap.LANE, issue_type="Bug",
        criteria_verdict={"C1": True}, widening=[], head_checks={CHECK: "pending", ap.TEST_FIRST_CHECK: "success"},
        required_checks=[CHECK, ap.TEST_FIRST_CHECK], decl={"tests": [{"paths": ["tests/test_*.py"], "check": CHECK}]},
        pr_type="fix", head_sha=SHA, review_reasons=[("Rules", "", "unsure")],
        second_review={"sha": SHA, "blocking": True, "summary": "the fix is wrong"})
    assert merges is False
    assert why.startswith("evidence missing: "), why
    assert "the second review blocks it" in why, why
    assert ap.fixable_refusal(why) == "evidence"


def test_a_long_pending_check_reason_asked_of_a_person_is_decided_again_once_the_check_is_green(monkeypatch):
    why = "; ".join(f"C{i}: `{CHECK}` is pending at {SHA}" for i in range(1, 7)) + " (G6)"
    assert mm.pending_names(why) == [CHECK]
    said = []
    monkeypatch.setattr(mm, "rate_held", lambda pr: False)
    monkeypatch.setattr(mm, "held", lambda repo, pr, head: "")
    monkeypatch.setattr(mm, "policy_digest", lambda: "digest")
    monkeypatch.setattr(mm, "engine_ref", lambda: "e" * 40)
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (said.extend(pairs), (True, ""))[1])
    assert mm.person("o/r", 9, SHA, why) == 0
    board = {}
    for pair in said:
        key, _, value = pair.partition("=")
        if value:
            board[key] = json.loads(value)
    assert ap.check_wait_due(board, SHA), board
