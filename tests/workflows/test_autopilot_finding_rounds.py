"""#1345: what the review or G6 finds at the end, when the autopilot can fix
it, starts a fix round within the pull request's rounds, instead of a
person's merge: G7 (auto-merge.yml's `decide` step) sorts its refusal with
autopilot.py `fixable_refusal`, and `refusal-fix` writes the finding on the
pull request's board once per head and asks for the continue, whose
next-step answers `fix`; a criterion whose test no required check runs is
told which test and which checks exist (C4). A description changed after
the review asks for a full review of it, once per change (C5)."""
import datetime
import importlib.util
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import run, step  # noqa: E402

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


# #2081: the continue the ask starts is a run, never in `rounds`: a round that
# pushed nothing is known by when the last round started, and by its end.

WHY = "the review does not find C1 met (G6)"
EARLIER, LATER = "2026-12-18T08:00:00Z", "2026-12-19T08:00:00Z"
NO_PUSH = {"rounds": 1, "refusal_fix_head": HEAD, "refusal_fix_kind": "criteria", "refusal_fix_rounds": 1,
           "refusal_fix_started": EARLIER, "round_started": LATER}


def still_to_come():
    """Boards, asked at HEAD, whose round did not end yet, by what they say."""
    at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"not started": dict(NO_PUSH, round_started=EARLIER),
            "under way": dict(NO_PUSH, round_running={"run": 1, "url": "u", "at": at}),
            "lost": dict(NO_PUSH, lost_round={"url": "u", "count": 1}),
            "sent back after a silent end": dict(NO_PUSH, silent_retry=HEAD),
            "asked before the board kept it": {k: v for k, v in NO_PUSH.items() if k != "refusal_fix_started"}}


def test_the_ask_keeps_when_the_last_round_had_started(ap, monkeypatch):
    w = Writes(ap, monkeypatch)
    for board, kept in (({"rounds": 1}, ""), ({"rounds": 1, "round_started": EARLIER}, EARLIER)):
        assert ap.refusal_fix_apply(REPO, 9, HEAD, WHY, board, 7, [], cap=3) == "asked"
        assert w.boards[-1]["refusal_fix_started"] == kept
        # The board as the ask left it: its round is still to come.
        assert ap.refusal_fix_apply(REPO, 9, HEAD, WHY, {**board, **w.boards[-1]}, 7, [], cap=3) == "asked"


def test_a_round_that_ran_and_pushed_nothing_is_over(ap, monkeypatch):
    w = Writes(ap, monkeypatch)
    for board in (NO_PUSH, dict(NO_PUSH, refusal_fix_started=""), dict(NO_PUSH, silent_retry=NEWER)):
        assert ap.refusal_fix_apply(REPO, 9, HEAD, WHY, board, 7, ["autopilot:continue"], cap=3) == "", board
    # Nothing more is asked at that head for it; a new head has its round.
    assert not w.calls and not w.boards
    assert ap.refusal_fix_apply(REPO, 9, NEWER, WHY, NO_PUSH, 7, [], cap=3) == "asked"
    assert w.boards[-1]["refusal_fix_started"] == LATER


def test_a_round_that_did_not_end_is_still_to_come(ap, monkeypatch):
    w = Writes(ap, monkeypatch)
    for what, board in still_to_come().items():
        assert ap.refusal_fix_apply(REPO, 9, HEAD, WHY, board, 7, [], cap=3) == "asked", what
    assert not w.calls and not w.boards


def test_the_sweep_takes_no_decision_again_for_a_round_asked_at_the_head(ap):
    # A round the infrastructure ended is started again from the issue's board:
    # meanwhile the pull request's board reads as a round that ran, and the
    # sweep itself does not ask its decision at that head for it.
    green = {"isDraft": False, "headRefOid": HEAD, "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": "SUCCESS", "contexts": {
        "pageInfo": {"hasNextPage": False}, "nodes": [{"__typename": "CheckRun", "name": "unit / Unit", "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}
    assert ap.decision_rerun(green, NO_PUSH, "a" * 40)[0] == ""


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


# The organisation's scripts the decide step calls, as fakes that record
# their call (the script, its arguments, WHY and GH_TOKEN) and answer as
# the test says: `decide` refuses with FAKE_WHY, `refusal-fix` and
# `rereview` exit FAKE_REFUSAL_FIX and FAKE_REREVIEW.
FAKE = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([os.path.basename(__file__), *sys.argv[1:], "WHY=" + os.environ.get("WHY", ""),
                        "GH_TOKEN=" + os.environ.get("GH_TOKEN", "")]) + "\\n")
sub = sys.argv[1] if len(sys.argv) > 1 else ""
if os.path.basename(__file__) == "autopilot.py":
    if sub == "decide":
        print(os.environ["FAKE_WHY"])
        sys.exit(1)
    if sub == "lane":
        print("x")
    if sub == "refusal-fix":
        sys.exit(int(os.environ.get("FAKE_REFUSAL_FIX", "1")))
    if sub == "rereview":
        sys.exit(int(os.environ.get("FAKE_REREVIEW", "1")))
"""


def decide(tmp_path, why, refusal_fix=1, rereview=1, round_token="round-token", mismatch="false"):
    """Run auto-merge.yml's decide step for an autopilot pull request whose
    decision refuses with WHY; the scripts it calls in the organisation's
    checkout are fakes (FAKE). [(script, args...)] of their calls, in order."""
    scripts = tmp_path / "temp" / "central" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("autopilot.py", "receipts.py", "merge-method.py", "credits.py", "repro-lane.py"):
        (scripts / name).write_text(FAKE, encoding="utf-8")
    s = step("auto-merge.yml", "autopilot", job="decide")
    ran = run(s, tmp_path, central=False,
              stubs={"gh": 'case "$*" in *closingIssuesReferences*) echo 7 ;; esac', "git": ":", "yq": ":", "sleep": ":"},
              env={"LABELS": "autopilot", "AUTHOR": BOT, "DX_BOT_LOGIN": BOT, "PR": "9", "HEAD": HEAD, "BASE": "b" * 40,
                   "BASE_REF": "main", "TITLE": "feat: x", "GH_TOKEN": "bot-token", "CHECKS_TOKEN": "checks-token",
                   "ROUND_TOKEN": round_token, "DESCRIPTION_MISMATCH": mismatch, "REPRO_RUN": "", "REPRO_RUN_ISSUE": "",
                   "FAKE_WHY": why, "FAKE_REFUSAL_FIX": str(refusal_fix), "FAKE_REREVIEW": str(rereview)})
    assert ran.code == 0, ran.stderr
    return [c for c in ran.calls if c[0] in ("autopilot.py", "merge-method.py") and c[1] not in ("lane",)]


def test_the_decision_asks_for_the_round_before_a_person(tmp_path):
    why = "the review does not find C1 met (G6)"
    # The round is asked for, with the round's token: no person.
    calls = decide(tmp_path / "asked", why, refusal_fix=0)
    assert [c[:2] for c in calls] == [["autopilot.py", "decide"], ["autopilot.py", "refusal-fix"]]
    assert calls[1][2:] == [f"WHY={why}", "GH_TOKEN=round-token"]
    # No round (spent, or nothing a round fixes): a person, after the ask.
    calls = decide(tmp_path / "person", why, refusal_fix=1)
    assert [c[:2] for c in calls] == [["autopilot.py", "decide"], ["autopilot.py", "refusal-fix"], ["merge-method.py", "person"]]
    assert calls[2][2] == f"WHY={why}"
    # Without the round's token, a person, as before.
    calls = decide(tmp_path / "token", why, refusal_fix=0, round_token="")
    assert [c[:2] for c in calls] == [["autopilot.py", "decide"], ["merge-method.py", "person"]]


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


def test_the_board_says_the_round_is_over_when_the_decision_does(wt):
    def said(board):
        item = {"number": 9, "isDraft": False, "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]},
                "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": "SUCCESS"}}}]}}
        wt.board_of = lambda item, read_all=None: (dict(board), True)
        return wt.blocker(item, rounds=3)

    assert said(NO_PUSH) == ("a person's merge", wt.MAINTAINER)
    for what, board in still_to_come().items():
        assert said(board) == (wt.FIX_ROUND, wt.AUTOPILOT), what


def test_the_continue_reads_the_finding_from_the_board(ap):
    board = {"refusal_fix_head": HEAD, "refusal_fix_kind": "criteria", "refusal_fix_why": "the review does not find C1 met (G6)"}
    assert ap.refusal_of(board, HEAD) == {"kind": "criteria", "why": "the review does not find C1 met (G6)"}
    assert ap.refusal_of(board, NEWER) is None
    what = step("autopilot.yml", "what", job="prep")["run"]
    assert "refusal_fix_head: $refusal_fix_head" in what


# C4: a criterion whose test no required check runs: the round is told which test and which checks.

ISSUE = """### Spec: tests

- C1 → tests/test_a.py
- C2 → e2e/flow.spec.ts
"""
DECL = {"tests": [{"paths": ["tests/**"], "check": "unit / Unit"}]}


def test_the_untested_criteria_name_their_test_and_its_check(ap):
    need(ap, "untested_of")
    got = ap.untested_of(ISSUE, DECL, "feat", ["unit / Unit", "conventions / Conventions"])
    assert got == [{"id": "C2", "test": "e2e/flow.spec.ts", "check": ""}]
    # A test mapped to a check the base does not require.
    got = ap.untested_of(ISSUE, DECL, "feat", ["conventions / Conventions"])
    assert {"id": "C1", "test": "tests/test_a.py", "check": "unit / Unit"} in got


def test_refusal_fix_keeps_the_test_and_the_checks_for_the_round(ap, tmp_path, monkeypatch):
    need(ap, "refusal_extra")
    import json
    (tmp_path / "body.md").write_text(ISSUE, encoding="utf-8")
    (tmp_path / "head-checks").write_text("\n".join(json.dumps(r) for r in (
        {"name": "unit / Unit", "status": "completed", "conclusion": "success", "id": 1, "check_suite": {"id": 5}},
        {"name": "e2e / Playwright", "status": "completed", "conclusion": "success", "id": 2, "check_suite": {"id": 6}})), encoding="utf-8")
    (tmp_path / "required").write_text(json.dumps({"type": "required_status_checks", "parameters": {
        "required_status_checks": [{"context": "unit / Unit"}]}}), encoding="utf-8")
    (tmp_path / "runs").write_text("", encoding="utf-8")
    (tmp_path / "policy.yml").write_text("test-first:\n  tests:\n    - paths: ['tests/**']\n      check: unit / Unit\n", encoding="utf-8")
    env = {"BODY": str(tmp_path / "body.md"), "HEAD_CHECKS": str(tmp_path / "head-checks"), "REQUIRED_CHECKS": str(tmp_path / "required"),
           "HEAD_RUNS": str(tmp_path / "runs"), "TEST_FIRST_POLICY": str(tmp_path / "policy.yml"), "TITLE": "feat: x", "HEAD": HEAD}
    extra = ap.refusal_extra("C2: no required check runs `e2e/flow.spec.ts` (G6)", env, "o/unlisted")
    assert extra["refusal_fix_untested"] == [{"id": "C2", "test": "e2e/flow.spec.ts", "check": ""}]
    assert extra["refusal_fix_required"] == ["unit / Unit"]
    assert extra["refusal_fix_checks"] == ["e2e / Playwright", "unit / Unit"]


def test_the_round_is_told_which_test_and_which_checks_exist(ap):
    refusal = {"kind": "untested", "why": "C2: no required check runs `e2e/flow.spec.ts` (G6)",
               "untested": [{"id": "C2", "test": "e2e/flow.spec.ts", "check": ""}],
               "required": ["unit / Unit"], "checks": ["e2e / Playwright", "unit / Unit"]}
    fix = ap.prompt_fix(REPO, 9, 1, 3, refusal=refusal)
    for want in ("C2", "`e2e/flow.spec.ts`", "`unit / Unit`", "`e2e / Playwright`", "test-first:", "required"):
        assert want in fix, want
    assert "found blocking or major points" not in fix


# C5: a description changed after the review asks for a full review of it, once per change.

def test_the_review_of_a_changed_description_is_full_and_reads_the_edits_body():
    # claude-review.yml's real outcome: on a head it already reviewed, a run
    # with no review:full reuses the verdict and never reads the new text
    # (why a re-run of its job could not, #1345 C5); with the label, read
    # live, it is a full review, and the text it reads is the event's body,
    # so an edit made after the label brings a review of the new text.
    rc = load("review_count_1345", "review-count.py")
    facts = {"last": HEAD, "head": HEAD, "has_verdict": True, "settled": 0, "count": 1, "max": 5, "spent": 1, "ceiling": 20}
    assert rc.mode(dict(facts, full=False)) == "reuse"
    assert rc.mode(dict(facts, full=True)) == "full"
    review = (ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8")
    assert "FULL_LABEL=$(gh pr view" in review and 'index("review:full")' in review
    assert "BODY: ${{ github.event.pull_request.body }}" in review
    # The edit's run waits on an older run's verdict only without the label.
    assert 'if [ "$ACTION" = edited ] && [ "$FULL_LABEL" != true ]' in review


def test_rereview_asks_for_a_full_review_then_edits_the_body_once_per_change(ap, monkeypatch):
    need(ap, "rereview_apply", "rereview_body")
    calls, boards, bodies = [], [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: boards.append(k))
    monkeypatch.setattr(ap, "set_body", lambda repo, pr, body: calls.append(("body",)) or bodies.append(body))
    assert ap.rereview_apply(REPO, 9, HEAD, "new text", {}) is True
    # review:full first, then the edit that fires `pull_request: edited`.
    assert calls[-2:] == [("pr", "edit", "9", "--repo", REPO, "--add-label", "review:full"), ("body",)]
    assert bodies[-1] != "new text" and ap.REREVIEW_MARK in bodies[-1] and "new text" in bodies[-1]
    key = boards[-1]["rereview"]
    # Its own edit is the same change: a refusal on it is a person's.
    assert ap.rereview_apply(REPO, 9, HEAD, bodies[-1], {"rereview": key}) is False
    assert ap.rereview_apply(REPO, 9, HEAD, "new text\r\n", {"rereview": key}) is False
    # Another change of the same head: asked again, the mark taken off so the body changes.
    assert ap.rereview_apply(REPO, 9, HEAD, ap.REREVIEW_MARK + "\nnewer text", {"rereview": key}) is True
    assert bodies[-1].rstrip() == "newer text"
    # Another head: asked again.
    assert ap.rereview_apply(REPO, 9, NEWER, "new text", {"rereview": key}) is True


def test_rereview_that_cannot_write_is_a_persons(ap, monkeypatch):
    def gh(*a, **k):
        if "--add-label" in a:
            raise RuntimeError("HTTP 403")
        return ""
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "set_board", lambda *a, **k: None)
    monkeypatch.setattr(ap, "set_body", lambda *a, **k: pytest.fail("no edit without review:full"))
    with pytest.raises(RuntimeError):
        ap.rereview_apply(REPO, 9, HEAD, "new text", {})


def test_the_decision_asks_for_the_review_with_a_token_for_that_alone():
    import yaml
    am = yaml.safe_load((ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8"))
    steps_ = am["jobs"]["decide"]["steps"]
    token = next(s for s in steps_ if s.get("id") == "round-bot")
    # No job is re-run (#1345 C5): issues and pull requests, no actions.
    assert token["with"]["permission-pull-requests"] == "write" and token["with"]["permission-issues"] == "write"
    assert "permission-actions" not in token["with"]
    assert "autopilot" in token["if"] and "DX_BOT_LOGIN" in token["if"]
    auto = next(s for s in steps_ if s.get("id") == "autopilot")
    assert auto["env"]["ROUND_TOKEN"] == "${{ steps.round-bot.outputs.token }}"
    # The round's token for those calls alone (#1391 C8, C10: and respec,
    # evidence-stop; #1421: the review asked again for a missing second
    # review, widening-stop and accept-ask).
    assert auto["run"].count("$ROUND_TOKEN") == 7


def test_a_description_changed_after_the_review_asks_for_the_review_again(tmp_path):
    changed = "the description changed after the review"
    # A mismatch the review did not write (the text edited after it) is a changed description.
    calls = decide(tmp_path / "asked", "the description does not match the code", rereview=0, mismatch="false")
    assert [c[:2] for c in calls] == [["autopilot.py", "decide"], ["autopilot.py", "refusal-fix"], ["autopilot.py", "rereview"]]
    assert calls[1][2] == f"WHY={changed}" and calls[2][-1] == "GH_TOKEN=round-token"
    # The review not asked again: a person, after the ask.
    calls = decide(tmp_path / "person", changed, rereview=1)
    assert [c[:2] for c in calls][-2:] == [["autopilot.py", "rereview"], ["merge-method.py", "person"]]
    assert calls[-1][2] == f"WHY={changed}"
    # Any other refusal never asks for the review.
    calls = decide(tmp_path / "other", "the review is blocking")
    assert "rereview" not in [c[1] for c in calls] and calls[-1][:2] == ["merge-method.py", "person"]
