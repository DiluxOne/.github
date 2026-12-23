"""#1177 C7: the release lane's files are part of the engine's core
(org.yml `core:`): an autopilot pull request that changes one holds the
core, and another issue whose Spec touches the same file waits for it
(#1553)."""
import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LANE = (".github/workflows/release-lane.yml", "scripts/release-lane.py", "scripts/release-scenarios.py")


def test_c7_core_lists_the_release_lanes_files():
    core = yaml.safe_load((ROOT / "org.yml").read_text(encoding="utf-8"))["core"]
    for path in LANE:
        assert path in core, path
        assert (ROOT / path).exists(), path


def test_c7_a_pull_request_on_the_release_lane_holds_the_core():
    spec = importlib.util.spec_from_file_location("autopilot_core_lane", ROOT / "scripts/autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    core = ap.org.core(ap.org.load())
    for path in LANE:
        assert ap.core_busy([path], core, [{"number": 12, "files": [path]}]) == 12, path
        # #1553: another file of the core holds it no more.
        assert ap.core_busy([path], core, [{"number": 12, "files": ["scripts/autopilot.py"]}]) == 0, path
