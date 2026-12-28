"""#1517 C2: the "Test first" check runs a WordPress plugin's integration
test (tests/Integration/) through the pack's `integration` way: wp-env
started as the browser way starts it, then the "Integration (single site)"
job's PHPUnit command on wp-env's tests site, limited to the one test and
writing JUnit. A test that fails an assertion at the base and passes at the
head is reproduced.

Each case builds a `wordpress-plugin` repository in `tmp_path` with real
commits at a base and a head and drives test-first.py's `plan` and `run`
through its CLI, as test-first.yml calls it, with `npx` and `npm` stubbed
on PATH."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
TEST = "tests/Integration/Repro/Issue7Test.php"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_1517", ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TF = load("test-first")
WAYS = load("repro-ways")
PACK = WAYS.read(str(KIND / "pack.yml"))
# The folder wp-env mounts the plugin under, from .wp-env.json (#1815).
RUN = (f'npx wp-env run tests-cli sh -c "cd wp-content/plugins/$(python3 {KIND}/plugin-folder.py) && php vendor/bin/phpunit '
       '-c phpunit-integration.xml --log-junit build/dx-repro-junit.xml {test}"')


class Repo:
    def __init__(self, path):
        self.path = path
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


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DX_REPRO_UNCONFINED", "1")
    monkeypatch.setenv("REPO", "Acme/none-such")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    (tmp_path / "repo").mkdir()
    return Repo(tmp_path / "repo")


def test_an_integration_test_plans_the_integration_way(fresh):
    base = fresh.commit({".github/review-policy.yml": "kind: wordpress-plugin\n", "plugin.php": "<?php\n"}, "chore: base")
    head = fresh.commit({TEST: "<?php\n"}, "fix: a")
    plan = TF.plan(str(fresh.path), str(ROOT), "fix: a", base, head, "none-such", 7)
    assert plan["result"] == "run", plan["message"]
    [test] = plan["tests"]
    assert (test["test"], test["way"], test["sandbox"]) == (TEST, "integration", "")
    spec = test["spec"]
    kind = str(KIND)
    assert spec["setup"] == ["npm ci --no-audit --no-fund", f"bash {kind}/offline-setup.sh apply",
                             f"core=$(bash {kind}/wp-core.sh) && WP_ENV_CORE=$core npx wp-env start", f"bash {kind}/offline-setup.sh block"]
    assert spec["run"] == RUN.replace("{test}", TEST)
    browser = PACK["repro"]["ways"]["browser"]
    assert (spec["junit"], spec["teardown"], spec["minutes"], spec["relay"]) == (
        browser["junit"], browser["teardown"], 20, {"bin": "node_modules/.bin/wp-env", "script": f"{kind}/wp-env-relay.py"})


def test_the_integration_way_comes_after_unit_so_a_reproduction_keeps_writing_unit_tests():
    ways = list(PACK["repro"]["ways"])
    assert "integration" in ways, ways
    assert ways.index("unit") < ways.index("integration"), ways
    way = PACK["repro"]["ways"]["integration"]
    assert way["layer"] == ["logic", "cli", "api"]
    assert way["test"] == "tests/Integration/Repro/Issue{n}Test.php"
    assert way["needs"] == [".wp-env.json", "package.json", "phpunit-integration.xml"]
    merged = WAYS.merged(PACK, {})
    assert WAYS.problems(merged) == []
    for layer in ("logic", "cli", "api"):
        assert WAYS.pick(merged, layer)[0] == "unit", layer
    # The command is the integration job's (plugin-tests-wp.yml), on the tests site.
    job = (ROOT / ".github" / "workflows" / "plugin-tests-wp.yml").read_text(encoding="utf-8")
    assert 'npx wp-env run tests-cli sh -c "cd wp-content/plugins/$REPO && php vendor/bin/phpunit -c phpunit-integration.xml"' in job


# PHPUnit's JUnit report for the test: a failed assertion, then a pass.
FAILS = ('<testsuites><testsuite name="Issue7Test"><testcase name="test_sync" class="Issue7Test" '
         'file="/var/www/html/wp-content/plugins/repo/tests/Integration/Repro/Issue7Test.php">'
         '<failure type="PHPUnit\\Framework\\ExpectationFailedException">Failed asserting that 1 is identical to 2.</failure>'
         '</testcase></testsuite></testsuites>')
PASSES = ('<testsuites><testsuite name="Issue7Test"><testcase name="test_sync" class="Issue7Test" '
          'file="/var/www/html/wp-content/plugins/repo/tests/Integration/Repro/Issue7Test.php"/></testsuite></testsuites>')

# npx and npm on PATH, as the way's setup and run call them: PHPUnit, run
# through `wp-env run tests-cli`, passes only on the head's code and only
# when it is handed the integration configuration and the one test.
STUB = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> @CALLS@
case "$*" in
  "wp-env run tests-cli sh -c "*phpunit*)
    mkdir -p build
    case "$6" in
      *"-c phpunit-integration.xml --log-junit build/dx-repro-junit.xml tests/Integration/Repro/Issue7Test.php") ;;
      *) exit 2 ;;
    esac
    if grep -q fixed plugin.php; then printf '%s' '@PASSES@' > build/dx-repro-junit.xml; exit 0; fi
    printf '%s' '@FAILS@' > build/dx-repro-junit.xml; exit 1 ;;
  *) : ;;
esac
"""


def test_an_integration_test_failing_at_the_base_and_passing_at_the_head_is_reproduced(fresh, tmp_path):
    calls = tmp_path / "calls"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    text = STUB.replace("@CALLS@", str(calls)).replace("@PASSES@", PASSES).replace("@FAILS@", FAILS)
    for name in ("npx", "npm"):
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    title = "fix: sync"
    base = fresh.commit({".github/review-policy.yml": "kind: wordpress-plugin\n", "plugin.php": "<?php // buggy\n"}, "chore: base")
    head = fresh.commit({"plugin.php": "<?php // fixed\n", TEST: "<?php\n"}, title)
    summary = tmp_path / "summary.md"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "DIR": str(fresh.path), "CENTRAL": str(ROOT), "TITLE": title,
           "BASE": base, "HEAD": head, "NUMBER": "7", "REPO": "Acme/none-such", "GITHUB_STEP_SUMMARY": str(summary),
           "RUNNER_TEMP": str(tmp_path), "DX_REPRO_UNCONFINED": "1"}
    env.pop("GITHUB_OUTPUT", None)
    script = str(ROOT / "scripts" / "test-first.py")
    planned = subprocess.run(["python3", script, "plan"], env=env, cwd=fresh.path, capture_output=True, text=True)
    assert planned.returncode == 0, planned.stdout + planned.stderr
    tests = next(line[len("tests="):] for line in planned.stdout.splitlines() if line.startswith("tests="))
    assert '"way":"integration"' in tests, tests
    ran = subprocess.run(["python3", script, "run"], env={**env, "TESTS": tests, "TYPE": "fix"}, cwd=fresh.path,
                         capture_output=True, text=True, timeout=300)
    said = summary.read_text(encoding="utf-8")
    assert ran.returncode == 0, ran.stdout + ran.stderr + said
    assert f"| `{TEST}` | reproduced | passed |" in said, said
    runs = [c for c in calls.read_text(encoding="utf-8").splitlines() if "phpunit" in c]
    assert len(runs) == 2, runs
