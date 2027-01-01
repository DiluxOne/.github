"""#2075: what a product's merge decision says while a required check of its
head is still to come, beside tests/repro/test_issue_2075.py: each state of
the check and of the second review that changes the refusal or leaves it as
it was, and what the board keeps of a long reason, which the sweep reads back."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SHA, OTHER = "a" * 40, "b" * 40
CHECK = "checks / PHP 8.0 unit tests"


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_2075_refusal", "autopilot.py")
mm = load("merge_method_2075_refusal", "merge-method.py")
PRODUCT = f"{ap.org.ORG}/plugin"
BODY = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text(encoding="utf-8"))["bodies"]["bug-by-person-merges"] + (
    "\n### Spec: approach\n\nFix the word.\n\n### Spec: files\n\n- footer.md\n\n### Spec: tests\n\n- C1 → tests/test_footer.py\n")
FILES = ["footer.md", "tests/test_footer.py"]
BLOCKS = {"sha": SHA, "blocking": True, "summary": "the fix is wrong"}


def why_of(check, second, test_first="success", runs_going=False):
    """decide's reason with the criterion's CHECK and "Test first" in those
    states (None: no check run) and a reason that asks for a second review."""
    policy = ap.autonomy.merge(ap.autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, PRODUCT)
    checks = {name: state for name, state in ((CHECK, check), (ap.TEST_FIRST_CHECK, test_first)) if state}
    merges, why = ap.decide(
        policy, BODY, "low", "low", "false", "true", FILES, FILES, "", ap.BOT, ap.LANE, issue_type="Bug", criteria_verdict={"C1": True},
        widening=[], head_checks=checks, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
        decl={"tests": [{"paths": ["tests/test_*.py"], "check": CHECK}]}, pr_type="fix", head_sha=SHA,
        review_reasons=[("Rules", "", "unsure")], second_review=second, runs_going=runs_going)
    assert merges is False, why
    return why


@pytest.mark.parametrize("check,test_first,runs_going", [
    ("pending", "success", False), ("pending", "pending", False), ("pending", "failure", False), (None, "success", True)])
def test_a_block_is_refused_as_missing_evidence_while_the_check_is_to_come(check, test_first, runs_going):
    why = why_of(check, BLOCKS, test_first, runs_going)
    assert why.startswith(ap.EVIDENCE_MISSING) and "the second review blocks it" in why, why
    assert CHECK not in why and "(G6)" not in why, why
    assert (ap.TEST_FIRST_CHECK in why) == (test_first != "success"), why
    assert ap.fixable_refusal(why) == "evidence"


@pytest.mark.parametrize("check,said", [("failure", "concluded failure"), ("skipped", "concluded skipped"), (None, "did not run")])
def test_a_check_that_is_not_to_come_is_refused_for_the_criterion(check, said):
    assert why_of(check, BLOCKS) == f"C1: `{CHECK}` {said} at {SHA} (G6)"


def test_with_no_block_at_the_head_the_reason_is_the_one_it_was():
    # It does not block: the wait for the check, as with no second review asked.
    assert why_of("pending", {"sha": SHA, "blocking": False}) == f"{mm.CHECK_WAIT}`{CHECK}` at {SHA}"
    # None yet, one of another head, one with no verdict: none of them blocks here.
    for second in (None, dict(BLOCKS, sha=OTHER), {"sha": SHA, "blocking": None, "summary": "x"}):
        assert why_of("pending", second) == f"C1: `{CHECK}` is pending at {SHA} (G6)", second


def asked(monkeypatch, why):
    """The board after merge-method.py `person` was given WHY."""
    said = []
    monkeypatch.setattr(mm, "read_board", lambda repo, pr: ({}, True))
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (said.extend(pairs), (True, ""))[1])
    assert mm.person("o/r", 9, SHA, why) == 0
    return {key: json.loads(value) for key, _, value in (pair.partition("=") for pair in said) if value}


def green():
    return {"number": 9, "isDraft": False, "headRefOid": SHA, "isCrossRepository": False, "baseRefName": "main",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS", "contexts": {
                "pageInfo": {"hasNextPage": False},
                "nodes": [{"__typename": "CheckRun", "name": CHECK, "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}


def parts(said, last=None):
    each = [f"C{i}: `{CHECK}` {said} at {SHA}" for i in range(1, 9)]
    return "; ".join(each + ([last] if last else [])) + " (G6)"


@pytest.mark.parametrize("said", ["is pending", "did not run"])
def test_a_long_reason_of_check_waits_is_kept_whole_and_decided_again_once(monkeypatch, said):
    why = parts(said)
    assert len(why) > 300
    board = asked(monkeypatch, why + "\n")
    assert board["person_merges"] == why and board["decision"] == "person"
    # Under the latest release's engine: only the check's wait has it decided again.
    latest = board.get("decision_ref") or ""
    assert ap.decision_rerun(green(), board, latest) == ("rerun", ap.CHECK_WAIT_RERUN)
    assert ap.decision_rerun(green(), dict(board, check_wait_rerun_head=SHA), latest)[0] == ""


def test_a_long_reason_with_another_part_is_cut_and_is_no_wait(monkeypatch):
    why = parts("is pending", f"C9: `{CHECK}` concluded failure at {SHA}")
    board = asked(monkeypatch, why)
    assert board["person_merges"] == why[:299] + "…"
    assert not ap.check_wait_due(board, SHA)
