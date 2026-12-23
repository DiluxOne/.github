"""#1553: two changes to different core files never wait for each other, not
even when one names its file whole; to the same file they do, as #1512 says.
scripts/autopilot.py's pure core_shares and core_busy, on org.yml's core and
on the test repository's (one directory per scenario, #694)."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PILOT, SYNC = "scripts/autopilot.py", "scripts/sync-repos.py"
SWEEP, RUN = ".github/workflows/autopilot-sweep.yml", ".github/workflows/autopilot.yml"


@pytest.fixture(scope="module")
def ap():
    spec = importlib.util.spec_from_file_location("autopilot_core_by_file", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def core(ap):
    return ap.org.core(ap.org.load())


def waits(ap, core, mine, theirs):
    """The pull request (#30, whose entries are THEIRS) the issue waits for."""
    return ap.core_busy(mine, core, [{"number": 30, "entries": theirs}])


def test_c1_a_whole_file_holds_no_other_file(ap, core):
    assert waits(ap, core, [SYNC], [PILOT]) == 0
    assert waits(ap, core, [f"{SYNC}::main"], [PILOT]) == 0
    assert waits(ap, core, [SWEEP], [PILOT]) == 0
    assert waits(ap, core, [SWEEP], [RUN]) == 0


def test_c1_one_file_in_common_is_enough(ap, core):
    assert waits(ap, core, [SYNC, SWEEP], [PILOT, SWEEP]) == 30


def test_c2_the_same_workflow_waits(ap, core):
    assert waits(ap, core, [SWEEP], [SWEEP]) == 30


def test_c3_a_whole_file_holds_its_functions_both_ways(ap, core):
    assert waits(ap, core, [f"{PILOT}::core_busy"], [PILOT]) == 30
    assert waits(ap, core, [PILOT], [f"{PILOT}::core_busy"]) == 30
    # A function beside another file's whole entry is still compared by function.
    assert waits(ap, core, [f"{PILOT}::core_busy", SYNC], [f"{PILOT}::core_next", SWEEP]) == 0
    assert waits(ap, core, [f"{PILOT}::core_busy", SYNC], [f"{PILOT}::core_busy", SWEEP]) == 30


def test_c4_a_glob_of_a_whole_directory_is_one_part(ap):
    """The test repository's core today: the directory of the one scenario
    that expects the wait (kinds/engine-test/pack.yml, #709)."""
    pack = ap.org.test_pack()["core"]
    one, two = (g.replace("**", f"{n}.md") for g in pack for n in (1, 2))
    assert waits(ap, pack, [one], [two]) == 30


def test_c4_two_files_of_one_scenario_share_it(ap):
    per_scenario = ["scenarios/*/**"]
    assert waits(ap, per_scenario, ["scenarios/a/1.md"], ["scenarios/a/2.md"]) == 30
    assert waits(ap, per_scenario, ["scenarios/a/1.md"], ["scenarios/b/1.md"]) == 0
