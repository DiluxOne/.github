"""A round that merges `main` compares with that `main` (#1374): once the
engine or the agent merged the `main` the round fetched (DX_MAIN), what the
round's Test first, its commits' titles and its `make pre-pr` compare with is
the merge base of the head and that `main`, not the base written before the
merge (DX_BASE), so the tests that came from `main` do not count as the pull
request's. A round that merged nothing keeps DX_BASE."""
import importlib.util
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GIT_ENV = dict(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def git(d, *args):
    return subprocess.run(["git", "-C", str(d), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, **GIT_ENV}).stdout.strip()


def write(repo, path, text):
    p = repo / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def history(tmp_path, pr_test=True):
    """A repository whose branch forked from `main` (OLD), then `main` added
    tests/workflows/test_main.py (MAIN) and the branch its own change (with
    tests/workflows/test_pr.py when PR_TEST), then merged that `main` in, as
    the agent does after a conflict."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, "src/a.py", "A = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: start")
    old = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "fix/1-thing")
    write(repo, "src/a.py", "A = 2\n")
    if pr_test:
        write(repo, "tests/workflows/test_pr.py", "def test_pr():\n    assert True\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fix: the thing (C1)")
    git(repo, "checkout", "-q", "main")
    write(repo, "tests/workflows/test_main.py", "def test_main():\n    assert True\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "feat: something on main")
    main = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "fix/1-thing")
    git(repo, "merge", "-q", "--no-edit", "main")
    return repo, old, main, git(repo, "rev-parse", "HEAD")


def planned_tests(repo, base, head):
    """test-first.py's plan of changed tests: the files BASE...HEAD adds or
    modifies, those under tests/."""
    tf = load("test_first", "scripts/test-first.py")
    return sorted(f for f in tf.changed(str(repo), base, head) if f.startswith("tests/"))


def round_test_first(ap, repo, monkeypatch, base, main):
    """test_first_here in REPO with DX_BASE=BASE and DX_MAIN=MAIN, its
    run_test_first a recorder that plans the changed tests: what it was
    given, the tests it planned and its verdict (fail: none planned)."""
    seen = {}

    def recorder(base_, head, title, number, left, central=None, env=None):
        tests = planned_tests(repo, base_, head)
        seen.update(base=base_, head=head, title=title, tests=tests)
        return ("run", "") if tests else ("fail", "Test first: a fix pull request needs a test that fails before the change.")

    monkeypatch.chdir(repo)
    monkeypatch.setattr(ap, "run_test_first", recorder)
    monkeypatch.setenv("DX_BASE", base)
    if main is None:
        monkeypatch.delenv("DX_MAIN", raising=False)
    else:
        monkeypatch.setenv("DX_MAIN", main)
    monkeypatch.setenv("BRANCH", "fix/1-thing")
    monkeypatch.delenv("DX_DEADLINE", raising=False)
    verdict, _ = ap.test_first_here("", git(repo, "rev-parse", "HEAD"), queued="fix: the thing")
    seen["verdict"] = verdict
    return seen


def test_c1_a_round_that_merged_main_plans_only_its_own_tests(tmp_path, monkeypatch):
    ap = load("autopilot", "scripts/autopilot.py")
    repo, old, main, head = history(tmp_path)
    # Before the fix: from the old base, main's test counts as the change's.
    assert planned_tests(repo, old, head) == ["tests/workflows/test_main.py", "tests/workflows/test_pr.py"]
    seen = round_test_first(ap, repo, monkeypatch, old, main)
    assert seen["base"] == main
    assert seen["tests"] == ["tests/workflows/test_pr.py"]


def test_c2_a_fix_without_its_own_test_fails_though_main_brought_one(tmp_path, monkeypatch):
    ap = load("autopilot", "scripts/autopilot.py")
    repo, old, main, head = history(tmp_path, pr_test=False)
    # From the old base, main's test would stand for the one the fix lacks.
    assert planned_tests(repo, old, head) == ["tests/workflows/test_main.py"]
    seen = round_test_first(ap, repo, monkeypatch, old, main)
    assert seen["tests"] == []
    assert seen["verdict"] == "fail"


def no_merge(tmp_path):
    """A branch that merged nothing: forked at OLD, `main` moved on to MAIN."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, "src/a.py", "A = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: start")
    old = git(repo, "rev-parse", "HEAD")
    write(repo, "tests/workflows/test_main.py", "def test_main():\n    assert True\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "feat: something on main")
    main = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-qb", "fix/1-thing", old)
    write(repo, "tests/workflows/test_pr.py", "def test_pr():\n    assert True\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fix: the thing (C1)")
    return repo, old, main


def test_c3_a_round_that_merged_nothing_keeps_todays_base(tmp_path, monkeypatch):
    ap = load("autopilot", "scripts/autopilot.py")
    repo, old, main = no_merge(tmp_path)
    monkeypatch.chdir(repo)
    assert hasattr(ap, "round_base"), "the autopilot has no round's base"
    assert ap.round_base(old, main) == old
    assert ap.round_base(old, "") == old
    assert ap.round_base("", main) == ""
    assert ap.round_base(old, "0" * 40) == old
    for dx_main in (main, None):
        seen = round_test_first(ap, repo, monkeypatch, old, dx_main)
        assert seen["base"] == old
        assert seen["tests"] == ["tests/workflows/test_pr.py"]


def test_c4_the_round_and_the_pull_request_plan_the_same_tests(tmp_path, monkeypatch):
    ap = load("autopilot", "scripts/autopilot.py")
    repo, old, main, head = history(tmp_path)
    seen = round_test_first(ap, repo, monkeypatch, old, main)
    # The pull request's check: the head merged into a `main` that moved on
    # since, compared HEAD^1...HEAD, as test-first.yml takes it.
    git(repo, "checkout", "-q", "main")
    write(repo, "src/b.py", "B = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: main moves on")
    git(repo, "checkout", "-q", "--detach")
    git(repo, "merge", "-q", "--no-edit", head)
    assert planned_tests(repo, "HEAD^1", "HEAD") == seen["tests"] == ["tests/workflows/test_pr.py"]
    # The base everything else in the round compares with is the same one.
    assert hasattr(ap, "env_base"), "the autopilot has no round's base"
    git(repo, "checkout", "-q", "fix/1-thing")
    env = ap.prepr_env("", {"DX_BASE": old, "DX_MAIN": main})
    assert env["DX_BASE"] == seen["base"] == main
    assert ap.prepr_env("", {"DX_BASE": old})["DX_BASE"] == old
    monkeypatch.setenv("DX_BASE", old)
    monkeypatch.setenv("DX_MAIN", main)
    assert ap.env_base() == main
    # main's own commit is no longer the round's.
    assert "feat: something on main" not in ap.local_subjects(ap.env_base())
    assert "feat: something on main" in ap.local_subjects(old)


def test_c4_the_work_job_and_verify_pass_the_rounds_main():
    import yaml
    wf = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())
    steps = {s.get("name"): s for s in wf["jobs"]["work"]["steps"]}
    for name in ("The fixed change", "Claude works"):
        assert steps[name]["env"].get("DX_MAIN") == "${{ steps.task.outputs.main }}", name
    assert wf["jobs"]["work"]["outputs"]["main"] == "${{ steps.task.outputs.main }}"
    verify = {s.get("name"): s for s in wf["jobs"]["verify"]["steps"]}
    assert verify["make pre-pr"]["env"].get("DX_MAIN") == "${{ needs.work.outputs.main }}"
    assert "work" in wf["jobs"]["verify"]["needs"]
