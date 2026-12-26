"""One round of the autopilot at a time for each branch, whatever started it
(#1373): a fix round is keyed by the issue its branch works on, as a round
started from the issue is, so the two wait for each other; the round that
waited starts from the branch's head and answers what is still pending."""
from steps import EXPR, evaluate, run, step, workflow

# The rounds of a pull request's fix: (workflow, job).
FIX_CALLERS = (
    ("org-pull-request.yml", "autopilot-fix"),
    ("org-pull-request.yml", "autopilot-queue"),
    # #1610: this repository's rounds, of a push's review or an edit's, run
    # in pull-request-engine.yml; its `read` reads the branch's issue
    # (scripts/pr-run.py, `round-of`), as pull-request.yml's key job does.
    ("pull-request-engine.yml", "autopilot-fix"),
)
CALLER_FILES = ["org-pull-request.yml", "pull-request.yml"]


def key_of(wf, branch, tmp_path):
    """What WF's `autopilot-key` job says the round is of, for BRANCH."""
    s = step(wf, "key", job="autopilot-key")
    ran = run(s, tmp_path, env={"HEAD_REF": branch}, central=False)
    assert ran.code == 0, ran.stderr
    return ran.output.get("issue", "")


def group(inputs):
    """autopilot.yml's concurrency group for a call with INPUTS."""
    conc = workflow("autopilot.yml")["concurrency"]
    assert conc["cancel-in-progress"] is False
    ctx = {"github.repository": "o/r"}
    ctx.update({f"inputs.{k}": "" for k in ("mode", "issue", "pr", "round-of", "description-ok", "central-ref")})
    ctx.update({f"inputs.{k}": v for k, v in inputs.items()})
    return EXPR.sub(lambda m: str(evaluate(m.group(1), ctx)), conc["group"])


def caller_inputs(wf, job, key, pr="326"):
    """The inputs WF's JOB passes to autopilot.yml, its expressions read with
    the key job's output KEY and the pull request PR."""
    ctx = {"needs.autopilot-key.outputs.issue": key, "github.event.pull_request.number": pr,
           "needs.read.outputs.round-of": key, "needs.read.outputs.number": pr}
    out = {}
    for name, value in (workflow(wf)["jobs"][job].get("with") or {}).items():
        if name not in ("mode", "pr", "round-of"):
            continue
        text = str(value)
        whole = EXPR.fullmatch(text.strip())
        if whole and whole.group(1).startswith("format("):
            out[name] = pr
        else:
            out[name] = EXPR.sub(lambda m: str(evaluate(m.group(1), ctx)), text)
    return out


def test_c1_the_key_job_reads_the_issue_from_the_branch(tmp_path):
    for i, wf in enumerate(CALLER_FILES):
        assert key_of(wf, "feat/287-x", tmp_path / str(i)) == "287", wf
        assert key_of(wf, "fix!/287-two-words", tmp_path / f"{i}b") == "287", wf


def test_c1_a_fix_round_waits_for_the_issues_continue_round(tmp_path):
    key = key_of("pull-request.yml", "feat/287-x", tmp_path)
    continue_round = group({"mode": "continue", "issue": "287"})
    for wf, job in FIX_CALLERS:
        fix_round = group(caller_inputs(wf, job, key))
        assert fix_round == continue_round == "autopilot-o/r-287", (wf, job, fix_round)


def test_c1_the_key_job_reads_nothing_and_holds_nothing():
    for wf in CALLER_FILES:
        jobs = workflow(wf)["jobs"]
        assert "autopilot-key" in jobs, wf
        job = jobs["autopilot-key"]
        assert job.get("permissions") == {}, wf
        s = step(wf, "key", job="autopilot-key")
        # The branch is untrusted text: through env, never in the script.
        assert "head.ref" in str(s["env"]["HEAD_REF"]), wf
        assert "${{" not in s["run"], wf
        for st in job["steps"]:
            assert "uses" not in st, wf
            assert "secrets" not in str(st), wf
        assert "issue" in job["outputs"], wf


def test_c2_every_fix_caller_passes_the_branchs_issue():
    for wf, job in FIX_CALLERS:
        j = workflow(wf)["jobs"][job]
        needs = j["needs"] if isinstance(j["needs"], list) else [j["needs"]]
        if wf == "pull-request-engine.yml":
            from engine import read_outputs
            assert "read" in needs and j["with"]["round-of"] == "${{ needs.read.outputs.round-of }}", (wf, job)
            bot = {"vars.DX_BOT_LOGIN": "b", "github.event.pull_request.user.login": "b"}
            assert read_outputs({**bot, "github.event.pull_request.head.ref": "fix!/287-two-words"})["round-of"] == "287"
            assert read_outputs({**bot, "github.event.pull_request.head.ref": "my-branch"})["round-of"] == ""
            assert j["if"].startswith("always()"), (wf, job)
            continue
        assert "autopilot-key" in needs, (wf, job)
        assert j["with"]["round-of"] == "${{ needs.autopilot-key.outputs.issue }}", (wf, job)
        # It runs when the key job did, whatever the gates before it did.
        assert j["if"].startswith("always()"), (wf, job)


def test_c2_a_round_that_waited_starts_from_the_branchs_head(tmp_path):
    s = step("autopilot.yml", "The working tree", job="work")
    # Never the event's commit: the branch as it is when the round starts.
    text = str(s)
    for sha in ("github.sha", "head.sha", "head_sha", "GITHUB_SHA"):
        assert sha not in text, sha
    ran = run(s, tmp_path, central=False, stubs={"git": "true", "base64": "echo x", "sleep": "true"},
              env={"TOKEN": "t", "BRANCH": "feat/287-x", "DEFAULT": "main", "REPRO_TEST": "",
                   "GITHUB_SERVER_URL": "https://github.com", "DX_BOT_LOGIN": "b", "DX_BOT_ID": "1"})
    assert ran.code == 0, ran.stderr
    git = ran.of("git")
    fetch = next(i for i, c in enumerate(git) if "fetch" in c)
    assert "+refs/heads/*:refs/remotes/origin/*" in git[fetch]
    checkout = git.index(["checkout", "-q", "-B", "feat/287-x", "origin/feat/287-x"])
    # The fetch is the round's own, when it starts, before the checkout.
    assert fetch < checkout


# --- C3, C4: what a round that waited still has to do -----------------------

import importlib.util
import json
import os
from pathlib import Path

from steps import ROOT

ASK = "<!-- dx-autopilot-ask -->"
BOT = "dilux-bot[bot]"


def autopilot():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("autopilot_1373", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "pending"), "autopilot.py has no pending()"
    return mod


def comment(login, at, body):
    return {"author": {"login": login}, "createdAt": at, "body": body}


# A `continue` round asked at 07:30 by the sweep, while another round of
# its branch worked; that round started at 07:05 (its board's
# `round_started`), read the maintainer's answer of 07:00, pushed at 07:45
# and asked its question at 07:50.
REQUESTED = "2026-12-19T07:30:00Z"
STARTED = "2026-12-19T07:05:00Z"
READ = [comment("maintainer", "2026-12-19T07:00:00Z", "Use the short label."),
        comment(BOT, "2026-12-19T06:00:00Z", ASK + "\nWhich label?"),
        comment(BOT, "2026-12-19T07:50:00Z", ASK + "\nAnd the icon?")]


def test_c3_nothing_is_pending_once_the_round_before_did_it():
    ap = autopilot()
    got = ap.pending(READ, {"maintainer"}, fix="", requested_at=REQUESTED, head_at="2026-12-19T07:45:33Z", prev_started=STARTED)
    assert got["answers"] == [] and got["fix"] == ""
    assert got["waited"] is True
    assert "done by the round before it" in got["done"]


def test_c3_a_round_that_did_not_wait_or_has_something_to_do_goes_on():
    ap = autopilot()
    # Nothing moved since it was asked: it did not wait, it runs as today
    # (a sweep's continue of a run that ran out of time, for one).
    assert ap.pending(READ[:2], {"maintainer"}, requested_at="2026-12-19T08:00:00Z", head_at="2026-12-19T07:45:33Z")["done"] == ""
    # A re-run, or a time it could not read: never "done".
    assert ap.pending(READ, {"maintainer"}, requested_at="", head_at="2026-12-19T07:45:33Z")["done"] == ""
    # A decider wrote after the last end: that is still to answer.
    late = READ + [comment("maintainer", "2026-12-19T07:55:00Z", "Keep the icon.")]
    got = ap.pending(late, {"maintainer"}, requested_at=REQUESTED, head_at="2026-12-19T07:45:33Z")
    assert got["done"] == "" and [a["text"] for a in got["answers"]] == ["Keep the icon."]
    # Anyone else's comment is no answer.
    other = READ + [comment("someone", "2026-12-19T07:55:00Z", "Do it my way.")]
    assert "done by" in ap.pending(other, {"maintainer"}, requested_at=REQUESTED, head_at="2026-12-19T07:45:33Z", prev_started=STARTED)["done"]


# The review of #1396: round 1 started at 06:55 and read the comments then.
# The maintainer wrote at 07:10, which asked this round (07:12), and round
# 1 ended with a question at 07:50, later than the comment, which it never
# read.
DURING = [comment(BOT, "2026-12-19T06:00:00Z", ASK + "\nWhich label?"),
          comment("maintainer", "2026-12-19T07:10:00Z", "Use the blue one."),
          comment(BOT, "2026-12-19T07:50:00Z", ASK + "\nAnd the icon?")]


def test_c3_a_comment_made_while_the_round_before_worked_is_still_pending():
    ap = autopilot()
    for started in ("2026-12-19T06:55:00Z", ""):
        got = ap.pending(DURING, {"maintainer"}, requested_at="2026-12-19T07:12:00Z", head_at="", prev_started=started)
        assert got["waited"] is True and got["done"] == "", started
    # Its push, too, proves nothing about the comment.
    assert ap.pending(DURING, {"maintainer"}, requested_at="2026-12-19T07:12:00Z", head_at="2026-12-19T07:40:00Z",
                      prev_started="2026-12-19T06:55:00Z")["done"] == ""
    # Had round 1 started after the comment, it read it: done.
    assert "done by" in ap.pending(DURING, {"maintainer"}, requested_at="2026-12-19T07:12:00Z", head_at="",
                                   prev_started="2026-12-19T07:11:00Z")["done"]


def test_c3_with_no_start_on_the_board_it_reads_from_the_end_before_the_request():
    ap = autopilot()
    # The 07:00 answer follows the 06:00 end: round 1 may have started
    # before it, so it is not taken as read.
    assert ap.pending(READ, {"maintainer"}, requested_at=REQUESTED, head_at="2026-12-19T07:45:33Z")["done"] == ""


def central_with_deciders(tmp_path, deciders, board=None):
    """A `.dx-central` that is this repository, but for deciders.py, which
    says DECIDERS are who decide (it reads GitHub otherwise), and
    receipts.py, whose pull request's board is `board` (JSON, `state get`)."""
    central = tmp_path / "work" / ".dx-central"
    (central / "scripts").mkdir(parents=True)
    for entry in ROOT.iterdir():
        if entry.name not in ("scripts", ".git"):
            (central / entry.name).symlink_to(entry)
    for entry in (ROOT / "scripts").iterdir():
        if entry.name not in ("deciders.py", "receipts.py"):
            (central / "scripts" / entry.name).symlink_to(entry)
    (central / "scripts" / "deciders.py").write_text(
        "import sys\nfor l in sys.stdin:\n    l = l.strip()\n    if l in %r:\n        print(l)\n" % (sorted(deciders),))
    (central / "scripts" / "receipts.py").write_text(
        "import json, os, sys\nboard = json.loads(%r)\n"
        "assert os.environ.get('ITEM') == 'pr' and os.environ.get('NUMBER') == '326'\n"
        "if sys.argv[1:3] == ['state', 'get']:\n    print(json.dumps(board.get(sys.argv[3])))\nelse:\n    sys.exit(1)\n" % (json.dumps(board or {}),))


def gh_stub(pr_comments, requested=REQUESTED, head_at="2026-12-19T07:45:33Z"):
    data = json.dumps(pr_comments).replace("'", "'\\''")
    return f"""case "$*" in
  "pr view 326 --repo o/r --json comments --jq .comments") echo '{data}' ;;
  "issue view 287 --repo o/r --json comments --jq .comments") echo '[]' ;;
  "api repos/o/r/pulls/326/comments --paginate"*) echo '[]' ;;
  "api repos/o/r/actions/runs/100 --jq .created_at") echo '{requested}' ;;
  "pr view 326 --repo o/r --json headRefOid --jq .headRefOid") echo 7c6e4ec7aaaa ;;
  "api repos/o/r/commits/7c6e4ec7aaaa --jq .commit.committer.date") echo '{head_at}' ;;
  *) exit 1 ;;
esac"""


def run_pending(tmp_path, asked, mode, pr_comments, answered="", board=None):
    central_with_deciders(tmp_path, {"maintainer"}, {"round_started": STARTED} if board is None else board)
    s = step("autopilot.yml", "pending", job="prep")
    return run(s, tmp_path, central=False, stubs={"gh": gh_stub(pr_comments)},
               env={"GH_TOKEN": "t", "ASKED": asked, "MODE": mode, "ISSUE": "287", "PR": "326", "ANSWERED": answered,
                    "GITHUB_RUN_ATTEMPT": "1", "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot"})


def test_c3_prep_ends_with_no_round_and_no_agent(tmp_path):
    ran = run_pending(tmp_path, "continue", "continue", READ)
    assert ran.code == 0, ran.stderr
    assert ran.output.get("go") == "false"
    assert "done by the round before it" in ran.stdout
    # Every later step of prep (the agent's task, its hand-off) waits on
    # `may`, which waits on this step's word.
    prep = workflow("autopilot.yml")["jobs"]["prep"]
    may = next(st for st in prep["steps"] if st.get("id") == "may")
    assert "steps.pending.outputs.go != 'false'" in may["if"]
    names = [st.get("id") or st.get("name") for st in prep["steps"]]
    assert names.index("pending") < names.index("may")


def test_c3_prep_runs_the_round_when_the_round_before_started_after_nothing_it_knows(tmp_path):
    # No `round_started` on the board: the answer of 07:00 may not have
    # been read, so the round runs.
    ran = run_pending(tmp_path, "continue", "continue", READ, board={})
    assert ran.code == 0, ran.stderr
    assert ran.output.get("go") != "false"


def test_c3_a_round_writes_when_it_started_on_the_board():
    prep = workflow("autopilot.yml")["jobs"]["prep"]
    names = [st.get("id") or st.get("name") for st in prep["steps"]]
    when = next(st for st in prep["steps"] if st.get("id") == "when")
    # Before the agent's task reads the deciders' comments.
    assert names.index("when") < names.index("task")
    assert 'state set "round_started=' in when["run"] and 'ITEM=pr NUMBER="$PR"' in when["run"]
    pending = next(st for st in prep["steps"] if st.get("id") == "pending")
    assert "state get round_started" in pending["run"] and 'PREV_STARTED_AT="$prev_started"' in pending["run"]


# The review blocks at the head (a fix asked), and the maintainer wrote at
# 07:55, after the autopilot's last end (its question of 07:50).
ANSWERED_LATE = READ + [comment("maintainer", "2026-12-19T07:55:00Z", "Keep the icon.")]


def test_c4_pending_returns_the_fix_and_the_answers():
    ap = autopilot()
    got = ap.pending(ANSWERED_LATE, {"maintainer"}, fix="the review blocks at the head",
                     requested_at=REQUESTED, head_at="2026-12-19T07:45:33Z")
    assert got["fix"] == "the review blocks at the head"
    assert got["answers"] == [{"login": "maintainer", "at": "2026-12-19T07:55:00Z", "text": "Keep the icon."}]
    assert got["done"] == ""


def test_c4_a_continue_that_finds_a_fix_runs_it_with_the_answers(tmp_path):
    # next-step turned the continue into a fix round (`what`'s mode).
    ran = run_pending(tmp_path, "continue", "fix", ANSWERED_LATE)
    assert ran.code == 0, ran.stderr
    assert ran.output.get("go") != "false"
    assert ran.output["answered"] == "true"
    assert ran.output["answered_at"] == "2026-12-19T07:55:00Z"


def test_c4_a_fix_round_reads_the_answers_too(tmp_path):
    ran = run_pending(tmp_path, "fix", "fix", ANSWERED_LATE)
    assert ran.code == 0, ran.stderr
    assert ran.output["answered"] == "true" and ran.output.get("go") != "false"
    # One a stop's answer already gave is left as `what` read it.
    again = run_pending(tmp_path / "again", "fix", "fix", ANSWERED_LATE, answered="true")
    assert "answered" not in again.output


def test_c4_the_fix_prompt_carries_what_the_pending_step_found():
    prep = workflow("autopilot.yml")["jobs"]["prep"]
    task = next(st for st in prep["steps"] if st.get("id") == "task")
    assert task["env"]["ANSWERED"] == "${{ steps.what.outputs.answered || steps.pending.outputs.answered }}"
    assert task["env"]["ANSWERED_AT"] == "${{ steps.what.outputs.answered_at || steps.pending.outputs.answered_at }}"
    # The fix prompt reads the answers when ANSWERED says so, from then on.
    assert 'if [ "${ANSWERED:-}" = true ]' in task["run"]
    assert 'SINCE="${ANSWERED_AT:-}"' in task["run"]


def test_c5_rounds_of_two_issues_run_at_the_same_time(tmp_path):
    seven = key_of("org-pull-request.yml", "feat/7-a", tmp_path / "7")
    eight = key_of("org-pull-request.yml", "fix/8-b", tmp_path / "8")
    assert (seven, eight) == ("7", "8")
    groups = {group(caller_inputs("org-pull-request.yml", "autopilot-fix", seven, pr="70")),
              group(caller_inputs("org-pull-request.yml", "autopilot-fix", eight, pr="80")),
              group({"mode": "continue", "issue": "7"})}
    assert groups == {"autopilot-o/r-7", "autopilot-o/r-8"}


def test_c5_a_branch_off_the_rule_keeps_the_pull_requests_key(tmp_path):
    for i, branch in enumerate(("my-branch", "feature/x-12", "Feat/12-x", "feat/12", "feat/12-x\nfix/9-y", "feat/1$(id)-x", "")):
        key = key_of("pull-request.yml", branch, tmp_path / str(i))
        assert key == "" or (branch.startswith("feat/12-x") and key == "12"), (branch, key)
        if key == "":
            assert group(caller_inputs("pull-request-engine.yml", "autopilot-fix", key, pr="326")) == "autopilot-o/r-326", branch
