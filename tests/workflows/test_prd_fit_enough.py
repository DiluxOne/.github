"""#1347 C4: a PRD that is enough gets `awaiting-acceptance` with no
question: the fit job's model (a fixed answer here) finds nothing missing,
and its last step labels the issue and says so in the G1 comment. An edit
that leaves that PRD as it was runs no model again (the comment's
`dx-fit` hash), and a model that could not run still leaves the issue
`awaiting-acceptance`, saying the check did not run (choice 1A)."""
import json
import subprocess
import sys

from steps import ROOT, run, step

WF = "issue-accepted.yml"
PRD = ("### Problem\n\nThe board's rows are not sorted.\n\n### Scope\n\n- Sort the board's rows by gate.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a board with rows G2 then G1, when it is drawn, then G1 comes first.\n\n### Criticality\n\nNormal\n")
ENOUGH = {"enough": True, "gaps": [], "dependencies": []}

GH = r"""
case "$*" in
  *dx-g1*".id"*) ;;
  *dx-g1*) cat "$DX_G1" ;;
  "api repos/o/r/issues/5 --jq .body // \"\"") cat "$DX_BODY" ;;
  *"issues?state=open"*) echo '[]' ;;
  *"/comments"*) echo "[]" ;;
esac
"""


def env(tmp_path, g1="[]", **more):
    tmp_path.mkdir(parents=True, exist_ok=True)
    body, comment = tmp_path / "body.md", tmp_path / "g1.json"
    body.write_text(PRD, encoding="utf-8")
    comment.write_text(g1, encoding="utf-8")
    return {"GH_TOKEN": "t", "NUMBER": "5", "DX_BOT_APP": "dilux-bot", "DX_BODY": str(body), "DX_G1": str(comment),
            "RUN_URL": "https://github.com/o/r/actions/runs/100", **more}


def applied(tmp_path, out):
    ran = run(step(WF, "apply", job="fit"), tmp_path, stubs={"gh": GH}, env=env(tmp_path, OUT=out))
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = ran.of("gh")
    added = [c[c.index("--add-label") + 1] for c in calls if "--add-label" in c]
    removed = [c[c.index("--remove-label") + 1] for c in calls if "--remove-label" in c]
    comments = [c[c.index("--body") + 1] for c in calls if c[:2] == ["issue", "comment"]]
    return added, removed, comments


def test_an_enough_prd_awaits_acceptance_with_no_question(tmp_path):
    added, removed, comments = applied(tmp_path, json.dumps(ENOUGH))
    assert added == ["awaiting-acceptance"] and "incomplete" in removed
    assert len(comments) == 1
    text = comments[0]
    assert "awaiting-acceptance" in text and "can be built from it as written" in text
    assert "Question" not in text and "Proposed answer" not in text


def test_an_unchanged_prd_runs_no_model_again(tmp_path):
    _, _, comments = applied(tmp_path / "first", json.dumps(ENOUGH))
    # The G1 comment as the bot left it, read back by the next edit.
    g1 = json.dumps([comments[0]])
    ran = run(step(WF, "inputs", job="fit"), tmp_path / "again", stubs={"gh": GH}, env=env(tmp_path / "again", g1=g1))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output.get("cached") == "true" and not ran.output.get("prompt")


def test_a_model_that_did_not_run_never_blocks_the_issue(tmp_path):
    added, _, comments = applied(tmp_path, "")
    assert added == ["awaiting-acceptance"]
    assert "did not run" in comments[0] and "https://github.com/o/r/actions/runs/100" in comments[0]


def test_the_model_answers_in_the_schema_prd_fit_checks():
    """The workflow's --json-schema is the one scripts/prd-fit.py describes."""
    want = subprocess.run([sys.executable, str(ROOT / "scripts" / "prd-fit.py"), "schema"], capture_output=True, text=True).stdout.strip()
    args = step(WF, "model", job="fit")["with"]["claude_args"]
    assert f"--json-schema '{want}'" in args
    assert '--allowedTools "Read,Glob,Grep"' in args
