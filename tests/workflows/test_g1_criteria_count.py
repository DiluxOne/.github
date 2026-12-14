"""The G1 comment counts the criteria the checker reads (#1068 C7): it said
"0 acceptance criteria" on issues whose criteria G1 had read, because
`issue-schema.py g1` dropped them from its answer and the comment counts
`.criteria` of that answer."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "issue-schema.py"
ACCEPTED = ROOT / ".github" / "workflows" / "issue-accepted.yml"

PRD = ("### Problem\n\nIt breaks.\n\n### Scope\n\n- Fix it.\n\n### Out of scope\n\nNothing.\n\n"
       "### Acceptance criteria\n\nC1: Given a, when b, then c.\nC2: Given d, when e, then f.\nC3: Given g, when h, then i.\n\n"
       "### Criticality\n\nNormal\n")


def g1_answer(body):
    out = subprocess.run([sys.executable, str(SCRIPT), "g1"], input=body, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    return out.stdout


def test_three_criteria_are_counted_three():
    answer = g1_answer(PRD)
    # What the comment's step runs on the answer: `jq -r '.criteria | length'`.
    step = ACCEPTED.read_text(encoding="utf-8")
    assert "n=$(jq -r '.criteria | length' <<<\"$result\")" in step
    if shutil.which("jq"):
        n = subprocess.run(["jq", "-r", ".criteria | length"], input=answer, capture_output=True, text=True).stdout.strip()
    else:
        n = str(len(json.loads(answer).get("criteria") or []))
    assert n == "3", answer


def test_the_comment_says_the_count():
    """Both of G1's comments print that count."""
    step = ACCEPTED.read_text(encoding="utf-8")
    assert len(re.findall(r"\(\$n acceptance criteria\)", step)) >= 2
    assert json.loads(g1_answer(PRD)).get("criteria") == ["C1", "C2", "C3"]
