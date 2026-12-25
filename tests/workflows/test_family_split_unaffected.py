"""#1369 C2: given a family of four where two are affected, when it is
split, then the other two are listed with the reason and no issue opens
there.

scripts/split.py's functions with stand-ins for GitHub: `check` holds a
statement that says every repository of the family once, and refuses one
that leaves a repository out, names one twice or gives no reason; the
record and the parent's board list the two not affected with their reason;
`open_parts` opens no issue in them."""
import importlib.util
import json

from split_fx import requires, family, family_prd, github, offer_and_use
from steps import ROOT

spec = importlib.util.spec_from_file_location("split_fam_c2", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

FAMILY = family("o/lib", "o/app", "o/docs", "o/cli")
BODY = family_prd(2)
IDS = ["C1", "C2"]


def test_the_two_not_affected_are_listed_with_their_reason_and_get_no_issue():
    requires(split, "check", "family", "own")
    proposal = offer_and_use(others=("o/docs", "o/cli"))
    assert split.check(proposal, IDS, family=FAMILY, own="o/app") == []
    io, calls, boards, made = github()
    rec = split.open_parts(io, "o/app", 7, {"title": "feat: one date format", "body": BODY}, proposal)
    assert {m["repo"] for m in made.values()} == {"o/lib", "o/app"}
    assert not [c for c in calls if c[1] in ("o/docs", "o/cli")]
    out = {c["repo"]: c for c in rec["candidates"]}
    assert set(out) == {"o/lib", "o/app", "o/docs", "o/cli"}
    assert out["o/docs"] == {"repo": "o/docs", "affected": False, "why": "o/docs shows no date"}
    assert out["o/lib"]["affected"] is True and out["o/lib"]["by"]
    text = split.board_section(rec)
    for repo in ("o/docs", "o/cli"):
        assert f"`{repo}`" in text and f"{repo} shows no date" in text
    # On the board before the first part opens, with the contracts.
    assert boards[0]["candidates"] == rec["candidates"]


def test_a_statement_that_misses_or_repeats_a_repository_or_gives_no_reason_is_refused():
    requires(split, "check", "family", "own")
    proposal = offer_and_use(others=("o/docs",))
    assert "o/cli is not said affected or not" in split.check(proposal, IDS, family=FAMILY, own="o/app")
    proposal = offer_and_use(others=("o/docs", "o/cli", "o/cli"))
    assert "o/cli is listed twice" in split.check(proposal, IDS, family=FAMILY, own="o/app")
    proposal = offer_and_use(others=("o/docs", "o/cli", "x/other"))
    assert "x/other is no repository of the family" in split.check(proposal, IDS, family=FAMILY, own="o/app")
    proposal = offer_and_use(others=("o/docs", "o/cli"))
    proposal["repositories"][2]["why"] = " "
    assert "o/docs is not affected and the answer does not say why" in split.check(proposal, IDS, family=FAMILY, own="o/app")
    proposal = offer_and_use(others=("o/docs", "o/cli"))
    proposal["parts"][0]["repo"] = "o/docs"
    reasons = split.check(proposal, IDS, family=FAMILY, own="o/app")
    assert any("o/docs is not one the PRD affects" in r for r in reasons) and "o/lib is affected and has no part" in reasons


def test_only_its_own_repository_affected_and_small_is_coded_whole_with_the_statement():
    requires(split, "verdict", "family", "own")
    answer = {"repositories": [{"repo": "o/app", "affected": True, "by": "its pages"}]
              + [{"repo": r, "affected": False, "why": f"{r} shows no date"} for r in ("o/lib", "o/docs", "o/cli")],
              "parts": [{"id": "P1", "repo": "o/app", "title": "t", "slice": "s", "criteria": IDS, "depends_on": [], "offers": [], "uses": []}],
              "contracts": [], "carrier": "P1", "flow_test": "tests/test_flow.py"}
    got = split.verdict(json.dumps(answer), IDS, 0, family=FAMILY, own="o/app")
    assert got["verdict"] == "whole" and len(got["candidates"]) == 4 and not got["reasons"]
    text = split.board_section({"decided": "whole", "why": got["why"], "candidates": got["candidates"]})
    assert "coded whole" in text and "o/cli shows no date" in text
