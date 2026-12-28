"""#1846: the `browser-network` way's setup (kinds/wordpress-plugin/network-setup.sh)
activates, with --network, the plugins its repository requires
(`requires-plugins-from`, in the order declared) before the plugin under test.

The script runs from a scratch checkout whose caller of plugin-tests-wp.yml
declares two required plugins, with `npx` stubbed on PATH to log each call.
"""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "kinds" / "wordpress-plugin" / "network-setup.sh"
REQUIRES = "base=DiluxOne/base-wp@main\nextra=DiluxOne/extra-wp@main\n"

CALLER = """name: tests
on: pull_request
jobs:
  tests:
    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7
    with:
      requires-plugins-from: |
        base=DiluxOne/base-wp@main
        extra=DiluxOne/extra-wp@main
"""

STUB = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$LOG"
case "$*" in
  *"core is-installed --network"*) exit 0 ;;
  *"plugin activate"*)
    if [ -n "${FAIL_ON:-}" ] && [[ " $* " == *" $FAIL_ON "* ]]; then
      echo "Error: The '$FAIL_ON' plugin could not be found." >&2
      exit 1
    fi ;;
esac
exit 0
"""


def run_setup(tmp_path, fail_on=""):
    checkout = tmp_path / "my-plugin"
    (checkout / ".github" / "workflows").mkdir(parents=True)
    (checkout / ".github" / "workflows" / "tests.yml").write_text(CALLER, encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    npx = bindir / "npx"
    npx.write_text(STUB, encoding="utf-8")
    npx.chmod(0o755)
    log = tmp_path / "npx.log"
    log.write_text("", encoding="utf-8")
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "LOG": str(log),
        "FAIL_ON": fail_on,
        "REQUIRES": REQUIRES,
        "OWNER": "DiluxOne",
    }
    done = subprocess.run(["bash", str(SCRIPT), "my-plugin"], env=env, cwd=checkout, capture_output=True, text=True)
    activations = [line for line in log.read_text(encoding="utf-8").splitlines() if "plugin activate" in line]
    return done, activations


def activated_slugs(activations):
    """The plugin names, in the order WP-CLI was asked to activate them."""
    slugs = []
    for line in activations:
        after = line.split("plugin activate", 1)[1].split()
        slugs += [word for word in after if not word.startswith("--")]
    return slugs


def test_the_network_setup_activates_the_required_plugins_in_order_before_the_plugin(tmp_path):
    done, activations = run_setup(tmp_path)
    assert done.returncode == 0, done.stderr
    assert activated_slugs(activations) == ["base", "extra", "my-plugin"]
    assert all("--network" in line for line in activations)


def test_the_network_setup_fails_naming_a_required_plugin_it_cannot_activate(tmp_path):
    done, activations = run_setup(tmp_path, fail_on="base")
    assert done.returncode != 0
    assert "base" in done.stdout + done.stderr
    assert "my-plugin" not in activated_slugs(activations)
