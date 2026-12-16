"""#1264: Test first judges a fix that changes tests alone (a flaky test's
fix, DiluxOne/diluxone-users-wordpress#317) by its tests passing at the
head, and still asks a fix that changes code for a test that fails before."""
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


def test_c1_tests_alone_pass_when_they_pass_at_the_head(monkeypatch):
    mod = load(monkeypatch, ["tests/Integration/CoverSignInTwoFactorTest.php", "tests/Unit/A/LoginTest.php"])
    got = plan(mod)
    assert got["result"] == "run" and got["type"] == "tests", got
    ok, message = mod.verdict(got["type"], [{"test": "tests/Unit/A/LoginTest.php", "base": "passed", "head": "passed"}])
    assert ok and "tests alone" in message, message
    ok, _ = mod.verdict(got["type"], [{"test": "tests/Unit/A/LoginTest.php", "base": "passed", "head": "reproduced"}])
    assert not ok


def test_c2_code_still_needs_a_failing_test(monkeypatch):
    mod = load(monkeypatch, ["tests/Unit/A/LoginTest.php", "src/Login.php"])
    got = plan(mod)
    assert got["type"] == "fix", got
    ok, _ = mod.verdict(got["type"], [{"test": "tests/Unit/A/LoginTest.php", "base": "passed", "head": "passed"}])
    assert not ok


def test_c2_a_not_tests_folder_never_makes_code_a_test(monkeypatch):
    mod = load(monkeypatch, ["tests/Unit/A/LoginTest.php", "scripts/run.py"])
    monkeypatch.setitem(DECL, "not-tests", ["tests/**/fixtures/**", "scripts/fixtures/**"])
    assert plan(mod)["type"] == "fix"
    assert hasattr(mod, "test_side"), "test-first.py has no test_side()"
    assert mod.test_side(DECL, "scripts/fixtures/a.json") and not mod.test_side(DECL, "scripts/run.py")
