"""Every WordPress plugin supports PHP 8.3, and nothing older (#1108).

The shipped pack's `php.minimum` is what scripts/php-versions.py reads for
every check: PHPStan's phpVersion, PHPCompatibility's testVersion, Psalm's
--php-version and the syntax and unit-test matrices. Whatever a plugin still
declares, the checks analyse for 8.3 and run from 8.3 to the tools' PHP; since
#1130 a plugin that declares less is checked from what it declares
(tests/workflows/test_php_declared_floor.py)."""
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "kinds" / "wordpress-plugin" / "pack.yml"
PROFILE = ROOT / "kinds" / "wordpress-plugin" / "review-profile.md"


def load_php_versions():
    spec = importlib.util.spec_from_file_location("php_versions", ROOT / "scripts" / "php-versions.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def settings():
    return yaml.safe_load(PACK.read_text(encoding="utf-8"))["settings"]


def header(version):
    return f"<?php\n/**\n * Plugin Name: P\n * Requires PHP: {version}\n */\n"


@pytest.mark.parametrize("declared", ["8.3", None])
def test_c1_checks_run_from_php_83(declared):
    php_versions = load_php_versions()
    pack = settings()
    main = header(declared) if declared else "<?php\n// no header\n"
    out, _notes = php_versions.plan(pack, main, "")
    assert out["minimum"] == "8.3", f"a plugin declaring {declared} is checked from {out['minimum']}"
    assert out["phpstan"] == "80300"
    versions = json.loads(out["versions"])
    assert versions[0] == "8.3"
    assert versions[-1] == pack["php"]["tools"]
    assert all(tuple(int(p) for p in v.split(".")) >= (8, 3) for v in versions), versions


def test_c1_review_profile_names_83():
    text = " ".join(PROFILE.read_text(encoding="utf-8").split())
    assert "Every plugin supports PHP 8.3" in text
    assert not re.search(r"\b7\.4\b", text), "the review profile still names PHP 7.4"
