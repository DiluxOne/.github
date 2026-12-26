"""#1670: a ready autopilot pull request with `needs-human` whose Spec no longer
matches its seal, and for which the merge decision asked for G3 at its head
(`respec_head` = head on its board), is answered `respec` by next_step, not
a wait for a person."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location("autopilot_1670", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)

HEAD = "a" * 40


def state(**pr):
    return {"issue": {"state": "OPEN", "labels": []}, "lane": "human-issue", "round": 1, "rounds": 3,
            "pr": {"author_is_bot": True, "draft": False, "head": HEAD, "merge": "clean",
                   "labels": ["autopilot", "needs-human"], **pr}}


def test_a_needs_human_pull_request_asked_for_g3_at_its_head_runs_g3_again():
    step = ap.next_step(state(respec_head=HEAD))
    assert (step["action"], step.get("as")) == ("spec", "respec"), step


def test_a_needs_human_pull_request_with_no_ask_at_its_head_waits_for_a_person():
    step = ap.next_step(state())
    assert (step["action"], step["who"]) == ("wait", "a maintainer"), step
