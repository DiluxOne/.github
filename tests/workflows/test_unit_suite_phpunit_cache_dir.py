"""#1116: Test first's sandbox keeps /app read-only (only /tmp and build/
writable), and PHPUnit 13 stops before any test when it cannot create the
`cacheDirectory` its configuration names ("Cache directory
"/app/.phpunit.cache" cannot be created"). On PHPUnit 10 or later the unit
suite's command puts PHPUnit's cache under build/, writable in the sandbox
and in CI; 9 and earlier (no `--cache-directory`) and an unknown version
keep the command as declared."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CACHE = ["--cache-directory", "build/.phpunit.cache"]


def command(tmp_path, version):
    lock = {"packages": [], "packages-dev": [{"name": "phpunit/phpunit", "version": version}]} if version else {"packages": []}
    (tmp_path / "composer.lock").write_text(json.dumps(lock), encoding="utf-8")
    got = subprocess.run([sys.executable, str(ROOT / "scripts/unit-suite.py"), "command"], cwd=tmp_path,
                         capture_output=True, text=True)
    assert got.returncode == 0, got.stderr
    return got.stdout.split("\n")


def has_cache(argv):
    return any(argv[i:i + 2] == CACHE for i in range(len(argv)))


@pytest.mark.parametrize("version", ["13.5.2", "12.5.0", "10.5.1"])
def test_c1_phpunit_10_or_later_keeps_its_cache_under_build(tmp_path, version):
    argv = command(tmp_path, version)
    assert has_cache(argv), argv


@pytest.mark.parametrize("version", ["9.6.20", None])
def test_c2_phpunit_9_or_unknown_runs_as_declared(tmp_path, version):
    argv = command(tmp_path, version)
    assert "--cache-directory" not in argv, argv


def test_run_ref_reads_the_mounted_vendor(tmp_path):
    """Test first's run-ref: a clean copy with no vendor/ and no
    composer.lock, the working tree's vendor in REPRO_VENDOR."""
    clean = tmp_path / "clean"
    clean.mkdir()
    vendor = tmp_path / "vendor" / "composer"
    vendor.mkdir(parents=True)
    (vendor / "installed.json").write_text(json.dumps({"packages": [{"name": "phpunit/phpunit", "version": "13.5.2"}]}), encoding="utf-8")
    got = subprocess.run([sys.executable, str(ROOT / "scripts/unit-suite.py"), "command"], cwd=clean, capture_output=True, text=True,
                         env={**__import__("os").environ, "REPRO_VENDOR": str(tmp_path / "vendor")})
    assert got.returncode == 0, got.stderr
    argv = got.stdout.split("\n")
    assert has_cache(argv), argv
    assert "--do-not-cache-result" not in argv, argv
