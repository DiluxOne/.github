"""#2041 (P3 of #1372): an issue whose text is an OpenSpec change is shaped
with each of its scenarios as a criterion, and none is lost. The contract is
`issue-schema.openspec_criteria`: code turns each scenario outside code fences
into a criterion line, the shaping prompt carries the lines, and the check
refuses a rewrite that lost one, naming the scenario. An issue with no OpenSpec
text is shaped as before."""
import importlib.util
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "issue-schema.py"
_spec = importlib.util.spec_from_file_location("issue_schema_2041", SCRIPT)
schema = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(schema)

AI = "🤖 AI-assisted · Claude Sonnet 5.5 (Anthropic)"

CHANGE = """## ADDED Requirements

### Requirement: Theme choice
The site SHALL let a visitor choose the theme.

#### Scenario: Turn it dark
- **GIVEN** a visitor on a light page
- **WHEN** they press the toggle
- **THEN** the page turns dark
- **AND** the toggle shows a sun

#### Scenario: Keep it
- **WHEN** they reload
- **THEN** the page stays dark

```markdown
#### Scenario: Only an example
- **WHEN** nobody reads it
- **THEN** it is no criterion
```

## MODIFIED Requirements

### Requirement: Print
#### Scenario: Print a dark page
- **GIVEN** a dark page
- **WHEN** it is printed
- **THEN** the paper is white
"""
LINES = [
    ("Turn it dark", "C1: Given a visitor on a light page, when they press the toggle, then the page turns dark and the toggle shows a sun"),
    ("Keep it", "C2: Given Theme choice, when they reload, then the page stays dark"),
    ("Print a dark page", "C3: Given a dark page, when it is printed, then the paper is white"),
]
TOP = "### Problem\n\nReading at night hurts.\n\n### Scope\n\n- A toggle in the header.\n\n### Out of scope\n\nNothing.\n\n"
BODY = TOP + CHANGE + "\n" + AI + "\n"


def criteria(body):
    fn = getattr(schema, "openspec_criteria", None)
    assert fn is not None, "scripts/issue-schema.py has no openspec_criteria"
    return fn(body)


def prd(lines, top=TOP, end=""):
    return top + "### Acceptance criteria\n\n" + "\n".join(f"- {line}" for line in lines) + "\n\n### Criticality\n\nNormal\n" + end


def one(steps, name="S", requirement="R"):
    """The criterion of one scenario whose text is STEPS."""
    found = criteria(f"### Requirement: {requirement}\n\n#### Scenario: {name}\n{steps}\n")
    assert [n for n, _ in found] == [name]
    return found[0][1]


# ---- C6: the issue shaped, end to end ----

def test_c6_each_scenario_is_a_criterion_in_order():
    assert criteria(BODY) == LINES


def test_c6_the_shaping_prompt_carries_every_line():
    criteria(BODY)
    prompt = schema.shape_prompt(BODY, [])
    # The whole fenced block: every line, in order, and no other (the fenced example is not there).
    block = "\n".join([schema.FENCE, *(line for _, line in LINES), schema.FENCE])
    assert prompt.endswith(f"The criteria:\n{block}\n")


def test_c6_a_scenario_past_what_the_prompt_quotes_is_carried_too():
    body = TOP + "A long story.\n" * 1000 + CHANGE
    assert "Print a dark page" not in body[:12000]
    criteria(body)
    assert LINES[2][1] in schema.shape_prompt(body, [])


def test_c6_a_rewrite_with_every_scenario_is_taken():
    criteria(BODY)
    result = schema.shape_check(BODY, prd([line for _, line in LINES], end="\n" + AI + "\n"))
    assert (result["ok"], result["why"], result["ready"]) == (True, "", True)


@pytest.mark.parametrize("lost", range(3))
def test_c6_a_rewrite_that_lost_one_is_refused_naming_it(lost):
    criteria(BODY)
    kept = [line for i, (_, line) in enumerate(LINES) if i != lost]
    result = schema.shape_check(BODY, prd(kept))
    assert result["ok"] is False
    assert result["why"] == f'it lost the OpenSpec scenario "{LINES[lost][0]}"'


def test_c6_a_rewrite_that_changed_or_lost_several_says_how_many():
    criteria(BODY)
    result = schema.shape_check(BODY, prd([LINES[0][1].replace("turns dark", "turns grey")]))
    assert result["why"] == 'it lost the OpenSpec scenario "Turn it dark" (and 2 more)'


def test_c6_the_command_the_workflow_runs_names_the_scenario(tmp_path):
    criteria(BODY)
    (tmp_path / "old.md").write_text(BODY, encoding="utf-8")
    (tmp_path / "new.md").write_text(prd([LINES[0][1], LINES[2][1]]), encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "shape-check", str(tmp_path / "old.md"), str(tmp_path / "new.md")],
                         capture_output=True, text=True)
    assert out.returncode != 0
    assert json.loads(out.stdout)["why"] == 'it lost the OpenSpec scenario "Keep it"'


# ---- no OpenSpec text: as before ----

PLAIN = [
    "", TOP, prd(["C1: Given a, when b, then c."]),
    TOP + "#### Scenario: Not in a requirement\n- WHEN a\n- THEN b\n",
    TOP + "```\n" + CHANGE.replace("```", "~~~") + "```\n",
    TOP + "### Requirement: No scenario\nIt SHALL work.\n",
]


@pytest.mark.parametrize("body", PLAIN)
def test_an_issue_with_no_openspec_change_has_no_line_and_the_same_prompt(body):
    assert criteria(body) == []
    prompt = schema.shape_prompt(body, [{"login": "ana", "body": "Yes."}])
    assert "OpenSpec" not in prompt
    assert prompt.endswith(f"The answers, by the author and the maintainers:\n{schema.FENCE}\n[ana] Yes.\n{schema.FENCE}\n")


def test_with_no_openspec_change_a_valid_section_still_may_not_grow():
    assert criteria(TOP) == []
    new = prd(["C1: Given a, when b, then c."], top=TOP.replace("header.\n", "header.\n- And a footer.\n"))
    assert schema.shape_check(TOP, new)["why"].startswith("it changes ### Scope")
    assert schema.shape_check(TOP, prd(["C1: Given a, when b, then c."]))["ok"]


# ---- what is read ----

@pytest.mark.parametrize("hidden", [
    "~~~~\n{0}\n~~~\n{0}\n~~~~\n",                              # a shorter run closes nothing
    "```\n~~~\n{0}\n```\n",                                     # nor does the other character
    "```\n    ```\n{0}\n```\n",                                 # nor one indented as code
    "    ```\n{0}\n    ```\n",                                     # a fence inside the list of steps
    "- ```\n{0}\n  ```\n",                                      # one opened on the bullet itself
    "<!--\n{0}\n-->\n",                                         # a comment
    "<!--\n```\n-->\n<!--\n{0}\n-->\n",                         # a fence in a comment opens nothing
    "## Notes\n#### Scenario: fake\n- WHEN x\n- THEN y\n",      # past the requirement
])
def test_a_scenario_in_code_or_hidden_is_not_read_and_the_next_one_is(hidden):
    fake = "### Requirement: fake\n#### Scenario: fake\n- WHEN x\n- THEN y"
    body = "### Requirement: R\n#### Scenario: A\n- WHEN a\n- THEN b\n\n" + hidden.format(fake) \
        + "\n### Requirement: Q\n#### Scenario: B\n- WHEN c\n- THEN d\n"
    assert criteria(body) == [("A", "C1: Given R, when a, then b"), ("B", "C2: Given Q, when c, then d")]


def test_a_fence_or_a_comment_with_no_closer_runs_to_the_end():
    rest = "\n#### Scenario: B\n- WHEN c\n- THEN d\n"
    start = "### Requirement: R\n#### Scenario: A\n- WHEN a\n- THEN b\n"
    for opener in ("```", "<!-- hidden"):
        assert [n for n, _ in criteria(start + opener + rest)] == ["A"]


def test_a_comment_shown_in_code_or_never_closed_in_a_line_stays():
    assert one("- WHEN it has `<!-- dx-fit: x -->` <!-- not this -->first\n- THEN ok") == "C1: Given R, when it has `<!-- dx-fit: x -->` first, then ok"
    assert one("- WHEN it opens with <!-- alone\n- THEN ok\n\n-->") == "C1: Given R, when it opens with <!-- alone, then ok"


@pytest.mark.parametrize("steps", [
    "- **GIVEN** a\n- **WHEN** b\n- **THEN** c",
    "* **Given:** a\n* **When**: b\n* **Then**: c",
    "GIVEN a\nWHEN b\nTHEN c",
    "1. __given__ a\n2. *when* b\n3. then: c",
    "- **GIVEN** a.\r\n- **WHEN** b,\r\n- **THEN** c",
    "Some words first.\n\n- GIVEN a\n\n- WHEN b\n\n- THEN c\n\n---\n\nA note after the change.",
    "- THEN c\n- WHEN b\n- GIVEN a",
])
def test_the_steps_are_read_however_they_are_written(steps):
    assert one(steps) == "C1: Given a, when b, then c"


def test_and_but_wrapped_lines_and_lists_join_their_step():
    steps = ("- **GIVEN** a user\n  with a role\n- **AND** a page\n- **WHEN** they open it\n- **BUT** it is late\n"
             "- **THEN** it lists:\n  - the name\n  - the price\n")
    assert one(steps) == ("C1: Given a user with a role and a page, when they open it but it is late, "
                          "then it lists: the name; the price")
    assert one("- **WHEN** the user is\n  given a role\n- **THEN** b") == "C1: Given R, when the user is given a role, then b"
    assert one("- AND it is dark\n- WHEN b\n- THEN c") == "C1: Given R and it is dark, when b, then c"
    assert one("- WHEN a\n- THEN b\n- WHEN c\n- THEN d") == "C1: Given R, when a, then b, when c, then d"


def test_the_closing_ai_line_is_no_part_of_a_step():
    body = "### Requirement: R\n#### Scenario: A\n- WHEN a\n- THEN b\n" + AI + "\n"
    assert criteria(body)[0][1].endswith("then b")
    assert criteria(body + "\n### Spec: approach\n\nx\n")[0][1].endswith("then b")


@pytest.mark.parametrize("steps, missing", [
    ("- WHEN a", ["THEN"]), ("- THEN b", ["WHEN"]), ("", ["WHEN", "THEN"]), ("- WHEN a\n- THEN\n```\nb\n```", ["THEN"]),
])
def test_a_scenario_with_no_when_or_then_is_a_doubt_not_a_loss(steps, missing):
    line = one(steps, name="Half")
    assert re.findall(r'\[Doubt: no (\w+) in "Half"\]', line) == missing
    assert schema.GWT.search(line)
    old = TOP + f"### Requirement: R\n#### Scenario: Half\n{steps}\n"
    why = schema.shape_check(old, prd([line]))["why"]
    assert "open doubt" in why and "Half" in why


def test_the_ids_go_on_from_the_ones_there():
    body = prd(["C2: Given a, when b, then c.", "C7: Given d, when e, then f."]) + "\n" + CHANGE
    assert [schema.CRITERION.match(line).group(1) for _, line in criteria(body)] == ["C8", "C9", "C10"]
    huge = prd(["C" + "9" * 5000 + ": Given a, when b, then c."]) + "\n" + CHANGE
    assert len(criteria(huge)) == 3


# ---- the check ----

def test_a_renumbered_criterion_is_not_a_lost_one():
    criteria(BODY)
    lines = [line.replace("C", f"C{9 - i}0", 1) for i, (_, line) in enumerate(LINES)]
    assert schema.shape_check(BODY, prd(lines))["ok"]


def test_one_line_answers_for_one_scenario():
    twice = TOP + "### Requirement: R\n#### Scenario: A\n- WHEN a\n- THEN b\n#### Scenario: B\n- WHEN a\n- THEN b\n"
    first, second = [line for _, line in criteria(twice)]
    assert schema.shape_check(twice, prd([first]))["why"] == 'it lost the OpenSpec scenario "B"'
    assert schema.shape_check(twice, prd([first, second]))["ok"]


def test_a_fence_in_a_step_is_inert_in_the_prompt_and_in_the_check():
    body = TOP + "### Requirement: R\n#### Scenario: A\n- WHEN it has ~~~~~~~~ and ```x``` in it\n- THEN b\n"
    line = criteria(body)[0][1]
    prompt = schema.shape_prompt(body, [])
    assert schema.inert(line) in prompt and line not in prompt
    assert schema.shape_check(body, prd([schema.inert(line)]))["ok"]


def test_a_valid_section_grows_by_the_scenarios_and_loses_nothing():
    old = prd(["C1: Given a, when b, then c."], end="\n" + CHANGE)
    lines = [line for _, line in criteria(old)]
    new = prd(["C1: Given a, when b, then c.", *lines], top=TOP.replace("header.\n", "header.\n- A visitor chooses the theme.\n"))
    assert schema.shape_check(old, new)["ok"]
    gone = schema.shape_check(old, new.replace("- A toggle in the header.\n", ""))
    assert gone["why"].startswith("it changes ### Scope")


@pytest.mark.parametrize("section", ["Scope", "Out of scope", "Acceptance criteria"])
def test_a_delta_heading_is_not_the_text_of_the_section_above_it(section):
    """The change pasted right after any section: its first heading is not
    that section's, so a valid one stays valid and is kept."""
    parts = prd(["C1: Given a, when b, then c."]).split("### ")
    at = next(i for i, p in enumerate(parts) if p.startswith(section + "\n"))
    old = "### ".join(parts[:at + 1]) + CHANGE + "\n### " + "### ".join(parts[at + 1:])
    lines = [line for _, line in criteria(old)]
    assert schema.shape_check(old, prd(["C1: Given a, when b, then c.", *lines]))["ok"]
    why = schema.shape_check(old, prd(["C1: Given a, when b, then z.", *lines]))["why"]
    assert why.startswith("it changes ### Acceptance criteria")


def test_a_change_after_the_claim_checkbox_can_be_shaped():
    box = "### Who works on it\n\n- [X] I want to work on this myself\n"
    old = TOP + box + "\n" + CHANGE
    lines = [line for _, line in criteria(old)]
    assert schema.shape_check(old, prd(lines, end="\n" + box))["ok"]
    assert schema.shape_check(old, prd(lines))["why"] == "it drops the form's claim checkbox"


def test_a_hostile_text_is_read_in_linear_time():
    criteria("")
    start = "### Requirement: R\n#### Scenario: A\n- WHEN a\n- THEN "
    began = time.monotonic()
    for piece in ("<!--", "`" * 3 + " ", "- ", " ", "*", "# ", "\n<!--", "\nx <!--", "\n- ```", "[Doubt", "\n#### Scenario: x"):
        criteria(start + piece * (65000 // len(piece)))
    criteria(start + " ".join("`" * n for n in range(1, 350)))
    assert time.monotonic() - began < 10
