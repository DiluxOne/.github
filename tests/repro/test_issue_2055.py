"""#2055: a part of a blocker closed as completed that was dropped (closed as
not planned) counts for nothing: the parent's close already judged the
criteria without it, so the blocker is done and nobody is asked."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = "o/r"
CENTRAL = "o/.github"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def closed(ref, reason="completed", **more):
    return {"ref": ref, "state": "closed", "state_reason": reason, "prs": [], **more}


def test_a_completed_blocker_with_a_dropped_part_is_done_and_nobody_is_asked():
    depends = load("depends")
    dropped = closed("o/r#240", "not_planned")
    parent = closed("o/r#159", parts=[closed("o/r#238"), dropped])
    assert depends.judge(parent, HOME, CENTRAL) == ("done", "")
    assert depends.entries([parent], HOME, False, CENTRAL) == []
