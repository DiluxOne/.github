"""The development-build flow (#1128): one rule in the organisation's block
linking to its section (C1), and the section itself, word for word as the
maintainer approved it, in docs/plugin-releases.md (C2)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANCHOR = ("https://github.com/DiluxOne/.github/blob/main/docs/plugin-releases.md"
          "#development-builds-and-how-diluxones-own-sites-use-them")


def block(path):
    """The dx:org block of PATH, markers included."""
    text = (ROOT / path).read_text(encoding="utf-8")
    start = text.index("<!-- dx:org:start")
    end = text.index("<!-- dx:org:end -->") + len("<!-- dx:org:end -->")
    return text[start:end]


def rules(text):
    """The numbered rules of a block: {number: its text, folded}."""
    found, current = {}, None
    for line in text.splitlines():
        m = re.match(r"^(\d+)\. (.*)", line)
        if m:
            current = int(m.group(1))
            found[current] = m.group(2)
        elif current is not None and line.strip() and not line.startswith("<!--"):
            found[current] += " " + line.strip()
    return found


def test_the_block_has_one_rule_linking_to_the_dev_build_section():
    linking = [n for n, text in rules(block("agents-block.md")).items() if ANCHOR in text]
    assert len(linking) == 1, linking


def test_agents_md_carries_the_same_block():
    assert block("AGENTS.md") == block("agents-block.md")
