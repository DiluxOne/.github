"""The unit suite's history flag follows the installed PHPUnit (#1110 C3, C4):
PHPUnit 13 deprecates `--do-not-cache-result`, reports it and ends "OK, but
there were issues!" with exit 1 while every test passes; 12 and older keep
it as today.

`unit-suite.py run` runs in a tree whose `composer.lock` resolves
phpunit/phpunit, with a fake `php` on PATH that behaves like PHPUnit 13
when given the flag."""
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FLAG = "--do-not-cache-result"
PHP = """#!/usr/bin/env python3
import sys
open(%r, "a").write(" ".join(sys.argv[1:]) + "\\n")
if %r in sys.argv:
    print("There was 1 PHPUnit test runner deprecation:")
    print("1) Option %s is deprecated")
    print("OK, but there were issues!")
    sys.exit(1)
print("OK (3 tests, 3 assertions)")
"""


def run(tmp_path, version, kind=""):
    tree = tmp_path / "plugin"
    (tree / "tests" / "Unit").mkdir(parents=True)
    lock = {"packages": [{"name": "yoast/phpunit-polyfills", "version": "4.0.0"}],
            "packages-dev": [{"name": "phpunit/phpunit", "version": version}]}
    (tree / "composer.lock").write_text(json.dumps(lock))
    log = tmp_path / "php.log"
    php = tmp_path / "bin" / "php"
    php.parent.mkdir()
    php.write_text(PHP % (str(log), FLAG, FLAG))
    php.chmod(php.stat().st_mode | stat.S_IXUSR)
    env = {k: v for k, v in os.environ.items() if k not in ("KIND", "GITHUB_REPOSITORY", "DX_REPOS_YML")}
    env["PATH"] = f"{php.parent}{os.pathsep}{env['PATH']}"
    if kind:
        env["KIND"] = kind
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "unit-suite.py"), "run"], cwd=tree, env=env, capture_output=True, text=True)
    return res, log.read_text() if log.exists() else ""


@pytest.mark.parametrize("kind", ["", "wordpress-plugin"])
def test_phpunit_13_passes_with_no_deprecation(tmp_path, kind):
    res, calls = run(tmp_path, "13.0.0", kind)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "deprecat" not in (res.stdout + res.stderr).lower()
    assert calls and FLAG not in calls


@pytest.mark.parametrize("version", ["12.5.0", "9.6.0", "v12.0.1"])
def test_phpunit_12_or_older_keeps_the_flag(tmp_path, version):
    res, calls = run(tmp_path, version)
    assert FLAG in calls, calls
