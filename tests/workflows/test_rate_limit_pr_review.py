"""#1533 C2: a review that hits GitHub's API rate limit adds no
`needs-human` and runs again after the reset. claude-review.yml's review
job notes the reset (scripts/gh-wait.sh, DX_RATE_NOTE) into its
`rate-limited` output, a workflow output too; its own `rate-limited` job
writes `rate_limited_job=review` on the board once the limit reset. The
pipelines neither decide the merge nor start a fix round on that review;
the sweep's head checks ask for nothing while the board holds it at the
head, and the waiting view shows it on GitHub's rate limit, never on the
maintainer. A review whose model action the limit itself cut (#1981) ends
the same way."""
import importlib.util
import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows"
CALLS_GH = re.compile(r"(^|[\s(|;&`$])gh\s|scripts/(?!config-overlay\.sh|gh-wait\.sh|engine-ref\.py)[\w.-]+\.(py|sh)")
HEAD = "7c6e4ec7"
RESET = 1900000000


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def jobs(name):
    return yaml.safe_load((WF / name).read_text())["jobs"]


def test_the_review_notes_the_reset_into_an_output_of_the_workflow():
    wf = yaml.safe_load((WF / "claude-review.yml").read_text())
    review = wf["jobs"]["review"]
    rate = review["steps"][-1]
    # Only a review that failed: a late call of a finished review that gave
    # up (its failure tolerated) leaves the review standing.
    assert rate.get("id") == "rate" and rate.get("if") == "failure()" and "DX_RATE_NOTE" in rate["run"]
    assert "tr -dc 0-9" in rate["run"] and "cut -c1-12" in rate["run"]
    assert review["outputs"]["rate-limited"] == "${{ steps.rate.outputs.reset }}"
    on = wf.get("on") or wf.get(True)
    assert on["workflow_call"]["outputs"]["rate-limited"]["value"] == "${{ jobs.review.outputs.rate-limited }}"


def test_an_outage_of_github_ends_the_review_as_the_rate_limit_does():
    """A review that gave up on GitHub's 5xx (gh-wait.sh, DX_SERVER_NOTE=1)
    notes it as a reset, so its `rate-limited` job and the sweep take it,
    and no fix round ends on `needs-human`."""
    review = jobs("claude-review.yml")["review"]
    assert str(review.get("env", {}).get("DX_SERVER_NOTE")) == "1"
    assert str(jobs("auto-merge.yml")["decide"].get("env", {}).get("DX_SERVER_NOTE")) == "1"


def test_the_review_s_board_gets_the_reset_from_its_own_job_and_nobody_is_asked():
    rl = jobs("claude-review.yml").get("rate-limited")
    assert rl, "claude-review.yml has a rate-limited job"
    assert rl["needs"] in ("review", ["review"])
    assert rl["if"].startswith("${{ always()") and "needs.review.outputs.rate-limited" in rl["if"]
    assert "head.repo.full_name == github.repository" in rl["if"]
    assert rl["runs-on"] == "ubuntu-latest" and rl["permissions"] == {}
    steps = rl["steps"]
    until = next(i for i, s in enumerate(steps) if "gh-wait.sh --until" in str(s.get("run")))
    token = next(i for i, s in enumerate(steps) if "create-github-app-token" in str(s.get("uses")))
    write = next(i for i, s in enumerate(steps) if "merge-method.py rate-limited" in str(s.get("run")))
    assert until < token < write
    assert not any(CALLS_GH.search(str(s.get("run") or "")) for s in steps[:until + 1]), "no API call before the reset"
    assert steps[write]["env"]["JOB"] == "review"
    perms = steps[token]["with"]
    assert perms.get("permission-contents") == "read" and perms.get("permission-pull-requests") == "write"
    text = yaml.safe_dump(rl)
    assert "needs-human" not in text and "--add-label" not in text


def test_a_review_that_ran_clears_an_earlier_rate_limit():
    steps = jobs("claude-review.yml")["review"]["steps"]
    clear = [s for s in steps if "rate_limited=" in str(s.get("run") or "") and "state set" in str(s.get("run") or "")]
    assert len(clear) == 1, "one step clears the board's rate limit once a review ran"
    run = clear[0]["run"]
    for key in ("rate_limited=", "rate_limited_head=", "rate_limited_job=", "rate_limited_rerun="):
        assert key in run, key
    assert "steps.verdict.outcome == 'success'" in str(clear[0].get("if"))


def test_the_pipelines_neither_decide_nor_start_a_round_on_a_review_the_limit_stopped():
    for name in ("org-pull-request.yml", "pull-request-engine.yml"):
        js = jobs(name)
        assert "needs.review.outputs.rate-limited == ''" in js["auto-merge"]["if"], name
        # A round on the other gates waits too: the sweep's re-run of the
        # review runs this job again with it.
        fix = js["autopilot-fix"]["if"]
        assert "needs.review.outputs.current != 'false' && needs.review.outputs.rate-limited == '' &&" in fix, name


def test_a_description_edit_s_run_neither_decides_nor_starts_a_round_on_it():
    """pull-request-edited.yml's decision and round are copies of
    pull-request.yml's guards (#1535's review): the same rate-limited term."""
    # #1610: the edit's decision and round run in pull-request-engine.yml,
    # the same jobs as a push's.
    js = jobs("pull-request-engine.yml")
    assert "needs.review.outputs.rate-limited == ''" in js["auto-merge"]["if"]
    assert "needs.review.outputs.current != 'false' && needs.review.outputs.rate-limited == '' &&" in js["autopilot-fix"]["if"]


def board(**more):
    return {"rate_limited": RESET, "rate_limited_head": HEAD, "rate_limited_job": "review", **more}


def test_the_sweep_s_head_checks_ask_for_nothing_while_the_limit_holds_at_the_head():
    ap = load("autopilot_1533_c2", "autopilot.py")
    fix = [{"step": "fix", "check": "review / Claude review", "why": "red"}]
    pr = {"number": 9, "headRefOid": HEAD}
    assert ap.head_steps_step(fix, pr, pr_board=board()) == ("", "")
    assert ap.head_steps_step(fix, pr, pr_board=board(rate_limited_head="other"))[0] == "continue", "another head's limit holds nothing"
    assert ap.head_steps_step(fix, pr, pr_board=board(rate_limited_rerun=RESET))[0] == "continue", "once re-run, its result is its own"
    assert ap.head_steps_step(fix, pr, pr_board={})[0] == "continue"


def waiting_blocker(st, state="FAILURE"):
    w = load("waiting_1533", "waiting.py")
    w.board_of = lambda item, read_all=None: (st, True)
    pr = {"number": 9, "isDraft": False, "author": {"login": "dilux-bot"}, "labels": {"nodes": [{"name": "autopilot"}]},
          "closingIssuesReferences": {"nodes": []},
          "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {"state": state}}}]}}
    return w, w.blocker_of(pr, rounds=3, deciders=[])


def test_the_view_waits_on_the_rate_limit_never_on_the_maintainer():
    w, (what, who) = waiting_blocker(board())
    assert hasattr(w, "RATE_LIMIT_WHO") and hasattr(w, "rate_limit_wait"), "waiting.py names the rate limit's wait"
    assert who != w.MAINTAINER and who == w.RATE_LIMIT_WHO
    assert "rate limit" in what and "2030-03-17 17:46 UTC" in what
    assert w.people({"author": {"login": "x"}}, who, ["maintainer"]) == [], "nobody is mentioned"
    for st in (board(rate_limited_head="other"), board(rate_limited_rerun=RESET), {}):
        assert waiting_blocker(st)[1][0] != what


LIMIT = "API rate limit exceeded for installation ID 1"
SECONDARY = "You have exceeded a secondary rate limit. Please wait a few minutes before you try again."
GH = """#!/bin/sh
echo "$@" >> "$FAKE/gh.log"
case "$*" in *"--json files"*|api\\ repos/*) echo "[]" ;; *"--json title"*) echo "fix: x" ;; *rate_limit*) echo "{\\"resources\\": {\\"core\\": {\\"remaining\\": $LEFT, \\"reset\\": $RESET}}}" ;; esac
exit 0
"""


def result(text, error=True, kind="result"):
    return json.dumps([{"type": "system"}, {"type": kind, "is_error": error, "result": text}])


def cut_review(tmp_path, log=None, left=0, reset=RESET, out="", var="EXECUTION_FILE"):
    """#1981: the review job's `verdict` step, then its `rate` step, on an
    execution file LOG (none written when None) and the answer OUT: the
    verdict's process, its outputs, the noted reset and gh's calls."""
    steps = {s.get("id"): s for s in jobs("claude-review.yml")["review"]["steps"] if s.get("id")}
    (tmp_path / ".dx-central").symlink_to(ROOT, target_is_directory=True)
    (tmp_path / "bin").mkdir()
    gh = tmp_path / "bin" / "gh"
    gh.write_text(GH)
    gh.chmod(0o755)
    (tmp_path / "previous.json").write_text("{}")
    (tmp_path / "open-threads.json").write_text("[]")
    execution = tmp_path / "execution.json"
    if log is not None:
        execution.write_text(log)
    env = {k: "" for k in steps["verdict"]["env"]}
    env.update(PATH=f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}", HOME=str(tmp_path), FAKE=str(tmp_path), LEFT=str(left), RESET=str(reset),
               RUNNER_TEMP=str(tmp_path), GITHUB_REPOSITORY="o/r", GITHUB_SERVER_URL="https://github.com", GITHUB_RUN_ID="1",
               GITHUB_OUTPUT=str(tmp_path / "out"), GITHUB_STEP_SUMMARY=str(tmp_path / "summary"), GH_TOKEN="x", BOT="b[bot]", PR="9",
               SHA="a" * 40, BASE="b" * 40, MODE="full", OWN="true", FLOOR="low", COUNT="0", OUT=out,
               DX_RATE_NOTE=str(tmp_path / "note"), DX_SERVER_NOTE="1", PYTHONDONTWRITEBYTECODE="1")
    env[var] = str(execution)
    done = subprocess.run(["bash", "-c", steps["verdict"]["run"]], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    subprocess.run(["bash", "-c", steps["rate"]["run"]], env={**env, "GITHUB_OUTPUT": str(tmp_path / "rate")}, cwd=tmp_path, check=True, timeout=60)
    rate = (tmp_path / "rate").read_text().strip() if (tmp_path / "rate").exists() else ""
    calls = (tmp_path / "gh.log").read_text() if (tmp_path / "gh.log").exists() else ""
    return done, (tmp_path / "out").read_text().splitlines(), rate.removeprefix("reset="), calls


def assert_left_to_the_limit(done, out, calls):
    assert done.returncode == 1, "nothing merges on a review that never finished"
    assert {"risk=high", "complexity=high", "blocking=true"} <= set(out)
    assert "::error::GitHub's API rate limit cut the review" in done.stdout and LIMIT not in done.stdout + done.stderr
    assert "no structured verdict" not in done.stdout
    assert set(calls.splitlines()) <= {"api rate_limit"}, "no label, no comment: the limit is spent"


@pytest.mark.parametrize("var", ["EXECUTION_FILE", "MORE1_EXECUTION_FILE", "MORE2_EXECUTION_FILE", "MORE3_EXECUTION_FILE", "VERIFY_EXECUTION_FILE"])
def test_a_review_the_limit_cut_before_its_verdict_notes_the_reset(tmp_path, var):
    done, out, reset, calls = cut_review(tmp_path, result(LIMIT), var=var)
    assert_left_to_the_limit(done, out, calls)
    assert reset == str(RESET) and "2030-03-17 17:46 UTC" in done.stdout


@pytest.mark.parametrize("text, left, reset", [(LIMIT, 5000, 1), (LIMIT, 0, 1), (SECONDARY, 0, RESET)])
def test_a_limit_already_reset_or_a_secondary_one_is_noted_a_minute_ahead(tmp_path, text, left, reset):
    before = int(time.time())
    done, out, noted, calls = cut_review(tmp_path, result(text), left=left, reset=reset)
    assert_left_to_the_limit(done, out, calls)
    assert before + 60 <= int(noted) <= int(time.time()) + 60


@pytest.mark.parametrize("log", [
    result(LIMIT, error=False), result(LIMIT, kind="user"), result(f"The diff handles {LIMIT}"),
    result(f"{LIMIT} is what the diff handles"), result("Reached the maximum number of turns"), LIMIT, None,
], ids=["not-an-error", "not-the-result", "a-mention", "a-longer-answer", "another-reason", "unreadable", "missing"])
def test_a_review_cut_for_another_reason_did_not_finish_as_before(tmp_path, log):
    done, out, reset, calls = cut_review(tmp_path, log)
    assert done.returncode == 1 and reset == ""
    assert {"risk=high", "complexity=high", "blocking=true"} <= set(out)
    assert "::error::The reviewer returned no structured verdict." in done.stdout
    assert "--add-label risk:high,complexity:high" in calls and "did not finish" in calls


def test_a_review_with_a_verdict_is_never_left_to_the_limit(tmp_path):
    verdict = {"risk": "low", "complexity": "low", "blocking": False, "type": "fix", "summary": "Fine.", "findings": [],
               "description_matches": True, "resolved_threads": []}
    done, out, reset, calls = cut_review(tmp_path, result(LIMIT), out=json.dumps(verdict))
    assert reset == "" and "rate limit cut" not in done.stdout
    assert "api rate_limit" not in calls
    assert done.returncode == 0 and "blocking=false" in out, done.stdout + done.stderr
