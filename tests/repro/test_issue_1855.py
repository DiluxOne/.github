"""#1855: a pull request whose merge decision ran at its head but whose board
records no outcome of it at that head (the board could not be read, and the
`merge_held_head` write failed too) is decided again by the hourly sweep, once
per head and release: autopilot.decision_rerun."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("autopilot_1855", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

HEAD = "a" * 40
OLD_HEAD = "b" * 40
LATEST = "c" * 40


def node():
    """The sweep's node: not a draft, every check of the head finished green,
    the merge decision's own check run among them (it ran at this head)."""
    checks = [
        {"__typename": "CheckRun", "name": "Pull request / tests", "status": "COMPLETED", "conclusion": "SUCCESS"},
        {"__typename": "CheckRun", "name": "Pull request / Auto-merge decision", "status": "COMPLETED", "conclusion": "SUCCESS"},
    ]
    rollup = {"state": "SUCCESS", "contexts": {"pageInfo": {"hasNextPage": False}, "nodes": checks}}
    return {"isDraft": False, "headRefOid": HEAD, "commits": {"nodes": [{"commit": {"statusCheckRollup": rollup}}]}}


def test_a_decision_with_no_outcome_on_the_board_at_its_head_is_decided_again_once():
    # C1: the decision ran at this head; the board records nothing of it.
    assert ap.decision_rerun(node(), {}, LATEST)[0] == "rerun"
    # C4: the board holds an outcome of an earlier head only.
    earlier = {"person_merges": "risk is high", "person_merges_head": OLD_HEAD, "decision": "person", "decision_ref": LATEST}
    assert ap.decision_rerun(node(), earlier, LATEST)[0] == "rerun"
    # C2: once per head and release.
    done = dict(earlier, decision_rerun_head=HEAD, decision_rerun_ref=LATEST)
    assert ap.decision_rerun(node(), done, LATEST)[0] == ""
    # C3: a person asked at this head under the latest release is not decided again.
    asked = {"person_merges": "risk is high", "person_merges_head": HEAD, "decision": "person", "decision_ref": LATEST}
    assert ap.decision_rerun(node(), asked, LATEST)[0] == ""
