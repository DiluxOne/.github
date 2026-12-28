"""#1461: a red check (or a red step of `make pre-pr`) the pull request
inherited from the default branch makes it wait for main, never stop for a
person. The end of a round compares a failed `make pre-pr` with main (C1,
C5); the board names the inherited checks and the issue that fixes them
(C2); the sweep resumes it once they are green on main (C3); a red check
the ruleset does not require never holds `finish ready` and is named on
the board (C4); and main's unfinished runs give way to its last completed
ones (C6). Pure functions, and the API stood in."""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MAIN, OLD = "b" * 40, "a" * 40
LINE = "##[error]tests/test_ledger.py::test_kill_map FAILED"
JOB = {"id": 21, "name": "unit", "workflow_name": "CI", "status": "completed", "conclusion": "failure",
       "html_url": "https://github.com/o/r/actions/runs/3/job/21"}


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_inherited_red", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def waiting():
    spec = importlib.util.spec_from_file_location("waiting_inherited_red", ROOT / "scripts/waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def end_inherited(ap):
    f = getattr(ap, "end_inherited", None)
    assert callable(f), "the end of a round does not compare a failed `make pre-pr` with main (end_inherited)"
    return f


def stand_ins(verdict, got=None):
    compared, stopped = [], []

    def compare(repo, line, key=None):
        compared.append(line)
        return verdict, (got if got is not None else ([JOB] if verdict == "red" else "why")), MAIN

    def stop(repo, number, pr, why, line, jobs, sha):
        stopped.append({"number": number, "pr": pr, "line": line, "jobs": jobs, "sha": sha})
        return 0

    return compared, stopped, compare, stop


def test_c1_an_inherited_red_prepr_at_the_end_waits_for_main_and_no_person_is_asked():
    ap = autopilot()
    f = end_inherited(ap)
    compared, stopped, compare, stop = stand_ins("red")
    tail = f"collected 40 items\n{LINE}\nmake: *** [Makefile:12: test] Error 1\n"
    assert f("o/r", 7, 9, True, "fail", tail, compare=compare, stop=stop) is True
    # Its first error line, never make's own, is what main is compared with.
    assert compared == [LINE]
    assert stopped == [{"number": 7, "pr": 9, "line": LINE, "jobs": [JOB], "sha": MAIN}]
    # The end's wiring: an inherited failure is a stop on main's failure,
    # never the held-back path that adds `needs-human`.
    src = (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")
    assert re.search(r"inherited = end_inherited\(repo, number, pr, held_back, prepr_verdict, tail", src)
    assert "if held_back and not inherited:" in src
    assert re.search(r'if inherited:\n\s+# #1461 C1.*\n(?:\s+#.*\n)*\s+v = "stopped"', src)
    # Nor the conflict's stop, nor a lost round's, which add `needs-human`.
    assert 'conflict_left and not stopped and not asked and not engine and not repeated and not inherited:' in src
    assert 'v in ("continue", "stopped")) and not stopped and not asked and not inherited:' in src


def test_c1_nothing_is_compared_when_the_round_did_not_fail_its_check():
    ap = autopilot()
    f = end_inherited(ap)
    compared, stopped, compare, stop = stand_ins("red")
    # Not held back, an engine failure, a time-out, no pull request: no comparison.
    for args in ((9, False, "fail"), (9, True, ap.ENGINE), (9, True, ap.TIMEOUT), (None, True, "fail")):
        assert f("o/r", 7, args[0], args[1], args[2], LINE, compare=compare, stop=stop) is False
    assert compared == [] and stopped == []
    # A tail with no error line: nothing to compare.
    assert f("o/r", 7, 9, True, "fail", "make: *** [x] Error 1\n", compare=compare, stop=stop) is False
    assert compared == []


BOT = "dilux-bot[bot]"
ISSUE = "https://github.com/o/r/issues/12"


def test_c2_the_wait_names_the_inherited_checks_and_the_issue_and_says_it_waits_for_main():
    ap = autopilot()
    names = getattr(ap, "main_red_names", None)
    waits = getattr(ap, "main_red_waits", None)
    assert callable(names) and callable(waits), "the wait on main's failure does not name its checks (main_red_names, main_red_waits)"
    jobs = [JOB, dict(JOB, id=22, name="lint `x` <!-- y -->", workflow_name=None)]
    got = names(jobs)
    assert got[0] == "CI / unit" and "<!--" not in got[1] and "`" not in got[1]
    # At most 10, each one once.
    assert len(names([dict(JOB, id=i, name=f"j{i}") for i in range(30)] + [JOB, JOB])) == 10
    w = waits("main", ISSUE, ["CI / unit"])
    assert w["url"] == ISSUE and w["step"] == f"main-red@{ISSUE}" and "who" not in w
    assert w["what"].startswith("waits for main: `CI / unit` fails there too; ") and ISSUE in w["what"]


def test_c2_the_stop_on_mains_failure_writes_the_checks_on_the_board(monkeypatch):
    ap = autopilot()
    boards, waited, posted = [], [], []

    class Done:
        def __init__(self, out):
            self.returncode, self.stdout, self.stderr = 0, out, ""

    def run(argv, env=None, **kw):
        if argv[-1] == "find":
            return Done("12\n")
        waited.append(json.loads(env["WAITS_JSON"]))
        return Done("")

    monkeypatch.setattr(ap.subprocess, "run", run)
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **k: boards.append(k))
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"headRefOid": "h"})
    monkeypatch.setattr(ap, "_board_env", lambda repo, n, item: {})
    monkeypatch.setattr(ap, "gh", lambda *a: posted.append(a) or "")
    monkeypatch.setattr(ap, "refresh_board", lambda repo, n: None)
    assert ap.stop_main_red("o/r", 7, 9, "why", LINE, [JOB], MAIN) == 0
    assert boards and boards[0].get("main_red_checks") == ["CI / unit"] and boards[0].get("main_red") == ISSUE
    assert waited and waited[0]["what"].startswith("waits for main: `CI / unit`") and ISSUE in waited[0]["what"]
    # Nobody is asked: no `needs-human`, no mention.
    assert not any("needs-human" in a for a in posted)


def test_c2_the_board_names_the_checks_and_the_issue(monkeypatch):
    w = waiting()
    pr = {"__typename": "PullRequest", "number": 9, "url": "https://github.com/o/r/pull/9", "state": "OPEN", "isDraft": False,
          "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []},
          "commits": {"nodes": [{"commit": {"oid": "h", "statusCheckRollup": {"state": "FAILURE"}}}]}}
    monkeypatch.setattr(w, "BOT_LOGINS", (BOT,))
    monkeypatch.setattr(w, "bug_open", lambda url: True)
    red = {"main_red": ISSUE, "main_red_head": "h", "main_red_checks": ["CI / unit", "Plugin checks / Plugin Check"]}
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: (red, True))
    got = w.waits_of(pr, ["boss"])
    assert got["url"] == ISSUE and "who" not in got
    assert got["what"].startswith("waits for main: `CI / unit`, `Plugin checks / Plugin Check` fail there too; ")
    assert f"{ISSUE} fixes it" in got["what"]
    # A board written before #1461 keeps today's words.
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: ({"main_red": ISSUE, "main_red_head": "h"}, True))
    assert w.waits_of(pr, ["boss"])["what"] == w.action(w.MAIN_RED)


def green_fn(ap):
    f = getattr(ap, "main_red_green", None)
    apply = getattr(ap, "main_red_green_apply", None)
    assert callable(f) and callable(apply), "the sweep does not resume a pull request once main's checks are green (main_red_green)"
    return f, apply


def test_c3_the_inherited_check_green_on_main_resumes_it_once_per_main():
    ap = autopilot()
    f, _ = green_fn(ap)
    red, green = JOB, dict(JOB, id=30, conclusion="success")
    assert f(["CI / unit"], [red, green], None, MAIN)[0] == "update"
    # Still red at main's latest completed job: it waits.
    assert f(["CI / unit"], [green, dict(red, id=31)], None, MAIN)[0] == ""
    # Not finished on main, or not there at all: it waits, never reads green.
    assert f(["CI / unit"], [red, dict(green, id=32, status="in_progress", conclusion=None)], None, MAIN)[0] == ""
    assert f(["CI / unit"], [], None, MAIN)[0] == ""
    # Tried at this main already; nothing named; main unread: nothing.
    assert f(["CI / unit"], [green], MAIN, MAIN)[0] == ""
    assert f([], [green], None, MAIN)[0] == ""
    assert f(["CI / unit"], [green], None, "")[0] == ""
    # A later main: once more.
    assert f(["CI / unit"], [green], OLD, MAIN)[0] == "update"


def resume(ap, monkeypatch, board, jobs, refuse=False):
    calls, written = [], []

    def gh(*args):
        calls.append(args)
        if args[:2] == ("pr", "view"):
            return json.dumps({"headRefOid": "h9", "author": {"login": ap.BOT_LOGINS[0]}, "state": "OPEN"})
        if args[:3] == ("api", "-X", "PUT") and refuse:
            raise RuntimeError("HTTP 422: merge conflict")
        if args[:1] == ("api",) and "actions/runs?head_sha=h9" in args[1]:
            return json.dumps({"workflow_runs": [{"id": 5, "status": "completed", "conclusion": "failure", "name": "CI"}], "total_count": 1})
        return ""

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(board), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **k: written.append(k))
    monkeypatch.setattr(ap, "default_head_jobs", lambda repo, workflows=None: ("main", MAIN, jobs))
    return calls, written


def test_c3_the_sweep_merges_main_in_with_no_persons_step(monkeypatch):
    ap = autopilot()
    _, apply = green_fn(ap)
    board = {"main_red": ISSUE, "main_red_head": "h9", "main_red_checks": ["CI / unit"]}
    green = [dict(JOB, id=30, conclusion="success")]
    calls, written = resume(ap, monkeypatch, board, green)
    assert apply("o/r", 9)[0] == "update"
    assert written == [{"main_red_green_sha": MAIN}]
    assert ("api", "-X", "PUT", "repos/o/r/pulls/9/update-branch", "-f", "expected_head_sha=h9") in calls
    # No label, no mention: nobody is asked.
    assert not any(c[:2] in (("pr", "edit"), ("issue", "edit")) for c in calls)
    # A branch that cannot be updated runs its failed runs again instead.
    calls, written = resume(ap, monkeypatch, board, green, refuse=True)
    assert apply("o/r", 9)[0] == "update"
    assert ("api", "-X", "POST", "repos/o/r/actions/runs/5/rerun-failed-jobs") in calls
    # Still red on main: nothing is written or merged.
    calls, written = resume(ap, monkeypatch, board, [JOB])
    assert apply("o/r", 9)[0] == "" and written == [] and not any(c[:3] == ("api", "-X", "PUT") for c in calls)
    # A stop on main's failure keeps main-red-retry, and an edited board is never acted on.
    calls, written = resume(ap, monkeypatch, dict(board, main_red_stop=True), green)
    assert apply("o/r", 9)[0] == "" and written == []
    # Its head moved since: it no longer waits on main.
    calls, written = resume(ap, monkeypatch, dict(board, main_red_head="h8"), green)
    assert apply("o/r", 9)[0] == "" and written == []
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(board), False))
    assert apply("o/r", 9)[0] == "" and written == []


def test_c3_the_sweep_asks_for_it():
    run = step("autopilot-sweep.yml", "Bring each one in step")["run"]
    m = re.search(r"\.main_red_stop != true.*\n(?:.*\n){0,6}?.*autopilot\.py main-red-green", run)
    assert m and "main_red" in m.group(0), "the sweep does not call main-red-green for a pull request waiting on main"


def run_(i, name, conclusion, status="completed"):
    return {"id": i, "name": name, "status": status, "conclusion": conclusion, "app": "github-actions"}


def test_c4_a_red_check_the_ruleset_does_not_require_is_named_not_held():
    ap = autopilot()
    f = getattr(ap, "optional_red", None)
    note = getattr(ap, "note_optional_red", None)
    assert callable(f) and callable(note), "finish ready does not name a red check the ruleset does not require (optional_red)"
    runs = [run_(1, "Gate", "success"), run_(2, "Plugin Check", "failure"), run_(3, "Lint `x`", "timed_out"),
            run_(4, "Flaky", "failure"), run_(5, "Flaky", "success"), run_(6, "Slow", None, "in_progress")]
    assert f(["Gate"], runs) == ["Plugin Check", "Lint x"]
    # A red required check is not optional: today's handling.
    assert f(["Gate", "Plugin Check"], runs) == ["Lint x"]
    assert f(["Gate"], [run_(1, "Gate", "failure")]) == []
    # Unread: nothing is named.
    assert f(None, runs) == [] and f(["Gate"], None) == []


def test_c4_finish_ready_writes_it_on_the_board(monkeypatch):
    ap = autopilot()
    note = getattr(ap, "note_optional_red", None)
    assert callable(note), "finish ready does not write the red checks that are not required on the board (note_optional_red)"
    written = []
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **k: written.append((n, item, k)))

    def read(*args):
        if "rules/branches/main" in args[1]:
            return json.dumps([[{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "Gate"}]}}]])
        if args[1] == "repos/o/r/branches/main":
            return json.dumps({"protection": {}})
        if "check-runs" in args[1]:
            return json.dumps({"total_count": 2, "check_runs": [
                {"id": 1, "name": "Gate", "status": "completed", "conclusion": "success", "app": {"slug": "github-actions"}},
                {"id": 2, "name": "Plugin Check", "status": "completed", "conclusion": "failure", "app": {"slug": "github-actions"}}]})
        raise AssertionError(args)

    assert note("o/r", 9, "h9", "main", read=read) == ["Plugin Check"]
    assert written == [(9, "pr", {"optional_red": ["Plugin Check"], "optional_red_head": "h9"})]


def test_c4_mark_ready_names_them_once_ready_and_never_refuses_for_them(monkeypatch):
    ap = autopilot()
    calls = []

    def gh(*args, **k):
        calls.append(("gh",) + args)
        return json.dumps({"body": "", "labels": []}) if args[:2] == ("issue", "view") else ""

    def pr_json(repo, pr, fields):
        if "headRefOid" in fields:
            calls.append(("head",))
        return {"body": "- [x] one", "headRefOid": "h9", "baseRefName": "main"}

    monkeypatch.setattr(ap, "question_open", lambda *a, **k: False)
    monkeypatch.setattr(ap, "pr_json", pr_json)
    monkeypatch.setattr(ap, "progress", lambda body: (1, 1))
    monkeypatch.setattr(ap.credits, "has_block", lambda body: True)
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap.subprocess, "run", lambda *a, **k: ap.subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(ap, "repro_needed", lambda *a: ("", ""))
    monkeypatch.setattr(ap, "unpushed", lambda branch: [])
    monkeypatch.setattr(ap, "set_body", lambda *a: calls.append(("set_body",)))
    monkeypatch.setattr(ap, "review_push", lambda repo, pr: calls.append(("push",)) or "h10")
    monkeypatch.setattr(ap, "note_optional_red",
                        lambda repo, pr, head, base, at=None: calls.append(("note", head, base, at)) or ["Plugin Check"])
    monkeypatch.setattr(ap, "refresh_board", lambda repo, number: calls.append(("board",)))
    assert ap.mark_ready("o/r", 9, 7, "Tested it.", agent=False) == ""
    order = [c[:3] if c[0] == "gh" else c for c in calls if c[0] != "gh" or c[1] == "pr"]
    # The head is read before the ready push; its checks are named for
    # the head that push made (h10), whose own checks have not run yet.
    assert order == [("head",), ("set_body",), ("gh", "pr", "ready"), ("push",), ("note", "h10", "main", "h9"), ("board",)]


def test_c4_the_red_checks_are_read_at_the_head_before_the_ready_commit(monkeypatch):
    """The review's finding (#1787): the ready push makes a head whose
    checks have not run; the red checks are those of the head before it,
    the same tree, and the board names them for the new head."""
    ap = autopilot()
    written = []
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", **k: written.append((n, item, k)))

    def read(*args):
        if "rules/branches/main" in args[1]:
            return json.dumps([[{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "Gate"}]}}]])
        if args[1] == "repos/o/r/branches/main":
            return json.dumps({"protection": {}})
        if "commits/h10/check-runs" in args[1]:
            return json.dumps({"total_count": 1, "check_runs": [
                {"id": 3, "name": "Plugin Check", "status": "queued", "conclusion": None, "app": {"slug": "github-actions"}}]})
        if "commits/h9/check-runs" in args[1]:
            return json.dumps({"total_count": 2, "check_runs": [
                {"id": 1, "name": "Gate", "status": "completed", "conclusion": "success", "app": {"slug": "github-actions"}},
                {"id": 2, "name": "Plugin Check", "status": "completed", "conclusion": "failure", "app": {"slug": "github-actions"}}]})
        raise AssertionError(args)

    # At the fresh head alone nothing has completed: nothing to name.
    assert ap.note_optional_red("o/r", 9, "h10", "main", read=read) == []
    written.clear()
    assert ap.note_optional_red("o/r", 9, "h10", "main", read=read, at="h9") == ["Plugin Check"]
    assert written == [(9, "pr", {"optional_red": ["Plugin Check"], "optional_red_head": "h10"})]


def test_c4_with_the_agents_commits_in_the_ready_push_nothing_stale_is_named(monkeypatch):
    ap = autopilot()
    calls = []
    monkeypatch.setattr(ap, "question_open", lambda *a, **k: False)
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: calls.append(("read", fields)) or {"body": "- [x] one"})
    monkeypatch.setattr(ap, "progress", lambda body: (1, 1))
    monkeypatch.setattr(ap.credits, "has_block", lambda body: True)
    monkeypatch.setattr(ap, "gh", lambda *a, **k: json.dumps({"body": "", "labels": []}) if a[:2] == ("issue", "view") else "")
    monkeypatch.setattr(ap.subprocess, "run", lambda *a, **k: ap.subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(ap, "repro_needed", lambda *a: ("", ""))
    monkeypatch.setattr(ap, "unpushed", lambda branch: [("c1", "fix: x")])
    monkeypatch.setattr(ap, "set_body", lambda *a: None)
    monkeypatch.setattr(ap, "push_branch", lambda *a: 0)
    monkeypatch.setattr(ap, "git_out", lambda *a: "h11")
    monkeypatch.setattr(ap, "wait_shown", lambda *a: True)
    monkeypatch.setattr(ap, "note_optional_red", lambda *a, **k: calls.append(("note",)) or [])
    monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
    assert ap.mark_ready("o/r", 9, 7, "Tested it.", agent=False) == ""
    assert ("note",) not in calls


def test_c4_the_board_says_which_red_checks_are_not_required(monkeypatch):
    w = waiting()
    note = getattr(w, "optional_red_note", None)
    assert callable(note), "the board does not name a red check that is not required (optional_red_note)"
    item = {"commits": {"nodes": [{"commit": {"oid": "h9"}}]}}
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: ({"optional_red": ["Plugin Check"], "optional_red_head": "h9"}, True))
    assert note(item) == "not required, red: `Plugin Check`"
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: ({"optional_red": ["Plugin Check"], "optional_red_head": "old"}, True))
    assert note(item) == ""


def test_c5_a_failure_main_passes_is_the_pull_requests_and_handled_as_today():
    ap = autopilot()
    f = end_inherited(ap)
    for verdict in ("green", "unknown"):
        compared, stopped, compare, stop = stand_ins(verdict)
        assert f("o/r", 7, 9, True, "fail", LINE, compare=compare, stop=stop) is False
        assert compared == [LINE] and stopped == []
    # A comparison that cannot be read is today's path too, never a stop on main.
    def broken(repo, line, key=None):
        raise RuntimeError("HTTP 502")
    assert f("o/r", 7, 9, True, "fail", LINE, compare=broken, stop=stand_ins("red")[3]) is False
    # False is what keeps today's held-back path (its `make pre-pr` comment,
    # `needs-human` only on an engine failure or the same failure twice),
    # which tests/workflows/test_autopilot_prepr_after_agent.py runs.
    # And main_red with a check main passes leaves it the pull request's.
    assert ap.main_red([JOB], [dict(JOB, id=40, conclusion="success")]) == []


def fallback_fns(ap):
    jobs = getattr(ap, "main_jobs_with_fallback", None)
    runs = getattr(ap, "main_runs_with_fallback", None)
    assert callable(jobs) and callable(runs), "main's unfinished runs do not give way to its last completed ones (main_jobs_with_fallback)"
    return jobs, runs


def test_c6_an_unfinished_job_at_mains_head_gives_way_to_its_last_completed_run():
    ap = autopilot()
    jobs, _ = fallback_fns(ap)
    running = dict(JOB, id=50, status="in_progress", conclusion=None)
    last = dict(JOB, id=21)
    merged = jobs([running], [last])
    # The pull request's red check fails on main's last completed run: inherited.
    assert ap.main_red([dict(JOB, id=99)], merged) == [last]
    # A job that finished at the head keeps the head's result.
    done = dict(JOB, id=51, conclusion="success")
    assert ap.main_red([dict(JOB, id=99)], jobs([done], [last])) == []
    # Nothing at the head and nothing completed: no fallback invented.
    assert ap.main_red([dict(JOB, id=99)], jobs([running], [])) == []


def test_c6_the_failed_prepr_is_compared_with_the_last_completed_run_instead_of_refusing(monkeypatch):
    ap = autopilot()
    _, runs = fallback_fns(ap)
    head = [{"id": 70, "name": "CI", "workflow_id": 1, "event": "push", "status": "in_progress", "conclusion": None, "head_sha": MAIN}]
    last = [{"id": 60, "name": "CI", "workflow_id": 1, "status": "completed", "conclusion": "failure", "head_sha": OLD,
             "event": "push", "head_repository": {"full_name": "o/r"}, "repository": {"full_name": "o/r"}, "created_at": "2026-12-20T10:00:00Z"}]
    merged = runs(head, last)
    assert merged == last
    # Today it refused: runs still going at the head.
    assert ap.main_head_verdict(LINE, head, [])[0] == "unknown"
    assert ap.main_head_verdict(LINE, merged, [(JOB, LINE + "\n", "")])[0] == "red"
    # A fork's run on a branch named like the default one never stands in.
    fork = [dict(last[0], head_repository={"full_name": "mallory/r"})]
    assert runs(head, fork) == head
    assert runs(head, [dict(last[0], event="pull_request")]) == head

    # main_head_compare reads that fallback and says which commit it compared with.
    def gh(*args):
        path = args[1]
        if path == "repos/o/r":
            return json.dumps({"default_branch": "main"})
        if path == "repos/o/r/commits/main":
            return json.dumps({"sha": MAIN})
        if f"head_sha={MAIN}" in path:
            return json.dumps({"total_count": 1, "workflow_runs": head})
        if "branch=main" in path and "status=completed" in path:
            return json.dumps({"total_count": 1, "workflow_runs": last})
        if path.startswith("repos/o/r/actions/runs/60/jobs"):
            return json.dumps([{"jobs": [JOB]}])
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "job_log", lambda repo, job_id: (LINE + "\n", ""))
    verdict, got, sha = ap.main_head_compare("o/r", LINE)
    assert verdict == "red" and got == [JOB] and sha == OLD

    # And default_head_jobs, which main-red and main-red-green read.
    def gh_jobs(*args):
        path = args[1]
        if path.startswith("repos/o/r/actions/runs/70/jobs"):
            return json.dumps([{"jobs": [dict(JOB, id=71, status="in_progress", conclusion=None)]}])
        return gh(*args)

    monkeypatch.setattr(ap, "gh", gh_jobs)
    default, sha, jobs = ap.default_head_jobs("o/r")
    assert default == "main" and sha == MAIN
    assert ap.main_red([dict(JOB, id=99)], jobs) == [JOB]
