"""The sweep's continue always fires (#1530): GitHub sends no `labeled` event
for a label the issue already carries, so a `--add-label autopilot:continue`
on an issue that kept it from an earlier run starts nothing, and the core's
queue waits behind a start that never runs (#1357 on 2026-12-22, labelled
since 2026-12-19). Every place autopilot-sweep.yml asks the continue takes
the label off first, in the same command line, as its stale-continue reset
already does."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/autopilot-sweep.yml"
ADD = re.compile(r'--add-label\s+"?autopilot:continue"?')
REMOVE = re.compile(r'--remove-label\s+"?autopilot:continue"?')
# The line before counts only when it is the remove command itself, on the
# same issue variable, never a comment that names it.
BEFORE = re.compile(r'^\s*gh issue edit "(\$\w+)" --repo "\$repo" --remove-label "autopilot:continue"')
ISSUE = re.compile(r'gh issue edit "(\$\w+)"')


def asks():
    """(line number, line, the line before) of every continue the sweep asks."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    return [(i + 1, line, lines[i - 1] if i else "") for i, line in enumerate(lines) if ADD.search(line)]


def test_the_sweep_asks_the_continue_somewhere():
    assert asks(), f"{WORKFLOW.name} asks no continue: the pattern no longer matches"


def test_every_continue_takes_the_label_off_first():
    stale = [n for n, line, before in asks()
             if not (REMOVE.search(line) and REMOVE.search(line).start() < ADD.search(line).start()) and not (BEFORE.match(before) and ISSUE.search(line) and BEFORE.match(before).group(1) == ISSUE.search(line).group(1))]
    assert not stale, f"{WORKFLOW.name} adds autopilot:continue without taking it off first at lines {stale}: on an issue that kept the label, no run starts (#1530)"
