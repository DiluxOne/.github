"""#1130, the maintainer's rule: every plugin is checked on the PHP it
declares, and the organisation's minimum (8.3, #1108) binds a plugin at its
next major, never the major it has published. Offload 2.x declares PHP 7.4:
its checks run from 7.4 (PHPStan's phpVersion 70400), and Offload 3.0
declaring 7.4 fails (DiluxOne/diluxone-offload-wordpress#167)."""
import importlib.util
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PACK = yaml.safe_load((ROOT / "kinds/wordpress-plugin/pack.yml").read_text(encoding="utf-8"))["settings"]
spec = importlib.util.spec_from_file_location("php_versions", ROOT / "scripts/php-versions.py")
pv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pv)


def plugin(path, version, php):
    path.write_text(f"<?php\n/**\n * Plugin Name: P\n * Version: {version}\n * Requires PHP: {php}\n */\n", encoding="utf-8")
    return str(path)


def plan(tmp_path, head, base=None):
    main = plugin(tmp_path / "p.php", *head)
    old = (plugin(tmp_path / "b.php", *base), str(tmp_path / "none.txt")) if base else None
    try:
        return pv.plan(PACK, main, str(tmp_path / "readme.txt"), old)
    except ValueError as err:
        return None, [str(err)]


def test_a_published_major_is_checked_on_the_php_it_declares(tmp_path):
    out, notes = plan(tmp_path, ("2.2.0", "7.4"), ("2.1.0", "7.4"))
    assert out is not None, notes
    assert out["minimum"] == "7.4" and out["phpstan"] == "70400", out
    assert json.loads(out["versions"])[0] == "7.4", out["versions"]


def test_its_next_major_declares_the_organisations_minimum(tmp_path):
    out, notes = plan(tmp_path, ("3.0.0", "7.4"), ("2.2.0", "7.4"))
    assert out is None and "a new major declares at least the organisation's minimum, PHP 8.3" in notes[0], notes
    out, notes = plan(tmp_path, ("3.0.0", "8.3"), ("2.2.0", "7.4"))
    assert out is not None and out["minimum"] == "8.3", notes
