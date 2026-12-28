"""#1823: the `browser-network` way's set-up activates the plugin under the
working folder's name, not the folder wp-env mounts it under. A repository
whose .wp-env.json maps `wp-content/plugins/example-plugin-wordpress` to `.`
and whose checkout folder is `example-plugin` must get
`example-plugin-wordpress` activated on the network."""
import json
import os
import stat
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"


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


def activations(tmp_path, wp_env):
    """The `plugin activate` calls the way's own network set-up step makes,
    run in a checkout folder named example-plugin with `npx` stubbed on PATH."""
    pack = yaml.safe_load((KIND / "pack.yml").read_text(encoding="utf-8"))
    way = find_way(pack, "browser-network")
    steps = [s.replace("{kind}", str(KIND)) for s in way["setup"] if "network-setup" in s]
    assert len(steps) == 1, steps

    checkout = tmp_path / "example-plugin"
    checkout.mkdir()
    (checkout / ".wp-env.json").write_text(json.dumps(wp_env), encoding="utf-8")
    (checkout / "example-plugin.php").write_text("<?php\n/* Plugin Name: Example */\n", encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "npx.log"
    stub = bin_dir / "npx"
    stub.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "$NPX_LOG"\nexit 0\n', encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", NPX_LOG=str(log))
    subprocess.run(["bash", "-c", steps[0]], cwd=checkout, env=env, capture_output=True, text=True)
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return [line for line in lines if "plugin activate" in line]


def test_the_network_setup_activates_the_folder_wp_env_mounts_the_plugin_under(tmp_path):
    wp_env = {"mappings": {"wp-content/plugins/example-plugin-wordpress": "."}}
    assert activations(tmp_path, wp_env) == [
        "wp-env run tests-cli wp plugin activate example-plugin-wordpress --network"]
