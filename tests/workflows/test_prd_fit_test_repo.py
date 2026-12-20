"""#1386 C1: the test repository's fit check calls no model. There the
release scenarios try the flow, never a model (autopilot.py `fixed`, org.yml
`test-repo` with its pack's `autopilot: fixed-change`): a model's gap or a
dependency on another scenario's open issue made `stop-edited-reaccepted-
answered` fail from run to run. The `fit` job's `inputs` step outputs
`fixed=true` and no prompt there, and its `apply` step takes the fixed
answer (enough, no gap, no dependency). Every other repository still asks
the model."""
import json
import subprocess
import sys

from steps import ROOT, run, step

WF = "issue-accepted.yml"
PRD = ("### Problem\n\nThe board's rows are not sorted.\n\n### Scope\n\n- Sort the board's rows by gate.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a board with rows G2 then G1, when it is drawn, then G1 comes first.\n\n### Criticality\n\nNormal\n")

GH = r"""
case "$*" in
  *dx-g1*".id"*) ;;
  *dx-g1*) echo '[]' ;;
  *"/issues/5 --jq .body // \"\"") cat "$DX_BODY" ;;
  *"issues?state=open"*) echo '[{"number": 7, "title": "feat: a greeting", "body": "x"}]' ;;
  *"/comments"*) echo "[]" ;;
esac
"""


def the_test_repo():
    org = subprocess.run([sys.executable, str(ROOT / "scripts" / "org.py"), "test-repo"], capture_output=True, text=True, check=True)
    return f"DiluxOne/{org.stdout.strip()}"


def env(tmp_path, repo, **more):
    tmp_path.mkdir(parents=True, exist_ok=True)
    body = tmp_path / "body.md"
    body.write_text(PRD, encoding="utf-8")
    return {"GH_TOKEN": "t", "NUMBER": "5", "DX_BOT_APP": "dilux-bot", "DX_BODY": str(body), "GITHUB_REPOSITORY": repo,
            "RUN_URL": f"https://github.com/{repo}/actions/runs/100", **more}


def test_the_test_repository_asks_no_model(tmp_path):
    repo = the_test_repo()
    ran = run(step(WF, "inputs", job="fit"), tmp_path, stubs={"gh": GH}, env=env(tmp_path, repo))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not ran.output.get("prompt"), "the test repository's fit check must call no model"
    assert ran.output.get("fixed") == "true"


def test_the_fixed_answer_awaits_acceptance_with_no_dependency(tmp_path):
    repo = the_test_repo()
    ran = run(step(WF, "apply", job="fit"), tmp_path, stubs={"gh": GH}, env=env(tmp_path, repo, OUT="", FIXED="true"))
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = ran.of("gh")
    added = [c[c.index("--add-label") + 1] for c in calls if "--add-label" in c]
    removed = [c[c.index("--remove-label") + 1] for c in calls if "--remove-label" in c]
    comments = [c[c.index("--body") + 1] for c in calls if c[:2] == ["issue", "comment"]]
    assert added == ["awaiting-acceptance"] and "incomplete" in removed
    assert len(comments) == 1
    assert "<!-- dx-fit: " in comments[0] and "dx-depends" not in comments[0]
    assert "did not run" not in comments[0]
    # No dependency is written (#1363: the relation is read, never linked).
    assert not [c for c in calls if "POST" in c and any("blocked_by" in a for a in c)]


def test_another_repository_still_asks_the_model(tmp_path):
    ran = run(step(WF, "inputs", job="fit"), tmp_path, stubs={"gh": GH}, env=env(tmp_path, "o/r"))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output.get("prompt") and ran.output.get("fixed") != "true"


def test_the_fixed_answer_is_prd_fits():
    got = subprocess.run([sys.executable, str(ROOT / "scripts" / "prd-fit.py"), "fixed"], capture_output=True, text=True)
    assert got.returncode == 0 and json.loads(got.stdout) == {"enough": True, "gaps": [], "dependencies": []}
