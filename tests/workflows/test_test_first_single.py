"""#1132: a plugin whose .wp-env.json says `"multisite": true` (Multisite
User Sync) keeps its single-site specs in tests/e2e/single/, which the
browser way ran on its network, failing at the base and at the head alike.
The browser-single way runs them on a single site: wp-env's `multisite`
set to false in .wp-env.override.json (single-site-setup.sh)."""
import importlib.util
import json
import subprocess
from pathlib import Path

_spec = importlib.util.spec_from_file_location("test_first_network_helpers", Path(__file__).with_name("test_test_first_network.py"))
_net = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_net)
KIND, PACK, WAYS, plan_of, fresh = _net.KIND, _net.PACK, _net.WAYS, _net.plan_of, _net.fresh


def test_c1_a_single_site_spec_plans_the_single_way(fresh):
    plan, _, _ = plan_of(fresh, "tests/e2e/single/x.spec.ts")
    assert plan["result"] == "run", plan["message"]
    [test] = plan["tests"]
    assert (test["test"], test["way"]) == ("tests/e2e/single/x.spec.ts", "browser-single"), test
    setup = test["spec"]["setup"]
    kind = str(KIND)
    assert f"bash {kind}/single-site-setup.sh" in setup, setup
    assert setup.index(f"bash {kind}/single-site-setup.sh") < setup.index(f"core=$(bash {kind}/wp-core.sh) && WP_ENV_CORE=$core npx wp-env start"), setup
    # Not the repository's setup project, which prepares a network.
    assert "playwright.dx-repro-single.config.ts" in test["spec"]["run"], test["spec"]["run"]
    config = (KIND / "playwright.dx-repro-single.config.ts").read_text(encoding="utf-8")
    assert "dependencies" not in config and "storageState" not in config and "'setup'" not in config


def test_c1_a_reproduction_still_takes_the_browser_way():
    ways = list(PACK["repro"]["ways"])
    assert "browser-single" in ways, ways
    assert ways.index("browser") < ways.index("browser-single")
    assert WAYS.pick(WAYS.merged(PACK, {}), "browser")[0] == "browser"
    assert WAYS.problems(WAYS.merged(PACK, {})) == []


def test_c2_the_setup_keeps_the_repositorys_override(tmp_path):
    script = KIND / "single-site-setup.sh"
    assert script.is_file(), "no setup turns a network's wp-env into a single site"
    (tmp_path / ".wp-env.override.json").write_text('{"port": 8890, "multisite": true}')
    subprocess.run(["bash", str(script)], cwd=tmp_path, check=True)
    assert json.loads((tmp_path / ".wp-env.override.json").read_text()) == {"port": 8890, "multisite": False}


# #1144: the browser opens the tests site its specs change with tests-cli.
PW_HOOK = """
import { register } from 'node:module';
register('data:text/javascript,' + encodeURIComponent(`
import { readFile } from 'node:fs/promises';
export async function resolve(specifier, context, next) {
  if (specifier === './playwright.config') specifier += '.ts';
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
export const devices = { 'Desktop Chrome': { browserName: 'chromium' } };
"""
PW_PRINT = """
const { default: config } = await import('./playwright.dx-repro-single.config.ts');
console.log(JSON.stringify([config.use.baseURL, config.projects[0].use.baseURL]));
"""


def base_urls(tmp_path, env=None, files=None):
    import json
    import os
    stub = tmp_path / "node_modules" / "@playwright" / "test"
    stub.mkdir(parents=True)
    (stub / "package.json").write_text('{"name": "@playwright/test", "type": "module", "main": "index.js"}')
    (stub / "index.js").write_text(PW_STUB)
    (tmp_path / "package.json").write_text('{"type": "module"}')
    (tmp_path / "playwright.dx-repro-single.config.ts").write_text((KIND / "playwright.dx-repro-single.config.ts").read_text())
    (tmp_path / "playwright.config.ts").write_text("export default { use: { baseURL: 'http://localhost:8898' } };\n")
    (tmp_path / "hook.mjs").write_text(PW_HOOK)
    (tmp_path / "print.mjs").write_text(PW_PRINT)
    for name, body in (files or {}).items():
        (tmp_path / name).write_text(body)
    clean = {k: v for k, v in os.environ.items() if k != "WP_ENV_TESTS_PORT"}
    done = subprocess.run(["node", "--no-warnings", "--import", "./hook.mjs", "print.mjs"], cwd=tmp_path,
                          env={**clean, **(env or {})}, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_c1_the_browser_opens_the_tests_site_of_wp_env_json(tmp_path):
    assert base_urls(tmp_path, files={".wp-env.json": '{"port": 8898, "testsPort": 8899}'}) == ["http://localhost:8899"] * 2


def test_c1_the_override_comes_before_wp_env_json(tmp_path):
    files = {".wp-env.json": '{"testsPort": 8899}', ".wp-env.override.json": '{"testsPort": 8901, "multisite": false}'}
    assert base_urls(tmp_path, files=files) == ["http://localhost:8901"] * 2


def test_c2_the_environment_wins_and_wp_env_default_is_last(tmp_path):
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    assert base_urls(tmp_path / "a", env={"WP_ENV_TESTS_PORT": "8893"}, files={".wp-env.json": '{"testsPort": 8899}'}) == ["http://localhost:8893"] * 2
    assert base_urls(tmp_path / "b") == ["http://localhost:8889"] * 2
