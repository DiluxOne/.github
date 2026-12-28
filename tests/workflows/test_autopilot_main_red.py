"""A failure that `main` has too is not the pull request's (#1068 C5): when
a check fails on an autopilot pull request's branch and at the head of the
default branch, the autopilot adds no `needs-human` and runs no round: it
links the one issue of the failure on `main` (the `ci:weekly` issue,
weekly-failure.sh find), the board waits on it with nobody mentioned, and
the failed checks run again on their own when that issue closes. The "may"
step runs as written, its helper scripts and gh stood in; the commands run
with gh and the board stood in."""
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml
from steps import evaluate, run

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("autopilot_1068", "autopilot.py")


def need(mod, *names):
    """The change's names are there: at the base, an assertion that says
    which is missing, never an AttributeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


HELPER = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *sys.argv[1:]]) + "\\n")
{body}
"""
AUTOPILOT = ("cmd = sys.argv[1]\n"
             "if cmd == 'lane': print('human-issue')\n"
             "elif cmd == 'main-red': print('waits on https://github.com/o/r/issues/12'); sys.exit(int(os.environ.get('RED_RC', '0')))\n"
             "elif cmd == 'superseded': sys.exit(1)\n"
             "elif cmd == 'checks-failed': sys.exit(0)\n"
             "elif cmd == 'checks-stop': sys.exit(1)\n"
             "elif cmd == 'rounds-spent': print('The rounds are spent.')\n")


def gate(tmp_path, round_=2, red_rc=0):
    s = next(x for x in yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())["jobs"]["prep"]["steps"] if x.get("id") == "may")
    queue_expr = s["env"]["QUEUE"].strip()[3:-2].strip()
    files = {".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=AUTOPILOT),
             ".dx-central/scripts/autonomy.py": HELPER.format(name="autonomy.py", body="print(json.dumps({'autopilot-rounds': 3}))"),
             ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body="print('match' if sys.argv[1] == 'verify-prd' else '')")}
    ran = run(s, tmp_path, central=False, files=files, stubs={"gh": 'case "$*" in *"--json labels"*) echo false ;; esac'},
              exprs={queue_expr: str(evaluate(queue_expr, {"github.event_name": "pull_request", "github.event.action": "synchronize", "steps.what.outputs.queue": ""})).lower(),
                     "inputs.mode": "fix", "steps.what.outputs.mode": "fix", "steps.what.outputs.issue": "7", "steps.what.outputs.pr": "9",
                     "steps.what.outputs.round": str(round_)},
              env={"RED_RC": str(red_rc)})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def flow_labels(calls):
    return [c for c in calls if c[0] == "gh" and ("needs-human" in c or any("autopilot:" in str(a) for a in c))]


def test_a_check_red_on_main_too_runs_no_round_and_adds_no_needs_human(tmp_path):
    # Past the rounds too: main's failure comes first, never `needs-human`.
    for n, round_ in enumerate((2, 9)):
        ran = gate(tmp_path / str(n), round_=round_)
        assert ["autopilot.py", "main-red"] in ran.calls, ran.calls
        assert ran.output.get("go") == "false"
        assert not flow_labels(ran.calls), ran.calls
        assert not [c for c in ran.calls if c[:3] in (["gh", "pr", "edit"], ["gh", "issue", "comment"])], ran.calls


@pytest.mark.parametrize("red_rc", [1, 2])
def test_a_check_main_does_not_share_keeps_todays_round(tmp_path, red_rc):
    ran = gate(tmp_path, red_rc=red_rc)
    assert ["autopilot.py", "main-red"] in ran.calls
    assert ran.output.get("go") == "true"
    assert ("::warning::" in ran.stdout) == (red_rc == 2)


class Done:
    returncode = 0
    stdout = ""
    stderr = ""


FAILED = [{"id": 1, "workflow_name": "Pull request", "name": "test-first / Test first", "conclusion": "failure",
           "html_url": "https://github.com/o/r/actions/runs/50/job/1"}]


def main_jobs(conclusion):
    return {"jobs": [{"id": 77, "workflow_name": "Pull request", "name": "test-first / Test first", "status": "completed",
                      "conclusion": conclusion, "html_url": "https://github.com/o/r/actions/runs/60/job/77"}]}


def stand_in(ap, monkeypatch, conclusion):
    calls, board = [], {}

    def fake_gh(*args, **kw):
        calls.append(args)
        if args == ("api", f"repos/{REPO}"):
            return json.dumps({"default_branch": "main"})
        if args == ("api", f"repos/{REPO}/commits/main"):
            return json.dumps({"sha": "m" * 40})
        if args[:2] == ("api", f"repos/{REPO}/actions/runs?head_sha={'m' * 40}&per_page=100"):
            return json.dumps({"workflow_runs": [{"id": 60, "name": "Pull request", "event": "push"}]})
        if args[:2] == ("api", f"repos/{REPO}/actions/runs/60/jobs?per_page=100"):
            return json.dumps([main_jobs(conclusion)])
        if args[:3] == ("api", "-X", "POST"):
            return "{}"
        if args[:2] == ("pr", "view"):
            return json.dumps({"headRefOid": "h9"})
        raise AssertionError(args)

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
    monkeypatch.setattr(ap, "failed_checks_of", lambda repo, pr: FAILED)
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: board.update(k))
    monkeypatch.setattr(ap.subprocess, "run", fake_run)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    return calls, board


def test_main_red_links_the_issue_of_main_and_the_board_waits_on_it(ap, monkeypatch):
    need(ap, "main_red", "MAIN_RED_MARK")
    calls, board = stand_in(ap, monkeypatch, "failure")
    assert ap.main(["main-red"]) == 0
    # The one issue of the failure on main, found or opened by its own script.
    assert ("weekly-failure", "find", "https://github.com/o/r/actions/runs/60") in calls
    comments = [a for a in calls if a[:4] == ("api", "-X", "POST", f"repos/{REPO}/issues/9/comments")]
    assert len(comments) == 1
    body = comments[0][-1]
    assert body.startswith("body=" + ap.MAIN_RED_MARK.format(number=12)) and "https://github.com/o/r/issues/12" in body
    # #1461 C2: and the inherited checks by name.
    assert board == {"main_red": "https://github.com/o/r/issues/12", "main_red_head": "h9",
                     "main_red_checks": ["Pull request / test-first / Test first"]}
    waits = next(c[2] for c in calls if c[0] == "receipts")
    assert waits["url"] == "https://github.com/o/r/issues/12" and "who" not in waits
    # No label, and nobody is asked.
    assert not [c for c in calls if "needs-human" in " ".join(map(str, c))] and "@" not in body


def test_a_check_that_passes_on_main_is_the_pull_requests(ap, monkeypatch):
    need(ap, "main_red", "MAIN_RED_MARK")
    calls, board = stand_in(ap, monkeypatch, "success")
    assert ap.main(["main-red"]) == 1
    assert board == {} and not [c for c in calls if c[0] == "weekly-failure"]


@pytest.mark.parametrize("refuse", [False, True])
def test_closing_the_issue_runs_the_failed_checks_again(ap, monkeypatch, refuse):
    need(ap, "MAIN_RED_MARK", "main_red_waiting")
    mark = ap.MAIN_RED_MARK
    calls = []

    def fake_gh(*args, **kw):
        calls.append(args)
        if args[:2] == ("pr", "list"):
            return json.dumps([{"number": 9, "author": {"login": "app/dilux-bot"}, "headRefOid": "h9"},
                               {"number": 10, "author": {"login": "app/dilux-bot"}, "headRefOid": "h10"},
                               {"number": 11, "author": {"login": "someone"}, "headRefOid": "h11"}])
        if args[1].endswith("/issues/9/comments"):
            return json.dumps([[{"user": {"login": BOT}, "body": mark.format(number=12)}]])
        if args[1].endswith("/issues/10/comments"):
            return json.dumps([[{"user": {"login": BOT}, "body": mark.format(number=13)}]])
        if "actions/runs?head_sha=h9" in args[1]:
            return json.dumps({"workflow_runs": [{"id": 5, "status": "completed", "conclusion": "failure", "name": "Pull request"},
                                                 {"id": 6, "status": "completed", "conclusion": "success", "name": "Plugin checks"}]})
        if args[-1].endswith("/rerun-failed-jobs"):
            return ""
        if args[:4] == ("api", "-X", "PUT", f"repos/{REPO}/pulls/9/update-branch"):
            if refuse:
                raise RuntimeError("gh: merge conflict between base and head (HTTP 422)")
            return "{}"
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("ISSUE", "12")
    assert ap.main(["main-red-closed"]) == 0
    updates = [a for a in calls if a[:3] == ("api", "-X", "PUT")]
    reruns = [a for a in calls if a[-1].endswith("/rerun-failed-jobs")]
    # The fix is on main: merged into the branch, every check runs on it.
    assert updates == [("api", "-X", "PUT", f"repos/{REPO}/pulls/9/update-branch", "-f", "expected_head_sha=h9")]
    # Only a branch that cannot be updated runs its failed runs again.
    assert reruns == ([("api", "-X", "POST", f"repos/{REPO}/actions/runs/5/rerun-failed-jobs")] if refuse else [])


def test_the_board_waits_on_the_issue_while_it_is_open(monkeypatch):
    waiting = load("waiting_1068", "waiting.py")
    need(waiting, "bug_open", "MAIN_RED")
    pr = {"__typename": "PullRequest", "number": 9, "url": "https://github.com/o/r/pull/9", "state": "OPEN", "isDraft": False,
          "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []},
          "commits": {"nodes": [{"commit": {"oid": "h", "statusCheckRollup": {"state": "FAILURE"}}}]}}
    monkeypatch.setattr(waiting, "BOT_LOGINS", (BOT,))
    opened = {"https://github.com/o/r/issues/12": True}
    monkeypatch.setattr(waiting, "bug_open", lambda url: opened[url])
    red = {"main_red": "https://github.com/o/r/issues/12", "main_red_head": "h"}
    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: (red, True))
    waits = waiting.waits_of(pr, ["boss"])
    assert waits["url"] == "https://github.com/o/r/issues/12" and "who" not in waits


def test_the_close_of_the_issue_reaches_the_autopilot():
    flow = yaml.safe_load((ROOT / ".github/workflows/waiting-update.yml").read_text(encoding="utf-8"))
    jobs = [j for j in flow["jobs"].values() if "main-red-closed" in " ".join(str(s.get("run")) for s in j.get("steps") or [])]
    assert len(jobs) == 1
    job = jobs[0]
    assert "closed" in job["if"] and "ci:weekly" in job["if"]
    # Its own token: merging main into the branch needs contents write,
    # which the board's token never gets.
    token = next(s for s in job["steps"] if s.get("id") == "bot")
    assert token["with"]["permission-contents"] == "write" and token["with"]["permission-actions"] == "write"
    # update-branch is a pull request's endpoint: read alone answers 403.
    assert token["with"]["permission-pull-requests"] == "write"
    board = next(s for s in flow["jobs"]["update"]["steps"] if s.get("id") == "bot")
    assert board["with"]["permission-contents"] == "read"


def test_a_failed_check_of_the_repositorys_own_asks_main_too(monkeypatch):
    """Plugin Check is no gate of the pipeline: where no fix round runs, the
    board asks main-red with every failed job at the head, and waits on the
    failure's issue when main fails it too, not on a person."""
    waiting = load("waiting_1068_own", "waiting.py")
    need(waiting, "main_red_own")
    pr = {"__typename": "PullRequest", "number": 9, "url": "https://github.com/o/r/pull/9", "state": "OPEN", "isDraft": False,
          "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []},
          "commits": {"nodes": [{"commit": {"oid": "h", "statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [
              {"__typename": "CheckRun", "name": "Plugin Check", "conclusion": "FAILURE", "checkSuite": {"workflowRun": {"workflow": {"name": "Plugin checks"}}}}]}}}}]}}
    monkeypatch.setattr(waiting, "BOT_LOGINS", (BOT,))
    monkeypatch.setattr(waiting, "bug_open", lambda url: True)
    asked = []
    red = {}

    def fake_run(argv, env=None, **kw):
        asked.append((argv[-1], env.get("MAIN_RED_HEAD"), env.get("PR")))
        red.update({"main_red": "https://github.com/o/r/issues/12", "main_red_head": "h"})
        done = Done()
        done.returncode = 0
        return done

    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: (dict(red), True))
    monkeypatch.setattr(waiting.subprocess, "run", fake_run)
    put = []
    waits = waiting.update(REPO, 9, ["boss"], read=lambda: pr, put=lambda *a: put.append(a))
    assert asked == [("main-red", "true", "9")]
    assert waits["url"] == "https://github.com/o/r/issues/12" and "who" not in waits


def test_main_red_reads_every_failed_job_at_the_head_when_asked(ap, monkeypatch):
    need(ap, "head_failed_jobs")
    calls, board = stand_in(ap, monkeypatch, "failure")
    own = [{"id": 3, "workflow_name": "Pull request", "name": "test-first / Test first", "conclusion": "failure",
            "html_url": "https://github.com/o/r/actions/runs/51/job/3"}]
    seen = []
    monkeypatch.setattr(ap, "head_failed_jobs", lambda repo, head: seen.append(head) or own)
    monkeypatch.setattr(ap, "failed_checks_of", lambda repo, pr: (_ for _ in ()).throw(AssertionError("the run's gates were read")))
    monkeypatch.setenv("MAIN_RED_HEAD", "true")
    assert ap.main(["main-red"]) == 0
    assert seen == ["h9"] and board["main_red_head"] == "h9"


def test_the_heads_failed_jobs_are_the_newest_runs_finished_or_not(ap):
    """A failed Plugin Check counts while the E2E of its run still runs; a
    failure that a later run of the same workflow passed does not."""
    need(ap, "head_failed_jobs")
    runs = {"workflow_runs": [
        {"id": 1, "workflow_id": 10, "name": "Plugin checks", "status": "in_progress", "conclusion": None, "created_at": "2026-12-14T01:00:00Z"},
        {"id": 2, "workflow_id": 20, "name": "Pull request", "status": "completed", "conclusion": "failure", "created_at": "2026-12-14T01:00:00Z"},
        {"id": 3, "workflow_id": 20, "name": "Pull request", "status": "completed", "conclusion": "success", "created_at": "2026-12-14T02:00:00Z"}]}
    jobs = {1: [{"id": 11, "name": "Plugin Check", "conclusion": "failure"}, {"id": 12, "name": "E2E", "conclusion": None}],
            2: [{"id": 21, "name": "conventions", "conclusion": "failure"}]}
    read = []

    def fake_gh(*args, **kw):
        read.append(args[1])
        if "runs?head_sha=h" in args[1]:
            # #1426: every page, as `--paginate --slurp` gives them.
            return json.dumps([runs] if "--slurp" in args else runs)
        run_id = int(re.search(r"/runs/(\d+)/jobs", args[1]).group(1))
        return json.dumps([{"jobs": jobs.get(run_id, [])}])

    got = ap.head_failed_jobs(REPO, "h", run=fake_gh)
    assert [(j["workflow_name"], j["name"]) for j in got] == [("Plugin checks", "Plugin Check")]
    assert not [r for r in read if "/runs/2/" in r]
