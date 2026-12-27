"""A failure the pull request did not cause does not pull a maintainer in
after the agent's step either (#1196, as #1068 C5 does for the pull
request's checks): when the agent stops with its own `make pre-pr` failed
at a step that also fails at the head of the default branch, the autopilot
adds no `needs-human`, mentions no one, and its board waits on the one
`ci:weekly` issue of that failure; when that issue closes, the default
branch is merged in and the autopilot continues. A step that passes on main
stops for a person as today; one it cannot compare does too, and the board
says it could not compare. The commands run with gh, the board and the
issue's script stood in."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"
SHA = "m" * 40
ISSUE_URL = "https://github.com/o/r/issues/12"
# The agent's `make pre-pr` output, and the same failure in main's log:
# another timing, a timestamp and the `##[error]` mark of a job's log.
AGENT_LOG = ("pytest -q tests\n..F.\n"
             "FAILED tests/test_x.py::test_y - AssertionError: 3 != 4 (0.42s)\n"
             "make: *** [Makefile:12: pre-pr] Error 1\n")
MAIN_LOG = ("##[group]Run pytest -q tests\n..F.\n"
            "##[error]FAILED tests/test_x.py::test_y - AssertionError: 3 != 4 (1.07s)\n"
            "##[error]Process completed with exit code 1.\n")
OTHER_LOG = "##[group]Run shellcheck\n##[error]SC2086: Double quote to prevent globbing in deploy.sh\n"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("autopilot_1196", "autopilot.py")


def need(mod, *names):
    """The change's names are there: at the base, an assertion that says
    which is missing, never an AttributeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


class Done:
    returncode = 0
    stdout = ""
    stderr = ""


def agent_stop(ap, tmp_path, log=AGENT_LOG, rc=2):
    """The agent's `check` failed (its mark, its log in DX_IO), then it ran
    `finish stop`: the outbox it leaves."""
    io = tmp_path / "io"
    io.mkdir()
    with open(io / ap.PRE_PR_MARK, "w", encoding="utf-8") as fh:
        json.dump({"head": "h9", "rc": rc, "make": rc}, fh)
    (io / ap.CHECK_LOG).write_text(log, encoding="utf-8")
    assert ap.agent_helper(["finish", "stop", "make pre-pr fails on a test this change does not touch."], str(io)) == 0
    return io / ap.OUTBOX


def stand_in(ap, monkeypatch, runs, logs):
    """gh, the board, the issue's script and receipts.py stood in: main's
    head has `runs`, each failed one with one failed job whose log is
    logs[run id]."""
    calls, board = [], {}

    def fake_gh(*args, **kw):
        calls.append(args)
        if args == ("api", f"repos/{REPO}"):
            return json.dumps({"default_branch": "main"})
        if args == ("api", f"repos/{REPO}/commits/main"):
            return json.dumps({"sha": SHA})
        if args[:2] == ("api", f"repos/{REPO}/actions/runs?head_sha={SHA}&per_page=100"):
            return json.dumps({"workflow_runs": runs})
        if args[:2] == ("api", f"repos/{REPO}/actions/runs?branch=main&status=completed&per_page=100"):
            # #1461 C6: no completed run on main to stand in either.
            return json.dumps({"workflow_runs": []})
        for r in runs:
            if args[:2] == ("api", f"repos/{REPO}/actions/runs/{r['id']}/jobs?per_page=100"):
                return json.dumps([{"jobs": [{"id": r["id"] * 10, "name": "tests", "status": "completed", "conclusion": r["conclusion"],
                                              "html_url": f"https://github.com/o/r/actions/runs/{r['id']}/job/{r['id'] * 10}"}]}])
        if args[:2] == ("pr", "view"):
            return json.dumps({"headRefOid": "h9"})
        if args[:3] == ("api", "-X", "POST") or args[:2] in (("pr", "comment"), ("pr", "edit"), ("issue", "comment"), ("issue", "edit")):
            return "{}"
        raise AssertionError(args)

    def fake_log(repo, job):
        calls.append(("job_log", job))
        got = logs.get(job // 10)
        return (got, "") if got is not None else ("", "HTTP 410: the log is gone")

    real_run = ap.subprocess.run

    def fake_run(argv, **kw):
        if len(argv) > 1 and str(argv[1]).endswith("weekly-failure.sh"):
            calls.append(("weekly-failure", *argv[2:], (kw.get("env") or {}).get("RUN_URL")))
            done = Done()
            done.stdout = "12\n"
            return done
        if len(argv) > 1 and str(argv[1]).endswith("receipts.py"):
            calls.append(("receipts", argv[-1], json.loads((kw.get("env") or {}).get("WAITS_JSON") or "null")))
            return Done()
        return real_run(argv, **kw)

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setattr(ap, "job_log", fake_log)
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: board.update(k))
    monkeypatch.setattr(ap, "refresh_board", lambda repo, n: None)
    monkeypatch.setattr(ap.subprocess, "run", fake_run)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    return calls, board


def run_at(rid, conclusion="failure", status="completed"):
    return {"id": rid, "workflow_id": rid, "name": f"W{rid}", "status": status, "conclusion": conclusion,
            "created_at": "2026-12-14T01:00:00Z", "html_url": f"https://github.com/o/r/actions/runs/{rid}"}


def labelled(calls, label):
    return [c for c in calls if label in " ".join(map(str, c))]


def posted(calls):
    """The comments written on the pull request, as text."""
    out = []
    for c in calls:
        if c[:2] == ("pr", "comment"):
            out.append(c[c.index("--body") + 1])
        elif c[:3] == ("api", "-X", "POST") and c[3].endswith("/issues/9/comments"):
            out.append(c[-1][len("body="):])
    return out


def draft_pr(head="h9", labels=("autopilot",)):
    return {"__typename": "PullRequest", "number": 9, "url": "https://github.com/o/r/pull/9", "state": "OPEN", "isDraft": True,
            "author": {"login": BOT}, "labels": {"nodes": [{"name": n} for n in labels]}, "closingIssuesReferences": {"nodes": []},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": "SUCCESS"}}}]}}


def test_c1_agent_stop_on_a_step_main_also_fails_waits_quietly(ap, monkeypatch, tmp_path):
    need(ap, "CHECK_LOG", "MAIN_RED_STOP", "finish_stop")
    # `check` keeps its output in DX_IO, as the terminal shows it.
    work = tmp_path / "work"
    work.mkdir()
    (work / "Makefile").write_text("pre-pr:\n\t@printf 'FAILED tests/test_x.py::test_y - AssertionError: 3 != 4\\n'; exit 1\n", encoding="utf-8")
    for cmd in (["init", "-q"], ["add", "Makefile"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", *cmd], cwd=work, check=True)
    kept = tmp_path / "kept"
    kept.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.delenv("DX_DEADLINE", raising=False)
    assert ap.run_pre_pr(str(kept)) != 0
    assert "FAILED tests/test_x.py::test_y" in (kept / ap.CHECK_LOG).read_text(encoding="utf-8")
    monkeypatch.chdir(ROOT)

    # The stop carries the failure's first error line, never make's own.
    outbox = agent_stop(ap, tmp_path)
    intents = ap.read_outbox(str(outbox))[0]
    assert intents[0]["kind"] == "stop" and intents[0]["prepr"].startswith("FAILED tests/test_x.py::test_y")

    calls, board = stand_in(ap, monkeypatch, [run_at(60), run_at(61, "success")], {60: MAIN_LOG})
    assert ap.apply_outbox(str(outbox), REPO, "7", "9") == 0
    # No `needs-human`, nobody mentioned.
    assert not labelled(calls, "needs-human"), calls
    said = posted(calls)
    assert len(said) == 1 and "@" not in said[0]
    assert said[0].startswith(ap.STOP) and ap.MAIN_RED_MARK.format(number=12) in said[0] and ap.MAIN_RED_STOP in said[0]
    assert ISSUE_URL in said[0]
    # The one issue of the failure on main, found or opened by its script.
    assert ("weekly-failure", "find", "https://github.com/o/r/actions/runs/60") in calls
    assert board["main_red"] == ISSUE_URL and board["main_red_head"] == "h9" and board["main_red_stop"] is True
    waits = next(c[2] for c in calls if c[0] == "receipts")
    assert waits["url"] == ISSUE_URL and "who" not in waits
    # Only the failed run's failed job is read, never a green one's.
    assert [c for c in calls if c[0] == "job_log"] == [("job_log", 600)]

    # Its board names the issue, a role: the draft waits on it, nobody named.
    waiting = load("waiting_1196", "waiting.py")
    monkeypatch.setattr(waiting, "BOT_LOGINS", (BOT,))
    monkeypatch.setattr(waiting, "bug_open", lambda url: True)
    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: (dict(board), True))
    got = waiting.waits_of(draft_pr(), ["boss"])
    assert got["url"] == ISSUE_URL and "who" not in got and got["role"] == waiting.MAIN_ISSUE
    # A new head is its own work again.
    assert waiting.waits_of(draft_pr(head="h10"), ["boss"])["url"] != ISSUE_URL


def test_c2_closing_the_main_red_issue_resumes_the_agent_stop(ap, monkeypatch):
    need(ap, "MAIN_RED_STOP", "red_closed_of")
    mark = ap.MAIN_RED_MARK
    calls = []

    def fake_gh(*args, **kw):
        calls.append(args)
        if args[:2] == ("pr", "list"):
            return json.dumps([{"number": 9, "author": {"login": "app/dilux-bot"}, "headRefOid": "h9"}])
        if args[1].endswith("/issues/9/comments"):
            return json.dumps([[{"user": {"login": BOT}, "body": f"{ap.STOP}\n{mark.format(number=12)}\n{ap.MAIN_RED_STOP}\nx"}]])
        if args[:3] == ("api", "-X", "PUT"):
            return "{}"
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("ISSUE", "12")
    assert ap.main(["main-red-closed"]) == 0
    # Main merged into the stopped draft, as #1068 C5 does.
    assert ("api", "-X", "PUT", f"repos/{REPO}/pulls/9/update-branch", "-f", "expected_head_sha=h9") in calls

    # The sweep, which asks for continues, continues its round once.
    board = {"main_red": ISSUE_URL, "main_red_head": "h9", "main_red_stop": True}
    state = {"12": "closed"}
    seen = []

    def sweep_gh(*args, **kw):
        seen.append(args)
        if args[:2] == ("api", f"repos/{REPO}/issues/12"):
            return state["12"] + "\n"
        raise AssertionError(args)

    def put(repo, n, item="issue", body=None, **k):
        seen.append(("board", repo, n, item, k))
        for key, v in k.items():
            board.pop(key, None) if v is None else board.update({key: v})

    monkeypatch.setattr(ap, "gh", sweep_gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(board), True))
    monkeypatch.setattr(ap, "set_board", put)
    pr = {"number": 9, "isDraft": True, "mergeStateStatus": "BEHIND", "labels": [{"name": "autopilot"}], "headRefOid": "h10",
          "author": {"login": "app/dilux-bot"}, "closingIssuesReferences": [{"number": 7, "url": "https://github.com/o/r/issues/7"}]}
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/central")

    def sweep(pr, labels=()):
        monkeypatch.setattr(ap.sys, "stdin", __import__("io").StringIO(json.dumps({"pr": pr, "issue_labels": list(labels)})))
        out = __import__("io").StringIO()
        monkeypatch.setattr(ap.sys, "stdout", out)
        assert ap.main(["sweep"]) == 0
        what, _, _why = out.getvalue().partition("\t")
        return what

    # Its issue still open: nothing but today's update.
    state["12"] = "open"
    assert sweep(pr) == "update"
    state["12"] = "closed"
    # A continue already asked for, or a person on it: no second continue,
    # and the key stays for later.
    assert sweep(pr, ["autopilot:continue"]) != "continue" and sweep(dict(pr, labels=[{"name": "autopilot"}, {"name": "needs-human"}])) != "continue"
    assert board["main_red_stop"] is True
    assert sweep(pr) == "continue"
    # The sweep only reads: its continue may still fail (no catch-up
    # written, the label not added), and then the next sweep asks again.
    assert board["main_red_stop"] is True and not [s for s in seen if s[0] == "board"]
    assert sweep(pr) == "continue"
    # The continue asked for (the label on its issue): no second one.
    assert sweep(pr, ["autopilot:continue"]) != "continue"
    # The run the continue starts counts itself: only then the key comes off.
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    monkeypatch.setenv("NUMBER", "7")
    monkeypatch.setenv("MODE", "continue")
    monkeypatch.setenv("RUNS", "2")
    monkeypatch.setattr(ap.sys, "stdout", __import__("io").StringIO())
    assert ap.main(["count"]) == 0
    assert "main_red_stop" not in board and board["main_red"] == ISSUE_URL and board["runs"]
    # Once: the key is off its board.
    assert sweep(pr) == "update"
    # Never a pull request whose checks waited (no agent stop).
    board.update({"main_red_stop": None})
    assert ap.sweep_step(dict(pr, isDraft=False, mergeStateStatus="CLEAN"), [], red_closed=False)[0] != "continue"


def test_c3_agent_stop_on_a_step_main_passes_stops_for_a_person(ap, monkeypatch, tmp_path):
    need(ap, "CHECK_LOG", "finish_stop")
    outbox = agent_stop(ap, tmp_path)
    # Main's head failed elsewhere only (another failure), and passed the rest.
    calls, board = stand_in(ap, monkeypatch, [run_at(60), run_at(61, "success")], {60: OTHER_LOG})
    assert ap.apply_outbox(str(outbox), REPO, "7", "9") == 0
    assert ("pr", "edit", "9", "--repo", REPO, "--add-label", "needs-human") in calls
    said = posted(calls)
    assert len(said) == 1 and said[0].startswith(ap.STOP) and ap.MAIN_RED_STOP not in said[0] and "dx-main-red" not in said[0]
    assert "could not compare" not in said[0]
    assert "main_red" not in board and not [c for c in calls if c[0] == "weekly-failure"]


@pytest.mark.parametrize("runs,logs,log", [
    ([], {}, AGENT_LOG),                                           # nothing ran at main's head
    ([run_at(60, None, "in_progress")], {}, AGENT_LOG),            # nothing finished there
    ([run_at(60)], {}, AGENT_LOG),                                 # its log cannot be read
    ([run_at(60)], {60: MAIN_LOG}, "make: *** [pre-pr] Error 2\n"),  # no error line of its own
], ids=["nothing-ran", "nothing-finished", "log-unread", "no-error-line"])
def test_c4_agent_stop_with_nothing_on_main_to_compare_stops_and_says_so(ap, monkeypatch, tmp_path, runs, logs, log):
    need(ap, "CHECK_LOG", "finish_stop")
    outbox = agent_stop(ap, tmp_path, log=log)
    calls, board = stand_in(ap, monkeypatch, runs, logs)
    assert ap.apply_outbox(str(outbox), REPO, "7", "9") == 0
    # As today: a person has it.
    assert ("pr", "edit", "9", "--repo", REPO, "--add-label", "needs-human") in calls
    said = posted(calls)
    assert len(said) == 1 and said[0].startswith(ap.STOP) and "could not compare" in said[0]
    assert "main_red" not in board and board["main_red_unknown_head"] == "h9" and board["main_red_unknown"]
    # The board says it could not compare, on the maintainer's row.
    waiting = load("waiting_1196_c4", "waiting.py")
    monkeypatch.setattr(waiting, "BOT_LOGINS", (BOT,))
    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: (dict(board), True))
    got = waiting.waits_of(draft_pr(labels=("autopilot", "needs-human")), ["boss"])
    assert "could not compare" in got["what"] and got["who"] == ["boss"]
    # Not once the head moved on.
    assert "could not compare" not in waiting.waits_of(draft_pr(head="h10", labels=("autopilot", "needs-human")), ["boss"])["what"]
