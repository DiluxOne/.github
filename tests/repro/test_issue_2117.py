"""#2117: where the default branch's commit has more than 100 checks, whether a
pull request's red check is red there too is read from the first 100 alone, so
`main_red` is unknown and the table waits for it with no longest time."""
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/workflows"))
REPO, NOW = "acme/shop", "2026-01-02T00:00:00Z"
BODY = "### Problem\n\nIt stops.\n\n### Spec: files\n\na.py\n"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main_red_of_a_pull_request_with_a_red_unit_check(how_unit_is_on_main):
    """The facts of pull request 2, whose `unit` check is red, where the default
    branch's commit has 300 checks and `unit` is the 250th (after the first 100)."""
    mod = load("facts")
    mod.engine_commit = lambda: "e" * 40
    import fake_github as gh

    main = [{"name": f"check {n}", "status": "COMPLETED", "conclusion": "SUCCESS"} for n in range(300)]
    main[249] = {"name": "unit", "status": "COMPLETED", "conclusion": how_unit_is_on_main}
    head = gh.sha(2)
    items = [
        gh.issue(1, body=BODY, labels=["accepted"], comments=[]),
        gh.pull(2, labels=["autopilot"], closes=[1], comments=[gh.board_comment({}, "PullRequest"), gh.review_comment(head)],
                checks=[{"name": "unit", "status": "COMPLETED", "conclusion": "FAILURE"}]),
    ]
    world = gh.FakeGitHub({REPO: gh.repository(items, seals=gh.seals(1, BODY), main=main)})
    return mod.read_item(REPO, 2, world.gh, NOW)["main_red"]


def test_a_red_check_that_is_green_on_a_default_branch_of_300_checks_is_not_main_red():
    found = main_red_of_a_pull_request_with_a_red_unit_check("SUCCESS")
    assert found["state"] == "no", found


def test_a_red_check_that_is_red_on_a_default_branch_of_300_checks_is_main_red_and_named():
    found = main_red_of_a_pull_request_with_a_red_unit_check("FAILURE")
    assert (found["state"], found["value"]) == ("yes", ["unit"]), found


def test_a_main_red_that_could_not_be_told_is_not_a_wait_for_it_past_the_default_time():
    table = load("step_table")
    data = yaml.safe_load((ROOT / "tests/table/bugs.yml").read_text(encoding="utf-8"))
    changed = {
        "checks_green": {"state": "no", "value": ["unit"], "since": "2026-12-31T08:30:00Z"},
        "failure": {"state": "yes", "value": {"why": "own", "checks": ["unit"]}, "since": "2026-12-31T08:30:00Z"},
        "main_red": {"state": "unknown", "value": "more of `contexts` exist than were read", "since": "2026-12-30T12:00:00Z"},
    }
    facts = {name: {"value": None, "since": None, "at": data["now"], **fact} for name, fact in {**data["quiet"]["pull request"], **changed}.items()}
    waits = table.facts_mod.waits()
    assert waits["default"] == 180
    got = table.decide(facts, waits, {}, data["now"], "e")
    assert not (got["step"] == "wait" and got["fact"] == "main_red"), got["reason"]
