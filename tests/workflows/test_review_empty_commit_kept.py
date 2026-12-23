"""#1559: a commit that changes no file ("chore: ready for review") moved the
head of a finished pull request whose automatic reviews were spent, so the
review was `capped`, G7 found no verdict at the head and a person was asked.
Now a verdict that is not blocking, whose description matched and that
answers every reason is carried over empty commits, as #1457 carries it over
clean merges of main; and the hourly sweep asks once for the review of a pull
request already stopped that way. Real git repos for the scope step, a fake
gh for the sweep."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_review_reuse_clean_merge import ANSWERED_NO, RECORD, git, ok, repo_with_reviewed_head, run_scope, write  # noqa: E402
from test_verdict_redecided_on_policy import ap  # noqa: E402

LAST, HEAD = "1" * 40, "a" * 40
G6 = "the review has not judged the acceptance criteria at this head (G6)"


def empty(repo, subject="chore: ready for review"):
    ok(repo, "commit", "-q", "--allow-empty", "-m", subject)


def scope(tmp_path, repo, last, **record):
    head, base = ok(repo, "rev-parse", "HEAD"), ok(repo, "rev-parse", "main")
    return run_scope(tmp_path, repo, last, head, base, {**RECORD, "description_matches": True, **record})["mode"]


def test_c1_an_empty_commit_keeps_a_capped_verdict(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    empty(repo)
    assert scope(tmp_path, repo, last) == "reuse"
    # Several, and with a clean merge of main among them.
    empty(repo, "chore: again")
    ok(repo, "merge", "-q", "--no-edit", "main")
    empty(repo, "chore: once more")
    assert scope(tmp_path, repo, last) == "reuse"


def test_c1_a_blocking_or_unanswered_verdict_is_not_kept(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    empty(repo)
    assert scope(tmp_path, repo, last, count=1) == "reuse"
    # The autopilot's blocked pull request is reviewed past the cap (#1062).
    assert scope(tmp_path, repo, last, blocking=True) == "full"
    assert scope(tmp_path, repo, last, reasons={**ANSWERED_NO, "rules": {"answer": "unsure"}}) == "capped"


def test_c2_a_description_that_did_not_match_is_not_kept(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    empty(repo)
    assert scope(tmp_path, repo, last, count=1) == "reuse"
    # #1532: the whole pull request is read again.
    assert scope(tmp_path, repo, last, count=1, description_matches=False) == "full"
    assert scope(tmp_path, repo, last, description_matches=False) == "capped"


def test_c3_a_commit_that_changes_a_file_is_capped(tmp_path):
    repo, last = repo_with_reviewed_head(tmp_path)
    empty(repo)
    assert scope(tmp_path, repo, last) == "reuse"
    write(repo, "b.txt", "mine, changed\n")
    ok(repo, "commit", "-q", "-m", "fix: mine again")
    assert scope(tmp_path, repo, last) == "capped"
    # Undone by the next commit: the tree is the reviewed one, the commits are not empty.
    ok(repo, "revert", "--no-edit", "HEAD")
    assert git(repo, "diff", "--quiet", last, "HEAD").returncode == 0
    assert scope(tmp_path, repo, last) == "capped"


def commit(sha, files=0, parents=1):
    return {"sha": sha, "parents": [{"sha": "p"}] * parents, "files": [{"filename": f"f{i}"} for i in range(files)]}


def sweep(monkeypatch, commits, *, pr=None, board=None, own=None, fail=False, total=None, record=None):
    """sweep_decision_rerun on pull request #5, twice: what it asked, its
    board and what each pass returns. COMMITS, those since the verdict;
    OWN, the shas not on the base (all of them when None)."""
    st = {"person_merges": G6, "person_merges_head": HEAD, "person_merges_policy": ap.verdict_digest(), **(board or {})}
    node = {"number": 5, "isDraft": False, "headRefOid": HEAD, "baseRefName": "main",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]}}
    rec = {"sha": LAST, "blocking": False, "description_matches": True, "reasons": ANSWERED_NO, **(record or {})}
    comments = [{"user": {"login": ap.BOT}, "body": f"{ap.REVIEW_MARK}\n<!-- dx-review-record {json.dumps(rec)} -->"}]
    asked = []

    def gh(*args, input_text=None):
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [node]}}}})
        path = args[1]
        if "/comments" in path:
            return json.dumps([[], comments] if "--slurp" in args else comments)
        if f"/compare/{LAST}...{HEAD}" in path:
            if fail:
                raise RuntimeError(fail)
            return json.dumps({"status": "ahead", "total_commits": total or len(commits), "commits": commits})
        if f"/compare/main...{HEAD}" in path:
            mine = [c for c in commits if own is None or c["sha"] in own]
            return json.dumps({"status": "ahead", "total_commits": len(mine), "commits": mine})
        for c in commits:
            if path.endswith(f"/commits/{c['sha']}"):
                return json.dumps(c)
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: (dict(st), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item, **keys: st.update(keys))
    monkeypatch.setattr(ap, "rereview_apply", lambda repo, n, head, body, b, force=False: asked.append((n, head)) or True)
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: pr or {"body": "x"})
    monkeypatch.setattr(ap, "checks_done_green", lambda rollup, but_decision=False: True)
    monkeypatch.setattr(ap, "decision_rerun", lambda *a, **k: ("", "nothing waits on a decision"))
    failed = [ap.sweep_decision_rerun("o/r", "f" * 40) for _ in range(2)]
    return asked, st, failed


def test_c4_the_sweep_asks_the_review_once(monkeypatch):
    asked, st, failed = sweep(monkeypatch, [commit("c1")])
    assert asked == [(5, HEAD)], asked
    assert st.get("kept_rereview_head") == HEAD and failed == [[], []]


def test_c4_main_brought_in_counts_and_its_commits_are_not_the_pull_requests(monkeypatch):
    asked, _, _ = sweep(monkeypatch, [commit("m1", files=3), commit("c2", files=3, parents=2), commit("c3")], own=("c2", "c3"))
    assert asked == [(5, HEAD)], asked


@pytest.mark.parametrize("case", [
    {"commits": [commit("c1", files=1)]},
    {"commits": [commit("c1"), commit("c2", files=2)]},
    {"commits": [commit("c1")], "board": {"person_merges": "Rules: x: a person merges it"}},
    {"commits": [commit("c1")], "board": {"person_merges_head": "b" * 40}},
    {"commits": [commit("c1")], "record": {"blocking": True}},
    {"commits": [commit("c1")], "record": {"sha": HEAD}},
])
def test_c4_any_other_stop_is_left_as_it_is(monkeypatch, case):
    assert sweep(monkeypatch, [commit("c1")])[0] == [(5, HEAD)]
    asked, st, _ = sweep(monkeypatch, **case)
    assert asked == [] and "kept_rereview_head" not in st


def test_c4_what_cannot_be_read_waits_for_the_next_sweep(monkeypatch):
    asked, st, failed = sweep(monkeypatch, [commit("c1")], fail="HTTP 502")
    assert failed == [[5], [5]] and asked == [] and "kept_rereview_head" not in st
    # A verdict on a commit a rebase dropped: not kept, and no failure.
    asked, st, failed = sweep(monkeypatch, [commit("c1")], fail="Not Found (HTTP 404)")
    assert failed == [[], []] and asked == [] and "kept_rereview_head" not in st
    # More commits than one page holds: not known to be empty.
    asked, st, _ = sweep(monkeypatch, [commit("c1")], total=300)
    assert asked == [] and "kept_rereview_head" not in st


# #1593: the autopilot's own, finished, with commits that change files
# after its last review: only that commit's review is missing.
def body(*lines):
    return "\n".join((ap.CHECKLIST_START, *lines, ap.CHECKLIST_END))


OWN = {"author": {"login": "app/dilux-bot"}, "labels": [{"name": "autopilot"}], "isCrossRepository": False, "body": body("- [x] **C1** a", "- [x] **C2** b")}
# #1597: written by the autopilot (its GitHub account), never a person.
CHANGED = [{**commit("c1", files=2), "author": {"login": ap.BOT}}]


def test_1593_c1_c2_a_finished_one_gets_the_review_of_its_last_commit_once(monkeypatch):
    asked, st, failed = sweep(monkeypatch, CHANGED, pr=OWN)
    assert asked == [(5, HEAD)] and st.get("kept_rereview_head") == HEAD and failed == [[], []]


@pytest.mark.parametrize("case", [
    {"pr": {**OWN, "author": {"login": "someone"}}}, {"pr": {**OWN, "labels": []}}, {"pr": {**OWN, "isCrossRepository": True}},
    {"pr": {**OWN, "body": body("- [x] **C1** a", "- [ ] **C2** b")}}, {"pr": {**OWN, "body": "no criteria"}},
    {"record": {"blocking": True}}, {"board": {"person_merges": "Rules: x: a person merges it"}}],
    ids=["a person's", "no label", "a fork's", "one left", "no criteria", "blocking", "another reason"])
def test_1593_c3_c4_no_other_is_reviewed_again(monkeypatch, case):
    assert sweep(monkeypatch, CHANGED, pr=OWN)[0] == [(5, HEAD)]
    asked, st, _ = sweep(monkeypatch, CHANGED, **{"pr": OWN, **case})
    assert asked == [] and "kept_rereview_head" not in st
