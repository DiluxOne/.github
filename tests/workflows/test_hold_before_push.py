"""A round reads the issue's acceptance again before it writes (#1375).

Removing `accepted` holds the issue (#1189), but a round already under way
read it only when it started. Now `autopilot.py still-accepted` asks again,
in the `draft` job before the draft opens (between the Spec's agent and the
work's) and in the `apply` job before the push: whether the issue still
carries `accepted` and whether its PRD is still the one sealed with it. The
steps run as written, their helper scripts and gh stood in; the command's
own logic (`still_accepted`, its retries) runs from the real script."""
import importlib.util
from pathlib import Path

import yaml
from steps import run

ROOT = Path(__file__).resolve().parents[2]
WF = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))
HELD_MARK = "<!-- dx-autopilot-held -->"


def _load():
    spec = importlib.util.spec_from_file_location("autopilot_hold_before_push", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


AP = _load()


def fn(name):
    f = getattr(AP, name, None)
    assert callable(f), f"scripts/autopilot.py has no {name}"
    return f


def issue(*labels, parent=None):
    return {"number": 7, "labels": {"nodes": [{"name": n} for n in labels]}, "parent": parent, "body": "## PRD\n"}


HELPER = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *sys.argv[1:]]) + "\\n")
{body}
"""
# still-accepted answers what the test says (STILL: its exit code, SAID:
# its stdout); holder lets it through; anything else does nothing.
AUTOPILOT = ("def still_accepted(): pass\n"
             "cmd = sys.argv[1]\n"
             "if cmd == 'still-accepted':\n"
             "    print(os.environ.get('SAID', ''))\n"
             "    sys.exit(int(os.environ.get('STILL', '0')))\n"
             "elif cmd == 'holder': print('nobody holds it')\n")
RECEIPTS = "if sys.argv[1:3] == ['state', 'get'] and sys.argv[3] == 'held': print(os.environ.get('WAS') or 'null')\n"


def held_text(why="it carries no `accepted`"):
    return f"{HELD_MARK}\nThe autopilot did not use this round's work on #7: {why}, so it is held."


def job_step(job, key):
    return next(s for s in WF["jobs"][job]["steps"] if key in (s.get("id"), s.get("name")))


def run_step(tmp_path, job, key, still=0, said="", was=""):
    """The step KEY of JOB, for issue #7 and its draft #9, with
    still-accepted answering STILL (exit code) and SAID; WAS, the board's
    `held` before."""
    files = {".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=AUTOPILOT),
             ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body=RECEIPTS),
             ".dx-central/scripts/impact.py": HELPER.format(name="impact.py", body=""),
             ".dx-central/scripts/issue-schema.py": HELPER.format(name="issue-schema.py", body="print('{}')")}
    gh = ('case "$*" in\n'
          "  *'--json comments'*) echo 0 ;;\n"
          "  *'--json body'*) echo '## PRD' ;;\n"
          "  *'.type.name'*) echo Bug ;;\n"
          "esac")
    exprs = {"steps.bot.outputs.token": "t", "needs.prep.outputs.issue": "7", "needs.prep.outputs.pr": "9",
             "needs.draft.outputs.pr": "9", "needs.draft.outputs.branch": "fix/7-x", "needs.prep.outputs.branch": "fix/7-x",
             "needs.prep.outputs.started": "2026-12-19T06:00:00Z", "needs.prep.outputs.lane": "human-issue"}
    return run(job_step(job, key), tmp_path, central=False, files=files, stubs={"gh": gh, "git": "exit 0"}, exprs=exprs,
               env={"STILL": str(still), "SAID": said, "WAS": was, "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]",
                    "DX_BOT_ID": "1", "GITHUB_REPOSITORY": "DiluxOne/x"})


def comments(ran):
    return [c for c in ran.of("gh") if c[:2] == ["issue", "comment"]]


# --- C1: a round writing code, `accepted` removed: nothing pushed, held --

def test_c1_still_accepted_holds_an_issue_without_accepted():
    said = fn("still_accepted")(issue("autopilot", "bug"), 7, "match", "9")
    assert said.startswith(HELD_MARK), said
    assert "`accepted`" in said and "held" in said and "#9" in said and AP.AI_LINE in said, said
    assert "not used" in said or "was not used" in said or "did not use" in said, said


def test_c1_still_accepted_lets_an_accepted_issue_with_its_sealed_prd_go():
    assert fn("still_accepted")(issue("accepted"), 7, "match", "9") == ""


def test_c1_the_apply_step_pushes_nothing_once_accepted_is_removed(tmp_path):
    ran = run_step(tmp_path, "apply", "applied", still=1, said=held_text())
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ["still-accepted"] in ran.of("autopilot.py"), ran.calls
    assert not [c for c in ran.of("autopilot.py") if c[0] not in ("holder", "still-accepted")], ran.calls
    assert ran.output.get("held", "").startswith(HELD_MARK), ran.output


def test_c1_the_board_says_held_and_the_issue_is_told_once(tmp_path):
    ran = run_step(tmp_path, "apply", "applied", still=1, said=held_text())
    sets = [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]]
    assert sets and sets[0][2].startswith("held="), ran.calls
    said = comments(ran)
    assert len(said) == 1 and said[0][2] == "7", ran.calls
    assert said[0][said[0].index("--body") + 1].startswith(HELD_MARK)
    # Already held on its board: noted again, said no second time.
    again = run_step(tmp_path / "again", "apply", "applied", still=1, said=held_text(), was='"2026-12-19T06:30:00Z"')
    assert not comments(again), again.calls


def test_c1_the_end_rule_writes_no_second_comment_for_this_hold():
    # The step said it on the issue; the end only notes the verdict, and
    # leaves the pull request as it was. A person's hold (#488) is said as before.
    end = fn("held_end_comment")
    assert end(held_text()) == ""
    assert end("a person claimed it") == AP.held_comment("a person claimed it")


# --- C2: between two paid steps, `accepted` removed: the next one does not run

DRAFT = "The Spec (G3), sealed, and the draft pull request"


def test_c2_the_draft_step_opens_nothing_once_accepted_is_removed(tmp_path):
    ran = run_step(tmp_path, "draft", DRAFT, still=1, said=held_text())
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ["still-accepted"] in ran.of("autopilot.py"), ran.calls
    # Asked after a person's hold and before G3, the seal and the draft.
    assert ran.of("autopilot.py") == [["holder"], ["still-accepted"]], ran.calls
    assert not ran.of("issue-schema.py") and not [c for c in ran.of("gh") if c[:1] == ["api"] or c[:2] == ["pr", "create"]], ran.calls
    assert not ran.output.get("pr"), ran.output
    assert ran.output.get("held", "").startswith(HELD_MARK), ran.output
    sets = [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]]
    assert sets and sets[0][2].startswith("held="), ran.calls
    assert len(comments(ran)) == 1, ran.calls


def test_c2_with_no_draft_the_work_s_agent_does_not_run():
    cond = WF["jobs"]["work"]["if"]
    assert "needs.draft.outputs.pr != ''" in cond, cond


def test_c2_an_accepted_issue_goes_on_to_g3(tmp_path):
    ran = run_step(tmp_path, "draft", DRAFT, still=0)
    assert ["still-accepted"] in ran.of("autopilot.py"), ran.calls
    assert "held" not in ran.output, ran.output
    assert ran.of("issue-schema.py"), ran.calls


# --- C3: the PRD edited and the acceptance off: no code for the old text pushed

def test_c3_a_prd_changed_since_its_seal_is_held_even_with_accepted():
    said = fn("still_accepted")(issue("accepted"), 7, "changed", "9")
    assert said.startswith(HELD_MARK) and "PRD changed" in said, said
    # The comment quotes no issue text.
    assert "## PRD" not in said


def test_c3_an_accepted_issue_with_no_seal_fails_closed():
    assert fn("still_accepted")(issue("accepted"), 7, "unsealed", "9").startswith(HELD_MARK)
    assert fn("still_accepted")(issue("accepted"), 7, "", "9").startswith(HELD_MARK)


def test_c3_the_seal_is_checked_on_the_issue_s_body_as_it_is_now():
    seen = []
    edited = dict(issue("accepted"), body="## PRD\nedited\n")
    code, said = fn("read_still_accepted")(lambda: edited, lambda body: seen.append(body) or "changed", lambda s: None, 7, "9")
    assert seen == ["## PRD\nedited\n"]
    assert code == 1 and said.startswith(HELD_MARK), said


def test_c3_edited_and_unaccepted_is_held_without_reading_the_seal():
    seen = []
    code, said = fn("read_still_accepted")(lambda: issue("autopilot"), lambda body: seen.append(body) or "match", lambda s: None, 7, "9")
    assert code == 1 and said.startswith(HELD_MARK) and not seen


def test_c3_the_apply_step_pushes_nothing_for_a_changed_prd(tmp_path):
    ran = run_step(tmp_path, "apply", "applied", still=1, said=held_text("its PRD changed since it was accepted"))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.of("autopilot.py") if c[0] not in ("holder", "still-accepted")], ran.calls
    assert ran.output.get("held", "").startswith(HELD_MARK), ran.output


# --- C4: held that way, accepted again: a round starts from the PRD as it stands

def test_c4_accepting_again_resumes_the_hold_this_round_wrote(tmp_path):
    from test_hold_by_accepted import may
    ran = run_step(tmp_path / "hold", "apply", "applied", still=1, said=held_text())
    sets = [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]]
    assert sets, ran.calls
    held = sets[0][2]
    assert held.startswith("held="), held
    # The acceptance's start (prep, #1189) reads the same key from the board:
    # it clears the hold and adds the continue that resumes it.
    back = may(tmp_path / "back", ["accepted"], mode="start", held=held.removeprefix("held="))
    assert back.output.get("go") == "false", back.stdout
    assert [c for c in back.of("gh") if c[:2] == ["issue", "edit"] and "autopilot:continue" in c], back.calls
    assert ["state", "set", "held="] in back.of("receipts.py"), back.calls


def test_c4_the_new_acceptance_s_seal_of_the_prd_as_it_stands_lets_the_round_write():
    now = dict(issue("accepted"), body="## PRD\nas it stands\n")
    seen = []
    code, said = fn("read_still_accepted")(lambda: now, lambda body: seen.append(body) or "match", lambda s: None, 7, "9")
    assert (code, said) == (0, "") and seen == ["## PRD\nas it stands\n"]


# --- C5: a lane's own issue, with no `accepted`, pushes as today ----------

def test_c5_a_lane_s_own_issue_is_never_held_nor_checked_against_a_seal():
    st = fn("still_accepted")
    parent = {"number": 189, "state": "OPEN", "repository": {"nameWithOwner": "DiluxOne/.github"}}
    for lane in (issue("lane:bugfix-reproduced"), issue(parent=parent)):
        for seal in ("match", "changed", "unsealed", ""):
            assert st(lane, 7, seal, "9") == "", (lane, seal)
        seen = []
        code, said = fn("read_still_accepted")(lambda: lane, lambda body: seen.append(body) or "changed", lambda s: None, 7, "9")
        assert (code, said, seen) == (0, "", []), (lane, said)


def test_c5_the_apply_step_goes_on_to_the_push_when_it_may(tmp_path):
    ran = run_step(tmp_path, "apply", "applied", still=0)
    assert ["still-accepted"] in ran.of("autopilot.py"), ran.calls
    assert "held" not in ran.output and "why" not in ran.output, ran.output
    assert [c for c in ran.of("autopilot.py") if c[0] not in ("holder", "still-accepted")], ran.calls
    assert not comments(ran) and not [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]], ran.calls


# --- C6: the labels cannot be read before the push: nothing pushed, and why

def test_c6_a_read_that_keeps_failing_is_tried_three_times_then_says_why():
    pauses, tries = [], []
    def down():
        tries.append(1)
        raise RuntimeError("could not read issue #7")
    code, said = fn("read_still_accepted")(down, lambda body: "match", pauses.append, 7, "9")
    assert code == 2, said
    assert len(tries) == 3 and pauses == [10, 10], (tries, pauses)
    assert "could not be read" in said and "3 tries" in said, said


def test_c6_a_read_that_fails_once_is_tried_again():
    answers = [RuntimeError("blip"), issue("accepted")]
    def flaky():
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    code, said = fn("read_still_accepted")(flaky, lambda body: "match", lambda s: None, 7, "9")
    assert (code, said) == (0, ""), said


def test_c6_a_seal_that_cannot_be_read_is_never_taken_as_a_go():
    def down(body):
        raise RuntimeError("verify-prd: error")
    code, said = fn("read_still_accepted")(lambda: issue("accepted"), down, lambda s: None, 7, "9")
    assert code == 2 and "seal" in said, said


def test_c6_the_command_exits_2_with_why(monkeypatch, capsys):
    def down(repo, number):
        raise RuntimeError("could not read issue #7")
    monkeypatch.setattr(AP.autonomy, "read_issue", down)
    monkeypatch.setattr(AP.time, "sleep", lambda s: None)
    monkeypatch.setenv("GITHUB_REPOSITORY", "DiluxOne/x")
    monkeypatch.setenv("NUMBER", "7")
    monkeypatch.setenv("PR", "9")
    assert AP.main(["still-accepted"]) == 2
    assert "could not be read" in capsys.readouterr().out


def test_c6_the_apply_step_pushes_nothing_and_the_end_says_why(tmp_path):
    ran = run_step(tmp_path, "apply", "applied", still=2, said="issue #7 could not be read after 3 tries (down)")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.of("autopilot.py") if c[0] not in ("holder", "still-accepted")], ran.calls
    assert "held" not in ran.output and not comments(ran), ran.calls
    assert "could not be read" in ran.output.get("why", "") and "nothing" in ran.output["why"], ran.output
    # The run's end comment carries it.
    end = next(s for s in WF["jobs"]["apply"]["steps"] if s.get("id") == "end")
    assert "steps.applied.outputs.why" in end["env"]["WHY"], end["env"]["WHY"]


def test_c6_the_draft_step_opens_nothing_and_says_why(tmp_path):
    ran = run_step(tmp_path, "draft", DRAFT, still=2, said="issue #7 could not be read after 3 tries (down)")
    assert ran.code == 0 and not ran.output.get("pr"), ran.output
    assert ran.of("autopilot.py") == [["holder"], ["still-accepted"]], ran.calls
    assert "could not be read" in ran.output.get("why", ""), ran.output


def test_c6_a_check_that_crashes_pushes_nothing_and_its_why_stays_one_line(tmp_path):
    # A crash exits 1 with a traceback and no held mark: never read as a go.
    for job, key in (("apply", "applied"), ("draft", DRAFT)):
        ran = run_step(tmp_path / job, job, key, still=1, said="Traceback (most recent call last):\n  File x\nRuntimeError: boom")
        assert ran.code == 0, ran.stdout + ran.stderr
        assert ran.of("autopilot.py") == [["holder"], ["still-accepted"]], ran.calls
        assert "held" not in ran.output and not comments(ran), ran.calls
        why = ran.output.get("why", "")
        assert "could not be read" in why and "RuntimeError: boom" in why, ran.output
