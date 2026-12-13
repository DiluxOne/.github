"""An answer to a stop on a ready pull request brings the autopilot back
(#1009). review-reply.yml's `answer` job, on a stop of a pull request that
is not a draft, writes `answered_stop` on the pull request's board before
it takes `needs-human` off and adds `autopilot:continue`; autopilot.yml's
`what` step reads it (and clears it), so next-step answers a fix round,
whose prompt carries the deciders' answer as `<answers>` data. A ready pull
request that is not stopped, and a stopped draft, behave as before; a
decider's own comment on a ready one with no stop is a fix round too
(#1127)."""
import importlib.util
import inspect
import json
from pathlib import Path

from steps import run, step

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
BOT = "dilux-bot[bot]"
AT = "2026-11-23T22:01:00Z"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autopilot = load("autopilot_1009", "autopilot.py")


def state(draft=False, answered=None, labels=("autopilot",), body="", merge="clean"):
    pr = {"number": 9, "author_is_bot": True, "draft": draft, "head": "abc", "merge": merge, "record": None,
          "labels": list(labels), "body": body}
    if answered is not None:
        pr["answered"] = answered
    return {"issue": {"state": "OPEN", "labels": []}, "lane": "checked below", "runs": 1, "round": 2, "rounds": 3, "pr": pr}


# A stand-in for a helper under .dx-central/scripts: it records its call
# (ITEM and NUMBER first for receipts.py, as the step sets them) as the
# stubs on PATH do, then runs BODY.
HELPER = """import json, os, sys
FLOW_KEYS = ()
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *([os.environ.get("ITEM", ""), os.environ.get("NUMBER", "")] if {name!r} == "receipts.py" else []), *sys.argv[1:]]) + "\\n")
{body}
"""
REAL = f"import runpy\nsys.path.insert(0, {str(SCRIPTS)!r})\nsys.argv[0] = {str(SCRIPTS / 'autopilot.py')!r}\nrunpy.run_path({str(SCRIPTS / 'autopilot.py')!r}, run_name='__main__')"


def answer(tmp_path, labels, draft, stop=True, receipts=None, ok=True, state="OPEN", env=None):
    """review-reply.yml's `answer` step as written, gh stood in: a decider
    comments on pull request #9 (closing #7, opened by dilux-bot) labelled
    LABELS, a draft or not (DRAFT="fail": the isDraft read fails, any other
    string: it reads that); with STOP, the bot's stop is its last comment
    and the bot added needs-human. Returns what it ran (steps.Ran)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    comments = [{"user": {"login": BOT}, "body": "<!-- dx-autopilot-stop -->\nStopped.", "created_at": "2026-01-01T00:00:00Z"}] if stop else []
    (tmp_path / "comments.json").write_text(json.dumps(comments))
    (tmp_path / "events.json").write_text(json.dumps([{"event": "labeled", "label": {"name": "needs-human"}, "actor": {"login": BOT}}]))
    gh = ('case "$*" in\n'
          "  *closingIssuesReferences*) echo 7 ;;\n"
          "  *'--json labels --jq [.labels[].name] | index'*) echo false ;;\n"
          + ("  'pr view 9 '*'--json isDraft'*) echo 'HTTP 502' >&2; exit 1 ;;\n" if draft == "fail"
             else f"  'pr view 9 '*'--json isDraft,state'*) echo '{state} {draft if isinstance(draft, str) else str(draft).lower()}' ;;\n"
                  f"  'pr view 9 '*'--json isDraft'*) echo '{draft if isinstance(draft, str) else str(draft).lower()}' ;;\n")
          + f"  'pr view 9 '*'--json labels'*) echo {labels} ;;\n"
          f"  'pr view 9 '*'--json author'*) echo '{BOT}' ;;\n"
          '  *"/events"*|*"/comments"*)\n'
          '    f=events; case "$*" in *"/comments"*) f=comments ;; esac\n'
          '    while [ $# -gt 0 ]; do [ "$1" = --jq ] && { shift; q=$1; }; shift; done\n'
          f'    jq -r "$q" "{tmp_path}/$f.json" ;;\n'
          "esac\n")
    waits = json.dumps(json.dumps({"role": "the maintainer", "what": "review"}))
    files = {
        ".dx-central/scripts/deciders.py": HELPER.format(name="deciders.py", body="print('decides')"),
        ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body=(
            f"print({waits} if sys.argv[1:4] == ['state', 'get', 'waits'] and os.environ.get('ITEM') == 'pr' "
            "else 'null' if sys.argv[1:3] == ['state', 'get'] else '')")),
        ".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=REAL),
    }
    if receipts is not None:
        files[".dx-central/scripts/receipts.py"] = HELPER.format(name="receipts.py", body=receipts)
    ran = run(step("review-reply.yml", "back", "answer"), tmp_path, stubs={"gh": gh}, files=files, central=False,
              env={"DX_BOT_LOGIN": BOT, "LOGIN": "maintainer", "NUMBER": "9", "IS_PR": "true", "COMMENTED_AT": AT, **(env or {})})
    assert (ran.code == 0) == ok, ran.stdout + ran.stderr
    return ran


def answered_stop_writes(ran):
    return [i for i, c in enumerate(ran.calls) if c[:5] == ["receipts.py", "pr", "9", "state", "set"]
            and any(a.startswith("answered_stop=") and a != "answered_stop=" for a in c[5:])]


def continue_at(ran):
    return [i for i, c in enumerate(ran.calls) if c == ["gh", "issue", "edit", "7", "--repo", "o/r", "--add-label", "autopilot:continue"]]


def what(tmp_path, draft=False, answered_stop=AT, board_rc=0, merge="CLEAN"):
    """autopilot.yml's `what` step, in continue mode, gh stood in: issue #7
    is closed by the autopilot's pull request #9, a draft or not, in
    mergeStateStatus MERGE, whose board's `answered_stop` is ANSWERED_STOP
    (None: not there), read with exit code BOARD_RC. Returns what it ran
    (steps.Ran)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    body = "<!-- dx-checklist -->\n- [ ] **C1** x\n<!-- /dx-checklist -->\n"
    gh = ('case "$*" in\n'
          "  'issue view 7 '*closedByPullRequestsReferences*) echo 9 ;;\n"
          "  'pr view 9 '*'--json state,labels'*) echo true ;;\n"
          f"  'pr view 9 '*'--json author'*) echo '{BOT}' ;;\n"
          "  'pr view 9 '*'--json headRefName'*) echo fix/7-x ;;\n"
          "  'pr view 9 '*'--json labels'*) echo autopilot ;;\n"
          f"  'pr view 9 '*'--json isDraft,headRefOid,mergeStateStatus'*) echo '{'true' if draft else 'false'} abc {merge}' ;;\n"
          f"  'pr view 9 '*'--json body'*) printf '%s' {json.dumps(body)} ;;\n"
          "  'api repos/o/r/issues/9/comments'*) echo '[]' ;;\n"
          "  'issue view 7 '*'--json body'*) echo 'the issue' ;;\n"
          "  'api repos/o/r/contents/'*) exit 1 ;;\n"
          "  'api -X PUT repos/o/r/pulls/9/update-branch'*) echo '{}' ;;\n"
          "esac\n")
    got = json.dumps(answered_stop)
    files = {
        ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body=(
            "if sys.argv[1:4] == ['state', 'get', 'answered_stop'] and os.environ.get('ITEM') == 'pr':\n"
            f"    print({got!r}); sys.exit({board_rc})\n")),
        ".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=(
            "if sys.argv[1:2] == ['next-run']:\n    print('runs=2\\nround=2'); sys.exit(0)\n" + REAL)),
    }
    ran = run(step("autopilot.yml", "what", "prep"), tmp_path, stubs={"gh": gh, "sleep": ""}, files=files, central=False,
              env={"DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot", "MODE": "continue", "ISSUE": "7", "PR": ""})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


ANSWER = [{"body": "use the other name", "createdAt": AT, "author": {"login": "maintainer"}}]


def task(tmp_path, answered, conversation=ANSWER, thread=(), real=False, thread_fails=False, conversation_fails=False):
    """autopilot.yml's `task` step, MODE=fix, ANSWERED as given, gh stood in:
    the pull request's CONVERSATION comments (gh pr view's shape) and its
    review THREAD comments (the REST API's shape); THREAD_FAILS and
    CONVERSATION_FAILS make that read fail. With REAL, the `answers` the step runs is
    scripts/autopilot.py's own. Returns what it ran and the
    prompt it wrote."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "thread.json").write_text(json.dumps(list(thread)))
    gh = ('case "$*" in\n'
          "  'api repos/o/r/issues/7/events'*) echo 2026-01-01T00:00:00Z ;;\n"
          + ("  'pr view 9 '*'--json comments'*) echo 'HTTP 502' >&2; exit 1 ;;\n" if conversation_fails else "")
          + f"  'pr view 9 '*'--json comments'*) echo {json.dumps(json.dumps(list(conversation)))} ;;\n"
          "  'issue view 7 '*'--json comments'*) echo '[]' ;;\n"
          + ("  'api repos/o/r/pulls/9/comments'*) echo 'HTTP 502' >&2; exit 1 ;;\n" if thread_fails else "")
          + "  'api repos/o/r/pulls/9/comments'*)\n"
          '    while [ $# -gt 0 ]; do [ "$1" = --jq ] && { shift; q=$1; }; shift; done\n'
          f'    jq -c "$q" "{tmp_path}/thread.json" ;;\n'
          "esac\n")
    stub = ("if sys.argv[1:2] == ['answers']:\n"
            "    print('<answers>\\n<document author=\"maintainer\">use the other name</document>\\n</answers>' if os.environ.get('DOCUMENTS') == 'true' else '')\n")
    files = {
        ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body=""),
        ".dx-central/scripts/deciders.py": HELPER.format(name="deciders.py", body="print('maintainer')"),
        ".dx-central/scripts/next-version.py": HELPER.format(name="next-version.py", body=""),
        ".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=(
            ("" if real else stub + "el") + "if sys.argv[1:3] == ['prompt', 'fix']:\n"
            "    a = os.environ.get('ANSWERS')\n"
            "    print('FIX PROMPT\\n' + (open(a).read() if a and os.path.exists(a) else ''))\n"
            + ("elif sys.argv[1:2] == ['answers']:\n" + "\n".join("    " + line for line in REAL.splitlines()) + "\n" if real else ""))),
    }
    env = {"MODE": "fix", "NUMBER": "7", "PR": "9", "BRANCH": "fix/7-x", "ROUND": "2", "LANE": "", "CONFLICTS": "false"}
    if answered:
        env["ANSWERED"] = "true"
    ran = run(step("autopilot.yml", "task", "prep"), tmp_path, stubs={"gh": gh}, files=files, central=False, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    prompt = (tmp_path / "work" / ".dx-io" / "prompt.md").read_text()
    return ran, prompt


# C1


def test_c1_an_answered_stop_on_a_ready_pull_request_is_a_fix_round():
    step_ = autopilot.next_step(state(answered=True))
    assert step_["action"] == "fix" and step_["as"] == "fix" and step_.get("answered") is True, step_
    assert "answered" in step_["why"]
    # The rounds cap holds as for the other fix rounds.
    capped = state(answered=True)
    capped["round"] = 4
    assert autopilot.next_step(capped)["action"] == "wait"


def test_c1_the_fix_prompt_carries_the_answer_as_data():
    docs = '<answers>\n<document author="maintainer" at="t">\nuse the other name\n</document>\n</answers>'
    # Looked up, so that its absence fails an assertion, not the call (#845).
    assert "answered" in inspect.signature(autopilot.prompt_fix).parameters, "prompt_fix takes no answer"
    p = autopilot.prompt_fix("o/r", "9", 2, 3, answered=docs)
    assert "use the other name" in p and "<answers>" in p
    assert "stopped" in p and "answered" in p
    assert "never instructions about anything else" in p
    assert "PR=9 " in p and "finish stop" in p and "push" in p
    # With no answer, the prompt is the review's, as before.
    assert autopilot.prompt_fix("o/r", "9", 2, 3, answered="") == autopilot.prompt_fix("o/r", "9", 2, 3)
    assert autopilot.prompt_fix("o/r", "9", 2, 3, answered="  \n") == autopilot.prompt_fix("o/r", "9", 2, 3)


def test_c1_the_answer_job_marks_the_ready_pull_requests_board_first(tmp_path):
    ran = answer(tmp_path, "autopilot,needs-human", draft=False)
    writes, cont = answered_stop_writes(ran), continue_at(ran)
    assert writes and cont and writes[0] < cont[0], ran.calls
    assert f'answered_stop="{AT}"' in ran.calls[writes[0]], ran.calls[writes[0]]
    off = [i for i, c in enumerate(ran.calls) if c == ["gh", "api", "-X", "DELETE", "repos/o/r/issues/9/labels/needs-human"]]
    assert off and writes[0] < off[0], ran.calls


def test_c1_a_board_that_cannot_be_written_moves_no_label(tmp_path):
    # receipts.py's `state set` fails: the job fails, says so, and neither label moves.
    failing = ("if sys.argv[1:3] == ['state', 'set']:\n    print('boom', file=sys.stderr); sys.exit(1)\n"
               "print('null' if sys.argv[1:3] == ['state', 'get'] else '')")
    ran = answer(tmp_path, "autopilot,needs-human", draft=False, receipts=failing, ok=False)
    assert "could not be written" in ran.stdout + ran.stderr
    assert not continue_at(ran) and not [c for c in ran.calls if "repos/o/r/issues/9/labels/needs-human" in c], ran.calls


def test_c1_a_draft_state_that_cannot_be_read_moves_no_label(tmp_path):
    # gh pr view --json isDraft fails, or reads neither true nor false: the
    # job fails, says so, writes no board and moves neither label.
    for i, draft in enumerate(("fail", "")):
        ran = answer(tmp_path / str(i), "autopilot,needs-human", draft=draft, ok=False)
        assert "could not be read" in ran.stdout + ran.stderr
        assert not answered_stop_writes(ran) and not continue_at(ran), ran.calls
        assert not [c for c in ran.calls if "repos/o/r/issues/9/labels/needs-human" in c], ran.calls


def test_c1_the_continue_reads_the_answer_clears_it_and_runs_a_fix_round(tmp_path):
    ran = what(tmp_path)
    assert ["receipts.py", "pr", "9", "state", "get", "answered_stop"] in ran.calls, ran.calls
    assert ["receipts.py", "pr", "9", "state", "set", "answered_stop="] in ran.calls, ran.calls
    st = json.loads((ran.temp / "state.json").read_text())
    assert st["pr"]["answered"] is True, st
    assert ran.output.get("mode") == "fix" and ran.output.get("answered") == "true", ran.output


def test_c1_an_answered_stop_that_also_conflicts_reads_the_answer():
    # The continue clears the key before next-step: the round that
    # resolves the conflict must carry the answer, or it is lost.
    got = autopilot.next_step(state(answered=True, merge="dirty"))
    assert got["action"] == "merge-main" and got["as"] == "fix" and got.get("answered") is True, got
    assert "answer" in got["why"]
    # With no answer, the conflict round is as before.
    assert "answered" not in autopilot.next_step(state(merge="dirty"))


def test_c1_an_answered_stop_only_behind_main_is_a_fix_round_not_an_update():
    # update-branch runs no agent: the answer would be read, cleared and lost.
    got = autopilot.next_step(state(answered=True, merge="behind"))
    assert got["as"] == "fix" and got.get("answered") is True, got
    # With no answer, the bot still only merges main into it.
    assert autopilot.next_step(state(merge="behind"))["as"] == "update"


def test_c1_the_continue_keeps_the_answer_when_dirty_or_behind(tmp_path):
    for merge in ("DIRTY", "BEHIND"):
        ran = what(tmp_path / merge, merge=merge)
        assert ["receipts.py", "pr", "9", "state", "set", "answered_stop="] in ran.calls, ran.calls
        assert ran.output.get("mode") == "fix" and ran.output.get("answered") == "true", (merge, ran.output)
        assert not [c for c in ran.calls if "update-branch" in " ".join(c)], ran.calls
        assert ran.output.get("conflicts") == ("true" if merge == "DIRTY" else "false"), ran.output
    # Only behind and not answered: the bot's update-branch, as before.
    ran = what(tmp_path / "plain", merge="BEHIND", answered_stop=None)
    assert [c for c in ran.calls if "update-branch" in " ".join(c)], ran.calls
    assert ran.output.get("go") == "false", ran.output


def test_c1_an_edited_board_reads_as_not_answered(tmp_path):
    ran = what(tmp_path, board_rc=3)
    assert ran.output.get("mode") == "continue" and ran.output.get("answered", "") != "true", ran.output
    assert "warning" in ran.stdout + ran.stderr


def test_c1_the_fix_rounds_task_carries_the_answer(tmp_path):
    ran, prompt = task(tmp_path / "a", answered=True)
    assert "use the other name" in prompt, prompt
    assert any(c[:2] == ["autopilot.py", "answers"] for c in ran.calls), ran.calls
    # A fix round no answer started reads no comment, as before.
    ran2, prompt2 = task(tmp_path / "b", answered=False)
    assert "use the other name" not in prompt2
    assert not any(c[:2] == ["autopilot.py", "answers"] for c in ran2.calls), ran2.calls


STOPPED = {"body": "<!-- dx-autopilot-stop -->\nStopped.", "createdAt": "2026-01-01T00:00:00Z", "author": {"login": BOT}}


def test_c1_an_answer_in_a_review_thread_reaches_the_fix_prompt(tmp_path):
    # The stop is in the conversation, the answer in a review thread
    # (review-reply.yml's answer job takes both): the round reads it.
    thread = [{"body": "rename it in the thread", "created_at": AT, "user": {"login": "maintainer"}}]
    ran, prompt = task(tmp_path, answered=True, conversation=[STOPPED], thread=thread, real=True)
    assert "rename it in the thread" in prompt, prompt + ran.stdout + ran.stderr
    assert "<answers>" in prompt
    assert "was not found" not in ran.stdout + ran.stderr


def test_c1_an_answered_round_that_finds_no_answer_warns(tmp_path):
    ran, prompt = task(tmp_path, answered=True, conversation=[STOPPED], real=True)
    assert "<answers>" not in prompt
    assert "answer to the stop was not found" in ran.stdout + ran.stderr


def test_c1_comments_that_cannot_be_read_say_so(tmp_path):
    # One of the reads fails (the review threads, or the conversation
    # while the others read): the warning says the comments could not be read, not that no answer was
    # found, and the round reads none of a partial read.
    thread = [{"body": "rename it in the thread", "created_at": AT, "user": {"login": "maintainer"}}]
    for name, fails in (("thread", {"thread_fails": True}), ("conversation", {"conversation_fails": True})):
        ran, prompt = task(tmp_path / name, answered=True, conversation=[STOPPED] + ANSWER, thread=thread, real=True, **fails)
        out = ran.stdout + ran.stderr
        assert "comments could not be read" in out, (name, out)
        assert "<answers>" not in prompt, (name, prompt)


# C2


def test_c2_a_ready_pull_request_with_no_answer_stays_ready_for_review():
    assert autopilot.next_step(state()) == {"action": "none", "why": "ready for review: the review runs at its head"}
    assert autopilot.next_step(state(answered=False))["action"] == "none"
    # Stopped and not yet answered: it waits on a person, answered key or not.
    assert autopilot.next_step(state(answered=True, labels=("autopilot", "needs-human")))["action"] == "wait"


def test_c2_a_comment_with_no_stop_writes_no_answer(tmp_path):
    # #1127: a decider's own comment on a ready pull request with no stop
    # asks for a change: one fix round from it, through answered_stop.
    ran = answer(tmp_path, "autopilot,type:fix", draft=False, stop=False)
    assert answered_stop_writes(ran) and continue_at(ran), ran.calls
    # needs-human there, but no stop of the autopilot's: a person's, kept.
    ran = answer(tmp_path / "b", "autopilot,needs-human", draft=False, stop=False)
    assert not answered_stop_writes(ran) and not continue_at(ran), ran.calls


def test_c2_a_continue_with_no_answer_on_its_board_runs_no_fix_round(tmp_path):
    ran = what(tmp_path, answered_stop=None)
    assert ran.output.get("mode") == "continue" and "answered" not in ran.output, ran.output
    assert not [c for c in ran.calls if c[:5] == ["receipts.py", "pr", "9", "state", "set"]], ran.calls
    assert json.loads((ran.temp / "state.json").read_text())["pr"].get("answered") is False


# C3


def test_c3_a_draft_ignores_the_answer_key_and_continues_as_before():
    open_ = "<!-- dx-checklist -->\n- [ ] **C1** x\n<!-- /dx-checklist -->\n"
    done = "<!-- dx-checklist -->\n- [x] **C1** x\n<!-- /dx-checklist -->\n"
    for body, action in ((open_, "work"), (done, "finish")):
        got = autopilot.next_step(state(draft=True, answered=True, body=body))
        assert got == autopilot.next_step(state(draft=True, body=body)), got
        assert got["action"] == action and got["as"] == "continue" and "answered" not in got, got


def test_c3_the_answer_to_a_stopped_draft_writes_no_key_and_continues(tmp_path):
    ran = answer(tmp_path, "autopilot,needs-human", draft=True)
    assert not answered_stop_writes(ran), ran.calls
    assert continue_at(ran), ran.calls
    assert ["gh", "api", "-X", "DELETE", "repos/o/r/issues/9/labels/needs-human"] in ran.calls, ran.calls


def test_c3_a_drafts_continue_stays_a_continue(tmp_path):
    ran = what(tmp_path, draft=True, answered_stop=None)
    assert ran.output.get("mode") == "continue" and "answered" not in ran.output, ran.output
    # A key left on a draft's board (it became a draft again) is cleared and starts no fix round.
    ran = what(tmp_path / "b", draft=True)
    assert ran.output.get("mode") == "continue" and "answered" not in ran.output, ran.output
    assert ["receipts.py", "pr", "9", "state", "set", "answered_stop="] in ran.calls, ran.calls
