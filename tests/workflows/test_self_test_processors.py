"""#2088: a shard of this repository's own tests, in one process, came to its
limit of 20 minutes. Each of the four pytest jobs of pull-request.yml runs its
files over the runner's processors (pytest-xdist), a file whole in one
process. C1 reads the four jobs' commands and needs nothing but PyYAML; the
others run each job's own step, with pip stood in, on a small tree of tests
that write down the process each ran in. Those need pytest-xdist, which the
jobs install and the `python` way of .github/review-policy.yml does not: they
are skipped there, and C1 is what keeps them from being skipped in the jobs."""
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/pull-request.yml"
# The pytest job of each part of tests/.
JOBS = {f"scripts-{part + 1}": part for part in range(1, 5)}
# The small tree: three files for each part, each with its tests in an order
# that is not the alphabet's. A test adds a line to DX_RAN (its name, its
# process) and fails when DX_BROKEN names it.
FILES = [f"tests/test_{n:02}.py" for n in range(12)]
TESTS = ["test_second", "test_first", "test_third"]
BODY = """import os
import pathlib


def ran(name):
    name = f"tests/{pathlib.Path(__file__).name}::{name}"
    with open(os.environ["DX_RAN"], "a") as log:
        log.write(f"{name} {os.getpid()}\\n")
    assert name not in os.environ["DX_BROKEN"].split()
""" + "".join(f"""

def {name}():
    ran("{name}")
""" for name in TESTS)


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


class Shard:
    """JOB's shard of the small tree, run by the job's own step over two
    processors, or in ONE_PROCESS by pytest on the same files."""

    def __init__(self, job, home, broken=(), one_process=False):
        pytest.importorskip("xdist")
        tree, temp, stubs = home / "tree", home / "temp", home / "bin"
        for folder in (tree / "tests", tree / "scripts", temp, stubs):
            folder.mkdir(parents=True)
        shutil.copy(ROOT / "scripts/self-test-shards.py", tree / "scripts")
        for name in FILES:
            (tree / name).write_text(BODY, encoding="utf-8")
        self.files = FILES[JOBS[job] - 1::4]
        # pip installs nothing: the packages are the ones this test runs with.
        (temp / "dx-pytest").symlink_to(Path(pytest.__file__).resolve().parents[1])
        (stubs / "python3").write_text(f'#!/bin/bash\n[ "$2" = pip ] && exit 0\nexec "{sys.executable}" "$@"\n')
        (stubs / "python3").chmod(0o755)
        # Nothing of the pytest this test runs in, its worker's name included.
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
        env.update(PATH=f"{stubs}:{env['PATH']}", RUNNER_TEMP=str(temp), DX_RAN=str(home / "ran"), DX_BROKEN=" ".join(broken),
                   PYTEST_XDIST_AUTO_NUM_WORKERS="2")
        command = script(job)
        if one_process:
            env["PYTHONPATH"] = str(temp / "dx-pytest")
            command = shlex.join(["python3", "-m", "pytest", "-p", "no:cacheprovider", "-p", "no:xdist", "--rootdir=.", "-q", *self.files])
        done = subprocess.run(["bash", "-e", "-c", command], cwd=tree, env=env, capture_output=True, text=True, timeout=120)
        self.code, self.log = done.returncode, done.stdout + done.stderr
        lines = (home / "ran").read_text().split("\n")[:-1] if (home / "ran").exists() else []
        # [(test, process)], in the order they ran.
        self.ran = [tuple(line.split()) for line in lines]
        self.processes = {process for _, process in self.ran}


@pytest.mark.parametrize("job", JOBS)
def test_c2_a_shard_runs_the_same_tests_as_in_one_process(job, tmp_path):
    alone, over = Shard(job, tmp_path / "alone", one_process=True), Shard(job, tmp_path / "over")
    assert (alone.code, len(alone.processes)) == (0, 1), alone.log
    assert (over.code, len(over.processes)) == (0, 2), over.log
    every = sorted(f"{file}::{name}" for file in over.files for name in TESTS)
    assert sorted(t for t, _ in alone.ran) == sorted(t for t, _ in over.ran) == every
    assert [re.findall(r"^(\d+) passed in", shard.log, re.M) for shard in (alone, over)] == [[str(len(every))]] * 2, over.log


@pytest.mark.parametrize("job", JOBS)
def test_c3_a_file_runs_whole_in_one_process_in_its_order(job, tmp_path):
    shard = Shard(job, tmp_path)
    assert (shard.code, len(shard.processes)) == (0, 2), shard.log
    for file in shard.files:
        mine = [(test, process) for test, process in shard.ran if test.startswith(f"{file}::")]
        assert [test for test, _ in mine] == [f"{file}::{name}" for name in TESTS], shard.ran
        assert len({process for _, process in mine}) == 1, f"{file} ran in more than one process: {mine}"


@pytest.mark.parametrize("failing", [1, 2])
@pytest.mark.parametrize("job", JOBS)
def test_c4_a_failing_test_in_any_process_is_red_and_named(job, failing, tmp_path):
    # The first two files of a shard go to different processes: one test
    # that fails, then one in each of the two processes.
    broken = [f"{file}::test_first" for file in FILES[JOBS[job] - 1::4][:failing]]
    shard = Shard(job, tmp_path, broken=broken)
    assert shard.code != 0, shard.log
    assert sorted(re.findall(r"^FAILED (\S+)", shard.log, re.M)) == broken, shard.log
    assert len({process for test, process in shard.ran if test in broken}) == failing, shard.ran
    # The others still ran.
    assert len(shard.ran) == len(shard.files) * len(TESTS), shard.ran
