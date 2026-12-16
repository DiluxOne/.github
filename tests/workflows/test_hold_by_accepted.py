"""Removing `accepted` holds the issue (#1189): no mode of the autopilot
goes on with an issue a person accepted once it no longer carries
`accepted`. The "may" step every mode passes runs as written, its helper
scripts and gh stood in (the hold's own command is the real one): a
continue on an issue without `accepted` ends before the agent with one
comment on the issue that says why (C1), and one with it goes on as today
(C3)."""
import json
import sys
from pathlib import Path

import yaml
from steps import run

ROOT = Path(__file__).resolve().parents[2]
AUTOPILOT_PY = ROOT / "scripts" / "autopilot.py"

HELPER = """import json, os, subprocess, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *sys.argv[1:]]) + "\\n")
{body}
"""
# The hold's command is the real script's; every other one is stood in.
# The workflow asks whether the scripts have it (`^def unaccepted`).
AUTOPILOT = ("def unaccepted(): pass\n"
             "cmd = sys.argv[1]\n"
             f"if cmd == 'unaccepted': sys.exit(subprocess.run([sys.executable, {str(AUTOPILOT_PY)!r}, *sys.argv[1:]]).returncode)\n"
             "elif cmd == 'lane': print('human-issue')\n"
             "elif cmd == 'may-continue': sys.exit(0)\n"
             "elif cmd in ('superseded', 'main-red', 'checks-stop'): sys.exit(1)\n")
RECEIPTS = ("if sys.argv[1] == 'verify-prd': print('match')\n"
            "elif sys.argv[1:3] == ['state', 'get'] and sys.argv[3] == 'held': print(os.environ.get('HELD') or 'null')\n")


def may(tmp_path, issue_labels, mode="continue", held="", code=0, helper_crash=False, parent=None, unreadable=False):
    """The "may" step for a continue (or a fix round) of the autopilot's
    draft #9 that closes #7, which carries ISSUE_LABELS (and PARENT, a
    sub-issue's parent), as GitHub's GraphQL gives it (autonomy.read_issue);
    UNREADABLE, GitHub does not answer."""
    s = next(x for x in yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())["jobs"]["prep"]["steps"] if x.get("id") == "may")
    body = AUTOPILOT.replace("cmd = sys.argv[1]\n", "cmd = sys.argv[1]\nif cmd == 'unaccepted': raise RuntimeError('down')\n") if helper_crash else AUTOPILOT
    files = {".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=body),
             ".dx-central/scripts/autonomy.py": HELPER.format(name="autonomy.py", body="print(json.dumps({'autopilot-rounds': 3}))"),
             ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body=RECEIPTS)}
    issue = {"number": 7, "labels": {"nodes": [{"name": n} for n in issue_labels]}, "parent": parent}
    graphql = "exit 1" if unreadable else f"echo {json.dumps({'data': {'repository': {'issue': issue}}})!r}"
    gh = ('case "$*" in\n'
          f"  'api graphql '*'i=7'*) {graphql} ;;\n"
          "  *'--json labels'*) echo false ;;\n"
          "esac")
    ran = run(s, tmp_path, central=False, files=files, stubs={"gh": gh},
              exprs={"inputs.mode": mode, "steps.what.outputs.mode": mode, "steps.what.outputs.issue": "7",
                     "steps.what.outputs.pr": "" if mode == "start" else "9", "steps.what.outputs.round": "1", "steps.what.outputs.runs": "2"},
              env={"QUEUE": "false", "HELD": held, "GITHUB_REPOSITORY": "DiluxOne/x"})
    assert ran.code == code, ran.stdout + ran.stderr
    return ran


def comments(ran):
    return [c for c in ran.of("gh") if c[:2] == ["issue", "comment"]]


def test_c1_a_continue_on_an_issue_without_accepted_stops_before_the_agent(tmp_path):
    ran = may(tmp_path, ["autopilot:continue"])
    assert ran.output.get("go") == "false", ran.stdout
    said = comments(ran)
    assert len(said) == 1, ran.calls
    assert said[0][2] == "7", said
    body = said[0][said[0].index("--body") + 1]
    assert "`accepted`" in body and "AI-generated" in body, body
    # Nothing else is asked: who holds it, its lane or its runs.
    assert not [c for c in ran.of("autopilot.py") if c[0] != "unaccepted"], ran.calls


def test_c1_a_fix_round_on_an_issue_without_accepted_stops_too(tmp_path):
    ran = may(tmp_path, [], mode="fix")
    assert ran.output.get("go") == "false", ran.stdout
    assert len(comments(ran)) == 1, ran.calls


def test_c1_the_hold_is_kept_on_the_issue_board(tmp_path):
    ran = may(tmp_path, [])
    sets = [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]]
    assert sets and sets[0][2].startswith("held="), ran.calls


def test_c1_a_hold_that_cannot_be_read_stops_the_step_and_comments_nothing(tmp_path):
    # The command crashes (a Python error exits 1 too, with no marked
    # comment): the step fails and says nothing on the issue.
    ran = may(tmp_path, ["autopilot:continue"], code=1, helper_crash=True)
    assert ran.output.get("go") != "true"
    assert not comments(ran), ran.calls


def test_c1_a_continue_refused_again_adds_no_second_comment(tmp_path):
    # Its board already says it is held: the hold is noted, nothing said.
    ran = may(tmp_path, ["autopilot:continue"], held='"2026-12-14T10:00:00Z"')
    assert ran.output.get("go") == "false", ran.stdout
    assert not comments(ran), ran.calls


def test_c1_an_issue_that_cannot_be_read_stops_the_step_and_comments_nothing(tmp_path):
    ran = may(tmp_path, ["autopilot:continue"], code=1, unreadable=True)
    assert ran.output.get("go") != "true"
    assert not comments(ran), ran.calls


def test_c1_a_delegated_sub_issue_is_the_lane_s_to_accept(tmp_path):
    # The delegated lane's sub-issue carries no `accepted` and no `lane:`
    # label: its parent is what the lane knows it by (autonomy.lane_of).
    parent = {"number": 189, "state": "OPEN", "repository": {"nameWithOwner": "DiluxOne/.github"}}
    for mode in ("continue", "fix"):
        ran = may(tmp_path / mode, [], mode=mode, parent=parent)
        assert ran.output.get("go") == "true", ran.stdout
        assert not comments(ran), ran.calls
        assert ["autopilot.py", "lane"] in ran.calls
        assert not [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]], ran.calls


def test_c1_a_lane_issue_is_the_lane_s_to_accept(tmp_path):
    # A lane's own issue carries no `accepted`: the policy accepted it, and
    # `autopilot.py lane` checks that acceptance.
    ran = may(tmp_path, ["lane:bugfix-reproduced"])
    assert not comments(ran), ran.calls
    assert ["autopilot.py", "lane"] in ran.calls


def test_c1_the_command_says_why_and_what_resumes_it():
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("autopilot_1189", AUTOPILOT_PY)
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    assert hasattr(ap, "unaccepted"), "missing: unaccepted"
    def issue(*labels, parent=None):
        return {"labels": {"nodes": [{"name": n} for n in labels]}, "parent": parent}
    said = ap.unaccepted(issue("autopilot:continue"), 7, "9")
    assert "`accepted`" in said and "#9" in said, said
    assert ap.unaccepted(issue("accepted", "autopilot:continue"), 7, "9") == ""
    assert ap.unaccepted(issue("lane:bugfix-reproduced"), 7, "") == ""
    assert ap.unaccepted(issue(parent={"number": 189}), 7, "9") == ""
    assert json.dumps(said)


def test_c1_adding_accepted_again_resumes_a_held_issue(tmp_path):
    ran = may(tmp_path, ["accepted"], mode="start", held='"2026-12-14T10:00:00Z"')
    assert ran.output.get("go") == "false", ran.stdout
    assert [c for c in ran.of("gh") if c[:2] == ["issue", "edit"] and "autopilot:continue" in c], ran.calls
    assert ["state", "set", "held="] in ran.of("receipts.py"), ran.calls


def test_c1_a_start_never_held_adds_no_continue(tmp_path):
    ran = may(tmp_path, ["accepted"], mode="start")
    assert not [c for c in ran.of("gh") if "autopilot:continue" in c], ran.calls
    assert not comments(ran), ran.calls


# --- C2: a comment on a closed autopilot pull request is no answer -------

REPLY_HELPER = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *sys.argv[1:]]) + "\\n")
{body}
"""


def answer(tmp_path, state, labels="autopilot,needs-human", asked="null", waits='{"role": "the autopilot"}'):
    """review-reply.yml's answer step as written, gh stood in: a decider
    comments on the autopilot's pull request #9 (closing #7, opened by
    dilux-bot, labelled LABELS, the bot's stop its last comment and
    needs-human the bot's), which is STATE."""
    bot = "dilux-bot[bot]"
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "comments.json").write_text(json.dumps(
        [{"user": {"login": bot}, "body": "<!-- dx-autopilot-stop -->\nStopped.", "created_at": "2026-01-01T00:00:00Z"}]))
    (tmp_path / "events.json").write_text(json.dumps([{"event": "labeled", "label": {"name": "needs-human"}, "actor": {"login": bot}}]))
    gh = ('case "$*" in\n'
          "  *closingIssuesReferences*) echo 7 ;;\n"
          "  *'--json labels --jq [.labels[].name] | index'*) echo false ;;\n"
          f"  'pr view 9 '*'--json state --jq'*) echo {state} ;;\n"
          f"  'pr view 9 '*'--json isDraft,state'*) echo '{state} true' ;;\n"
          "  'pr view 9 '*'--json isDraft'*) echo true ;;\n"
          f"  'pr view 9 '*'--json labels'*) echo {labels} ;;\n"
          f"  'pr view 9 '*'--json author'*) echo '{bot}' ;;\n"
          '  *"/events"*|*"/comments"*)\n'
          '    f=events; case "$*" in *"/comments"*) f=comments ;; esac\n'
          '    while [ $# -gt 0 ]; do [ "$1" = --jq ] && { shift; q=$1; }; shift; done\n'
          f'    jq -r "$q" "{tmp_path}/$f.json" ;;\n'
          "esac\n")
    scripts = ROOT / "scripts"
    board = (f"print({json.dumps(waits)!r} if sys.argv[1:4] == ['state', 'get', 'waits'] "
             f"else {asked!r} if sys.argv[1:4] == ['state', 'get', 'asked'] else 'null' if sys.argv[1:3] == ['state', 'get'] else '')")
    files = {
        ".dx-central/scripts/deciders.py": REPLY_HELPER.format(name="deciders.py", body="print('decides')"),
        ".dx-central/scripts/receipts.py": REPLY_HELPER.format(name="receipts.py", body=board),
        ".dx-central/scripts/autopilot.py": REPLY_HELPER.format(name="autopilot.py", body=(
            f"import runpy\nsys.path.insert(0, {str(scripts)!r})\nrunpy.run_path({str(scripts / 'autopilot.py')!r}, run_name='__main__')")),
    }
    s = next(x for x in yaml.safe_load((ROOT / ".github/workflows/review-reply.yml").read_text())["jobs"]["answer"]["steps"] if x.get("id") == "back")
    ran = run(s, tmp_path, stubs={"gh": gh}, files=files, central=False,
              env={"DX_BOT_LOGIN": bot, "LOGIN": "maintainer", "NUMBER": "9", "IS_PR": "true", "IN_THREAD": "false",
                   "COMMENT_BODY": "Closing this one."})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def continued(ran):
    return [c for c in ran.of("gh") if "autopilot:continue" in c]


def test_c2_a_comment_on_a_closed_autopilot_pull_request_adds_no_continue(tmp_path):
    for n, state in enumerate(("CLOSED", "MERGED")):
        # After its stop (needs-human), on one that waits on the autopilot,
        # and while a question waits on the issue.
        for m, kw in enumerate(({}, {"labels": "autopilot"}, {"asked": '"2026-01-01T00:00:00Z"'})):
            ran = answer(tmp_path / f"{n}-{m}", state, **kw)
            assert not continued(ran), (state, kw, ran.calls)
            assert not [c for c in ran.of("gh") if c[:2] == ["api", "-X"]], ran.calls
            assert not [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]], ran.calls


def test_c2_the_same_comment_on_an_open_one_still_brings_it_back(tmp_path):
    ran = answer(tmp_path, "OPEN")
    assert continued(ran), ran.calls


# --- C3: with `accepted`, an answer's continue goes on as today ----------

def test_c3_a_continue_with_accepted_runs(tmp_path):
    ran = may(tmp_path, ["accepted", "autopilot:continue"])
    assert ran.output.get("go") == "true", ran.stdout
    assert not comments(ran), ran.calls
    # Its own gates ran, as before the hold: who holds it, its lane, its runs.
    asked = [c[0] for c in ran.of("autopilot.py")]
    assert ["unaccepted", "holder", "lane", "may-start", "may-continue"] == [a for a in asked if a in
                                                                            ("unaccepted", "holder", "lane", "may-start", "may-continue")], ran.calls
    assert not [c for c in ran.of("receipts.py") if c[:2] == ["state", "set"]], ran.calls


def test_c3_a_fix_round_with_accepted_runs(tmp_path):
    ran = may(tmp_path, ["accepted"], mode="fix")
    assert ran.output.get("go") == "true", ran.stdout
    assert not comments(ran), ran.calls


def test_c3_a_maintainers_answer_on_the_open_draft_brings_it_back(tmp_path):
    ran = answer(tmp_path, "OPEN", asked='"2026-01-01T00:00:00Z"')
    assert ["issue", "edit", "7", "--repo", "o/r", "--add-label", "autopilot:continue"] in ran.of("gh"), ran.calls


# --- C4: the docs say how to hold an issue -------------------------------

def test_c4_the_model_says_removing_accepted_holds_and_adding_it_resumes():
    from steps import sections
    found = sections((ROOT / "docs/model.md").read_text(encoding="utf-8"))
    hold = next((t for h, t in found.items() if "holds an issue" in h.lower()), "")
    assert hold, f"no section on holding an issue in docs/model.md: {sorted(found)}"
    text = " ".join(hold.split())
    assert "Removing `accepted` holds" in text, text
    assert "Adding `accepted` again resumes" in text, text
    # Neither its pull request's comments nor closing it brings it back.
    assert "closed" in text, text
