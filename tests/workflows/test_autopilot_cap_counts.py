"""#1519: what counts towards the runs cap, and whom it stops. A run the
sweep started for the engine's own reason is free when it changed nothing of
the pull request's (nothing pushed, or main merged and nothing else); a
finished pull request with no red check is never stopped by the cap; a run
that pushed a fix counts, whoever started it."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_autopilot_silent_retry as silent  # noqa: E402
import test_sweep_holds_unaccepted as held  # noqa: E402
from accepted_fx import person_issue  # noqa: E402

HEAD = silent.HEAD
DONE = "<!-- dx-checklist -->\n- [x] **C1** a\n- [x] **C2** b\n<!-- /dx-checklist -->\n"
LEFT = DONE.replace("[x] **C2**", "[ ] **C2**")


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1519", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "only_merges"), "a run that changed nothing of the pull request's cannot be told"
    return mod


def counted(n):
    return [{"n": i, "free": False} for i in range(1, n + 1)]


def count(ap, monkeypatch, issue, runs=5, mode="continue"):
    """`autopilot.py count`: (the pull request's runs, the issue's writes)."""
    wrote = {"pr": {}, "issue": {}}
    boards = {"pr": {"runs": counted(runs - 1)}, "issue": issue}
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (boards[item], True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **k: wrote[item].update(k))
    for k, v in {"GITHUB_REPOSITORY": "o/r", "PR": "8", "NUMBER": "7", "RUNS": str(runs), "MODE": mode, "GITHUB_RUN_ID": "1", "RUN_URL": "u"}.items():
        monkeypatch.setenv(k, v)
    assert ap.main(["count"]) == 0
    return wrote["pr"]["runs"], wrote["issue"]


def end_of(tmp_path, monkeypatch, entry):
    """`autopilot.py end` of the run whose board entry is ENTRY."""
    plain = silent.autopilot

    def marked():
        ap = plain()
        write = ap.set_board
        monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **k: write(repo, n, item, **dict(k, **({"runs": [entry]} if k.get("runs") == counted(1) else {}))))
        return ap
    monkeypatch.setattr(silent, "autopilot", marked)
    return silent.End(tmp_path, monkeypatch)


def test_c1_the_sweeps_run_is_marked_and_counts_until_it_ends(monkeypatch):
    ap = load()
    runs, issue = count(ap, monkeypatch, {"swept": True})
    assert runs[-1] == {"n": 5, "free": False, "swept": True}
    assert issue == {"swept": None}, "read once"


def test_c1_a_run_nobody_marked_reads_as_before(monkeypatch):
    ap = load()
    runs, issue = count(ap, monkeypatch, {})
    assert runs[-1] == {"n": 5, "free": False} and issue == {}


def test_c1_it_changed_nothing_so_four_count_and_the_next_continues():
    ap = load()
    board = {"runs": counted(4) + [ap.run_entry(5, False, swept=True)]}
    free = ap.free_end("continue", False, False, False, False, False, swept_idle=ap.swept_run(board, 5))
    runs = ap.freed_runs(board, 5, free)
    assert runs[-1] == {"n": 5, "free": True, "swept": True}
    assert ap.run_numbers({"runs": runs})[1] == 4
    assert ap.may_continue([], LEFT, 4, 5)[0] is True


@pytest.mark.parametrize("mode,stopped,asked", [("fix", False, False), ("continue", True, False), ("continue", False, True)])
def test_c3_a_fix_round_a_stop_and_a_question_are_the_agents_own_end(mode, stopped, asked):
    ap = load()
    assert ap.free_end(mode, stopped, asked, False, False, False, swept_idle=True) is False


def commit(sha, *parents):
    return {"sha": sha, "parents": [{"sha": p} for p in parents]}


def test_c1_main_merged_and_nothing_else_is_not_its_own_work():
    ap = load()
    # Compare lists main's commits too: only the branch's own line is read.
    merged = {"commits": [commit("m1", "m0"), commit("m2", "m1"), commit("h", "b", "m2")]}
    assert ap.only_merges(merged, "b", "h") is True


@pytest.mark.parametrize("why,commits,head", [
    ("a fix before the merge", [commit("f", "b"), commit("h", "f", "m1")], "h"),
    ("a fix after the merge", [commit("x", "b", "m1"), commit("h", "x")], "h"),
    ("the line does not reach the start", [commit("h", "x", "m1")], "h"),
    ("a commit turning on itself", [commit("h", "h", "m1")], "h"),
    ("nothing listed", [], "h")])
def test_c3_anything_else_counts_as_its_own_work(why, commits, head):
    ap = load()
    assert ap.only_merges({"commits": commits}, "b", head) is False, why


def test_c3_what_was_pushed_unread_counts(monkeypatch):
    ap = load()

    def down(*args, **kw):
        raise RuntimeError("gh: Bad Gateway (HTTP 502)")
    monkeypatch.setattr(ap, "gh", down)
    assert ap.merged_main_only("o/r", "b", "h") is False
    assert ap.head_green("o/r", "8") is False


def test_c3_five_runs_that_pushed_a_fix_stop_on_the_cap():
    ap = load()
    board = {"runs": [ap.run_entry(n, False, swept=True) for n in range(1, 6)]}
    pushed = {"commits": [commit("f", "b")]}
    free = ap.free_end("continue", False, False, False, False, False, swept_idle=ap.swept_run(board, 5) and ap.only_merges(pushed, "b", "f"))
    assert ap.freed_runs(board, 5, free) is None
    assert ap.run_numbers(board)[1] == 5
    for green in (False, True):
        ok, why = ap.may_continue([], LEFT, 5, 5, green=green)
        assert not ok and "the cap is 5" in why


def test_c2_a_finished_one_with_no_red_check_passes_the_cap():
    ap = load()
    ok, why = ap.may_continue([], DONE, 5, 5, green=True)
    assert ok and "the cap does not stop it" in why
    # Red, a person's, or a board edited by hand: as today.
    assert ap.may_continue([], DONE, 5, 5)[0] is False
    assert ap.may_continue(["needs-human"], DONE, 5, 5, green=True)[0] is False
    assert ap.may_continue([], DONE, None, 5, green=True)[0] is False


def test_c2_the_next_step_at_the_cap_is_its_finish():
    ap = load()
    def at_cap(body, **pr):
        return ap.next_step({"issue": {"state": "OPEN", "labels": []}, "lane": "x", "runs": 5, "cap": 5,
                             "pr": {"author_is_bot": True, "draft": True, "merge": "clean", "labels": ["autopilot"], "body": body, **pr}})["action"]
    assert at_cap(DONE, checks_failed=False) == "finish"
    assert (at_cap(DONE, checks_failed=True), at_cap(DONE), at_cap(LEFT, checks_failed=False)) == ("wait", "wait", "wait")


def test_c2_the_end_continues_it_once_past_the_cap():
    ap = load()
    def end(**k):
        return ap.end_verdict("continue", "8", True, False, 2, 2, False, 5, 5, **k)
    assert (end(green=True), end(green=True, nudged=True), end()) == ("continue", "silent", "silent")
    assert ap.end_verdict("continue", "8", True, False, 1, 2, False, 5, 5, green=True) == "silent"


@pytest.mark.parametrize("runs,green", [
    ([{"status": "completed", "conclusion": "success"}, {"status": "completed", "conclusion": "skipped"}], True),
    ([{"status": "in_progress", "conclusion": None}], True), ([], True), (None, False), ("x", False), ([None], False)]
    + [([{"status": "completed", "conclusion": c}], False) for c in ("failure", "timed_out", "cancelled", "action_required", "startup_failure")])
def test_c2_a_red_check_or_an_unread_one_is_not_green(runs, green):
    ap = load()
    assert ap.no_red_check(runs) is green


@pytest.mark.parametrize("conclusion,code", [("success", 0), ("failure", 1)])
def test_c2_may_continue_reads_the_heads_checks(monkeypatch, conclusion, code):
    ap = load()
    pr = {"body": DONE, "labels": [], "isDraft": True, "state": "OPEN", "headRefOid": "h"}
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: {f: pr[f] for f in fields.split(",")})
    monkeypatch.setattr(ap, "all_pages", lambda read, path, key: [{"conclusion": conclusion}] if "/commits/h/check-runs" in path and key == "check_runs" else None)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": ({"runs": counted(5)}, True))
    for k, v in {"GITHUB_REPOSITORY": "o/r", "PR": "8", "AS": "continue"}.items():
        monkeypatch.setenv(k, v)
    assert ap.main(["may-continue"]) == code


@pytest.mark.parametrize("began,swept,free", [
    (HEAD, True, True), ("b" * 40, True, False), ("", True, False), (HEAD, False, False)],
    ids=["pushed nothing", "pushed a change", "where it began unknown", "not the sweep's"])
def test_c1_c3_the_end_of_a_continue_frees_only_a_run_that_changed_nothing(tmp_path, monkeypatch, began, swept, free):
    """`end` as the workflow runs a continue: HEAD_BEFORE is empty there."""
    load()
    monkeypatch.setenv("HEAD_START", began)
    entry = {"n": 1, "free": False, **({"swept": True} if swept else {})}
    ended = end_of(tmp_path, monkeypatch, entry)
    assert ended.rc == 0 and ended.board["runs"][-1]["free"] is free


def test_c1_the_sweep_marks_the_run_it_asks_for(tmp_path):
    """A check still red after its re-runs: `swept` on the issue's board, then the continue."""
    draft = {"number": 5, "isDraft": True, "mergeStateStatus": "BLOCKED", "labels": [{"name": "autopilot"}], "headRefOid": "abc", "baseRefName": "main",
            "author": {"login": "app/dilux-bot"}, "closingIssuesReferences": [{"number": 7}], "body": DONE}
    ran = held.sweep(tmp_path, person_issue(7), tries=3, answers={"pr": draft})
    log = ran.stdout + ran.stderr
    assert [c[2] for c in held.continues(ran)] == ["7"], log
    said = [f.read_text(encoding="utf-8") for f in (tmp_path / "fx").rglob("*") if f.is_file()]
    assert any(re.search(r'"swept":\s*true', t) for t in said), log
