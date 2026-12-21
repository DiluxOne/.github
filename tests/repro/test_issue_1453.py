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


# The stand-in for GitHub in the step: every call recorded, no comment of the bot's.
GH = 'case "$*" in *"/comments"*) ;; esac\n'
PARTIAL = PRD.split("### Criticality")[0]


def shaped(tmp_path, old, new, fit=""):
    import json
    from steps import run, step
    temp = Path(tmp_path) / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "body.md").write_text(old, encoding="utf-8")
    (temp / "fit.md").write_text(fit, encoding="utf-8")
    return run(step("issue-accepted.yml", "shaped", job="shape"), tmp_path, stubs={"gh": GH}, env={
        "GH_TOKEN": "t", "NUMBER": "5", "LOGIN": "alice", "DX_BOT_APP": "dilux-bot", "OUT": json.dumps({"body": new})})


def test_c2_a_rewrite_that_fails_the_schema_is_refused_with_its_reasons():
    r = schema.shape_check(PARTIAL, PARTIAL)
    assert r["ok"] is False, r
    assert "### Criticality is missing or empty" in r["why"]


def test_c2_the_step_leaves_the_body_as_it_was_and_says_so(tmp_path):
    ran = shaped(tmp_path, PARTIAL, PARTIAL)
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = ran.of("gh")
    assert not any("--body-file" in c and c[:2] == ["issue", "edit"] for c in calls), calls
    assert not any("--add-label" in c or "--remove-label" in c for c in calls), calls
    said = [c[c.index("--body") + 1] for c in calls if c[:2] == ["issue", "comment"] and "--body" in c]
    assert len(said) == 1, calls
    assert "could not be written into the issue" in said[0]
    assert "body is left as it was" in said[0]
    assert "### Criticality is missing or empty" in said[0]
    assert "fit" not in ran.output


def test_c3_a_rewrite_answering_every_question_is_ready():
    r = schema.shape_check(PRD, IN_SCOPE, fit=True)
    assert (r["ok"], r["ready"], r["add"], r["remove"]) == (True, True, [], []), r
    r = schema.shape_check(PARTIAL, PRD)
    assert (r["ok"], r["ready"]) == (True, True), r


def test_c3_every_saved_rewrite_goes_to_the_fit_check(tmp_path):
    """Whatever the model wrote, a body the step saves is never left
    `incomplete` with no word: it passes the schema and goes to the fit check."""
    cases = [(PRD, IN_SCOPE, FIT), (PRD, BESIDE, FIT), (PARTIAL, PRD, ""), (PARTIAL, PARTIAL, "")]
    saved = 0
    for i, (old, new, fit) in enumerate(cases):
        ran = shaped(Path(tmp_path) / str(i), old, new, fit)
        assert ran.code == 0, ran.stdout + ran.stderr
        edited = any("--body-file" in c and c[:2] == ["issue", "edit"] for c in ran.of("gh"))
        saved += edited
        assert ran.output.get("fit") == ("true" if edited else None), (i, ran.output, ran.of("gh"))
    assert saved == 2


def test_c3_the_fit_with_no_gap_makes_it_awaiting_acceptance():
    fit = load("prd_fit_1453", "prd-fit.py")
    o = fit.outcome(IN_SCOPE, {"enough": True, "gaps": [], "dependencies": []}, [], 5)
    assert (o["add"], o["remove"]) == (["awaiting-acceptance"], ["incomplete"]), o
