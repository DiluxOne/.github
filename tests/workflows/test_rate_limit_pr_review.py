"""#1533 C2: a review that hits GitHub's API rate limit adds no
`needs-human` and runs again after the reset. claude-review.yml's review
job notes the reset (scripts/gh-wait.sh, DX_RATE_NOTE) into its
`rate-limited` output, a workflow output too; its own `rate-limited` job
writes `rate_limited_job=review` on the board once the limit reset. The
pipelines neither decide the merge nor start a fix round on that review;
the sweep's head checks ask for nothing while the board holds it at the
head, and the waiting view shows it on GitHub's rate limit, never on the
maintainer."""
import importlib.util
import re
from pathlib import Path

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
