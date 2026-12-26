"""#1369 C1: given a family of two where one uses a function of the other,
and a PRD that changes it, when it is split, then both have a part, and the
one that offers it blocks the other.

scripts/split.py's functions with the family as candidates and stand-ins
for GitHub: `needs` answers `family` for a small PRD, `check` holds the
proposal and refuses one whose user does not wait on the owner, and
`open_parts` opens one part in each repository, the user's "blocked by" the
owner's, across repositories."""
import importlib.util

from split_fx import requires, family, family_prd, github, offer_and_use
from steps import ROOT

spec = importlib.util.spec_from_file_location("split_fam_c1", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

FAMILY = family("o/lib", "o/app")
BODY = family_prd(2)


def test_a_small_prd_of_a_family_is_split_among_its_repositories():
    requires(split, "needs", "family")
    assert split.needs(BODY, "Feature", "", {}, family=FAMILY)[0] == "family"
    # A family of one, or none, is as today: two criteria are coded whole.
    assert split.needs(BODY, "Feature", "", {}, family=family("o/app"))[0] == "whole"
    assert split.needs(BODY, "Feature", "", {})[0] == "whole"
    # A part is never split again; a hand-written Repositories goes on as today.
    assert split.needs(BODY, "Feature", "o/app#1", {}, family=FAMILY)[0] == "skip"


def test_both_have_a_part_and_the_one_that_offers_it_blocks_the_other():
    requires(split, "check", "family", "own")
    proposal = offer_and_use()
    assert split.check(proposal, ["C1", "C2"], family=FAMILY, own="o/app") == []
    io, calls, _, made = github()
    rec = split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": BODY}, proposal)
    rows = {r["part"]: r for r in rec["parts"]}
    assert rows["P1"]["repo"] == "o/lib" and rows["P2"]["repo"] == "o/app"
    lib, app = rows["P1"]["key"], rows["P2"]["key"]
    assert lib.startswith("o/lib#") and app.startswith("o/app#") and set(made) == {lib, app}
    # The one that offers it opens first and blocks the one that uses it.
    assert rows["P2"]["depends_on"] == [lib]
    assert ("block", app, lib) in calls
    assert [c[1] for c in calls if c[0] == "create"] == ["o/lib", "o/app"]
    # Both are sub-issues of the parent, wherever they are.
    assert {(c[1], c[2]) for c in calls if c[0] == "link"} == {("o/lib", rows["P1"]["number"]), ("o/app", rows["P2"]["number"])}
    assert next(c for c in rec["contracts"] if c["name"] == "fmt_date")["owner"] == lib


def test_a_user_that_does_not_wait_on_the_owner_is_refused():
    requires(split, "check", "family", "own")
    proposal = offer_and_use()
    proposal["parts"][1]["depends_on"] = []
    reasons = split.check(proposal, ["C1", "C2"], family=FAMILY, own="o/app")
    assert any("P2 uses fmt_date" in r and "P1" in r for r in reasons), reasons


def test_a_contract_of_the_carrier_that_another_part_uses_says_to_move_it():
    # Review of #1700: the carrier merges last, so a part cannot wait on
    # it; the refusal says to move the contract, not two rules at odds.
    requires(split, "check", "family", "own")
    proposal = offer_and_use()
    proposal["carrier"] = "P1"
    proposal["parts"][1]["depends_on"] = []
    reasons = split.check(proposal, ["C1", "C2"], family=FAMILY, own="o/app")
    assert any("a contract of the carrier P1" in r and "move fmt_date to a part other than the carrier" in r for r in reasons), reasons
    assert not any("does not depend on it" in r for r in reasons), reasons
