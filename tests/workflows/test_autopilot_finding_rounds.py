"""#1345: what the review or G6 finds at the end, when the autopilot can fix
it, starts a fix round within the pull request's rounds, instead of a
person's merge: G7 (auto-merge.yml's `decide` step) sorts its refusal with
autopilot.py `fixable_refusal`, and `refusal-fix` writes the finding on the
pull request's board once per head and asks for the continue, whose
next-step answers `fix`; a criterion whose test no required check runs is
told which test and which checks exist (C4). A description changed after
the review asks for a review of the same head, once per change (C5)."""
import importlib.util
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"
HEAD, NEWER = "h" * 40, "n" * 40


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("autopilot_1345_rounds", "autopilot.py")


@pytest.fixture()
def wt(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("waiting_1345_rounds", "waiting.py")


def need(mod, *names):
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def state(**pr):
    return {"issue": {"state": "OPEN", "labels": []}, "lane": "x", "round": pr.pop("rnd", 1), "rounds": 3,
            "pr": dict({"number": 9, "author_is_bot": True, "draft": False, "merge": "clean", "head": HEAD, "labels": ["autopilot"]}, **pr)}


class Writes:
    def __init__(self, ap, monkeypatch):
        self.calls, self.boards = [], []
        monkeypatch.setattr(ap, "gh", lambda *a, **k: self.calls.append(a) or "")
        monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: self.boards.append(k))

    def continues(self):
        return [c for c in self.calls if c[:2] == ("issue", "edit") and "autopilot:continue" in c]


# C3: a criterion not found met, or a description that does not match: a fix round.

def test_the_refusal_is_sorted_into_what_a_round_can_fix(ap):
    need(ap, "fixable_refusal")
    assert ap.fixable_refusal("the review does not find C1, C3 met (G6)") == "criteria"
    assert ap.fixable_refusal("the description does not match the code") == "description"
    assert ap.fixable_refusal("C2: no required check runs `tests/test_x.py` (G6)") == "untested"
    assert ap.fixable_refusal("C2: `unit / Unit` is not a required check (G6)") == "untested"
    # Anything else stays a person's.
    for why in ("risk high is above the lane's medium", "the review is blocking", "the description changed after the review",
                "the issue is marked Critical: a person merges it", "the review has not judged the acceptance criteria at this head (G6)",
                "C1: `unit / Unit` concluded failure at the head (G6)", ""):
        assert ap.fixable_refusal(why) == "", why


def test_refusal_fix_asks_for_one_round_per_head(ap, monkeypatch):
    need(ap, "refusal_fix_apply")
    w = Writes(ap, monkeypatch)
    why = "the review does not find C1 met (G6)"
    assert ap.refusal_fix_apply(REPO, 9, HEAD, why, {"rounds": 1}, 7, [], cap=3) == "asked"
    assert w.continues() == [("issue", "edit", "7", "--repo", REPO, "--add-label", "autopilot:continue")]
    board = w.boards[-1]
    assert (board["refusal_fix_head"], board["refusal_fix_kind"], board["refusal_fix_why"], board["refusal_fix_rounds"]) == (HEAD, "criteria", why, 1)
    # The decision runs again at the same head before the round: still asked, nothing more.
    asked = {"rounds": 1, "refusal_fix_head": HEAD, "refusal_fix_kind": "criteria", "refusal_fix_rounds": 1}
    assert ap.refusal_fix_apply(REPO, 9, HEAD, why, asked, 7, [], cap=3) == "asked"
    assert len(w.continues()) == 1 and len(w.boards) == 1
    # The round ran and the head is the same: a person, as today.
    assert ap.refusal_fix_apply(REPO, 9, HEAD, why, dict(asked, rounds=2), 7, [], cap=3) == ""
    # A new head: a new round.
    assert ap.refusal_fix_apply(REPO, 9, NEWER, why, dict(asked, rounds=2), 7, [], cap=3) == "asked"
    # The rounds spent: a person, as today.
    assert ap.refusal_fix_apply(REPO, 9, NEWER, why, {"rounds": 3}, 7, [], cap=3) == ""
    # A refusal no round fixes: a person.
    assert ap.refusal_fix_apply(REPO, 9, NEWER, "the review is blocking", {}, 7, [], cap=3) == ""


def test_the_description_that_does_not_match_gets_its_round(ap, monkeypatch):
    w = Writes(ap, monkeypatch)
    assert ap.refusal_fix_apply(REPO, 9, HEAD, "the description does not match the code", {}, 7, [], cap=3) == "asked"
    assert w.boards[-1]["refusal_fix_kind"] == "description"


def test_next_step_answers_fix_at_the_refused_head(ap):
    step_ = ap.next_step(state(refusal_fix_head=HEAD))
    assert (step_["action"], step_["as"]) == ("fix", "fix") and "G7" in step_["why"]
    assert ap.next_step(state(refusal_fix_head=HEAD, rnd=4))["for"] == "claim"
    assert ap.next_step(state(refusal_fix_head=NEWER))["action"] != "fix"


def test_the_round_is_told_the_finding(ap):
    why = "the review does not find C1 met (G6)"
    fix = ap.prompt_fix(REPO, 9, 1, 3, refusal={"kind": "criteria", "why": why})
    assert why in fix and "found blocking or major points" not in fix
    desc = ap.prompt_fix(REPO, 9, 1, 3, refusal={"kind": "description", "why": "the description does not match the code"})
    assert "describe <file>" in desc


def test_the_decision_asks_for_the_round_before_a_person():
    run = step("auto-merge.yml", "autopilot", job="decide")["run"]
    tail = run[run.index('if why=$(python3 "$RUNNER_TEMP/central/scripts/autopilot.py" decide); then'):]
    other = tail[tail.index("else"):]
    assert "autopilot.py\" refusal-fix" in other
    assert other.index("refusal-fix") < other.index('person "$why"')


def test_the_board_waits_on_the_round(wt):
    rc = wt._receipts()

    def item(board, head=HEAD):
        return {"__typename": "PullRequest", "number": 9, "title": "t", "url": f"https://github.com/{REPO}/pull/9", "isDraft": False, "state": "OPEN",
                "body": "b", "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]},
                "repository": {"nameWithOwner": REPO, "name": "r", "isPrivate": False}, "reviewThreads": {"nodes": []},
                "comments": {"nodes": [{"author": {"login": BOT}, "body": f"{rc.BOARD}\nrows\n" + rc.state_block(board)}]},
                "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": "SUCCESS", "contexts": {"nodes": []}}}}]},
                "closingIssuesReferences": {"nodes": [{"number": 7, "repository": {"nameWithOwner": REPO}, "labels": {"nodes": [{"name": "accepted"}]}}]}}

    asked = {"refusal_fix_head": HEAD, "refusal_fix_kind": "criteria", "refusal_fix_rounds": 1, "rounds": 1,
             "person_merges": "older", "person_merges_head": NEWER}
    assert wt.blocker(item(asked), rounds=3) == (wt.FIX_ROUND, wt.AUTOPILOT)
    # The cap lowered since: the maintainer.
    assert wt.blocker(item(dict(asked, rounds=3, refusal_fix_rounds=3)), rounds=3) == (wt.ROUNDS_SPENT, wt.MAINTAINER)
    # Its round ran at this head: the decision's own again.
    assert wt.blocker(item(dict(asked, rounds=2)), rounds=3) != (wt.FIX_ROUND, wt.AUTOPILOT)
    assert wt.blocker(item(asked, head=NEWER), rounds=3) != (wt.FIX_ROUND, wt.AUTOPILOT)


def test_the_continue_reads_the_finding_from_the_board(ap):
    board = {"refusal_fix_head": HEAD, "refusal_fix_kind": "criteria", "refusal_fix_why": "the review does not find C1 met (G6)"}
    assert ap.refusal_of(board, HEAD) == {"kind": "criteria", "why": "the review does not find C1 met (G6)"}
    assert ap.refusal_of(board, NEWER) is None
    what = step("autopilot.yml", "what", job="prep")["run"]
    assert "refusal_fix_head: $refusal_fix_head" in what
