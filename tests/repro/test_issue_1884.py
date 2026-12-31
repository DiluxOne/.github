"""#1884: a merge decision asked a person because `test` concluded failure at
a head; the engine re-ran `test`, it passed at the same head (`passed_second`),
every check is green. The sweep's `decision_rerun` must decide again, once per
head, under the same release that decided."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHA = "d" * 40
LATEST = "e" * 40


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1884", "autopilot.py")


def green_node():
    return {"number": 9, "isDraft": False, "headRefOid": SHA, "isCrossRepository": False, "baseRefName": "main",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS", "contexts": {
                "pageInfo": {"hasNextPage": False},
                "nodes": [{"__typename": "CheckRun", "name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}


def test_a_decision_that_asked_a_person_for_a_failed_check_that_then_passed_is_decided_again():
    board = {"person_merges": f"C1: `test` concluded failure at {SHA} (G6)", "person_merges_head": SHA,
             "decision": "person", "decision_ref": LATEST,
             "passed_second": [{"check": "test", "failed_url": "https://example.test/1", "url": "https://example.test/2"}],
             "passed_second_head": SHA}
    what, why = ap.decision_rerun(green_node(), board, LATEST)
    assert what == "rerun", why
