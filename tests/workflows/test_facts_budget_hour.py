"""What reading the facts of the organisation costs in an hour (#1984 C11,
#2027): 30 repositories as busy as C10's, each read in full six times and
with 100 events, one item read for each, fit in the App's GraphQL points,
also when every one of those items is a pull request, which takes 2 (#2059).
The points are those the reader's own queries cost
(test_facts_budget_repository.py), not a guess."""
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


def test_c11_the_most_the_reader_may_cost_still_fits():
    """A repository at the most its contract allows; the items all issues
    that name nothing, or all pull requests."""
    repository = reader()
    assert an_hour(repository.MOST, 1) == 4980 <= POINTS_AN_HOUR / 2
    assert an_hour(repository.MOST, ITEM_MOST) == 7980 < POINTS_AN_HOUR
