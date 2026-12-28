"""#1815: the `integration` way and the browser way's `theme` command must enter the
folder wp-env mounts the plugin under, which `.wp-env.json` can name differently from
the working folder (`"mappings": {"wp-content/plugins/<name>": "."}`)."""
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _way(name):
    ways = _load("repro-ways")
    return ways.read(str(ROOT / "kinds" / "wordpress-plugin" / "pack.yml"))["repro"]["ways"][name], ways


def _args_wp_env_gets(tmp_path, command):
    """Run COMMAND in a folder named example-plugin whose .wp-env.json maps
    example-plugin-wordpress to `.` (and another plugin's folder to a path that is
    not `.`), with `npx` and `curl` stubbed; what npx was called with."""
    work = tmp_path / "example-plugin"
    work.mkdir()
    (work / ".wp-env.json").write_text(json.dumps({
        "core": None,
        "mappings": {
            "wp-content/plugins/example-plugin-wordpress": ".",
            "wp-content/plugins/other-plugin": "../other-plugin",
        },
    }))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "npx.log"
    (bin_dir / "npx").write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {log}\n')
    (bin_dir / "curl").write_text("#!/bin/sh\nexit 0\n")
    for stub in bin_dir.iterdir():
        stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    subprocess.run(["bash", "-c", command], cwd=work, env=env, capture_output=True, text=True)
    return log.read_text() if log.exists() else ""


def _enters_the_mapped_folder(args):
    assert "wp-content/plugins/example-plugin-wordpress" in args
    assert not re.search(r"plugins/example-plugin(?!-wordpress)", args)
    assert "other-plugin" not in args


def test_integration_way_enters_the_folder_wp_env_maps_the_plugin_to(tmp_path):
    way, ways = _way("integration")
    command = ways.fill(way["run"], 1815, str(ROOT), "wordpress-plugin",
                        "tests/Integration/Repro/Issue1815Test.php")
    _enters_the_mapped_folder(_args_wp_env_gets(tmp_path, command))


def test_theme_command_gives_wp_cli_a_path_under_the_folder_wp_env_maps_the_plugin_to(tmp_path):
    way, ways = _way("browser")
    command = ways.fill(way["theme"], 1815, str(ROOT), "wordpress-plugin").replace("{theme}", "astra")
    _enters_the_mapped_folder(_args_wp_env_gets(tmp_path, command))
