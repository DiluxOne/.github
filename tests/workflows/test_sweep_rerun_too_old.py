"""#1549: GitHub refuses to re-run a run created over a month ago (HTTP 403),
and the sweep asked for it every hour, its step red and the pull request
never moving. Now that refusal is final: the checks start in a new run at
the pull request (the default branch merged in, or one empty commit), the
board says so, the old run is not asked for again, and the step does not
fail. Any other 403 is reported as before."""
import importlib.util
import inspect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("autopilot_1549", ROOT / "scripts" / "autopilot.py")
ap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ap)
wspec = importlib.util.spec_from_file_location("waiting_1549", ROOT / "scripts" / "waiting.py")
waiting = importlib.util.module_from_spec(wspec)
wspec.loader.exec_module(waiting)

HEAD = "a" * 40
TOO_OLD = ("gh: Unable to retry this workflow run because it was created over a month ago (HTTP 403)\n"
           "{\"message\":\"Unable to retry this workflow run because it was created over a month ago\"}")
NOT_ACCESSIBLE = "gh: Resource not accessible by integration (HTTP 403)"
UP_TO_DATE = "gh: There are no new commits on the base branch. (HTTP 422)"


def red(name, id, run=77):
    return {"id": id, "name": name, "status": "completed", "conclusion": "failure", "app": ap.ACTIONS_APP, "run_id": run,
            "url": f"https://github.com/o/r/actions/runs/{run}/job/{id}", "started_at": None, "completed_at": None,
            "log": "FAIL one test", "limit": None}


def steps_of(*runs):
    steps = ap.head_check_steps([], list(runs), [])
    assert [s["step"] for s in steps] == ["rerun"] * len(runs), steps
    return steps


class GitHub:
    """gh's stand-in: what was asked, in order, and the answers given."""

    def __init__(self, refuse=None, pr=None):
        self.asked, self.refuse = [], dict(refuse or {})
        self.pr = pr or {"author": ap.BOT_LOGINS[0], "labels": ["autopilot"], "cross": False}

    def __call__(self, *args):
        self.asked.append(args)
        text = " ".join(str(a) for a in args)
        for key, error in self.refuse.items():
            if key in text:
                raise RuntimeError(error)
        if "graphql" in args:
            return json.dumps({"data": {"repository": {"pullRequest": {"isInMergeQueue": False, "headRefOid": HEAD}}}})
        if args[-2:] == ("--jq", "{sha: .head.sha, ref: .head.ref}"):
            return json.dumps({"sha": HEAD, "ref": "fix/9-x"})
        if args[-2:] == ("--jq", ".tree.sha"):
            return "t" * 40
        if "repos/o/r/git/commits" in args:
            return "b" * 40
        if args[:2] == ("api", "repos/o/r/pulls/5"):
            return json.dumps(self.pr)
        return ""

    def posted(self, what):
        return [a for a in self.asked if any(what in str(x) for x in a)]


def apply(gh, steps, state={}, renew=True):
    """head_checks_apply with a board writer and STATE, the board it read
    (an empty one by default; None, a writer passed without a board read)."""
    writes = []
    # Only what differs from the defaults is passed, so the code as it was
    # fails on an assertion of what the bug breaks, not on a keyword.
    extra = dict({"state": state} if state is not None else {}, **({} if renew else {"renew": False}))
    takes = inspect.signature(ap.head_checks_apply).parameters
    assert all(k in takes for k in extra), f"head_checks_apply takes no {sorted(set(extra) - set(takes))}"
    failed = ap.head_checks_apply("o/r", 5, 7, HEAD, steps, call=gh, board=lambda *a, **k: writes.append((a, k)), **extra)
    return failed, writes


def too_old_of(writes):
    got = [k["rerun_too_old"] for a, k in writes if "rerun_too_old" in k]
    assert len(got) == 1, writes
    return got[0]


def test_rerun_too_old_tells_that_refusal_from_any_other():
    rerun_too_old = getattr(ap, "rerun_too_old", lambda err: False)
    assert rerun_too_old(RuntimeError(TOO_OLD))
    assert rerun_too_old("This run is too old to be re-run (HTTP 403)")
    for other in (NOT_ACCESSIBLE, "gh: This workflow run cannot be retried (HTTP 403)", "HTTP 502: Bad Gateway",
                  "created over a month ago (HTTP 404)", ""):
        assert not rerun_too_old(other), other


def test_c1_the_default_branch_merged_in_starts_a_new_run(capsys):
    gh = GitHub({"actions/jobs/2/rerun": TOO_OLD})
    failed, writes = apply(gh, steps_of(red("unit", 2)))
    assert failed == []
    puts = gh.posted("update-branch")
    assert len(puts) == 1 and f"expected_head_sha={HEAD}" in puts[0], gh.asked
    assert not gh.posted("git/refs/heads"), "nothing pushed once the branch is updated"
    mark = too_old_of(writes)
    assert mark["head"] == HEAD and mark["how"] == "update-branch" and "jobs/2" in mark["ids"]
    assert mark["url"] == "https://github.com/o/r/actions/runs/77/job/2" and mark["checks"] == ["unit"]
    assert "over a month ago" in mark["why"] and len(mark["why"]) <= 200
    said = capsys.readouterr().out
    assert "too old" in said and "default branch merged in" in said and "could not be re-run" not in said, said


def test_c1_one_empty_commit_when_there_is_nothing_to_merge(capsys):
    gh = GitHub({"actions/jobs/2/rerun": TOO_OLD, "update-branch": UP_TO_DATE})
    failed, writes = apply(gh, steps_of(red("unit", 2)))
    assert failed == []
    assert len(gh.posted("git/refs/heads/fix/9-x")) == 1, gh.asked
    assert too_old_of(writes)["how"] == "empty-commit"
    assert "one empty commit" in capsys.readouterr().out


def test_c1_never_a_push_on_a_branch_that_is_not_the_autopilots_own():
    others = ({"author": "someone", "labels": ["autopilot"], "cross": False},
              {"author": ap.BOT_LOGINS[0], "labels": ["autopilot", "claimed"], "cross": False},
              {"author": ap.BOT_LOGINS[0], "labels": ["autopilot"], "cross": True},
              {"author": ap.BOT_LOGINS[0], "labels": [], "cross": False})
    for pr in others:
        # update-branch would succeed (a merge of main is a push too), and
        # when it is refused the empty commit would: neither is asked for.
        for refuse in ({"actions/jobs/2/rerun": TOO_OLD}, {"actions/jobs/2/rerun": TOO_OLD, "update-branch": UP_TO_DATE}):
            gh = GitHub(refuse, pr=pr)
            failed, writes = apply(gh, steps_of(red("unit", 2)))
            assert failed == [] and not gh.posted("update-branch") and not gh.posted("git/refs/heads"), (pr, gh.asked)
            assert too_old_of(writes)["how"] == "none", pr


def test_c1_never_a_push_while_a_round_holds_it():
    running = {"run": 1, "url": "https://github.com/o/r/actions/runs/1", "at": "2099-01-01T00:00:00Z", "since": "2099-01-01T00:00:00Z"}
    for refuse in ({"actions/jobs/2/rerun": TOO_OLD}, {"actions/jobs/2/rerun": TOO_OLD, "update-branch": UP_TO_DATE}):
        gh = GitHub(refuse)
        failed, writes = apply(gh, steps_of(red("unit", 2)), state={"round_running": running})
        assert failed == [] and not gh.posted("update-branch") and not gh.posted("git/refs/heads"), gh.asked
        assert too_old_of(writes)["how"] == "none"


def unreadable(*a, **k):
    raise RuntimeError("#5's board could not be read: HTTP 502")


def test_c1_never_a_push_when_the_board_is_unknown(monkeypatch, capsys):
    # The board could not be read, was edited by hand, or a writer was
    # passed without it: no round on it is never assumed.
    for refuse in ({"actions/jobs/2/rerun": TOO_OLD}, {"actions/jobs/2/rerun": TOO_OLD, "update-branch": UP_TO_DATE}):
        gh = GitHub(refuse)
        failed, writes = apply(gh, steps_of(red("unit", 2)), state=None)
        assert failed == [] and not gh.posted("update-branch") and not gh.posted("git/"), gh.asked
        assert too_old_of(writes)["how"] == "none"
        for read in (unreadable, lambda *a, **k: ({}, False)):
            gh = GitHub(refuse)
            rc, writes = sweep_step(monkeypatch, gh, steps_of(red("unit", 2)), read=read)
            assert rc == 0 and not gh.posted("update-branch") and not gh.posted("git/"), gh.asked
            assert [k["rerun_too_old"]["how"] for n, item, k in writes if "rerun_too_old" in k] == ["none"], writes
    assert "nothing is pushed" in capsys.readouterr().out


def test_c1_the_empty_commit_only_on_the_head_that_was_read():
    gh = GitHub({"actions/jobs/2/rerun": TOO_OLD, "update-branch": UP_TO_DATE})
    failed = ap.head_checks_apply("o/r", 5, 7, "c" * 40, steps_of(red("unit", 2)), call=gh, board=lambda *a, **k: None, state={})
    assert failed == [] and not gh.posted("git/commits") and not gh.posted("git/refs"), gh.asked


def test_c1_dependabots_branch_is_only_marked():
    gh = GitHub({"actions/jobs/2/rerun": TOO_OLD})
    failed, writes = apply(gh, steps_of(red("unit", 2)), renew=False)
    assert failed == [] and not gh.posted("update-branch") and not gh.posted("git/refs/heads"), gh.asked
    assert too_old_of(writes)["how"] == "none"


def pr_item(board, head=HEAD):
    return {"number": 5, "board": board, "commits": {"nodes": [{"commit": {"oid": head}}]}}


def test_c1_the_board_says_so(monkeypatch):
    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: (item["board"], True))
    too_old_note = getattr(waiting, "too_old_note", lambda item: "")
    mark = {"head": HEAD, "ids": ["jobs/2"], "how": "update-branch", "url": "https://github.com/o/r/actions/runs/77/job/2",
            "checks": ["unit"], "why": "too old"}
    note = too_old_note(pr_item({"rerun_too_old": mark}, head="c" * 40))
    assert "`unit`" in note and mark["url"] in note and "too old for GitHub to run again" in note and "default branch merged in" in note
    assert "one empty commit" in too_old_note(pr_item({"rerun_too_old": dict(mark, how="empty-commit")}, head="c" * 40))
    assert "a push starts it" in too_old_note(pr_item({"rerun_too_old": dict(mark, how="none")}))
    assert too_old_note(pr_item({"rerun_too_old": dict(mark, how="none")}, head="c" * 40)) == ""
    assert too_old_note(pr_item({"rerun_too_old": dict(mark, url="javascript:x")})) == ""
    assert too_old_note(pr_item({})) == ""
    # On the pull request's line of the waiting view.
    item = {"number": 5, "url": "https://github.com/o/r/pull/5", "isDraft": False, "author": {"login": "dilux-bot"},
            "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []}, "board": {"rerun_too_old": mark},
            "commits": {"nodes": [{"commit": {"oid": "c" * 40, "statusCheckRollup": {"state": "PENDING"}}}]}}
    assert "too old for GitHub to run again" in waiting.waits_of(item, ["boss"])["what"]


def test_c2_the_old_run_is_not_asked_for_a_second_time(capsys):
    steps = steps_of(red("unit", 2))
    gh = GitHub({"actions/jobs/2/rerun": TOO_OLD, "update-branch": UP_TO_DATE},
                pr={"author": "someone", "labels": ["autopilot"], "cross": False})
    failed, writes = apply(gh, steps)
    mark = too_old_of(writes)
    assert failed == [] and mark["how"] == "none"
    # The next pass, the same pull request at the same head, its board read.
    again = GitHub({"actions/jobs/2/rerun": TOO_OLD})
    failed, writes = apply(again, steps, state={"rerun_too_old": mark})
    assert failed == [] and not again.posted("actions/"), again.asked
    assert not again.posted("update-branch") and not [k for a, k in writes if "rerun_too_old" in k]
    assert "not asked for again" in capsys.readouterr().out


def test_c2_a_job_of_the_marked_run_is_not_asked_for_either():
    gh = GitHub({"actions/runs/77/rerun-failed-jobs": TOO_OLD})
    failed, writes = apply(gh, steps_of(red("unit", 2), red("e2e", 3)))
    mark = too_old_of(writes)
    assert failed == [] and "runs/77" in mark["ids"]
    again = GitHub()
    failed, _ = apply(again, steps_of(red("lint", 4)), state={"rerun_too_old": mark})
    assert failed == [] and not again.posted("actions/"), again.asked


def test_c2_at_another_head_or_another_run_it_is_asked_for():
    mark = {"head": "c" * 40, "ids": ["jobs/2", "runs/77"], "how": "none", "url": "https://github.com/o/r/actions/runs/77/job/2"}
    gh = GitHub()
    assert apply(gh, steps_of(red("unit", 2)), state={"rerun_too_old": mark})[0] == []
    assert gh.posted("actions/jobs/2/rerun"), gh.asked
    gh = GitHub()
    apply(gh, steps_of(red("unit", 5, run=88)), state={"rerun_too_old": dict(mark, head=HEAD)})
    assert gh.posted("actions/jobs/5/rerun"), gh.asked


def sweep_step(monkeypatch, gh, steps, state=None, read=None):
    """`autopilot.py head-checks <sha> --apply`, the sweep's step, its exit
    code and the keys written on the boards (READ, board_state's stand-in)."""
    import io
    writes = []
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: writes.append((n, item, k)))
    monkeypatch.setattr(ap, "board_state", read or (lambda repo, n, item="issue": (dict(state or {}), True)))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("PR", "5")
    monkeypatch.setenv("ISSUE", "")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(steps)))
    return ap.main(["head-checks", HEAD, "--apply"]), writes


def test_c3_only_that_refusal_and_the_step_does_not_fail(monkeypatch):
    gh = GitHub({"actions/jobs/2/rerun": TOO_OLD})
    rc, writes = sweep_step(monkeypatch, gh, steps_of(red("unit", 2)))
    assert rc == 0, gh.asked
    assert [k["rerun_too_old"]["how"] for n, item, k in writes if "rerun_too_old" in k] == ["update-branch"]
    # Nothing at all to start, the step still does not fail.
    gh = GitHub({"actions/jobs/2/rerun": TOO_OLD, "update-branch": UP_TO_DATE}, pr={"author": "someone", "labels": [], "cross": True})
    assert sweep_step(monkeypatch, gh, steps_of(red("unit", 2)))[0] == 0
    # And the next pass, the board read, asks for nothing and does not fail.
    mark = [k["rerun_too_old"] for n, item, k in writes if "rerun_too_old" in k][0]
    again = GitHub({"actions/jobs/2/rerun": TOO_OLD})
    rc, _ = sweep_step(monkeypatch, again, steps_of(red("unit", 2)), state={"rerun_too_old": mark})
    assert rc == 0 and not again.posted("actions/"), again.asked


def test_c3_a_board_that_cannot_be_written_fails_the_step(monkeypatch):
    gh = GitHub({"actions/jobs/2/rerun": TOO_OLD})
    def refuse(*a, **k):
        raise RuntimeError("#5's board could not be written: edited by hand")
    monkeypatch.setattr(ap, "set_board", refuse)
    failed = ap.head_checks_apply("o/r", 5, 7, HEAD, steps_of(red("unit", 2)), call=gh, board=refuse)
    assert failed == ["rerun_too_old"]


def test_c4_any_other_403_is_reported_as_today(monkeypatch, capsys):
    for error in (NOT_ACCESSIBLE, "gh: Must have admin rights to Repository. (HTTP 403)", "HTTP 502: Bad Gateway"):
        gh = GitHub({"actions/jobs/2/rerun": error})
        rc, writes = sweep_step(monkeypatch, gh, steps_of(red("unit", 2)))
        assert rc == 1, error
        assert not gh.posted("update-branch") and not gh.posted("git/refs/heads"), gh.asked
        assert not [k for n, item, k in writes if "rerun_too_old" in k], writes
        said = capsys.readouterr()
        assert "could not be re-run" in said.err and "the next sweep tries again" in said.err, said


def test_c4_a_too_old_refusal_hides_no_other_failure_of_the_pass(monkeypatch):
    gh = GitHub({"actions/runs/77/rerun-failed-jobs": TOO_OLD, "actions/jobs/9/rerun": NOT_ACCESSIBLE})
    steps = steps_of(red("unit", 2), red("e2e", 3), red("lint", 9, run=88))
    rc, writes = sweep_step(monkeypatch, gh, steps)
    assert rc == 1
    mark = [k["rerun_too_old"] for n, item, k in writes if "rerun_too_old" in k]
    assert len(mark) == 1 and "runs/88" not in mark[0]["ids"] and "jobs/9" not in mark[0]["ids"], mark
    failed = ap.head_checks_apply("o/r", 5, 7, HEAD, steps, call=GitHub(dict(gh.refuse)), board=lambda *a, **k: None)
    assert failed == ["lint"]


def test_c2_a_second_run_too_old_at_the_same_head_keeps_the_first():
    first = {"head": HEAD, "ids": ["jobs/2", "runs/77"], "how": "none", "url": "https://github.com/o/r/actions/runs/77/job/2"}
    gh = GitHub({"actions/jobs/5/rerun": TOO_OLD, "update-branch": UP_TO_DATE}, pr={"author": "someone", "labels": [], "cross": False})
    failed, writes = apply(gh, steps_of(red("unit", 2), red("lint", 5, run=88)), state={"rerun_too_old": first})
    assert failed == [] and not gh.posted("actions/jobs/2/rerun")
    assert {"jobs/2", "runs/77", "jobs/5", "runs/88"} <= set(too_old_of(writes)["ids"])
