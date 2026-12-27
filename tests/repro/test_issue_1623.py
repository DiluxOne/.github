"""#1623: a product's autopilot pull request whose only unmet criteria wait
for a required check still queued or in progress at the head was put on the
maintainer (`merge-method.py person`), and the hourly sweep decided it again
only once a newer release was out (#1477). Now G7 says it waits for that
check (`waits for a required check: `), `merge-method.py wait` writes that
wait on the board with no person asked, the board names the check, and the
sweep decides it again once that head's checks are green, once per head."""
import importlib.util
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
PIPELINE = "pipeline"
WAIT = "waits for a required check: "


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1623", "autopilot.py")
mm = load("merge_method_1623", "merge-method.py")
wt = load("waiting_1623", "waiting.py")
PRODUCT = f"{ap.org.ORG}/plugin"
BODY = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text(encoding="utf-8"))["bodies"]["bug-by-person-merges"] + (
    "\n### Spec: approach\n\nFix the word.\n\n### Spec: files\n\n- footer.md\n\n### Spec: tests\n\n- C1 → tests/test_footer.py\n")
FILES = ["footer.md", "tests/test_footer.py"]


def decide(checks):
    policy = ap.autonomy.merge(ap.autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, PRODUCT)
    assert ap.autonomy.is_product(policy)
    return ap.decide(policy, BODY, "low", "low", "false", "true", FILES, FILES, "", ap.BOT, ap.LANE, issue_type="Bug",
                     criteria_verdict={"C1": True}, widening=[], head_checks=checks, required_checks=[PIPELINE, ap.TEST_FIRST_CHECK],
                     decl={"tests": [{"paths": ["tests/test_*.py"], "check": PIPELINE}]}, pr_type="fix", head_sha=SHA)


# C1: only pending required checks: a wait on them, no person.

def test_c1_only_pending_checks_is_a_wait_that_names_them():
    merges, why = decide({PIPELINE: "pending", ap.TEST_FIRST_CHECK: "pending"})
    assert merges is False
    assert why.startswith(WAIT), why
    assert f"`{PIPELINE}`" in why and f"`{ap.TEST_FIRST_CHECK}`" in why and SHA in why
    assert "person" not in why
    # Only Test first still running: a wait too.
    merges, why = decide({PIPELINE: "success", ap.TEST_FIRST_CHECK: "pending"})
    assert merges is False and why.startswith(WAIT) and f"`{ap.TEST_FIRST_CHECK}`" in why and f"`{PIPELINE}`" not in why
    # Everything green: it merges, as before.
    assert decide({PIPELINE: "success", ap.TEST_FIRST_CHECK: "success"})[0] is True


def test_c1_merge_method_wait_writes_the_wait_and_asks_nobody(monkeypatch, capsys):
    assert getattr(mm, "CHECK_WAIT", None) == WAIT
    assert callable(getattr(mm, "wait", None)), "merge-method.py has a `wait`"
    said = []
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (said.append(pairs), (True, ""))[1])
    monkeypatch.setattr(mm, "read_board", lambda repo, pr: ({}, True))
    why = f"{WAIT}`{PIPELINE}`, `{ap.TEST_FIRST_CHECK}` at {SHA}"
    assert mm.wait("o/r", 8, SHA, why) == 0
    out = capsys.readouterr().out
    assert "A human merges" not in out and "@" not in out
    assert f"`{PIPELINE}`" in out and SHA in out
    pairs = said[-1]
    assert f'check_wait_head="{SHA}"' in pairs
    assert any(p.startswith("check_wait=") and PIPELINE in p for p in pairs)
    assert "person_merges=" in pairs and "person_merges_head=" in pairs
    assert 'decision="wait"' in pairs


def test_c1_pending_names_reads_only_pending_parts():
    assert callable(getattr(mm, "pending_names", None)), "merge-method.py has `pending_names`"
    names = mm.pending_names(f"C1: `{PIPELINE}` is pending at {SHA} (G6)")
    assert names == [PIPELINE]
    names = mm.pending_names(f"evidence missing: `{ap.TEST_FIRST_CHECK}` is pending at {SHA}: each criterion's test must fail at the base "
                             f"and pass at the head; Errors (x.py): its test that shows it: `{PIPELINE}` is pending at {SHA}")
    assert names == [ap.TEST_FIRST_CHECK, PIPELINE]
    assert mm.pending_names(f"C1: `{PIPELINE}` concluded failure at {SHA} (G6)") is None
    assert mm.pending_names(f"C1: `{PIPELINE}` is pending at {SHA}; C2: `{PIPELINE}` did not run at {SHA} (G6)") is None
    assert mm.pending_names("the review is blocking") is None
    assert mm.pending_names("") is None


def rollup(status):
    return {"state": "PENDING", "contexts": {"pageInfo": {"hasNextPage": False},
                                              "nodes": [{"__typename": "CheckRun", "name": PIPELINE, "status": status, "conclusion": None}]}}


def pr_of(status):
    return {"labels": {"nodes": [{"name": "autopilot"}]}, "author": {"login": ap.BOT}, "isDraft": False,
            "closingIssuesReferences": {"nodes": []}, "reviewThreads": {"nodes": []},
            "commits": {"nodes": [{"commit": {"oid": SHA, "statusCheckRollup": rollup(status)}}]}}


def test_c1_the_board_names_the_check_and_no_person(monkeypatch):
    board = {"check_wait": [PIPELINE], "check_wait_head": SHA, "decision": "wait"}
    monkeypatch.setattr(wt, "board_of", lambda item, read_all=None: (board, True))
    what, who = wt.blocker_of(pr_of("IN_PROGRESS"))
    assert who == wt.CHECKS, (what, who)
    assert PIPELINE in what
    what, who = wt.blocker_of(pr_of("COMPLETED"))
    assert who == wt.AUTOPILOT and who != wt.MAINTAINER, (what, who)
    # Another head's wait is not this one's.
    board["check_wait_head"] = "b" * 40
    assert PIPELINE not in wt.blocker_of(pr_of("IN_PROGRESS"))[0]


# The decide step of auto-merge.yml, run as written (tests/workflows/steps.py),
# with the organisation's scripts stood in: decide says it waits for a check.
FAKE = """import json, os, sys
name = os.path.basename(__file__)
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([name, *sys.argv[1:], "WHY=" + os.environ.get("WHY", ""), "HEAD=" + os.environ.get("HEAD", "")]) + "\\n")
sub = sys.argv[1] if len(sys.argv) > 1 else ""
if name == "autopilot.py" and sub == "closing-issue":
    print("7")
elif name == "autopilot.py" and sub == "decide":
    print(os.environ["FAKE_WHY"])
    sys.exit(1)
elif name == "autopilot.py" and sub in ("refusal-fix", "evidence-stop"):
    sys.exit(1)
elif sub == "lane":
    print("x")
"""
PR_VIEW = {"closingIssuesReferences": [{"number": 7}], "author": {"login": "app/dilux-bot"}, "labels": [{"name": "autopilot"}],
           "body": "## What changes\n\nCloses #7.\n", "headRefName": "fix/7-the-word", "isCrossRepository": False}


def decide_step(tmp_path, why):
    import json
    import shlex
    sys.path.insert(0, str(ROOT / "tests" / "workflows"))
    from steps import run, step
    scripts = tmp_path / "temp" / "central" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("autopilot.py", "receipts.py", "merge-method.py", "credits.py", "repro-lane.py"):
        (scripts / name).write_text(FAKE, encoding="utf-8")
    view = shlex.quote(json.dumps(PR_VIEW))
    gh = ('q=""; prev=""; for a in "$@"; do [ "$prev" = --jq ] && q=$a; prev=$a; done\n'
          'case "$*" in\n'
          f"  'pr view '*'--json closingIssuesReferences --jq'*) printf '%s' {view} | jq -r \"$q\" ;;\n"
          "  'pr view '*'--json state'*) echo OPEN ;;\n"
          f"  'pr view '*closingIssuesReferences*) printf '%s' {view} ;;\n"
          "esac")
    bot = ap.BOT
    return run(step("auto-merge.yml", "autopilot", job="decide"), tmp_path, central=False,
               stubs={"gh": gh, "git": ":", "sleep": ":"},
               env={"LABELS": "autopilot", "AUTHOR": bot, "DX_BOT_LOGIN": bot, "DX_BOT_APP": "dilux-bot", "PR": "9", "HEAD": SHA, "BASE": "b" * 40,
                    "BASE_REF": "main", "TITLE": "fix: x", "GH_TOKEN": "t", "CHECKS_TOKEN": "t", "ROUND_TOKEN": "t",
                    "DESCRIPTION_MISMATCH": "false", "REPRO_RUN": "", "REPRO_RUN_ISSUE": "", "FAKE_WHY": why})


def test_c1_auto_merge_waits_with_no_round_stop_or_person(tmp_path):
    why = f"{WAIT}`{PIPELINE}` at {SHA}"
    ran = decide_step(tmp_path, why)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ["wait", f"WHY={why}", f"HEAD={SHA}"] in ran.of("merge-method.py"), ran.of("merge-method.py")
    assert not [c for c in ran.of("merge-method.py") if c[0] in ("person", "merge")]
    assert not [c for c in ran.of("autopilot.py") if c[0] in ("refusal-fix", "evidence-stop")]
    assert "A human merges" not in ran.stdout



# C2: that wait, every check of the head green: the sweep decides it again,
# once at that head, with no release asked.

def green_node(head=SHA):
    return {"number": 9, "isDraft": False, "headRefOid": head, "isCrossRepository": False, "baseRefName": "main",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS", "contexts": {
                "pageInfo": {"hasNextPage": False},
                "nodes": [{"__typename": "CheckRun", "name": PIPELINE, "status": "COMPLETED", "conclusion": "SUCCESS"}]}}}}]}}


WAITED = {"check_wait": [PIPELINE], "check_wait_head": SHA, "decision": "wait", "decision_ref": "e" * 40}


def test_c2_a_check_wait_is_decided_again_once_its_checks_are_green():
    what, why = ap.decision_rerun(green_node(), dict(WAITED), "")
    assert what == "rerun", why
    # The same with a latest release that is the decision's own engine: no release is asked.
    assert ap.decision_rerun(green_node(), dict(WAITED), "e" * 40)[0] == "rerun"
    # Once at that head.
    assert ap.decision_rerun(green_node(), dict(WAITED, check_wait_rerun_head=SHA), "")[0] == ""
    # Not while a check still runs.
    running = green_node()
    running["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"][0].update(status="IN_PROGRESS", conclusion=None)
    assert ap.decision_rerun(running, dict(WAITED), "")[0] == ""
    # Another head's wait is not this one's.
    assert ap.decision_rerun(green_node("c" * 40), dict(WAITED), "")[0] == ""


def test_c2_the_sweep_marks_the_head_it_decided_again(monkeypatch):
    redone = []
    monkeypatch.setattr(ap, "open_pr_nodes", lambda owner, name: [green_node()])
    monkeypatch.setattr(ap, "rollup_rest", lambda *a, **k: "")
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: (dict(WAITED), True))
    monkeypatch.setattr(ap, "rereview_run", lambda *a, **k: False)
    monkeypatch.setattr(ap, "kept_rereview", lambda *a, **k: False)
    monkeypatch.setattr(ap, "empty_range_rereview", lambda *a, **k: False)
    monkeypatch.setattr(ap, "decision_redo", lambda repo, n, head, latest, **kw: (redone.append((n, head, kw)), ("rerun", "1"))[1])
    assert ap.sweep_decision_rerun("o/r", "") == []
    assert len(redone) == 1, redone
    n, head, kw = redone[0]
    assert (n, head) == (9, SHA)
    assert (kw.get("done") or {}).get("check_wait_rerun_head") == SHA


# C3: a check that failed, was skipped or never ran: refused as today, with
# today's reason; pending mixed with any of them too.

TF_TAIL = ": each criterion's test must fail at the base and pass at the head"


def test_c3_a_failed_skipped_or_missing_check_is_refused_as_today():
    green_tf = {ap.TEST_FIRST_CHECK: "success"}
    assert decide({PIPELINE: "failure", **green_tf}) == (False, f"C1: `{PIPELINE}` concluded failure at {SHA} (G6)")
    assert decide({PIPELINE: "skipped", **green_tf}) == (False, f"C1: `{PIPELINE}` concluded skipped at {SHA} (G6)")
    assert decide(dict(green_tf)) == (False, f"C1: `{PIPELINE}` did not run at {SHA} (G6)")
    assert decide({PIPELINE: "success", ap.TEST_FIRST_CHECK: "failure"}) == (
        False, f"{ap.EVIDENCE_MISSING}`{ap.TEST_FIRST_CHECK}` concluded failure at {SHA}{TF_TAIL}")
    assert decide({PIPELINE: "success"}) == (False, f"{ap.EVIDENCE_MISSING}`{ap.TEST_FIRST_CHECK}` did not run at {SHA}{TF_TAIL}")


def test_c3_pending_mixed_with_a_failure_is_refused_as_today():
    assert decide({PIPELINE: "pending", ap.TEST_FIRST_CHECK: "failure"}) == (False, f"C1: `{PIPELINE}` is pending at {SHA} (G6)")
    assert decide({PIPELINE: "failure", ap.TEST_FIRST_CHECK: "pending"}) == (False, f"C1: `{PIPELINE}` concluded failure at {SHA} (G6)")


def test_c3_auto_merge_still_sends_a_failed_check_on_as_today(tmp_path):
    why = f"C1: `{PIPELINE}` concluded failure at {SHA} (G6)"
    ran = decide_step(tmp_path, why)
    assert not [c for c in ran.of("merge-method.py") if c[0] == "wait"]
    assert [c for c in ran.of("autopilot.py") if c[0] == "refusal-fix"]
    assert [c for c in ran.of("merge-method.py") if c[0] == "person"]


# C4: a pull request a pending check sent to a person before this change,
# every check of that head green: decided again once at that head, even on
# the latest release's engine.

LATEST = "e" * 40
ASKED = {"person_merges": f"C1: `{PIPELINE}` is pending at {SHA} (G6)", "person_merges_head": SHA, "decision": "person", "decision_ref": LATEST}


def test_c4_a_person_asked_only_for_a_pending_check_is_decided_again_once():
    what, why = ap.decision_rerun(green_node(), dict(ASKED), LATEST)
    assert what == "rerun", why
    tf = dict(ASKED, person_merges=f"{ap.EVIDENCE_MISSING}`{ap.TEST_FIRST_CHECK}` is pending at {SHA}{TF_TAIL}")
    assert ap.decision_rerun(green_node(), tf, LATEST)[0] == "rerun"
    assert ap.decision_rerun(green_node(), dict(ASKED, check_wait_rerun_head=SHA), LATEST)[0] == ""
    # A person asked for anything else, on the latest engine: not decided again.
    other = dict(ASKED, person_merges=f"C1: `{PIPELINE}` concluded failure at {SHA} (G6)")
    assert ap.decision_rerun(green_node(), other, LATEST)[0] == ""
    # Another head's ask is not this one's.
    assert ap.decision_rerun(green_node("c" * 40), dict(ASKED), LATEST)[0] == ""


def test_c4_the_sweep_marks_the_head_it_decided_again(monkeypatch):
    redone = []
    monkeypatch.setattr(ap, "open_pr_nodes", lambda owner, name: [green_node()])
    monkeypatch.setattr(ap, "rollup_rest", lambda *a, **k: "")
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: (dict(ASKED), True))
    monkeypatch.setattr(ap, "rereview_run", lambda *a, **k: False)
    monkeypatch.setattr(ap, "kept_rereview", lambda *a, **k: False)
    monkeypatch.setattr(ap, "empty_range_rereview", lambda *a, **k: False)
    monkeypatch.setattr(ap, "decision_redo", lambda repo, n, head, latest, **kw: (redone.append((n, head, kw)), ("rerun", "1"))[1])
    assert ap.sweep_decision_rerun("o/r", LATEST) == []
    assert [(n, h, (kw.get("done") or {}).get("check_wait_rerun_head")) for n, h, kw in redone] == [(9, SHA, SHA)]
