"""An agent never asks a maintainer for the engine's step (#1176): the
organisation's block says it in a rule of its own, rule 7's examples ask for
no step of a pull request, docs/agents.md says the same in "Never", and this
repository's AGENTS.md carries the block word for word."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def words(text):
    """Text with its line breaks and indentation folded, as Markdown reads it."""
    return " ".join(text.split())


def block():
    return (ROOT / "agents-block.md").read_text(encoding="utf-8")


def rule(text, number):
    """The words of the block's numbered rule, up to the next one."""
    found = re.search(rf"(?ms)^{number}\. (.*?)(?=^\d+\. |^<!-- dx:org:end)", text)
    assert found, f"rule {number}"
    return words(found.group(1))


# What the rule must say, whatever its wording around them (#1176 C1).
RULE_SAYS = (
    "never asks a maintainer for",
    "a step of a pull request",
    "a flow label",
    "a decision already taken",
    "gap of the engine",
    "DiluxOne/.github",
    "full URL",
)


def test_c1_a_rule_says_an_agent_never_asks_a_maintainer_for_the_engines_step():
    eleven = rule(block(), 11)
    for said in RULE_SAYS:
        assert said in eleven, said
    for label in ("`autopilot:continue`", "`needs-human`", "`autopilot:*`"):
        assert label in eleven, label


# A step of a pull request: what the engine does, never what an example asks
# a maintainer for (#1176 C2).
PR_STEP = re.compile(r"(?i)\b(approve|merge|re-?run|mark it ready)\b|/pull/")


def examples(seven):
    """Rule 7's examples to a maintainer: the quoted actions in the
    parentheses before "never "the issue needs accepting" alone", not its
    fork half, which says what someone from a fork cannot do."""
    head = seven.split('never "the issue needs accepting" alone')[0]
    found = re.search(r"\(([^()]*)\),?\s*$", head)
    assert found, "rule 7 has its examples"
    return re.findall(r'"([^"]+)"', found.group(1))


def test_c2_none_of_rule_7s_examples_asks_for_a_step_of_a_pull_request():
    seven = rule(block(), 7)
    said = examples(seven)
    assert "Add `accepted` to https://github.com/DiluxOne/<repo>/issues/<n>" in said
    assert len(said) >= 2, said
    assert "Approve and merge" not in seven
    assert not [s for s in said if PR_STEP.search(s)], said
    # Its fork half stays as it was.
    assert "Someone working from a fork or a clone cannot accept, approve or merge" in seven


def section(text, title):
    """The words of a Markdown section, up to the next heading of its level."""
    found = re.search(rf"(?ms)^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text)
    assert found, title
    return found.group(1)


def test_c3_docs_agents_never_holds_the_same_rule_and_links_to_the_block():
    docs = (ROOT / "docs/agents.md").read_text(encoding="utf-8")
    never = section(docs, "Never")
    bullet = [words(b) for b in re.split(r"(?m)^- ", never) if "gap of the engine" in b]
    assert len(bullet) == 1, "one bullet in Never holds the rule"
    bullet = bullet[0]
    for said in RULE_SAYS[1:]:
        assert said in bullet, said
    assert "Ask a maintainer for" in bullet
    for label in ("`autopilot:continue`", "`needs-human`", "`autopilot:*`"):
        assert label in bullet, label
    assert "](../agents-block.md)" in bullet and "rule 11" in bullet
    # Its examples to a maintainer, like rule 7's, ask for no step of a pull request.
    assert "Approve and merge" not in docs


def test_c4_agents_md_carries_the_block_word_for_word():
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    copied = re.search(r"(?s)<!-- dx:org:start.*?<!-- dx:org:end -->", agents)
    assert copied, "AGENTS.md has the dx:org markers"
    assert copied.group(0) == block().strip("\n")
    # The copy is the block as it is now, with the new rule and its examples.
    assert "never asks a maintainer for" in rule(copied.group(0), 11)
    assert "Approve and merge" not in agents
