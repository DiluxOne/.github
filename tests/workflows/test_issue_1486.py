"""#1486: a pull request's review and rounds run main's engine, where its
action is once merged (C1), a pull request that waits on a person, or whose
issue is no longer accepted, does not hold the engine's core (C2), and the
silent-end retries are counted from the pull request's own comments (C3). Uses
`core_others`, `core_busy` and the run end's pure helpers, with gh stood in."""
import importlib.util
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CORE = [".github/workflows/"]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_issue_1486", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pull(n, issue, draft, labels=()):
    return {"number": n, "isDraft": draft, "files": [{"path": ".github/workflows/autopilot.yml"}],
            "labels": [{"name": l} for l in labels],
            "closingIssuesReferences": [{"number": issue}], "author": {"login": "dilux-bot"}}


def weigh(ap, monkeypatch, prs, issue_labels=("accepted",), parent=None):
    monkeypatch.setattr(ap.org, "core_key", lambda f, core: "core" if str(f).startswith(".github/workflows/") else None)
    written = []

    def read(*args):
        got = {"labels": [{"name": l} for l in issue_labels], "state": "OPEN"}
        if "parent" in args[args.index("--json") + 1].split(","):
            got["parent"] = parent
        return json.dumps(got)

    got = ap.core_others("o/r", prs, read=read, blocked_of=lambda repo, n: [],
                         board_of=lambda repo, n: ({}, True), write=lambda repo, n, **k: written.append((n, k)),
                         lanes=["lane:adopt"])
    return got, ap.core_busy([".github/workflows/x.yml"], CORE, got), written


def test_c2_the_oldest_core_pull_request_labelled_needs_human_does_not_hold_it(monkeypatch):
    ap = autopilot()
    for draft in (True, False):
        got, busy, written = weigh(ap, monkeypatch, [pull(1473, 1400, draft, ["autopilot", "needs-human"])])
        # The waiting issue starts: nothing holds the core.
        assert busy == 0, (draft, got)
        # Nothing is written on its board: once a person answers and
        # needs-human comes off, it takes its old place again.
        assert written == [] and got[0]["released"] is False, (draft, got, written)


def test_c2_without_needs_human_it_still_holds_it(monkeypatch):
    ap = autopilot()
    for draft in (True, False):
        got, busy, _ = weigh(ap, monkeypatch, [pull(1473, 1400, draft, ["autopilot"])])
        assert busy == 1473, (draft, got)


def test_c2_a_newer_one_still_holds_it_when_the_oldest_waits_on_a_person(monkeypatch):
    ap = autopilot()
    got, busy, _ = weigh(ap, monkeypatch, [pull(1473, 1400, True, ["needs-human"]), pull(1480, 1477, True)])
    assert busy == 1480, got


def test_c2_a_ready_pull_request_whose_issue_is_not_accepted_lets_go(monkeypatch):
    # The maintainer's answer on #1486: draft or not, an open pull request
    # whose issue is no longer accepted does not hold the core.
    ap = autopilot()
    got, busy, written = weigh(ap, monkeypatch, [pull(1473, 1400, False)], issue_labels=())
    assert busy == 0, got
    assert written == [(1400, {"core_released": True})]
    # Its issue accepted again, or a lane's: it holds as before.
    for labels in (("accepted",), ("lane:adopt",)):
        assert weigh(ap, monkeypatch, [pull(1473, 1400, False)], issue_labels=labels)[1] == 1473


def test_c2_a_delegated_sub_issues_pull_request_still_holds_it(monkeypatch):
    # The delegated lane's sub-issue carries no label: it is accepted by its
    # parent, so its pull request, draft or ready, keeps holding the core.
    ap = autopilot()
    parent = {"number": 189, "state": "OPEN", "repository": {"nameWithOwner": "DiluxOne/.github"}}
    for draft in (True, False):
        got, busy, written = weigh(ap, monkeypatch, [pull(1473, 1400, draft)], issue_labels=(), parent=parent)
        assert busy == 1473 and written == [], (draft, got, written)


# `gh issue view --json`'s fields (gh 2.107.0, the runners' gh): the stand-in
# above answers any field, so the fields core_others asks for are checked here.
GH_ISSUE_FIELDS = {
    "assignees", "author", "blockedBy", "blocking", "body", "closed", "closedAt", "closedByPullRequestsReferences",
    "comments", "createdAt", "id", "isPinned", "issueType", "labels", "milestone", "number", "parent", "projectCards",
    "projectItems", "reactionGroups", "state", "stateReason", "subIssues", "subIssuesSummary", "title", "updatedAt", "url",
}


def asked_fields(ap, core):
    asked = []

    def read(*args):
        if args[:2] == ("issue", "view"):
            asked.extend(args[args.index("--json") + 1].split(","))
        return json.dumps({"labels": [], "state": "OPEN", "parent": None, "body": ""})

    ap.core_others("o/r", [pull(1473, 1400, True)], read=read, blocked_of=lambda repo, n: [],
                   board_of=lambda repo, n: ({}, True), write=lambda repo, n, **k: None, lanes=[],
                   core=CORE if core else None, diff_of=lambda n: "")
    return asked


def test_c2_the_issue_read_asks_gh_only_for_fields_it_offers():
    ap = autopilot()
    for core in (False, True):
        asked = asked_fields(ap, core)
        assert "parent" in asked and set(asked) <= GH_ISSUE_FIELDS, (core, asked)


def test_c2_the_pinned_field_list_is_gh_s_own():
    import shutil
    import subprocess
    import pytest
    if not shutil.which("gh"):
        pytest.skip("gh is not installed here")
    out = subprocess.run(["gh", "issue", "view", "--json"], capture_output=True, text=True, timeout=60)
    offered = set(re.findall(r"^\s+(\w+)\s*$", out.stdout + out.stderr, re.M))
    if not offered:
        pytest.skip("this gh does not list its fields")
    assert {"labels", "state", "body", "parent"} <= offered, sorted(offered)


def streak_of(ap, board, comments):
    """The run end's count of silent ends in a row: the board's and the
    pull request's own retries, the higher."""
    assert hasattr(ap, "silent_streak"), "the run end does not count the retries already made on the pull request"
    return ap.silent_streak(board, comments)


def comment(ap, body, at, login="dilux-bot"):
    return {"author": {"login": login}, "body": body, "createdAt": at}


def retried_twice(ap):
    """Two silent ends retried, with an unfinished draft's end and a
    pre-pr round's between them: neither went to a person, and both
    cleared the board's streak."""
    return [comment(ap, ap.retry_comment("It ended once.", "https://github.com/o/r/actions/runs/1", n=1), "2026-12-21T10:00:00Z"),
            comment(ap, ap.UNFINISHED + "\nThe draft is not finished.", "2026-12-21T11:00:00Z"),
            comment(ap, ap.retry_comment("It ended twice.", "https://github.com/o/r/actions/runs/2", n=1), "2026-12-21T12:00:00Z"),
            comment(ap, ap.PREPR_MARK + "\nmake pre-pr failed.", "2026-12-21T13:00:00Z")]


def test_c3_two_retries_already_made_stop_the_third_and_the_comment_says_so():
    ap = autopilot()
    comments = retried_twice(ap)
    # The board's streak was cleared by the ends between them.
    streak = streak_of(ap, {}, comments)
    assert streak == 2
    v = ap.end_verdict("fix", 1840, True, False, 0, 3, False, 1, 10, silent_streak=streak, rounds_left=True)
    assert v == "silent"
    tried = ap.retries_tried(comments, streak)
    assert [t["run"] for t in tried] == ["https://github.com/o/r/actions/runs/1", "https://github.com/o/r/actions/runs/2"]
    body = ap.silent_comment("It ended a third time.", "https://github.com/o/r/actions/runs/3", tried=tried)
    assert "retried it 2 times" in body and "no other retry starts" in body
    assert "runs/1" in body and "runs/2" in body and "runs/3" in body


def test_c3_one_retry_made_still_retries():
    ap = autopilot()
    comments = retried_twice(ap)[:2]
    streak = streak_of(ap, {}, comments)
    assert streak == 1
    assert ap.end_verdict("fix", 1840, True, False, 0, 3, False, 1, 10, silent_streak=streak, rounds_left=True) == "retry"


def test_c3_three_older_retries_keep_their_list_of_rounds():
    # Three RETRY comments from before this change: the streak is 3, and
    # the silent comment still lists every retried round.
    ap = autopilot()
    comments = [comment(ap, ap.retry_comment(f"It ended {n}.", f"https://github.com/o/r/actions/runs/{n}", n=1), f"2026-12-21T1{n}:00:00Z")
                for n in (1, 2, 3)]
    streak = streak_of(ap, {}, comments)
    assert streak == 3
    tried = ap.silent_tried(comments, streak)
    assert [t["run"] for t in tried] == [f"https://github.com/o/r/actions/runs/{n}" for n in (1, 2, 3)]
    body = ap.silent_comment("It ended again.", "https://github.com/o/r/actions/runs/4", tried=tried)
    assert "retried it 3 times" in body and all(f"runs/{n}" in body for n in (1, 2, 3, 4))
    # No retry made, nothing listed.
    assert ap.silent_tried([], 0) == []


def test_c3_an_end_that_went_to_a_person_starts_the_count_again():
    ap = autopilot()
    for mark in ("STOP", "SILENT", "CAP", "ASK"):
        comments = retried_twice(ap) + [comment(ap, getattr(ap, mark) + "\nA person has it.", "2026-12-21T14:00:00Z")]
        assert streak_of(ap, {}, comments) == 0, mark
        assert ap.retries_tried(comments) == [], mark


def test_c3_only_the_bots_retries_count_and_the_higher_count_wins():
    ap = autopilot()
    forged = [comment(ap, ap.retry_comment("x", "", n=1), "2026-12-21T10:00:00Z", login="someone")] * 3
    assert streak_of(ap, {}, forged) == 0
    # The board's count, when higher, still holds.
    assert streak_of(ap, {"silent_streak": 2}, []) == 2
    assert streak_of(ap, {"silent_streak": "x"}, []) == ap.SILENT_RETRIES


# C1, as the maintainer answered on #1486 (2026-12-28T10:36Z): met by #1610
# as it stands, with no workflow change. The review, the fix round, the
# auto-merge and the waiting view run in pull-request-engine.yml, on
# `workflow_run`, so from main's YAML with `central-ref: main`: a step a pull
# request adds never runs in its own review, which runs main's copy, and once
# merged its action is in the same commit as the step that uses it. The
# head's `.github/actions/` is never put over `.dx-central` in a job that
# holds a secret.
WF = ROOT / ".github/workflows"
ENGINE_REUSABLES = {"pull-request-assignee.yml", "claude-review.yml", "auto-merge.yml", "autopilot.yml",
                    "waiting-update.yml", "pr-screenshots.yml"}


def load(name):
    doc = yaml.safe_load((WF / name).read_text(encoding="utf-8"))
    return doc, doc.get("on", doc.get(True))


def test_c1_the_review_and_its_rounds_run_from_mains_copy_never_the_pull_requests():
    engine, on = load("pull-request-engine.yml")
    # workflow_run: GitHub runs main's YAML, and `./` is main there.
    assert list(on) == ["workflow_run"], on
    called = {}
    for name, job in engine["jobs"].items():
        uses = job.get("uses", "")
        if uses.startswith("./.github/workflows/"):
            called[Path(uses).name] = job.get("with", {}).get("central-ref")
    assert ENGINE_REUSABLES <= set(called), called
    # Each reusable reads `.dx-central` at main, the same commit as its YAML.
    assert {n: called[n] for n in ENGINE_REUSABLES} == {n: "main" for n in ENGINE_REUSABLES}, called
    # The pull request's own runs, at its head, never call them.
    for own in ("pull-request.yml", "pull-request-edited.yml"):
        doc, _ = load(own)
        mine = {Path(j.get("uses", "")).name for j in doc["jobs"].values()}
        assert not (mine & ENGINE_REUSABLES), (own, mine & ENGINE_REUSABLES)


def actions_used(text):
    return set(re.findall(r"uses:\s*\./(?:\.dx-central/)?\.github/actions/([A-Za-z0-9._-]+)", text))


def present(root):
    return {p.name for p in (root / ".github/actions").iterdir() if (p / "action.yml").is_file()}


def test_c1_once_merged_every_step_finds_its_action_in_the_same_commit():
    # Merged, main holds a step and its action in one commit, and the review
    # reads main's .dx-central: so every action a workflow of this tree uses
    # must be in this same tree. It fails on a step whose action is missing.
    have = present(ROOT)
    used_by = {wf.name: actions_used(wf.read_text(encoding="utf-8")) for wf in WF.glob("*.yml")}
    assert any(used_by.values()), "no workflow uses a local action: the check reads nothing"
    for name, used in used_by.items():
        assert not used - have, (name, used - have)
    # And the check sees a missing one: a step naming an action not in the tree.
    assert actions_used("      - uses: ./.dx-central/.github/actions/not-here-1486\n") - have == {"not-here-1486"}


def test_c1_no_job_that_holds_a_secret_puts_the_heads_actions_over_dx_central():
    for wf in WF.glob("*.yml"):
        text = wf.read_text(encoding="utf-8")
        assert "actions-ref" not in text, wf.name
