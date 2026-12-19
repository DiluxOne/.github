"""#1347 C1: a PRD with a criterion that reads data nothing in the
repository records does not get `awaiting-acceptance`: G1 (the schema)
passes, the fit check finds the gap, and the G1 comment names that
criterion and what is missing.

The `ready` job's check no longer labels a complete PRD itself before an
acceptance: it hands it to the `fit` job, whose model (a fixed answer here)
reads the repository, and whose last step applies what scripts/prd-fit.py
decides."""
import json

from steps import evaluate, run, step, workflow

WF = "issue-accepted.yml"
PRD = ("### Problem\n\nThe board does not say who owns a file.\n\n### Scope\n\n- Show each file's owner on the board.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a file with an owner recorded, when the board is built, then it shows that owner.\n"
       "C2: Given a file, when the board is built, then it lists the file.\n\n### Criticality\n\nNormal\n")
GAP = {"enough": False, "dependencies": [],
       "gaps": [{"criterion": "C1", "missing": "the owner of a file, which nothing in the repository records",
                 "question": "Where is a file's owner recorded?", "proposal": "In CODEOWNERS, which the Scope adds."}]}

# The stand-in for GitHub: the issue's last edit, no comments yet, no
# Type, no G1 comment of the bot's; every write records its call only.
GH = r"""
case "$*" in
  *graphql*) echo "2026-01-01T00:00:00Z" ;;
  *dx-g1*) ;;
  *"/comments"*) echo "[]" ;;
  "api repos/o/r/issues/5 --jq .body // \"\"") cat "$DX_BODY" ;;
  *"issues?state=open"*) echo '[{"number": 7, "title": "Other", "body": ""}]' ;;
esac
"""


def deciders(tmp_path):
    """Who decides, read from a fixture instead of GitHub: nobody commented."""
    fx, org = tmp_path / "deciders.json", tmp_path / "org.yml"
    fx.write_text(json.dumps({"roles": {}, "codeowners": None, "files": []}), encoding="utf-8")
    org.write_text("{}\n", encoding="utf-8")
    return {"DECIDERS_FIXTURE": str(fx), "DX_ORG_YML": str(org), "DX_REPOS_YML": str(org)}


def body_file(tmp_path):
    path = tmp_path / "body.md"
    path.write_text(PRD, encoding="utf-8")
    return str(path)


def test_the_g1_check_leaves_a_complete_prd_to_the_fit_check(tmp_path):
    s = step(WF, "check", job="ready")
    ran = run(s, tmp_path, stubs={"gh": GH}, env={
        "GH_TOKEN": "t", "BODY": PRD, "NUMBER": "5", "LABEL": "accepted", "ACTION": "opened",
        "SENDER": "alice", "AUTHOR": "alice", "DX_BOT_APP": "dilux-bot", "DX_BODY": body_file(tmp_path), **deciders(tmp_path)})
    assert ran.code == 0, ran.stdout + ran.stderr
    added = [c for c in ran.of("gh") if "--add-label" in c]
    assert not any("awaiting-acceptance" in c for c in added), added
    assert ran.output.get("fit") == "true", ran.output


def test_the_fit_job_runs_after_the_g1_check():
    job = workflow(WF)["jobs"]["fit"]
    assert set(job["needs"]) >= {"ready", "shape"}
    ctx = {"needs.ready.outputs.fit": "true", "needs.shape.outputs.fit": ""}
    assert evaluate(job["if"], ctx) is True
    assert evaluate(job["if"], {"needs.ready.outputs.fit": "", "needs.shape.outputs.fit": ""}) is False


def test_a_criterion_on_data_nothing_records_is_named_and_not_awaiting(tmp_path):
    s = step(WF, "apply", job="fit")
    ran = run(s, tmp_path, stubs={"gh": GH}, env={
        "GH_TOKEN": "t", "NUMBER": "5", "OUT": json.dumps(GAP), "RUN_URL": "https://github.com/o/r/actions/runs/100",
        "DX_BOT_APP": "dilux-bot", "DX_BODY": body_file(tmp_path)})
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = ran.of("gh")
    added = [c[c.index("--add-label") + 1] for c in calls if "--add-label" in c]
    assert "awaiting-acceptance" not in added and "incomplete" in added, calls
    comments = [c[c.index("--body") + 1] for c in calls if c[:2] == ["issue", "comment"] and "--body" in c]
    assert len(comments) == 1, calls
    text = comments[0]
    assert text.startswith("<!-- dx-g1 -->")
    assert "**C1**" in text and "nothing in the repository records" in text
    assert "Proposed answer: In CODEOWNERS" in text


def test_the_author_s_answers_to_the_fit_questions_are_written_into_the_prd(tmp_path):
    """The shaping (#588) reads the fit check's questions from the G1 comment,
    so the author's answer goes into the PRD, and its check lets a valid
    section grow by lines."""
    from steps import ROOT
    import subprocess
    import sys
    g1 = "<!-- dx-g1 -->\n<!-- dx-fit: " + "a" * 64 + " -->\n1. **C1**: the owner of a file, which nothing in the repository records"
    gh = GH.replace('  *dx-g1*) ;;\n', '  *dx-g1*) cat "$DX_G1" ;;\n').replace('  *"/comments"*) echo "[]" ;;\n', '  *"/comments"*) echo \'[{"login": "alice", "body": "In CODEOWNERS.", "url": "u/1"}]\' ;;\n')
    (tmp_path / "g1.json").write_text(json.dumps([g1]), encoding="utf-8")
    ran = run(step(WF, "who", job="shape"), tmp_path, stubs={"gh": gh}, env={
        "GH_TOKEN": "t", "NUMBER": "5", "LOGIN": "alice", "AUTHOR": "alice", "DX_BOT_APP": "dilux-bot",
        "DX_BODY": body_file(tmp_path), "DX_G1": str(tmp_path / "g1.json"), **deciders(tmp_path)})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "nothing in the repository records" in ran.output.get("rewrite", "")
    assert "check" in step(WF, "shaped", job="shape")["run"] and "--fit" in step(WF, "shaped", job="shape")["run"]
    old, new = tmp_path / "old.md", tmp_path / "new.md"
    old.write_text(PRD, encoding="utf-8")
    new.write_text(PRD.replace("- Show each file's owner on the board.\n", "- Show each file's owner on the board.\n- Owners come from CODEOWNERS.\n"), encoding="utf-8")
    script = str(ROOT / "scripts" / "issue-schema.py")
    assert subprocess.run([sys.executable, script, "shape-check", str(old), str(new), "--fit"], capture_output=True).returncode == 0
    assert subprocess.run([sys.executable, script, "shape-check", str(old), str(new)], capture_output=True).returncode == 1
