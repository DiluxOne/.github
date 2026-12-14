"""The "Test first" check runs a WordPress plugin's network specs on a
network (#1032, kinds/wordpress-plugin/pack.yml, scripts/test-first.py): a
spec under tests/e2e/network/ runs through the pack's `browser-network`
way, on the tests site turned into a subdirectory network with the plugin
network-activated (kinds/wordpress-plugin/network-setup.sh) and the
repository's playwright.network.config.ts; every other spec keeps the
single-site `browser` way, as before.

Each case builds a `wordpress-plugin` repository in `tmp_path` with real
commits at a base and a head and drives `plan` (and `run`, with `npx`
stubbed on PATH) as the workflow does."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TF = load("test-first")
WAYS = load("repro-ways")
PACK = WAYS.read(str(KIND / "pack.yml"))


class Repo:
    def __init__(self, path):
        import subprocess
        self.path = path
        self.run = subprocess.run
        self.git("init", "-q", ".")

    def git(self, *args):
        return self.run(["git", *args], cwd=self.path, check=True, capture_output=True, text=True).stdout.strip()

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


def plan_of(repo, spec, title="fix: a"):
    base = repo.commit({".github/review-policy.yml": "kind: wordpress-plugin\n", "plugin.php": "<?php\n"}, "chore: base")
    head = repo.commit({spec: "x\n"}, title)
    return TF.plan(str(repo.path), str(ROOT), title, base, head, "none-such", 7), base, head


def test_c1_a_network_spec_plans_the_network_way(fresh):
    plan, _, _ = plan_of(fresh, "tests/e2e/network/x.spec.ts")
    assert plan["result"] == "run", plan["message"]
    [test] = plan["tests"]
    assert (test["test"], test["way"], test["sandbox"]) == ("tests/e2e/network/x.spec.ts", "browser-network", "")
    spec = test["spec"]
    kind = str(KIND)
    # The single site's setup, offline, closed after its start (#1147, #1211), then the network on it.
    assert spec["setup"][:6] == ["npm ci --no-audit --no-fund", "npx playwright install --with-deps chromium",
                                 f"cp {kind}/playwright.dx-repro-network.config.ts playwright.dx-repro-network.config.ts",
                                 f"bash {kind}/offline-setup.sh apply", f"core=$(bash {kind}/wp-core.sh) && WP_ENV_CORE=$core npx wp-env start", f"bash {kind}/offline-setup.sh block"]
    assert spec["setup"][6] == f'bash {kind}/network-setup.sh "${{PWD##*/}}"'
    assert spec["run"] == "npx playwright test -c playwright.dx-repro-network.config.ts --project=chromium tests/e2e/network/x.spec.ts"
    browser = PACK["repro"]["ways"]["browser"]
    assert (spec["junit"], spec["teardown"], spec["minutes"]) == (browser["junit"], browser["teardown"], browser["minutes"])


def test_c1_the_network_way_is_declared_after_the_browser_way_so_a_reproduction_keeps_the_single_site():
    ways = list(PACK["repro"]["ways"])
    assert "browser-network" in ways, ways
    assert ways.index("browser") < ways.index("browser-network")
    assert WAYS.pick(WAYS.merged(PACK, {}), "browser")[0] == "browser"
    assert WAYS.problems(WAYS.merged(PACK, {})) == []
    assert PACK["repro"]["ways"]["browser-network"]["needs"] == [".wp-env.json", "package.json", "playwright.network.config.ts"]


def test_c1_the_network_configuration_builds_on_the_repositorys_network_one():
    path = KIND / "playwright.dx-repro-network.config.ts"
    assert path.is_file(), f"{path} is missing"
    config = path.read_text(encoding="utf-8")
    assert "import base from './playwright.network.config';" in config
    for said in ("retries: 0", "outputFile: 'build/dx-repro-junit.xml'", "name: 'chromium'", "testMatch: /\\.spec\\.ts$/"):
        assert said in config, said


# What Playwright's JUnit report holds for the spec: a failed assertion, a
# pass, and a fixture's REST call that failed before any assertion.
FAILS = ('<testsuites><testsuite><testcase name="menu" classname="x.spec.ts">'
         '<failure message="expect(received).toBe(expected)">Expected: 2 Received: 1</failure></testcase></testsuite></testsuites>')
PASSES = '<testsuites><testsuite><testcase name="menu" classname="x.spec.ts"/></testsuite></testsuites>'
NO_NETWORK = ('<testsuites><testsuite><testcase name="menu" classname="x.spec.ts">'
              '<error message="apiRequestContext.get: 404 /alpha/wp-json/"/></testcase></testsuite></testsuites>')

# npx and npm on PATH, as the way's setup and run call them. wp-env's state
# lives in STATE, as a site's database: `wp-env start` gives a fresh single
# site (each run's tree is a wp-env of its own); `multisite-convert` makes it
# a network unless TAKES is off; `plugin activate ... --network` records the
# network activation. Playwright passes only with the network configuration,
# on a network with the plugin network-activated, on the head's code.
STUB = r"""#!/usr/bin/env bash
state=@STATE@
printf '%s\n' "$*" >> "$state/calls"
case "$*" in
  "wp-env start") rm -f "$state/network" "$state/active" ;;
  *"core is-installed --network"*) [ -f "$state/network" ] ;;
  *"core multisite-convert"*) [ "@TAKES@" = no ] || : > "$state/network" ;;
  *"plugin activate"*"--network"*) : > "$state/active" ;;
  "playwright test "*)
    mkdir -p build
    if [ "$3 $4" = "-c playwright.dx-repro-network.config.ts" ] && [ -f playwright.dx-repro-network.config.ts ] \
       && [ -f "$state/network" ] && [ -f "$state/active" ] && [ -f "${@: -1}" ]; then
      if grep -q fixed plugin.php; then printf '%s' '@PASSES@' > build/dx-repro-junit.xml; exit 0; fi
      printf '%s' '@FAILS@' > build/dx-repro-junit.xml; exit 1
    fi
    printf '%s' '@NO_NETWORK@' > build/dx-repro-junit.xml; exit 1 ;;
  *) : ;;
esac
"""


def stub(tmp_path, takes=True):
    state = tmp_path / "state"
    state.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    text = (STUB.replace("@STATE@", str(state)).replace("@TAKES@", "yes" if takes else "no")
            .replace("@PASSES@", PASSES).replace("@FAILS@", FAILS).replace("@NO_NETWORK@", NO_NETWORK))
    for name in ("npx", "npm"):
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    return bin_dir, state


def run_cli(repo, tmp_path, bin_dir, title="fix: menu"):
    """plan then run, through the CLI as test-first.yml calls it, with the
    stubs first on PATH: (plan's output, run's process, summary)."""
    import os
    import subprocess
    base = repo.commit({".github/review-policy.yml": "kind: wordpress-plugin\n", "plugin.php": "<?php // buggy\n"}, "chore: base")
    head = repo.commit({"plugin.php": "<?php // fixed\n", "tests/e2e/network/x.spec.ts": "test('menu', () => {});\n"}, title)
    summary = tmp_path / "summary.md"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "DIR": str(repo.path), "CENTRAL": str(ROOT), "TITLE": title,
           "BASE": base, "HEAD": head, "NUMBER": "7", "REPO": "Acme/none-such", "GITHUB_STEP_SUMMARY": str(summary),
           "RUNNER_TEMP": str(tmp_path), "DX_REPRO_UNCONFINED": "1"}
    env.pop("GITHUB_OUTPUT", None)
    script = str(ROOT / "scripts" / "test-first.py")
    planned = subprocess.run(["python3", script, "plan"], env=env, cwd=repo.path, capture_output=True, text=True)
    assert planned.returncode == 0, planned.stdout + planned.stderr
    tests = next(line[len("tests="):] for line in planned.stdout.splitlines() if line.startswith("tests="))
    ran = subprocess.run(["python3", script, "run"], env={**env, "TESTS": tests, "TYPE": "fix"}, cwd=repo.path,
                         capture_output=True, text=True, timeout=300)
    return tests, ran, summary.read_text(encoding="utf-8")


def test_c2_a_network_spec_failing_an_assertion_at_the_base_and_passing_at_the_head_is_reproduced(fresh, tmp_path):
    bin_dir, state = stub(tmp_path)
    tests, ran, said = run_cli(fresh, tmp_path, bin_dir)
    assert '"way":"browser-network"' in tests
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "| `tests/e2e/network/x.spec.ts` | reproduced | passed |" in said
    assert "`tests/e2e/network/x.spec.ts` fails at the base and passes at the head" in said
    calls = (state / "calls").read_text(encoding="utf-8").splitlines()
    # Base, then head: each on a site of its own, made a network, the plugin
    # network-activated, before Playwright ran with the network configuration.
    assert [c for c in calls if c == "wp-env start"] == ["wp-env start"] * 2
    runs = [i for i, c in enumerate(calls) if c.startswith("playwright test ")]
    activations = [i for i, c in enumerate(calls) if c.startswith("wp-env run tests-cli wp plugin activate ") and c.endswith(" --network")]
    assert len(runs) == 2 and len(activations) == 2 and all(a < r for a, r in zip(activations, runs))
    assert all(calls[r] == "playwright test -c playwright.dx-repro-network.config.ts --project=chromium tests/e2e/network/x.spec.ts"
               for r in runs)


@pytest.mark.parametrize("path", ["tests/e2e/specs/login.spec.ts", "tests/e2e/repro/issue-69.spec.ts", "tests/e2e/specs/network.spec.ts"])
def test_c3_a_single_site_spec_runs_on_a_single_site_exactly_as_before(fresh, path):
    plan, _, _ = plan_of(fresh, path)
    assert plan["result"] == "run", plan["message"]
    [test] = plan["tests"]
    assert (test["test"], test["way"], test["sandbox"]) == (path, "browser", "")
    kind = str(KIND)
    # The way as it was before #1032, word for word: no network setup; the
    # wp-env relay since #1123, as the network way has it; offline since #1147, after the start since #1211; the fixed WordPress since #1148.
    assert test["spec"] == {
        "setup": ["npm ci --no-audit --no-fund", "npx playwright install --with-deps chromium",
                  f"cp {kind}/playwright.dx-repro.config.ts playwright.dx-repro.config.ts",
                  f"bash {kind}/offline-setup.sh apply", f"core=$(bash {kind}/wp-core.sh) && WP_ENV_CORE=$core npx wp-env start", f"bash {kind}/offline-setup.sh block"],
        "run": f"npx playwright test -c playwright.dx-repro.config.ts --project=chromium {path}",
        "relay": {"bin": "node_modules/.bin/wp-env", "script": f"{kind}/wp-env-relay.py"},
        "junit": "build/dx-repro-junit.xml", "teardown": "npx wp-env stop", "minutes": 20, "test": path}
    assert "network" not in " ".join(test["spec"]["setup"])


def test_c4_a_network_that_cannot_be_set_up_fails_the_check_as_could_not_run(fresh, tmp_path):
    # The conversion runs and leaves no network: `wp core is-installed
    # --network` still fails after it.
    bin_dir, state = stub(tmp_path, takes=False)
    _, ran, said = run_cli(fresh, tmp_path, bin_dir)
    assert ran.returncode == 1, ran.stdout + ran.stderr
    assert "| `tests/e2e/network/x.spec.ts` | limit | limit |" in said
    assert "`tests/e2e/network/x.spec.ts` could not run" in said
    assert "not a network after converting it" in ran.stdout + ran.stderr
    calls = (state / "calls").read_text(encoding="utf-8").splitlines()
    # Neither the plugin nor the spec ran on the single site.
    assert not any(c.startswith("playwright test ") for c in calls)
    assert not any(" plugin activate " in c for c in calls)


# The network configuration, evaluated (#1038): the real
# playwright.dx-repro-network.config.ts, beside a playwright.network.config.ts
# the test writes and a stub @playwright/test, loaded by node with a hook that
# resolves the extensionless import and loads .ts as an ES module. What it
# prints is the default export's `projects`, RegExps as their source.
PW_HOOK = """
import { register } from 'node:module';
register('data:text/javascript,' + encodeURIComponent(`
import { readFile } from 'node:fs/promises';
export async function resolve(specifier, context, next) {
  if (specifier === './playwright.network.config') specifier += '.ts';
  return next(specifier, context);
}
export async function load(url, context, next) {
  if (url.endsWith('.ts')) {
    return { format: 'module', source: await readFile(new URL(url), 'utf8'), shortCircuit: true };
  }
  return next(url, context);
}
`));
"""
PW_STUB = """
export const defineConfig = (config) => config;
export const devices = { 'Desktop Chrome': { browserName: 'chromium', viewport: { width: 1280, height: 720 } } };
"""
PW_PRINT = """
const { default: config } = await import('./playwright.dx-repro-network.config.ts');
console.log(JSON.stringify(config.projects, (key, value) => (value instanceof RegExp ? value.source : value)));
"""
PW_CHROME = {"browserName": "chromium", "viewport": {"width": 1280, "height": 720}}

# diluxone-users-wordpress#257's playwright.network.config.ts, in shape.
PW_USERS = """
import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: './tests/e2e/network',
  use: { baseURL: 'http://localhost:8889' },
  projects: [
    { name: 'network-setup', testDir: './tests/e2e/network', testMatch: /network\\.setup\\.ts/, teardown: 'network-teardown' },
    { name: 'network-teardown', testDir: './tests/e2e/network', testMatch: /network\\.teardown\\.ts/ },
    {
      name: 'network',
      testDir: './tests/e2e/network',
      testMatch: /.*\\.spec\\.ts/,
      dependencies: ['network-setup'],
      use: { storageState: 'build/network-admin.json', launchOptions: { args: ['--host-resolver-rules=MAP *.test 127.0.0.1'] } },
    },
  ],
});
"""


def projects(tmp_path, network_config):
    stub_dir = tmp_path / "node_modules" / "@playwright" / "test"
    stub_dir.mkdir(parents=True)
    (stub_dir / "package.json").write_text('{"name": "@playwright/test", "type": "module", "main": "index.js"}', encoding="utf-8")
    (stub_dir / "index.js").write_text(PW_STUB, encoding="utf-8")
    (tmp_path / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    (tmp_path / "playwright.dx-repro-network.config.ts").write_text(
        (KIND / "playwright.dx-repro-network.config.ts").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "playwright.network.config.ts").write_text(network_config, encoding="utf-8")
    (tmp_path / "hook.mjs").write_text(PW_HOOK, encoding="utf-8")
    (tmp_path / "print.mjs").write_text(PW_PRINT, encoding="utf-8")
    import json
    import subprocess
    done = subprocess.run(["node", "--no-warnings", "--import", "./hook.mjs", "print.mjs"], cwd=tmp_path,
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return {p["name"]: p for p in json.loads(done.stdout)}, [p["name"] for p in json.loads(done.stdout)]


def test_c1_the_network_way_keeps_the_repositorys_setup_and_teardown_by_their_names(tmp_path):
    found, names = projects(tmp_path, PW_USERS)
    assert names == ["network-setup", "network-teardown", "chromium"], names
    assert found["chromium"].get("dependencies") == ["network-setup"]
    assert found["network-setup"].get("teardown") == "network-teardown"
    for project in found.values():
        for name in [*project.get("dependencies", []), *([project["teardown"]] if project.get("teardown") else [])]:
            assert name in found, (project["name"], name)


def test_c2_the_spec_project_runs_as_chromium_with_the_repositorys_use_and_dependencies(tmp_path):
    found, _ = projects(tmp_path, PW_USERS)
    chromium = found["chromium"]
    assert chromium["use"] == {**PW_CHROME, "storageState": "build/network-admin.json",
                               "launchOptions": {"args": ["--host-resolver-rules=MAP *.test 127.0.0.1"]}}
    assert chromium["dependencies"] == ["network-setup"]
    assert chromium["testDir"] == "./tests/e2e/network"
    assert "tests/e2e/network/repro/x.spec.ts".startswith(chromium["testDir"].removeprefix("./") + "/")
    assert (chromium["testMatch"], chromium["testIgnore"]) == (r"\.spec\.ts$", [])
    assert "network" not in found


# A base whose projects are named as the way first expected them.
PW_NAMED = """
import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: './tests/e2e',
  projects: [
    { name: 'setup', testMatch: /global\\.setup\\.ts/, teardown: 'teardown' },
    { name: 'teardown', testDir: './tests/e2e/global', testMatch: /global\\.teardown\\.ts/ },
    { name: 'chromium', dependencies: ['setup'], use: { storageState: 'build/admin.json' } },
  ],
});
"""


def test_c3_a_base_named_setup_teardown_and_chromium_resolves_exactly_as_before(tmp_path):
    found, names = projects(tmp_path, PW_NAMED)
    # What the config gave before #1038, field by field.
    assert names == ["setup", "teardown", "chromium"]
    assert found["setup"] == {"name": "setup", "testMatch": r"global\.setup\.ts", "teardown": "teardown", "testDir": "./tests/e2e"}
    assert found["teardown"] == {"name": "teardown", "testDir": "./tests/e2e/global", "testMatch": r"global\.teardown\.ts"}
    assert found["chromium"] == {"name": "chromium", "dependencies": ["setup"], "testDir": "./tests/e2e",
                                 "testMatch": r"\.spec\.ts$", "testIgnore": [],
                                 "use": {**PW_CHROME, "storageState": "build/admin.json"}}


def test_c3_a_base_with_no_projects_still_runs_its_specs_in_chromium(tmp_path):
    found, names = projects(tmp_path, "export default { testDir: './tests/e2e' };\n")
    assert names == ["chromium"]
    assert found["chromium"] == {"name": "chromium", "testDir": "./tests/e2e", "testMatch": r"\.spec\.ts$",
                                 "testIgnore": [], "use": PW_CHROME}


SPEC_MATCH = r"testMatch: /.*\.spec\.ts/,"


@pytest.mark.parametrize("spec_match", [SPEC_MATCH, "testMatch: '**/*.spec.ts',",
                                        "testMatch: ['**/*.unit.ts', 'network/*.spec.ts'],", ""])
def test_c4_the_users_network_setup_runs_before_the_spec_that_calls_its_sites(tmp_path, spec_match):
    # The spec project's testMatch as a RegExp, a glob, a list or none.
    assert SPEC_MATCH in PW_USERS
    config = PW_USERS.replace(SPEC_MATCH, spec_match)
    found, names = projects(tmp_path, config)
    # The setup that creates /alpha/ and /beta/ and keeps the super admin's
    # session, where the repository put it, before the spec's fixtures run.
    assert "network-setup" in found, names
    assert found["network-setup"]["testMatch"] == r"network\.setup\.ts"
    assert found["network-setup"]["testDir"] == "./tests/e2e/network"
    assert found["chromium"]["dependencies"] == ["network-setup"]
    assert names.index("network-setup") < names.index("chromium")
    assert "network" not in found
