"""#1880 (P1 of #1361): which issues G3 asks facts of, by Type and by the
threat trigger (policy/issue-schema.yml `Spec: facts`, issue-schema.py
facts_required), and that the Spec's prompt asks for exactly what G3 then
requires, in the form the pinned checker reads."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PRD = """### Problem

The guide names an old page.

### Scope

- The guide.

### Out of scope

- The rest.

### Acceptance criteria

- C1: Given the guide, when it is read, then it names the page.

### Criticality

Normal
"""
FACT = "- FACT-01 quote supports: C1\n  file: docs/guide.md\n  line: 1\n  text: `The old page.`\n\nrevert: no\n"
THREAT = "workflow: a GitHub workflow or action, .github/workflows/x.yml"
PHASES = "### Spec: impact\n\nThe guide.\n\n### Spec: threats\n\n- None: no input.\n\n### Spec: architecture\n\nIn the guide.\n"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_1880t", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


schema, ap = load("issue-schema"), load("autopilot")


def git(cwd, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "guide.md").write_text("The old page.\n", encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "docs: base")
    monkeypatch.chdir(root)
    return {"checkout": str(root), "commit": git(root, "rev-parse", "HEAD")}


def spec_text(facts=None, phases="", approach="Name the page."):
    middle = f"### Spec: facts\n\n{facts}\n" if facts is not None else ""
    return (f"### Spec: approach\n\n{approach}\n\n### Spec: files\n\n- docs/guide.md\n\n### Spec: tests\n\n- C1 → tests/test_guide.py\n\n"
            + middle + phases)


def g3(typ, facts=None, checkout=None, threats=(), phases=""):
    assert hasattr(schema, "facts_required"), "issue-schema.py decides which issues give facts"
    return schema.check(PRD + "\n" + spec_text(facts, phases), "spec", issue_type=typ, threats=list(threats), facts=checkout)["errors"]


def helper(tmp_path, typ, text):
    d = tmp_path / "io"
    d.mkdir(exist_ok=True)
    (d / "g3.json").write_text(json.dumps({"type": typ, "kind": "", "prd": PRD}), encoding="utf-8")
    (d / "spec.md").write_text(text, encoding="utf-8")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = ap.agent_helper(["spec", str(d / "spec.md")], str(d))
    return code, out.getvalue(), [i["kind"] for i in ap.read_outbox(str(d / "outbox.jsonl"))[0]]


def test_c6_a_docs_issue_with_no_threat_is_asked_for_no_facts(repo, tmp_path):
    assert g3("Docs", checkout=repo) == []
    assert "Spec: facts" not in ap.prompt_spec("o/r", 7, PRD, issue_type="Docs")
    code, said, queued = helper(tmp_path, "Docs", spec_text())
    assert (code, queued) == (0, ["spec"]), said


def test_c6_the_requirement_by_type_and_threat():
    required = getattr(schema, "facts_required", None)
    assert callable(required), "issue-schema.py facts_required"
    got = {(t, fires): required(t, fires) for t in ("Feature", "Bug", "Docs", "Task", None) for fires in (False, True)}
    assert got == {("Feature", False): "all", ("Feature", True): "all", ("Bug", False): "cause", ("Bug", True): "cause",
                   ("Docs", False): "none", ("Docs", True): "cause", ("Task", False): "none", ("Task", True): "cause",
                   (None, False): "none", (None, True): "cause"}


def test_c6_the_policy_says_which_types_give_facts():
    spec = yaml.safe_load((ROOT / "policy" / "issue-schema.yml").read_text(encoding="utf-8"))["spec"]
    section = next((s for s in spec if s["heading"] == "Spec: facts"), None)
    assert section and section["types"] == ["Feature", "Bug"] and section["format"] == "facts"
    headings = [s["heading"] for s in spec]
    assert headings.index("Spec: tests") < headings.index("Spec: facts") < headings.index("Spec: impact")


@pytest.mark.parametrize("typ,threats,phases", [("Bug", (), ""), ("Feature", (), PHASES), ("Docs", (THREAT,), "### Spec: threats\n\n- None.\n")])
def test_c6_where_facts_are_asked_g3_refuses_a_spec_without_one(repo, typ, threats, phases):
    missing = g3(typ, checkout=repo, threats=threats, phases=phases)
    assert len(missing) == 1 and missing[0].startswith("Spec: facts: E-SECTION: "), missing
    guess = "- ASSUME-01 unverified supports: C1\n  text: `the page is old`\n\nrevert: no\n"
    only = g3(typ, guess, checkout=repo, threats=threats, phases=phases)
    assert len(only) == 1 and only[0].startswith("Spec: facts: E-SECTION: "), "an assumption alone is no fact"
    assert g3(typ, FACT, checkout=repo, threats=threats, phases=phases) == []


def test_c6_a_spec_already_on_an_issue_passes_where_no_checkout_is_given():
    assert g3("Bug") == []
    assert g3("Feature", phases=PHASES) == []


def test_c6_facts_nobody_asked_for_are_still_checked_and_an_empty_section_is_not(repo):
    assert g3("Docs", FACT, checkout=repo) == []
    assert g3("Docs", FACT.replace("old", "new"), checkout=repo) == ["FACT-01: E-NO-TEXT: the text is not in docs/guide.md"]
    assert g3("Docs", "None.", checkout=repo) == []


def test_c6_the_prompt_asks_for_what_g3_requires():
    form = getattr(ap, "SPEC_FACTS_FORMAT", None)
    assert isinstance(form, str) and form.strip(), "autopilot.SPEC_FACTS_FORMAT"
    for typ, threats in (("Bug", ()), ("Feature", ()), ("Docs", (THREAT,))):
        prompt = ap.prompt_spec("o/r", 7, PRD, issue_type=typ, threats=threats)
        assert form in prompt and prompt.index("### Spec: tests ") < prompt.index("### Spec: facts "), typ
    assert form not in ap.prompt_spec("o/r", 7, PRD, issue_type="Task")


def test_c6_the_form_the_prompt_teaches_is_the_one_the_checker_reads(tmp_path):
    assert hasattr(ap, "SPEC_FACTS_FORMAT"), "autopilot.SPEC_FACTS_FORMAT"
    root = tmp_path / "taught"
    (root / "app").mkdir(parents=True)
    (root / "app" / "main.py").write_text("\n" * 5 + "def main(argv=None):\n    LOG.info('x')\n", encoding="utf-8")
    for name in ("report", "store"):
        (root / "app" / f"{name}.py").write_text("json.dump(x, fh)\n", encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "chore: base")
    facts = load("spec-facts")
    got = facts.check("### Spec: facts\n\n" + ap.SPEC_FACTS_FORMAT, str(root), git(root, "rev-parse", "HEAD"))
    assert facts.lines(got) == [] and got["ok"] is True, got
    assert {f["kind"] for f in got["facts"]} == {"quote", "absent", "writers"}
    assert {a["state"] for a in got["assumptions"]} == {"confirmed", "unverified"}


def test_c6_the_author_of_a_spec_with_no_facts_is_told_the_form(repo, tmp_path):
    assert hasattr(ap, "SPEC_FACTS_FORMAT"), "autopilot.SPEC_FACTS_FORMAT"
    code, said, queued = helper(tmp_path, "Bug", spec_text())
    assert code == 1 and queued == [] and "Spec: facts: E-SECTION: " in said and ap.SPEC_FACTS_FORMAT in said
    code, said, queued = helper(tmp_path, "Bug", spec_text(FACT))
    assert (code, queued) == (0, ["spec"]), said


def test_c6_the_threats_rule_still_asks_first_and_names_the_facts_too(repo, tmp_path):
    assert hasattr(ap, "SPEC_FACTS_FORMAT"), "autopilot.SPEC_FACTS_FORMAT"
    touchy = "Name the page that shows the password bubble."
    code, said, queued = helper(tmp_path, "Docs", spec_text(approach=touchy))
    assert code == 1 and queued == [] and "### Spec: threats" in said, said
    assert "Spec: facts: E-SECTION: " in said and ap.SPEC_FACTS_FORMAT in said
    code, said, queued = helper(tmp_path, "Docs", spec_text(FACT, "### Spec: threats\n\n- None.\n", touchy))
    assert (code, queued) == (0, ["spec"]), said


def test_c6_a_run_that_ends_after_both_refusals_stops_for_the_later_one(repo, tmp_path):
    assert hasattr(ap, "SPEC_FACTS_FORMAT"), "autopilot.SPEC_FACTS_FORMAT"
    touchy = "Name the page that shows the password bubble."
    helper(tmp_path, "Docs", spec_text(FACT, approach=touchy))
    code, said, queued = helper(tmp_path, "Docs", spec_text(FACT.replace("old", "new"), "### Spec: threats\n\n- None.\n", touchy))
    assert code == 1 and queued == [], said
    assert ap.threats_left(str(tmp_path / "io")) is True
    stop = ap.read_outbox(str(tmp_path / "io" / "outbox.jsonl"))[0][-1]
    assert stop["kind"] == "stop" and "FACT-01: E-NO-TEXT: " in stop["text"]
