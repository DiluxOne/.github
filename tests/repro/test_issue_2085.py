"""#2085: a sub-issue the delegated lane accepted (its PRD seal says
`policy (lane delegated)`, no `lane-*.json` receipt) is accepted, not pending."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/workflows"))
REPO, NOW = "acme/shop", "2026-01-02T00:00:00Z"
BODY = "### Problem\n\nIt stops.\n\n### Spec: files\n\na.py\n"


def facts():
    spec = importlib.util.spec_from_file_location("facts", ROOT / "scripts/facts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.engine_commit = lambda: "e" * 40
    return mod


def test_a_sub_issue_the_delegated_lane_accepted_is_accepted_not_pending():
    mod = facts()
    import fake_github as gh

    sub = gh.issue(2, body=BODY, labels=[], comments=[], parent={"number": 9})
    seals = gh.seals(2, BODY, by="policy (lane delegated)", spec=False)
    world = gh.FakeGitHub({REPO: gh.repository([sub], seals=seals)})

    found = mod.read_item(REPO, 2, world.gh, NOW)

    assert found["accepted"]["state"] == "yes", found["accepted"]
    assert found["accepted_by_decider"]["state"] == "yes", found["accepted_by_decider"]
