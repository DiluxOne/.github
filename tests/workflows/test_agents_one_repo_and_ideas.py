"""An agent answers for its own repository, and gives shape to the person's
idea (#1393): the organisation's block says both in rules 14 and 15, the sync
carries them to every repository's AGENTS.md, and docs/agents.md says them in
its section 1 (with an example whose PRD passes the schema) and in "Never"."""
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


def test_c1_rule_14_an_agent_looks_after_its_own_repository():
    fourteen = rule(block(), 14)
    for said in (
        "the repository its session was opened in",
        "never asks the person for anything of another repository",
        "never lists that repository's links as pending",
    ):
        assert said in fourteen, said
    for step in ("accept", "answer", "try", "review", "close", "decide"):
        assert step in fourteen, step
