"""What reading the facts of the organisation costs in an hour (#1984 C11,
#2027): 30 repositories as busy as C10's, each read in full six times and
with 100 events, one item read for each, take at most half of the App's
GraphQL points. The points are those the reader's own queries cost
(test_facts_budget_repository.py), not a guess."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

# What GitHub's `rate_limit` answers for this App's installation (the
# maintainer's answer on #2027). Not GitHub's general 5,000.
POINTS_AN_HOUR = 10000
REPOSITORIES, WHOLE_READS, EVENTS = 30, 6, 100


def reader():
    """test_facts_budget_repository.py: its reader, its busy repository."""
    assert (ROOT / "scripts/facts.py").exists(), "scripts/facts.py is not there: nothing reads an item's facts"
    import test_facts_budget_repository
    return test_facts_budget_repository


def an_hour(whole, item):
    return REPOSITORIES * (WHOLE_READS * whole + EVENTS * item)


def test_c11_thirty_repositories_take_half_the_hour_at_most():
    repository = reader()
    mod, world = repository.facts(), repository.busy()
    found = mod.read_repository(repository.REPO, world.gh, repository.NOW)
    whole, items = world.points, []
    for number in found:
        world.points = 0
        mod.read_item(repository.REPO, number, world.gh, repository.NOW)
        items.append(world.points)
    spent = an_hour(whole, max(items))
    assert spent <= POINTS_AN_HOUR / 2, f"{spent} points: {whole} for a repository, {max(items)} for an item"
    assert world.rest == []


def test_c11_the_most_the_reader_may_cost_still_fits():
    """A repository at the most its contract allows, an item at its 1."""
    repository = reader()
    assert an_hour(repository.MOST, 1) == 4980 <= POINTS_AN_HOUR / 2
    # One point more for each whole read would not.
    assert an_hour(repository.MOST + 1, 1) > POINTS_AN_HOUR / 2
