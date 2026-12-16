"""#1264: Test first passes a fix that changes tests alone (a flaky test's
fix, DiluxOne/diluxone-users-wordpress#317), and still asks a test of a fix
that changes code."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DECL = {"setup": [], "tests": [{"paths": ["tests/Unit/**/*Test.php"], "way": "unit"}],
        "not-tests": ["tests/**/fixtures/**"]}


def load(monkeypatch, files):
    spec = importlib.util.spec_from_file_location("test_first_1264", ROOT / "scripts" / "test-first.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "declaration", lambda *a, **k: ("wordpress-plugin", DECL, {"ways": {"unit": {"sandbox": "php-unit"}}}))
    monkeypatch.setattr(mod, "problems", lambda *a, **k: [])
    monkeypatch.setattr(mod, "changed", lambda *a, **k: list(files))
    return mod


def plan(mod):
    return mod.plan(".", str(ROOT), "fix: a flaky test", "base", "head", "plugin", "1")


def test_c1_tests_alone_pass(monkeypatch):
    got = plan(load(monkeypatch, ["tests/Integration/CoverSignInTwoFactorTest.php", "tests/Unit/A/LoginTest.php"]))
    assert got["result"] == "pass", got
    assert "tests alone" in got["message"]


def test_c2_code_still_needs_a_failing_test(monkeypatch):
    got = plan(load(monkeypatch, ["tests/Integration/CoverSignInTwoFactorTest.php", "src/Login.php"]))
    assert got["result"] == "fail" and got["reason"] == "no-test", got
