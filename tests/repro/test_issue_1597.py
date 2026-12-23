"""#1597: the release scenario `conventions-fix` failed on v7.52.3's candidate.
#1594 (#1593) made the hourly sweep ask a full review of the autopilot's own
finished pull request whatever commits came after its verdict and whoever
wrote them. The scenario pushes `scenarios/conventions-fix/retitled.md` as a
person to the autopilot's pull request, the sweep asked a review, the review
blocked and `needs-human` arrived. Now a commit since the verdict whose
GitHub author is a person leaves the pull request waiting for a person, as
v7.52.2 did; the autopilot's own last commit is still reviewed once (#1593).
A fake gh, two passes of the sweep, as test_review_empty_commit_kept.py."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
from test_review_empty_commit_kept import HEAD, OWN, ap, commit, sweep  # noqa: E402


def authored(sha, login, files=1):
    c = commit(sha, files=files)
    c["author"] = {"login": login}
    c["files"] = [{"filename": "scenarios/conventions-fix/retitled.md"}] if files else []
    return c


PERSON = "a-tester"


def test_c1_a_persons_push_to_the_autopilots_finished_pull_request_asks_nothing(monkeypatch):
    asked, st, failed = sweep(monkeypatch, [authored("p1", PERSON)], pr=OWN)
    assert asked == [], asked
    assert "kept_rereview_head" not in st and failed == [[], []]


def test_c1_the_autopilots_own_last_commit_is_still_reviewed_once(monkeypatch):
    asked, st, failed = sweep(monkeypatch, [authored("c1", ap.BOT)], pr=OWN)
    assert asked == [(5, HEAD)], asked
    assert st.get("kept_rereview_head") == HEAD and failed == [[], []]
    # Its App login as `gh` names it is the autopilot too.
    asked, _, _ = sweep(monkeypatch, [authored("c1", f"app/{ap.org.APP}")], pr=OWN)
    assert asked == [(5, HEAD)], asked


def test_c1_one_persons_commit_among_the_autopilots_is_enough_to_ask_nothing(monkeypatch):
    commits = [authored("c1", ap.BOT), authored("p1", PERSON), authored("c2", ap.BOT)]
    asked, st, _ = sweep(monkeypatch, commits, pr=OWN)
    assert asked == [] and "kept_rereview_head" not in st


def test_c1_a_commit_with_no_linked_account_is_not_the_autopilots(monkeypatch):
    c = commit("c1", files=1)
    c["author"] = None
    asked, st, _ = sweep(monkeypatch, [c], pr=OWN)
    assert asked == [] and "kept_rereview_head" not in st


def test_c1_merges_of_main_and_main_s_commits_are_not_counted(monkeypatch):
    # main's commit by a person and the merge by a person: only the
    # pull request's own, non-merge commits count.
    main = authored("m1", PERSON)
    merge = authored("mg", PERSON)
    merge["parents"] = [{"sha": "a"}, {"sha": "b"}]
    asked, _, _ = sweep(monkeypatch, [main, merge, authored("c1", ap.BOT)], pr=OWN, own=("mg", "c1"))
    assert asked == [(5, HEAD)], asked


def test_c1_a_persons_empty_commit_is_still_kept(monkeypatch):
    # #1559 unchanged: no change of its own, whoever wrote it.
    asked, _, _ = sweep(monkeypatch, [authored("p1", PERSON, files=0)], pr=OWN)
    assert asked == [(5, HEAD)], asked


def test_c1_more_commits_than_one_answer_asks_nothing(monkeypatch):
    asked, st, _ = sweep(monkeypatch, [authored("c1", ap.BOT)], pr=OWN, total=300)
    assert asked == [] and "kept_rereview_head" not in st
