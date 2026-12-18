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


def load_sync():
    import importlib.util
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("sync_repos_1303", ROOT / "scripts/sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c2_the_sync_carries_rule_13_to_a_repositorys_agents_md():
    sync = load_sync()
    current = block()
    # A repository whose AGENTS.md has the block as it was, without rule 13.
    old = re.sub(r"(?ms)^13\. .*?(?=^<!-- dx:org:end)", "", current)
    assert old != current and "13. " not in old
    theirs = "# AGENTS.md\n\n" + old.rstrip("\n") + "\n\n## Our own rules\n\nRun `make test`.\n"
    synced = sync.with_block(theirs, current)
    copied = re.search(r"(?s)<!-- dx:org:start.*?<!-- dx:org:end -->", synced).group(0)
    assert copied == current.strip("\n")
    assert "pushes to its branch" in rule(copied, 13)
    # Their own section stays as it was.
    assert synced.endswith("## Our own rules\n\nRun `make test`.\n")
    # A second sync changes nothing.
    assert sync.with_block(synced, current) == synced


def section(text, title):
    """The words of a Markdown section, up to the next heading of its level."""
    found = re.search(rf"(?ms)^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text)
    assert found, title
    return found.group(1)


def test_c5_docs_agents_describes_the_rule_why_and_the_coherence_check():
    docs = (ROOT / "docs/agents.md").read_text(encoding="utf-8")
    never = section(docs, "Never")
    bullet = [words(b) for b in re.split(r"(?m)^- ", never) if "the autopilot's branch" in b]
    assert len(bullet) == 1, "one bullet in Never holds the rule"
    bullet = bullet[0]
    for said in ("push to", "merge `main` into", "rebase", "resolve its conflicts", "`/claim`", "](../agents-block.md)", "rule 13"):
        assert said in bullet, said
    # Why a push under a run loses the round.
    assert "loses the round" in bullet and "#934" in bullet
    check = words(section(docs, "Instructions that agree"))
    for said in ("scripts/agent-instructions.py", "`instruction-contradictions`", "AGENTS.md", "CLAUDE.md", "`@AGENTS.md`",
                 "`.claude/`", "CONTRIBUTING.md", "Docs (links and names)", "`instruction-coherence`", "`agents: false`", "org-drift"):
        assert said in check, said
