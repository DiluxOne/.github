"""#1966: "Test first" runs an integration file again on a network when the
single site skipped some of its cases, and gives it one outcome from both
runs: the plan adds that run only for a repository whose integration targets
at the BASE have a network, and the run starts it only when a case was
skipped. Both runs keep to the way's minutes together (#1965).

Real commits in a `wordpress-plugin` repository in `tmp_path`, test-first.py's
`plan` and `run_reaching`, with `npx` and `npm` stubbed on PATH as a wp-env
that starts as a single site and is a network once `wp core
multisite-convert` ran; the stub's PHPUnit reports what each case is there."""
import importlib.util
import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
TEST = "tests/Integration/Repro/Issue7Test.php"
OTHER = "tests/Integration/Repro/Issue8Test.php"
BOTH = '["single","network"]'


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_1966", ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TF = load("test-first")

# PHPUnit's report comes from CASES: a line per site and code (`single buggy`,
# `network fixed`), the state of the case only a network can run.
STUB = r"""#!/usr/bin/env python3
import os, re, sys, time
from pathlib import Path
said, state = " ".join(sys.argv[1:]), Path("@TMP@/network")
with open("@TMP@/calls", "a") as fh:
    fh.write(said + "\n")
if said.startswith("wp-env start"):
    state.unlink(missing_ok=True)
elif "core is-installed --network" in said:
    sys.exit(0 if state.exists() else 1)
elif "core multisite-convert" in said:
    if Path("@TMP@/no-network").exists():
        print("Error: the network could not be made"); sys.exit(1)
    if Path("@TMP@/slow").exists():
        time.sleep(30)
    state.touch()
elif "phpunit" in said:
    site = "network" if state.exists() else "single"
    code = "fixed" if "fixed" in Path("plugin.php").read_text() else "buggy"
    test = re.search(r"tests/\S+Test\.php", said).group(0)
    case = dict(l.rsplit(" ", 1) for l in Path("@TMP@/cases").read_text().splitlines())[f"{site} {code}"]
    if case == "none":
        sys.exit(1)
    tag = {"ran": "", "skipped": "<skipped/>", "errored": '<error type="Error">boom</error>',
           "failed": '<failure type="ExpectationFailedException">Failed asserting that 1 is 2.</failure>'}[case]
    os.makedirs("build", exist_ok=True)
    Path("build/dx-repro-junit.xml").write_text(
        f'<testsuites><testsuite><testcase name="test_any" class="T" file="/x/{test}"/>'
        f'<testcase name="test_network" class="T" file="/x/{test}">{tag}</testcase></testsuite></testsuites>')
"""


class World:
    def __init__(self, tmp):
        self.tmp, self.path = tmp, tmp / "repo"
        self.path.mkdir()
        self.git("init", "-q", ".")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.path, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files, message):
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
                 "commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def plan(self, targets=BOTH, head_files=None, tests=(TEST,)):
        base = {".github/review-policy.yml": "kind: wordpress-plugin\n", "plugin.php": "<?php // buggy\n"}
        if targets is not None:
            base[".github/workflows/tests.yml"] = caller(targets)
        self.base = self.commit(base, "chore: base")
        self.head = self.commit({"plugin.php": "<?php // fixed\n", **{t: "<?php\n" for t in tests}, **(head_files or {})}, "fix: sync")
        plan = TF.plan(str(self.path), str(ROOT), "fix: sync", self.base, self.head, "none-such", 7)
        assert plan["result"] == "run", plan["message"]
        return plan["tests"]

    def run(self, tests, cases, kind="fix", **kwargs):
        """(ok, message, results, unreached), CASES being the network-only
        case's state at (base on single, base on network, head on single,
        head on network)."""
        keys = ("single buggy", "network buggy", "single fixed", "network fixed")
        (self.tmp / "cases").write_text("".join(f"{k} {c}\n" for k, c in zip(keys, cases)), encoding="utf-8")
        return TF.run_reaching(str(self.path), str(ROOT), tests, kind, self.base, self.head, **kwargs)

    def calls(self, word):
        return [c for c in (self.tmp / "calls").read_text(encoding="utf-8").splitlines() if word in c]


def caller(targets):
    return ("jobs:\n  tests:\n    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7\n"
            f"    with:\n      integration-targets: '{targets}'\n")


@pytest.fixture
def world(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("npx", "npm"):
        (bin_dir / name).write_text(STUB.replace("@TMP@", str(tmp_path)), encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("DX_REPRO_UNCONFINED", "1")
    monkeypatch.setenv("DX_IMAGES_PULL", "false")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    for name in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "RUNNER_ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    return World(tmp_path)


def outcome(done):
    [result] = done[2]
    return result["base"], result["head"]


# The plan.

def test_the_plan_has_the_ways_run_made_a_network(world):
    [test] = world.plan()
    second = test["skipped"]
    assert second["target"] == "network"
    assert second["spec"] == {**test["spec"], "setup": [*test["spec"]["setup"], f'bash {KIND}/network-setup.sh "${{PWD##*/}}"']}


@pytest.mark.parametrize("targets", ['["single"]', '["moon"]'])
def test_no_second_run_without_a_network_target_or_for_inputs_ci_refuses(world, targets):
    [test] = world.plan(targets)
    assert "skipped" not in test


def test_a_repository_with_no_caller_has_the_workflows_default_the_network(world):
    [test] = world.plan(None)
    assert test["skipped"]["target"] == "network"


@pytest.mark.parametrize("at_base, at_head, has", [('["single"]', BOTH, False), (BOTH, '["single"]', True)])
def test_the_targets_are_the_bases_never_the_pull_requests(world, at_base, at_head, has):
    [test] = world.plan(at_base, {".github/workflows/tests.yml": caller(at_head)})
    assert ("skipped" in test) is has


# The run.

def test_a_bug_only_a_network_shows_is_reproduced_at_the_base_and_passed_at_the_head(world):
    done = world.run(world.plan(), ("skipped", "failed", "skipped", "ran"))
    assert outcome(done) == ("reproduced", "passed")
    assert done[0], done[1]
    assert f"`{TEST}` fails at the base and passes at the head" in done[1]
    assert len(world.calls("phpunit")) == 4
    assert len(world.calls("multisite-convert")) == 2


def test_a_file_that_skips_nothing_runs_once_a_side(world):
    done = world.run(world.plan(), ("failed", "failed", "ran", "ran"))
    assert outcome(done) == ("reproduced", "passed")
    assert len(world.calls("phpunit")) == 2
    assert not world.calls("multisite-convert") and not world.calls("--network")


def test_a_case_skipped_on_both_sites_is_broken(world):
    done = world.run(world.plan(), ("skipped",) * 4)
    assert outcome(done) == ("broken", "broken")
    assert not done[0]
    assert len(world.calls("phpunit")) == 4


def test_a_skipped_case_with_no_network_target_is_broken_and_runs_once_a_side(world):
    done = world.run(world.plan('["single"]'), ("skipped", "failed", "skipped", "ran"))
    assert outcome(done) == ("broken", "broken")
    assert not done[0]
    assert len(world.calls("phpunit")) == 2 and not world.calls("--network")


@pytest.mark.parametrize("case, want", [("failed", "reproduced"), ("errored", "broken"), ("none", "limit")])
def test_what_the_network_run_says_wins_over_the_single_sites_pass(world, case, want):
    done = world.run(world.plan(), ("skipped", "failed", "skipped", case))
    assert outcome(done) == ("reproduced", want)
    assert not done[0]
    assert ("could not run at the head" if want == "limit" else f"does not pass at the head ({want})") in done[1]


def test_a_network_that_cannot_be_made_could_not_run_with_its_own_reason(world):
    (world.tmp / "no-network").touch()
    done = world.run(world.plan(), ("skipped", "failed", "skipped", "ran"))
    assert outcome(done) == ("limit", "limit")
    why = done[2][0]["why"]["head"]
    assert "network-setup.sh" in why["reason"], why
    assert any("the network could not be made" in line for line in why["lines"]), why
    assert not done[0] and "could not run at the head" in done[1]


def test_the_autopilots_head_only_run_has_the_second_run_too(world):
    done = world.run(world.plan(), ("skipped", "failed", "skipped", "ran"), kind=TF.HEAD_ONLY)
    assert outcome(done) == ("skipped", "passed")
    assert done[0], done[1]


# The time: a side's two runs keep to the way's minutes together.

@pytest.fixture
def clock(monkeypatch):
    """test-first.py's clock: the real one, `ahead` seconds forward."""
    clock = SimpleNamespace(ahead=0)
    clock.time = lambda: time.time() + clock.ahead
    monkeypatch.setattr(TF, "time", clock)
    return clock


def test_the_second_run_ends_when_the_ways_minutes_from_the_firsts_start_do(world, clock, monkeypatch):
    # Each run takes 5 minutes; an end somebody else set never reaches the first.
    monkeypatch.setenv("RUN_BY", "1")
    way, runs = TF.run_way, []

    def five_minutes(cmd, root, env):
        runs.append((clock.time(), env.get("RUN_BY")))
        found = way(cmd, root, env)
        clock.ahead += 5 * 60
        return found
    monkeypatch.setattr(TF, "run_way", five_minutes)
    done = world.run(world.plan(), ("skipped", "failed", "skipped", "ran"))
    assert [by is not None for _, by in runs] == [False, True, False, True]
    for (started, _), (_, by) in (runs[:2], runs[2:]):
        assert started + 20 * 60 - 5 < int(by) <= started + 20 * 60
    assert outcome(done) == ("reproduced", "passed")
    assert done[0], done[1]


def test_a_second_run_with_none_of_the_ways_minutes_left_could_not_run(world, clock):
    # The runs read the real clock: the side began 20 minutes before it, so
    # the network's set-up, 30 seconds here, is cut.
    clock.ahead = -20 * 60
    (world.tmp / "slow").touch()
    done = world.run(world.plan(), ("skipped", "failed", "skipped", "ran"))
    assert outcome(done) == ("limit", "limit")
    assert "longer than the way's 20 minutes" in done[2][0]["why"]["head"]["reason"], done[2]
    assert not done[0] and "could not run at the head" in done[1]


def test_a_second_test_whose_two_sides_fit_the_jobs_time_runs_whole(world, clock, monkeypatch):
    # Each run takes 10 minutes, a side 20: the first test 40, the second 40.
    way = TF.run_way
    monkeypatch.setattr(TF, "run_way", lambda *a: (way(*a), setattr(clock, "ahead", clock.ahead + 10 * 60))[0])
    saved = world.tmp / "results.json"
    ok, message, results, unreached = world.run(world.plan(tests=(TEST, OTHER)), ("skipped", "failed", "skipped", "ran"),
                                                saved=str(saved), deadline=time.time() + 82 * 60)
    assert unreached == [] and json.loads(saved.read_text(encoding="utf-8"))["unreached"] == []
    assert [(r["test"], r["base"], r["head"]) for r in results] == [(t, "reproduced", "passed") for t in (TEST, OTHER)]
    assert ok, message
    assert len(world.calls("multisite-convert")) == 4
