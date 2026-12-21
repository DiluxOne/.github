"""#1453: an issue whose questions were all answered never reached
`awaiting-acceptance`, and nothing told the author why. The G1 rewrite was
told to write a criterion's answer "under Acceptance criteria, next to that
criterion"; the model added a plain line there, which is not a criterion,
`shape_check` refused only structural errors, so the body was saved, the
schema check failed, and the issue stayed `incomplete` with no word on why.

The rewrite now sends a criterion's fact to Scope, `shape_check` refuses a
rewrite that does not pass the schema (with its reasons), and the workflow
leaves the body as it was and says so."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "workflows"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


schema = load("issue_schema_1453", "issue-schema.py")

PRD = ("### Problem\n\nThe board does not say who owns a file.\n\n### Scope\n\n- Show each file's owner on the board.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a file with an owner recorded, when the board is built, then it shows that owner.\n"
       "C2: Given a file, when the board is built, then it lists the file.\n\n### Criticality\n\nNormal\n")
FIT = "<!-- dx-g1 -->\n<!-- dx-fit: " + "a" * 64 + " -->\n1. **C1**: Where is a file's owner recorded?"
FACT = "- Owners come from CODEOWNERS."
# What the model wrote before #1453: the fact as a plain line next to C1.
BESIDE = PRD.replace("then it shows that owner.\n", "then it shows that owner.\nOwners come from CODEOWNERS.\n")
# What it writes now: the fact in Scope, the criteria untouched.
IN_SCOPE = PRD.replace("- Show each file's owner on the board.\n", "- Show each file's owner on the board.\n" + FACT + "\n")


def test_c1_the_prompt_sends_a_criterion_s_fact_to_scope():
    prompt = schema.shape_prompt(PRD, [{"login": "alice", "body": "In CODEOWNERS."}], FIT)
    assert "next to that criterion" not in prompt
    assert "a fact it adds to a criterion goes under Scope" in prompt
    assert "no line under Acceptance criteria that is not a criterion of that form" in prompt
    # Without the fit's questions, the general rule says it too.
    assert "no line under Acceptance criteria that is not a criterion of that form" in schema.shape_prompt(PRD, [])


def test_c1_a_plain_line_under_the_criteria_is_refused_and_the_fact_in_scope_taken():
    beside = schema.shape_check(PRD, BESIDE, fit=True)
    assert beside["ok"] is False, beside
    assert "Acceptance criteria" in beside["why"]
    scope = schema.shape_check(PRD, IN_SCOPE, fit=True)
    assert scope["ok"] is True and scope["ready"] is True, scope
