"""What reading the facts of the organisation costs in an hour (#1984 C11,
#2027): 30 repositories as busy as C10's, each read in full six times and
with 100 events, one item read for each, fit in the App's GraphQL points,
also when every one of those items is a pull request, which takes 2 (#2059).
The points are those the reader's own queries cost
(test_facts_budget_repository.py), not a guess.

#2059 C4: read whole once an hour, busy with all the facts of the next step
read, the 30 stay under GitHub's general 5,000 points."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

# What GitHub's `rate_limit` answers for this App's installation (the
# maintainer's answer on #2027). Not GitHub's general 5,000.
POINTS_AN_HOUR = 10000
REPOSITORIES, WHOLE_READS, EVENTS = 30, 6, 100
# An item that names another: a pull request, its issue.
ITEM_MOST = 2


def reader():
    """test_facts_budget_repository.py: its reader, its busy repository."""
    assert (ROOT / "scripts/facts.py").exists(), "scripts/facts.py is not there: nothing reads an item's facts"
    import test_facts_budget_repository
    return test_facts_budget_repository


def an_hour(whole, item):
    return REPOSITORIES * (WHOLE_READS * whole + EVENTS * item)


def test_c11_thirty_repositories_fit_in_the_hour():
    repository = reader()
    mod, world = repository.facts(), repository.busy()
    found = mod.read_repository(repository.REPO, world.gh, repository.NOW)
    whole, items = world.points, []
    for number in found:
        world.points = 0
        mod.read_item(repository.REPO, number, world.gh, repository.NOW)
        items.append(world.points)
    spent = an_hour(whole, max(items))
    assert max(items) == ITEM_MOST and spent <= an_hour(repository.MOST, ITEM_MOST) < POINTS_AN_HOUR, f"{spent} points: {whole} for a repository, {max(items)} for an item"
    assert world.rest == []


def test_c4_thirty_repositories_read_once_an_hour_stay_under_five_thousand():
    repository = reader()
    mod, world = repository.facts(), repository.busier()
    found = mod.read_repository(repository.REPO, world.gh, repository.NOW)
    pulls = [item for item in found.values() if "head" in item]
    assert (len(pulls), len(found) - len(pulls)) == (25, 50)
    # Each one is read for what it is: none is spared by being unknown.
    new = ["stop_over", "complete", "split", "core", "dependabot", "named_by", "closed_by_person", "sync", "names_issue", "issue_accepted", "criteria", "runs", "rounds",
           "drop_rounds", "failure", "main_red", "verdict", "judged"]
    assert not set(new) - set(mod.FACTS), f"facts.py gives no {sorted(set(new) - set(mod.FACTS))}"
    unread = {(number, name): item[name]["value"] for number, item in found.items() for name in new if name in item and item[name]["state"] == "unknown"}
    assert unread == {}
    said = {name: {item[name]["state"] for item in found.values() if name in item} for name in new}
    assert said["core"] == said["dependabot"] == said["named_by"] == said["issue_accepted"] == said["judged"] == {"yes", "no"} and said["failure"] == {"yes"}, said
    assert world.points <= repository.MOST and REPOSITORIES * repository.MOST == 330 < 5000, world.queries
    assert world.rest == []
    # One item alone says the same, for its 2 points at most.
    for number in (1, 2, 5, 1001, 1002, 1003):
        world.points = 0
        assert mod.read_item(repository.REPO, number, world.gh, repository.NOW) == found[number]
        assert world.points <= ITEM_MOST


def test_c11_the_most_the_reader_may_cost_still_fits():
    """A repository at the most its contract allows; the items all issues
    that name nothing, or all pull requests."""
    repository = reader()
    assert an_hour(repository.MOST, 1) == 4980 <= POINTS_AN_HOUR / 2
    assert an_hour(repository.MOST, ITEM_MOST) == 7980 < POINTS_AN_HOUR
