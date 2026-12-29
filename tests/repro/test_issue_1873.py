"""#1873: a required check not created yet (a job with `needs`, whose check run
GitHub creates only once what it needs has ended) was read by G7 as "did not
run", and the decision asked a person to merge. The check was then created and
passed, and the hourly sweep did not decide again until another release.

Criterion C4: a decision that asked a person at a head only because required
checks did not run there, once every check of that head is green and the sweep
runs, is decided again, once at that head, with no new release."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
LATEST = "e" * 40
PIPELINE = "pipeline"
TF_TAIL = ": each criterion's test must fail at the base and pass at the head"


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1873", "autopilot.py")


def green_node(head=SHA):
    """The sweep's node of a pull request whose every check, the one created late included, is green."""
    return {"number": 9, "isDraft": False, "headRefOid": head, "isCrossRepository": False, "baseRefName": "main",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS", "contexts": {
                "pageInfo": {"hasNextPage": False},
                "nodes": [{"__typename": "CheckRun", "name": PIPELINE, "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}


def asked(why):
    """A board whose decision, on the latest engine, asked a person at SHA for `why`."""
    return {"person_merges": why, "person_merges_head": SHA, "decision": "person", "decision_ref": LATEST}


def test_a_person_asked_only_for_checks_that_did_not_run_is_decided_again_once_they_are_green():
    what, why = ap.decision_rerun(green_node(), asked(f"C1: `{PIPELINE}` did not run at {SHA} (G6)"), LATEST)
    assert what == "rerun", why
    tf = f"{ap.EVIDENCE_MISSING}`{ap.TEST_FIRST_CHECK}` did not run at {SHA}{TF_TAIL}"
    assert ap.decision_rerun(green_node(), asked(tf), LATEST)[0] == "rerun"
    # Once at that head.
    board = dict(asked(f"C1: `{PIPELINE}` did not run at {SHA} (G6)"), check_wait_rerun_head=SHA)
    assert ap.decision_rerun(green_node(), board, LATEST)[0] == ""
    # A check that failed is decided as today: a person, not decided again.
    assert ap.decision_rerun(green_node(), asked(f"C1: `{PIPELINE}` concluded failure at {SHA} (G6)"), LATEST)[0] == ""
