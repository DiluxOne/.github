"""#2088: a shard of this repository's own tests, in one process, came to its
limit of 20 minutes. Each of the four pytest jobs of pull-request.yml runs its
files over the runner's processors (pytest-xdist), a file whole in one
process. C1 reads the four jobs' commands and needs nothing but PyYAML."""
import re
import shlex
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/pull-request.yml"
# The pytest job of each part of tests/.
JOBS = {f"scripts-{part + 1}": part for part in range(1, 5)}


def script(job):
    """The `run:` of JOB's one pytest step."""
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"][job]["steps"]
    found = [s["run"] for s in steps if str(s.get("name") or "").startswith("tests/ (pytest)")]
    assert len(found) == 1, f"{job} has {len(found)} pytest steps"
    return found[0]


def arguments(job, module):
    """What JOB's step hands to `python3 -m MODULE`, its one call."""
    calls = [words[words.index(module) + 1:] for words in map(shlex.split, script(job).splitlines())
             if module in words and words[words.index(module) - 1] == "-m"]
    assert len(calls) == 1, f"{job} calls {module} {len(calls)} times"
    return calls[0]


@pytest.mark.parametrize("job", JOBS)
def test_c1_each_job_runs_its_shard_over_the_processors(job):
    pins = [a for a in arguments(job, "pip") if a.startswith("pytest-xdist")]
    assert len(pins) == 1 and re.fullmatch(r"pytest-xdist==\d+(\.\d+)+", pins[0]), f"{job} installs {pins or 'no pytest-xdist'}"
    assert pins == [a for a in arguments("scripts-2", "pip") if a.startswith("pytest-xdist")], f"{job} installs another version"
    given = " ".join(arguments(job, "pytest"))
    assert re.search(r"(^| )-n auto --dist loadfile( |$)", given), f"{job} runs pytest {given}"
    # Said once: a later one of either would be the one that counts.
    assert len(re.findall(r"(?:^| )(?:-n|--numprocesses|--dist)(?= |=)", given)) == 2, f"{job} runs pytest {given}"
