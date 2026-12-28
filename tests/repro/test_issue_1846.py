"""#1846: the `browser-network` way's set-up network-activates the plugins
the repository declares in `requires-plugins-from`, in the order declared,
before the plugin under test, as the "E2E (network)" job of
plugin-tests-wp.yml does; a required plugin that cannot be activated fails
the set-up, naming it, and the plugin under test is not activated."""
import os
import stat
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
CALLER = "DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7"


def find_way(node, name):
    if isinstance(node, dict):
        if isinstance(node.get(name), dict):
            return node[name]
        for value in node.values():
            found = find_way(value, name)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = find_way(value, name)
            if found:
                return found
    return None


def run_setup(tmp_path, requires=None, fail_slug=""):
    """The way's own network set-up step, run in a checkout folder named
    example-plugin whose tests.yml calls plugin-tests-wp.yml with REQUIRES
    as `requires-plugins-from`, with `npx` stubbed on PATH to log each call
    (and to fail the activation of FAIL_SLUG). Returns the exit code, the
    stderr and the `plugin activate` calls, in order."""
    pack = yaml.safe_load((KIND / "pack.yml").read_text(encoding="utf-8"))
    way = find_way(pack, "browser-network")
    steps = [s.replace("{kind}", str(KIND)) for s in way["setup"] if "network-setup" in s]
    assert len(steps) == 1, steps

    checkout = tmp_path / "example-plugin"
    (checkout / ".github" / "workflows").mkdir(parents=True)
    (checkout / "example-plugin.php").write_text("<?php\n/* Plugin Name: Example */\n", encoding="utf-8")
    job = {"uses": CALLER}
    if requires is not None:
        job["with"] = {"requires-plugins-from": requires}
    workflow = {"name": "Tests", "on": {"pull_request": None}, "jobs": {"tests": job}}
    (checkout / ".github" / "workflows" / "tests.yml").write_text(yaml.safe_dump(workflow), encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "npx.log"
    stub = bin_dir / "npx"
    stub.write_text(
        '#!/usr/bin/env bash\n'
        'printf "%s\\n" "$*" >> "$NPX_LOG"\n'
        'if [ -n "$FAIL_SLUG" ] && [ "$*" = "wp-env run tests-cli wp plugin activate $FAIL_SLUG --network" ]; then\n'
        '  echo "Error: Plugin activation failed." >&2; exit 1\n'
        'fi\n'
        'exit 0\n', encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", NPX_LOG=str(log), FAIL_SLUG=fail_slug)
    done = subprocess.run(["bash", "-c", steps[0]], cwd=checkout, env=env, capture_output=True, text=True)
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return done.returncode, done.stderr, [line for line in lines if "plugin activate" in line]


def activate(slug):
    return f"wp-env run tests-cli wp plugin activate {slug} --network"


def test_c1_one_required_plugin_is_network_activated_before_the_plugin(tmp_path):
    rc, err, calls = run_setup(tmp_path, "base-plugin=DiluxOne/base-plugin@main")
    assert rc == 0, err
    assert calls == [activate("base-plugin"), activate("example-plugin")]


def test_c2_two_required_plugins_are_network_activated_in_the_order_declared(tmp_path):
    rc, err, calls = run_setup(tmp_path, "zeta-plugin=DiluxOne/zeta@main,\nalpha-plugin=DiluxOne/alpha@v1")
    assert rc == 0, err
    assert calls == [activate("zeta-plugin"), activate("alpha-plugin"), activate("example-plugin")]


def test_c3_with_no_required_plugin_only_the_plugin_is_activated(tmp_path):
    rc, err, calls = run_setup(tmp_path, None)
    assert rc == 0, err
    assert calls == [activate("example-plugin")]


def test_c3_a_required_plugin_given_as_an_expression_counts_as_none(tmp_path):
    rc, err, calls = run_setup(tmp_path, "${{ inputs.requires }}")
    assert rc == 0, err
    assert calls == [activate("example-plugin")]


def test_c4_a_required_plugin_that_cannot_be_activated_fails_the_setup_naming_it(tmp_path):
    rc, err, calls = run_setup(tmp_path, "base-plugin=DiluxOne/base@main,other-plugin=DiluxOne/other@main",
                               fail_slug="base-plugin")
    assert rc != 0
    assert "::error::network-setup.sh: the required plugin 'base-plugin' could not be network-activated" in err
    assert calls == [activate("base-plugin")]
