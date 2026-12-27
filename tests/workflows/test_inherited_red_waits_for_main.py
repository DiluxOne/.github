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
