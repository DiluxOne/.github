"""Nobody touches the autopilot's branch while it works (#1303): the
organisation's block says it in rule 13, the sync carries it to every
repository's AGENTS.md, and docs/agents.md says it with why and with the
coherence check that keeps every instruction file in step."""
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


# What rule 13 must say, whatever its wording around them (#1303 C1).
RULE_SAYS = (
    "the autopilot works on an issue",
    "pushes to its branch",
    "merges `main` into it",
    "rebases it",
    "resolves its conflicts",
    "adds commits to it",
    "behind `main`",
    "conflicting",
    "a red check",
    "`needs-human`",
    "The engine brings the branch in step with `main` and resolves its conflicts itself",
    "loses the run's work",
    "`/claim`",
    "answer in words",
    "DiluxOne/.github",
    "full URL",
)


def test_c1_rule_13_says_nobody_touches_the_autopilots_branch():
    thirteen = rule(block(), 13)
    for said in RULE_SAYS:
        assert said in thirteen, said
    # Rule 1's "never finish it by hand" points to it.
    assert "rule 13" in rule(block(), 1)


def test_c1_agents_md_carries_the_block_word_for_word():
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    copied = re.search(r"(?s)<!-- dx:org:start.*?<!-- dx:org:end -->", agents)
    assert copied, "AGENTS.md has the dx:org markers"
    assert copied.group(0) == block().strip("\n")
    assert "pushes to its branch" in rule(copied.group(0), 13)
