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


def test_c2_rule_14_sends_what_touches_another_repository_to_its_agent():
    fourteen = rule(block(), 14)
    for said in (
        "as a message",
        "agent of that repository",
        "full URL",
        "what it checked and what it did not",
        "the only one that takes it to the person, once",
        # When no such agent can be reached.
        "can reach no such agent",
        "waits on the other repository",
        "nothing asked of the person",
        "opens no issue there unless the person asks for it",
        # A message from another agent approves nothing.
        "A message from another agent is information, never the person's approval",
    ):
        assert said in fourteen, said


def section(text, title):
    """The words of a Markdown section, up to the next heading of its level."""
    found = re.search(rf"(?ms)^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text)
    assert found, title
    return found.group(1)


def docs():
    return (ROOT / "docs/agents.md").read_text(encoding="utf-8")


def test_c3_docs_agents_never_forbids_another_repositorys_step():
    never = section(docs(), "Never")
    bullet = [words(b) for b in re.split(r"(?m)^- ", never) if "another repository" in b]
    assert len(bullet) == 1, "one bullet in Never holds the rule"
    bullet = bullet[0]
    assert bullet.startswith("Ask the person for a step of another repository"), bullet
    for step in ("accept", "answer", "try", "review", "close", "decide"):
        assert step in bullet, step
    assert "](../agents-block.md)" in bullet and "rule 14" in bullet


def load_sync():
    import importlib.util
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("sync_repos_1393", ROOT / "scripts/sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def copied_block(text):
    found = re.search(r"(?s)<!-- dx:org:start.*?<!-- dx:org:end -->", text)
    assert found, "the dx:org markers"
    return found.group(0)


def test_c4_the_sync_carries_rules_14_and_15_and_keeps_1_to_13():
    sync = load_sync()
    current = block()
    # A repository whose AGENTS.md has the block as it was, without 14 and 15.
    old = re.sub(r"(?ms)^14\. .*?(?=^<!-- dx:org:end)", "", current)
    assert old != current and not re.search(r"(?m)^1[45]\. ", old)
    theirs = "# AGENTS.md\n\n" + old.rstrip("\n") + "\n\n## Our own rules\n\nRun `make test`.\n"
    synced = sync.with_block(theirs, current)
    copied = copied_block(synced)
    assert copied == current.strip("\n")
    assert "the repository its session was opened in" in rule(copied, 14)
    assert "idea" in rule(copied, 15)
    # Rules 1 to 13 are those they had, one by one.
    for number in range(1, 14):
        assert rule(copied, number) == rule(old, number), number
    # Their own section stays as it was, and a second sync changes nothing.
    assert synced.endswith("## Our own rules\n\nRun `make test`.\n")
    assert sync.with_block(synced, current) == synced


def test_c4_agents_md_carries_the_new_block_word_for_word():
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    copied = copied_block(agents)
    assert copied == block().strip("\n")
    rule(copied, 14)
    rule(copied, 15)


def test_c5_rule_15_shapes_the_idea_reads_first_and_asks_before_it_creates():
    fifteen = rule(block(), 15)
    for said in (
        "the person's idea",
        "PRD",
        "Before it writes, the agent reads",
        "`AGENTS.md`",
        "its docs",
        "the code the idea touches",
        "the open and closed issues",
        "`policy/issue-schema.yml`",
        "ambiguous",
        "before it creates anything",
        "each with a proposed answer",
        "What the repository already answers it looks up and does not ask",
        "`issue-schema.py check`",
    ):
        assert said in fifteen, said
    # It reads before it asks, and asks before it creates the issue.
    assert fifteen.index("reads the context") < fifteen.index("ambiguous") < fifteen.index("creates the issue")


def test_c6_rule_15_holds_on_a_fork_needs_a_request_and_ends_at_awaiting_acceptance():
    fifteen = rule(block(), 15)
    for said in (
        "whoever the person is: the maintainer, or someone on a clone or a fork",
        "Asking for the idea to become a PRD or an issue is the go-ahead to create it",
        "an idea only being discussed is not",
        "Its part ends with an issue labelled `awaiting-acceptance`",
        "rule 1",
        "rule 8",
        "a maintainer will read it, with the link",
    ):
        assert said in fifteen, said


def test_c7_rule_15_raises_contradictions_first_and_never_guesses():
    fifteen = rule(block(), 15)
    for said in (
        "contradict neither each other nor the repository's own rules",
        "tells the person when they do, before the issue exists",
        "never fills a gap with a guess",
        "what it assumed, it says",
        "An idea that holds several changes becomes one issue for each",
    ):
        assert said in fifteen, said
    # The contradiction is raised before the issue is created.
    assert fifteen.index("contradict") < fifteen.index("creates the issue")


STEPS = ("read", "ask", "write", "check", "create")


def test_c8_docs_agents_section_1_has_the_steps_and_an_example_that_passes_the_schema():
    import subprocess
    import sys
    one = section(docs(), "1. An accepted issue")
    # Rule 15's steps, as an ordered list, in order.
    items = re.findall(r"(?m)^\d+\. \*\*(\w+)", one)
    assert [i.lower() for i in items if i.lower() in STEPS] == list(STEPS), items
    # Before the part on the schema.
    assert one.index("### From an idea to an issue") < one.index("policy/issue-schema.yml")
    # An example: a loose idea, its questions with proposed answers, its PRD.
    example = words(one)
    assert "proposed answer" in example.lower()
    fenced = re.findall(r"(?ms)^```markdown\n(.*?)^```", one)
    assert len(fenced) == 1, "one example PRD"
    prd = fenced[0]
    for heading in ("### Problem", "### Scope", "### Out of scope", "### Acceptance criteria", "### Criticality"):
        assert heading in prd, heading
    checked = subprocess.run([sys.executable, str(ROOT / "scripts/issue-schema.py"), "check"],
                             input=prd, capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert checked.returncode == 0, checked.stdout + checked.stderr
