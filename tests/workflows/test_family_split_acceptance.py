"""#1369 C3: given a parent accepted by someone who decides in both
repositories, when the parts open, then neither asks for another
acceptance; given one where they do not decide, then its maintainer is
asked.

Two sides: scripts/autonomy.py's delegated lane, which now asks, for a part
in another repository than its parent's, whether the person who accepted
the parent decides there (`deciders.py may accepted`, read through an
injected reader); and scripts/split.py's `open_parts`, which labels such a
part `awaiting-acceptance` and asks that repository's deciders once."""
import importlib.util

from split_fx import requires, family, family_prd, github, offer_and_use
from steps import ROOT


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


split = load("split_fam_c3", "split.py")
autonomy = load("autonomy_fam_c3", "autonomy.py")
LANE = {"origin": {"parent": True}}


def part(repo_of_parent="o/app"):
    """A part as ISSUE_QUERY reads it: opened by dilux-bot, linked to a
    parent `boss` accepted, never edited after."""
    return {"number": 21, "authorAssociation": "NONE", "author": {"login": "dilux-bot"}, "lastEditedAt": None,
            "labels": {"nodes": []}, "userContentEdits": {"nodes": []},
            "timelineItems": {"nodes": [{"__typename": "ParentIssueAddedEvent", "createdAt": "2026-12-01T10:00:00Z"}]},
            "parent": {"number": 7, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": repo_of_parent},
                       "labels": {"nodes": [{"name": "accepted"}]},
                       "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                                    "actor": {"__typename": "User", "login": "boss"}}]}}}


def accepts(issue, repository, decides):
    requires(autonomy, "delegated_accepts", "may_accept")
    asked = []

    def may(repo, who, number):
        asked.append((repo, who, number))
        if decides is None:
            raise RuntimeError("HTTP 502")
        return decides
    return autonomy.delegated_accepts("delegated", LANE, issue, repository, may), asked


def test_the_lane_accepts_a_part_elsewhere_when_the_acceptor_decides_there():
    (ok, why), asked = accepts(part(), "o/lib", True)
    assert ok and "boss" in why
    assert asked == [("o/lib", "boss", 21)]


def test_the_lane_refuses_it_when_the_acceptor_does_not_decide_there_or_it_cannot_be_read():
    (ok, why), _ = accepts(part(), "o/lib", False)
    assert not ok and "boss" in why and "o/lib" in why and "accepted" in why
    (ok, why), _ = accepts(part(), "o/lib", None)
    assert not ok and "could not be read" in why


def test_a_part_in_its_parents_repository_asks_nothing():
    (ok, _), asked = accepts(part("o/lib"), "o/lib", False)
    assert ok and asked == []


def test_the_parts_open_with_no_second_acceptance_where_the_acceptor_decides():
    requires(split, "open_parts", "acceptor")
    io, calls, _, made = github(accepts=lambda repo, n: True)
    rec = split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": family_prd(2)}, offer_and_use())
    assert not [c for c in calls if c[0] == "ask"]
    assert all(not m["labels"] for m in made.values())
    assert all(not r.get("acceptance") for r in rec["parts"])


def test_the_part_where_the_acceptor_does_not_decide_asks_its_maintainer_once():
    requires(split, "open_parts", "acceptor")
    io, calls, _, made = github(accepts=lambda repo, n: repo == "o/app")
    rec = split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": family_prd(2)}, offer_and_use())
    lib = next(r for r in rec["parts"] if r["repo"] == "o/lib")
    assert [c for c in calls if c[0] == "ask"] == [("ask", "o/lib", lib["number"])]
    assert made[lib["key"]]["labels"] == ["awaiting-acceptance"]
    assert lib["acceptance"] == "asked"
    # A read that fails is not a yes: that part waits too.
    io, calls, _, _ = github(accepts=lambda repo, n: None if repo == "o/lib" else True)
    split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": family_prd(2)}, offer_and_use())
    assert [c[1] for c in calls if c[0] == "ask"] == ["o/lib"]


def test_the_parts_acceptance_is_read_with_its_number_as_the_lane_reads_it():
    # Review of #1700: deciders.py decides from the issue's files, so the
    # open-time read takes the part's number, as the lane's does.
    requires(split, "open_parts", "acceptor")
    asked = []

    def accepts(repo, n):
        asked.append((repo, n))
        return n != 21  # who decides depends on the part read
    io, calls, _, made = github(accepts=accepts)
    rec = split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": family_prd(2)}, offer_and_use())
    lib = next(r for r in rec["parts"] if r["repo"] == "o/lib")
    assert asked == [("o/lib", lib["number"])] and lib["number"] == 21
    assert [c for c in calls if c[0] == "ask"] == [("ask", "o/lib", 21)]


def test_the_ask_names_the_part_and_who_decides_there():
    requires(split, "acceptance_wait")
    wait = split.acceptance_wait("o/lib", 21, "boss")
    assert "https://github.com/o/lib/issues/21" in wait["what"] and "`accepted`" in wait["what"] and "@​boss" in wait["what"]


def test_a_part_a_person_accepts_in_a_family_repository_is_not_split_again():
    # Review of #1700: the part waits on `awaiting-acceptance` and that
    # repository's decider accepts it; the lane is theirs, not the
    # delegated one, so no PARENT is given. Its body still says what it is
    # a part of, and it is never split again.
    requires(split, "needs", "family")
    requires(split, "part_of")
    fam = family("o/lib", "o/app")
    body = split.part_body(family_prd(2), offer_and_use(), "P1", "o/app#7", (), "o/app")
    decide, why = split.needs(body, "Feature", "", {}, split.limits(), fam)
    assert decide == "skip" and "o/app#7" in why, (decide, why)
    extra = split.extra_body(family_prd(2), ["C1"], "o/app#7", 3)
    assert split.needs(extra, "Feature", "", {}, split.limits(), fam)[0] == "skip"
    # A PRD of its own is still split among the family.
    assert split.needs(family_prd(2), "Feature", "", {}, split.limits(), fam)[0] == "family"
