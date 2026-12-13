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
    assert setup.index(f"bash {kind}/single-site-setup.sh") < setup.index("npx wp-env start"), setup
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
