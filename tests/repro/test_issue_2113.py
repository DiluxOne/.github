"""#2113: in a repository at `decision-engine: table`, a green pull request
whose merge decision at its head ended in a wait for a required check, which
has passed since, is decided again at once (`decide`), not after the 180
minutes of policy/waits.yml's default."""
import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
NOW = "2026-12-31T12:00:00Z"


def load():
    spec = importlib.util.spec_from_file_location("step_table_2113", ROOT / "scripts" / "step_table.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def green_pull_request(decision):
    """The quiet green pull request of tests/table/bugs.yml, with the merge
    decision as facts.py gives it (`wait`: value "wait", no time; not made at
    the head yet: value None)."""
    quiet = yaml.safe_load((ROOT / "tests/table/bugs.yml").read_text(encoding="utf-8"))["quiet"]["pull request"]
    facts = {**quiet, "decision": decision}
    return {name: {"value": None, "since": None, "at": NOW, **fact} for name, fact in facts.items()}


def step_of(decision):
    mod = load()
    return mod.decide(green_pull_request(decision), mod.facts_mod.waits(), {}, NOW)


def test_a_green_pull_request_whose_decision_waited_for_a_passed_check_is_decided_again():
    got = step_of({"state": "pending", "value": "wait", "since": None})
    assert got["step"] == "decide", got["reason"]


def test_a_green_pull_request_with_no_decision_at_its_head_yet_waits():
    got = step_of({"state": "pending", "value": None, "since": "2026-12-31T11:40:00Z"})
    assert got["step"] == "wait", got["reason"]
