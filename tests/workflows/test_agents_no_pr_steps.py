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
