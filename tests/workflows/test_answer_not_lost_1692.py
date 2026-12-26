"""#1692: a person's answer to the autopilot is never lost. The job that
takes it has the time to wait for GitHub's API rate limit, and fails when who
decides cannot be read instead of reading it as someone who does not (C1,
C2); the sweep does not close a red Dependabot update whose stop somebody
who decides answered, and brings the autopilot back (C3 to C5)."""
import json
import os
import subprocess

import pytest

from steps import step, workflow
from test_dependabot_red_accepted import PRODUCT, lane_issue, started
from test_dependabot_red_accepted import setup as lane_setup
from test_dependabot_red_taken import dependabot_pr, fake_gh

BOT = "dilux-bot[bot]"
STOP = "<!-- dx-autopilot-stop -->\n**The autopilot stopped here.** It cannot install alone."


def said(login, at, body, kind="User"):
    return {"user": {"login": login, "type": kind}, "created_at": f"2026-12-25T0{at}:00Z", "body": body}


STOPPED = said(BOT, "1:40", STOP, "Bot")
MENTION = said(BOT, "1:41", "@boss: a person takes it from here", "Bot")
ANSWER = said("boss", "1:53", "Option A.")


def sweep(monkeypatch, comments, may=0, mine=(), draft=True, apply=True, starts=True):
    """The sweep's pass on lane issue #30, stopped with `needs-human`, whose
    comments are COMMENTS; deciders.py answers MAY. (failed, calls, scripts)."""
    ap, scripts = lane_setup(monkeypatch)
    assert hasattr(ap, "dependabot_red_answered"), "the sweep closes the lane's issue without looking for an answer"
    calls = []
    issue = lane_issue(ap, labels=[{"name": "lane:dependabot-red"}, {"name": "needs-human"}])
    inner = fake_gh([dependabot_pr()], [issue], list(mine), calls)

    def read(*args):
        if args[:2] == ("pr", "view") and "state,url" not in args:
            calls.append(args)
            return json.dumps({"isDraft": draft, "labels": [{"name": "autopilot"}, {"name": "needs-human"}]})
        if not starts and "autopilot:continue" in args and args[0] == "issue":
            raise RuntimeError("HTTP 502")
        return inner(*args)

    def ran(script, args, env):
        if script == "deciders.py":
            scripts.calls.append((script, tuple(args), dict(env)))
            return (may if args[-1] == "boss" or may > 1 else 1), "who decides", ""
        return scripts(script, args, env)

    def issue_comments(repo, number):
        if isinstance(comments, Exception):
            raise comments
        return list(comments) if int(number) == 30 else []

    monkeypatch.setattr(ap, "issue_comments", issue_comments)
    monkeypatch.setattr(ap, "dependabot_red_script", ran)
    return ap.dependabot_red_apply(PRODUCT, apply, read), calls, scripts


def closed(calls):
    return [c[:3] for c in calls if c[1:2] == ("close",)]


def freed(calls, number=30):
    return ("api", "-X", "DELETE", f"repos/{PRODUCT}/issues/{number}/labels/needs-human") in calls


def test_c3_an_answered_stop_is_not_closed_and_goes_on(monkeypatch):
    failed, calls, _ = sweep(monkeypatch, [STOPPED, MENTION, ANSWER])
    assert failed == [] and closed(calls) == []
    assert freed(calls) and len(started(calls)) == 1
    order = [c for c in calls if c[1:3] == ("-X", "DELETE") or "autopilot:continue" in c and c[0] == "issue"]
    assert order[0][2] == "DELETE", "the continue's run stays out of an issue that still waits on a person"


@pytest.mark.parametrize("draft", [True, False])
def test_c3_with_a_pull_request_of_its_own(monkeypatch, draft):
    mine = [{"number": 31, "url": f"https://github.com/{PRODUCT}/pull/31", "state": "OPEN", "closingIssuesReferences": [{"number": 30}]}]
    failed, calls, scripts = sweep(monkeypatch, [STOPPED, ANSWER, said("eve", "1:59", "Nice.")], mine=mine, draft=draft)
    assert failed == [] and closed(calls) == []
    assert freed(calls, 31) and freed(calls) and len(started(calls)) == 1
    kept = [c for c in scripts.of("receipts.py", "state") if any("answered_stop" in a for a in c[1])]
    assert [(c[2]["NUMBER"], c[1][2]) for c in kept] == ([] if draft else [("31", 'answered_stop="2026-12-25T01:53:00Z"')])


def test_c3_a_start_that_fails_is_tried_by_the_next_sweep(monkeypatch):
    failed, calls, _ = sweep(monkeypatch, [STOPPED, ANSWER], starts=False)
    assert failed == [30] and closed(calls) == []
    assert calls[-1] == ("issue", "edit", "30", "--repo", PRODUCT, "--add-label", "needs-human")


def test_c3_a_dry_run_changes_nothing(monkeypatch):
    _, calls, _ = sweep(monkeypatch, [STOPPED, ANSWER], apply=False)
    assert closed(calls) == [] and not freed(calls) and started(calls) == []


@pytest.mark.parametrize("comments", [
    [STOPPED, MENTION],
    [said("boss", "1:10", "Looks odd."), STOPPED],
    [STOPPED, said("eve", "1:53", "Option B.")],
    [STOPPED, said("other[bot]", "1:53", "Option B.", "Bot")],
    [STOPPED, ANSWER, said(BOT, "2:30", STOP, "Bot")],
], ids=["nobody", "before the stop", "does not decide", "another bot", "stopped again"])
def test_c4_with_no_answer_both_close(monkeypatch, comments):
    failed, calls, _ = sweep(monkeypatch, comments)
    assert failed == []
    assert closed(calls) == [("pr", "close", "12"), ("issue", "close", "30")]
    assert started(calls) == [] and not freed(calls)


@pytest.mark.parametrize("comments,may", [(RuntimeError("HTTP 502"), 0), ([STOPPED, ANSWER], 2), ([STOPPED, ANSWER], 3)],
                         ids=["the comments", "who decides", "the rate limit"])
def test_c5_what_cannot_be_read_closes_nothing(monkeypatch, comments, may):
    failed, calls, _ = sweep(monkeypatch, comments, may=may)
    assert failed == [30]
    assert closed(calls) == [] and started(calls) == [] and not freed(calls)


def test_c1_the_job_has_the_time_to_wait_for_the_reset():
    job = workflow("review-reply.yml")["jobs"]["answer"]
    wait = next(s for s in job["steps"] if "TIMEOUT" in (s.get("env") or {}))
    # The limit resets within the hour; gh-wait.sh keeps 3 minutes of the job.
    assert job["timeout-minutes"] >= 65 and wait["env"]["TIMEOUT"] == job["timeout-minutes"]


@pytest.mark.parametrize("rc,code", [(0, 0), (1, 0), (2, 1), (3, 1)])
def test_c2_an_answer_is_dropped_only_on_a_definite_no(tmp_path, rc, code):
    (tmp_path / "bin").mkdir()
    (tmp_path / ".dx-central/scripts").mkdir(parents=True)
    log = tmp_path / "calls.log"
    (tmp_path / "bin/gh").write_text(
        f'#!/bin/bash\necho "$*" >> "{log}"\ncase "$*" in\n'
        "  *'index('*) echo false ;;\n"
        "  *closedByPullRequestsReferences*) ;;\n"
        "  *'--json labels'*) echo needs-human ;;\n"
        f"  *'/events'*) echo '{BOT}' ;;\nesac\n")
    (tmp_path / "bin/gh").chmod(0o755)
    scripts = tmp_path / ".dx-central/scripts"
    (scripts / "deciders.py").write_text(f"import sys\nprint('::error::unread')\nsys.exit({rc})\n")
    (scripts / "receipts.py").write_text("import sys\nprint('null' if sys.argv[1:3] == ['state', 'get'] else '')\n")
    (scripts / "autopilot.py").write_text("print('stop')\n")
    (tmp_path / "out").write_text("")
    env = dict(os.environ, PATH=f"{tmp_path / 'bin'}:{os.environ['PATH']}", GITHUB_OUTPUT=str(tmp_path / "out"), GITHUB_REPOSITORY="o/r",
               RUNNER_TEMP=str(tmp_path), DX_BOT_LOGIN=BOT, NUMBER="7", IS_PR="false", LOGIN="boss", COMMENT_BODY="Option A.")
    ran = subprocess.run(["bash", "-c", step("review-reply.yml", "Bring the autopilot back", job="answer")["run"]], env=env, cwd=tmp_path,
                         capture_output=True, text=True, timeout=60)
    assert ran.returncode == code, ran.stdout + ran.stderr
    assert ("--add-label autopilot:continue" in log.read_text()) is (rc == 0)
    assert ("the answer on #7 was not taken" in ran.stdout) is (rc > 1)
