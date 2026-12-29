"""#1847: "Test first" runs, for an autopilot's pull request of any type, the
changed tests whose `test-first:` entry (read at the base) names no
`check:`, at the head only, and they must pass there; `fix` and `feat` keep
failing at the base and passing at the head (scripts/test-first.py).

Each case builds a repository in `tmp_path` with real commits at a base and
a head, and drives `plan` and `run` as the workflow does."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TF = load("test-first")

PYTEST_HOME = str(Path(pytest.__file__).resolve().parents[1])

WAY = f"""repro:
  ways:
    py:
      layer: logic
      test: tests/repro/test_issue_{{n}}.py
      run: PYTHONPATH={PYTEST_HOME}:. PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider --rootdir=. -o junit_family=xunit1 --junitxml=build/j.xml {{test}}
      junit: build/j.xml
      minutes: 2
"""

POLICY = WAY + """test-first:
  setup: []
  tests:
    - paths: ["tests/checked/test_*.py"]
      way: py
      check: "tests / Unit"
    - paths: ["tests/**/test_*.py"]
      way: py
  not-tests: ["tests/**/fixtures/**"]
"""

BUGGY = "def add(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    return a + b\n"
TEST = ("import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parents[2]))\n"
        "from src.calc import add\n\n\ndef test_add_adds():\n    assert add(1, 2) == 3\n")
RED = "def test_red():\n    assert 1 == 2\n"
GREEN = "def test_green():\n    assert 1 == 1\n"


class Repo:
    def __init__(self, path):
        self.path = path
        self.git("init", "-q", ".")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.path, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files, message):
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
                 "commit", "-qm", message)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DX_REPRO_UNCONFINED", "1")
    monkeypatch.setenv("REPO", "Acme/none-such")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("AUTOPILOT", raising=False)
    (tmp_path / "repo").mkdir()
    return Repo(tmp_path / "repo")


def check(r, title, base, head, autopilot):
    p = TF.plan(str(r.path), str(ROOT), title, base, head, "none-such", 7, autopilot=autopilot)
    if p["result"] != "run":
        return p["result"] == "pass", p["message"], p, []
    ok, message, results = TF.run(str(r.path), str(ROOT), p["tests"], p["type"], base, head)
    return ok, message, p, results


def test_c1_an_autopilot_chore_runs_its_check_less_test_at_the_head_and_passes(fresh):
    base = fresh.commit({".github/review-policy.yml": POLICY, "src/__init__.py": "", "src/calc.py": FIXED}, "chore: base")
    head = fresh.commit({"tests/unit/test_calc.py": TEST}, "chore: a test of add")
    ok, message, plan, results = check(fresh, "chore: a test of add", base, head, autopilot=True)
    assert plan["result"] == "run", plan["message"]
    assert plan["type"] == TF.HEAD_ONLY == "head"
    assert [t["test"] for t in plan["tests"]] == ["tests/unit/test_calc.py"]
    assert "`tests/unit/test_calc.py`" in plan["message"] and "at the head" in plan["message"]
    # The base is never run: a test of code the base lacks needs none.
    assert results == [{"test": "tests/unit/test_calc.py", "base": "skipped", "head": "passed"}]
    assert ok, message
    assert "`tests/unit/test_calc.py`" in message and "pass at the head" in message


def test_c1_the_base_is_not_run_so_a_test_the_base_cannot_import_still_passes(fresh):
    base = fresh.commit({".github/review-policy.yml": POLICY, "README.md": "x\n"}, "chore: base")
    head = fresh.commit({"src/__init__.py": "", "src/calc.py": FIXED, "tests/unit/test_calc.py": TEST}, "ci: calc and its test")
    ok, message, plan, results = check(fresh, "ci: calc and its test", base, head, autopilot=True)
    assert plan["type"] == "head"
    assert results[0]["base"] == "skipped" and results[0]["head"] == "passed"
    assert ok, message


def test_c1_a_check_less_test_failing_at_the_head_fails_the_check_named(fresh):
    base = fresh.commit({".github/review-policy.yml": POLICY, "README.md": "x\n"}, "chore: base")
    head = fresh.commit({"tests/unit/test_red.py": RED}, "chore: a red test")
    ok, message, plan, results = check(fresh, "chore: a red test", base, head, autopilot=True)
    assert plan["result"] == "run"
    assert results == [{"test": "tests/unit/test_red.py", "base": "skipped", "head": "reproduced"}]
    assert not ok
    assert "`tests/unit/test_red.py` does not pass at the head" in message


def test_c1_a_test_whose_entry_names_a_check_is_left_to_that_check(fresh):
    base = fresh.commit({".github/review-policy.yml": POLICY, "README.md": "x\n"}, "chore: base")
    head = fresh.commit({"tests/checked/test_green.py": GREEN, "tests/fixtures/test_f.py": RED}, "chore: a checked test")
    ok, message, plan, results = check(fresh, "chore: a checked test", base, head, autopilot=True)
    assert plan["result"] == "pass" and plan["tests"] == [] and results == []
    assert ok


def test_c1_a_person_s_chore_keeps_running_nothing(fresh):
    base = fresh.commit({".github/review-policy.yml": POLICY, "README.md": "x\n"}, "chore: base")
    head = fresh.commit({"tests/unit/test_red.py": RED}, "chore: a red test")
    ok, message, plan, results = check(fresh, "chore: a red test", base, head, autopilot=False)
    assert plan["result"] == "pass" and plan["tests"] == [] and results == []
    assert "alters no behaviour" in message


def test_c1_the_entry_is_read_at_the_base_never_the_pull_request_s(fresh):
    base = fresh.commit({".github/review-policy.yml": POLICY, "README.md": "x\n"}, "chore: base")
    # The pull request gives its own tests a `check:`: still run here.
    head = fresh.commit({".github/review-policy.yml": POLICY.replace('tests/checked/test_*.py', 'tests/unit/test_*.py'),
                         "tests/unit/test_red.py": RED}, "chore: exempt itself")
    ok, message, plan, _ = check(fresh, "chore: exempt itself", base, head, autopilot=True)
    assert plan["result"] == "run" and [t["test"] for t in plan["tests"]] == ["tests/unit/test_red.py"]
    assert not ok


def test_c1_the_cli_reads_autopilot_and_writes_the_head_only_summary(fresh, tmp_path):
    base = fresh.commit({".github/review-policy.yml": POLICY, "src/__init__.py": "", "src/calc.py": FIXED}, "chore: base")
    head = fresh.commit({"tests/unit/test_calc.py": TEST}, "chore: a test of add")
    summary = tmp_path / "summary.md"
    env = {**os.environ, "DIR": str(fresh.path), "CENTRAL": str(ROOT), "TITLE": "chore: a test of add", "BASE": base, "HEAD": head,
           "NUMBER": "7", "GITHUB_STEP_SUMMARY": str(summary), "AUTOPILOT": "1"}
    planned = subprocess.run(["python3", str(ROOT / "scripts" / "test-first.py"), "plan"], env=env, capture_output=True, text=True)
    assert planned.returncode == 0, planned.stdout + planned.stderr
    out = {}
    for line in planned.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("tests", "type", "result"):
            out[key] = value
    assert out["result"] == "run" and out["type"] == "head"
    ran = subprocess.run(["python3", str(ROOT / "scripts" / "test-first.py"), "run"], env={**env, "TESTS": out["tests"], "TYPE": "head"},
                         capture_output=True, text=True)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "| `tests/unit/test_calc.py` | not run | passed |" in summary.read_text(encoding="utf-8")


def test_c1_the_autopilot_s_own_run_of_the_check_plans_as_the_autopilot_s(tmp_path, monkeypatch):
    """scripts/autopilot.py run_test_first passes AUTOPILOT=1 to the plan, so
    its local verdict is the pull request's."""
    spec = importlib.util.spec_from_file_location("autopilot", ROOT / "scripts" / "autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    central = tmp_path / "central"
    (central / "scripts").mkdir(parents=True)
    (central / "scripts" / "test-first.py").write_text(
        "import json, os\njson.dump({'result': 'pass', 'type': 'chore', 'tests': [], 'setup': [],"
        " 'message': 'AUTOPILOT=' + os.environ.get('AUTOPILOT', '')}, open(os.environ['PLAN_FILE'], 'w'))\n")
    (tmp_path / "repo").mkdir()
    r = Repo(tmp_path / "repo")
    base = r.commit({"a.txt": "a\n"}, "chore: base")
    head = r.commit({"a.txt": "b\n"}, "chore: b")
    monkeypatch.chdir(r.path)
    verdict, text = ap.run_test_first(base, head, "chore: b", "8", 600, central=str(central),
                                      env={**os.environ, "RUNNER_ENVIRONMENT": "github-hosted"})
    assert (verdict, text) == ("pass", "AUTOPILOT=1")


@pytest.mark.parametrize("autopilot", [True, False])
def test_c6_a_fix_s_test_still_fails_at_the_base_and_passes_at_the_head(fresh, autopilot):
    base = fresh.commit({".github/review-policy.yml": POLICY, "src/__init__.py": "", "src/calc.py": BUGGY}, "chore: base")
    head = fresh.commit({"src/calc.py": FIXED, "tests/unit/test_calc.py": TEST}, "fix: add adds")
    ok, message, plan, results = check(fresh, "fix: add adds", base, head, autopilot=autopilot)
    assert plan["result"] == "run" and plan["type"] == "fix"
    assert "run at the base and at the head" in plan["message"]
    assert results == [{"test": "tests/unit/test_calc.py", "base": "reproduced", "head": "passed"}]
    assert ok and message == "Test first: `tests/unit/test_calc.py` fails at the base and passes at the head."


@pytest.mark.parametrize("autopilot", [True, False])
def test_c6_a_fix_s_test_that_passes_at_the_base_still_fails_the_check(fresh, autopilot):
    base = fresh.commit({".github/review-policy.yml": POLICY, "src/__init__.py": "", "src/calc.py": FIXED}, "chore: base")
    head = fresh.commit({"tests/unit/test_calc.py": TEST, "src/other.py": "x = 1\n"}, "fix: add adds")
    ok, message, plan, results = check(fresh, "fix: add adds", base, head, autopilot=autopilot)
    assert plan["type"] == "fix"
    assert results == [{"test": "tests/unit/test_calc.py", "base": "passed", "head": "passed"}]
    assert not ok and message.startswith("The test does not show the bug")


def test_c6_a_fix_s_check_less_test_is_not_judged_at_the_head_alone():
    ok, message = TF.verdict("fix", [{"test": "t.py", "base": "skipped", "head": "passed"}])
    assert not ok
