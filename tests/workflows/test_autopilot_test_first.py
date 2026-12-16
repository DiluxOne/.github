"""The autopilot checks its tests as "Test first" does (#1149): once `make
pre-pr` passed, `autopilot.py check` and the `verify` job run
scripts/test-first.py's plan and run on a checkout of the base, the job's
secrets left out, and a failing verdict is the agent's to fix before its
commits go to GitHub."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot", ROOT / "scripts/autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    return ap


def loaded():
    module = autopilot()
    assert hasattr(module, "run_test_first"), "the autopilot does not run Test first"
    return module


GIT_ENV = dict(GIT_CONFIG_GLOBAL="/dev/null", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def git(d, *args):
    return subprocess.run(["git", "-C", str(d), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, **GIT_ENV}).stdout.strip()


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


# A stand-in for scripts/test-first.py: `plan` writes PLAN_FILE, keeps what it
# saw (its environment, the tree's HEAD); `run` writes RESULTS_FILE as
# FAKE_RESULTS says.
FAKE = r'''
import json, os, subprocess, sys
seen = os.path.join(os.environ["SEEN"], sys.argv[1] + ".json")
h = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True); head = h.stdout.strip() or h.stderr
json.dump({"env": dict(os.environ), "cwd_head": head, "setup": os.path.exists("setup-ran")}, open(seen, "w"))
if sys.argv[1] == "plan":
    json.dump(json.loads(os.environ["FAKE_PLAN"]), open(os.environ["PLAN_FILE"], "w"))
else:
    print("the tests' table")
    json.dump(json.loads(os.environ["FAKE_RESULTS"]), open(os.environ["RESULTS_FILE"], "w"))
'''


def two_commits(tmp_path):
    repo, central, seen = tmp_path / "repo", tmp_path / "central", tmp_path / "seen"
    for d in (repo, central / "scripts", seen):
        d.mkdir(parents=True)
    (central / "scripts" / "test-first.py").write_text(FAKE)
    git(repo, "init", "-q")
    (repo / "a.txt").write_text("base\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: base")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "a.txt").write_text("head\n")
    git(repo, "commit", "-qam", "feat: the change (C1)")
    return repo, central, seen, base, git(repo, "rev-parse", "HEAD")


RUN_PLAN = {"result": "run", "type": "feat", "message": "", "setup": ["touch setup-ran"],
            "tests": [{"test": "tests/x.spec.ts", "sandbox": "", "way": "browser"}]}


def run_it(ap, tmp_path, monkeypatch, plan, results, extra_env=None):
    repo, central, seen, base, head = two_commits(tmp_path)
    monkeypatch.chdir(repo)
    env = {**os.environ, "SEEN": str(seen), "FAKE_PLAN": json.dumps(plan), "FAKE_RESULTS": json.dumps(results),
           "GH_TOKEN": "ghs_secret", "GITHUB_TOKEN": "ghs_secret2", "CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat",
           "ANTHROPIC_API_KEY": "sk-ant-api", "DILUX_BOT_PRIVATE_KEY": "-----BEGIN", "GITHUB_ENV": "/tmp/env",
           "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "oidc", "RUNNER_ENVIRONMENT": "github-hosted",
           "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraheader", "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic secret", **(extra_env or {})}
    verdict, text = ap.run_test_first(base, head, "feat: the change", "8", 600, central=str(central), env=env)
    return verdict, text, repo, seen, base, head


def test_c1_a_test_that_errors_at_the_base_stops_the_commits(tmp_path, monkeypatch):
    ap = loaded()
    broken = {"ok": False, "message": "the test broke at the base", "results": [{"test": "tests/x.spec.ts", "base": "broken", "head": "passed"}]}
    verdict, text, repo, seen, base, head = run_it(ap, tmp_path, monkeypatch, RUN_PLAN, broken)
    assert verdict == "fail"
    assert "the tests' table" in text
    plan_seen, run_seen = (json.loads((seen / f"{s}.json").read_text()) for s in ("plan", "run"))
    # On a checkout of the base, the declaration's setup run there first.
    assert run_seen["cwd_head"] == base and run_seen["setup"]
    assert run_seen["env"]["BASE"] == base and run_seen["env"]["HEAD"] == head and run_seen["env"]["TYPE"] == "feat"
    assert plan_seen["env"]["TITLE"] == "feat: the change"
    # The working tree stays at the agent's head, and the base's checkout goes.
    assert git(repo, "rev-parse", "HEAD") == head
    assert len(git(repo, "worktree", "list").splitlines()) == 1


def test_c1_no_secret_reaches_the_plan_the_setup_or_the_tests(tmp_path, monkeypatch):
    ap = loaded()
    passed = {"ok": True, "message": "ok", "results": [{"test": "tests/x.spec.ts", "base": "reproduced", "head": "passed"}]}
    verdict, _, _, seen, _, _ = run_it(ap, tmp_path, monkeypatch, RUN_PLAN, passed)
    assert verdict == "pass"
    for side in ("plan", "run"):
        env = json.loads((seen / f"{side}.json").read_text())["env"]
        for name in ("GH_TOKEN", "GITHUB_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "DILUX_BOT_PRIVATE_KEY",
                     "GITHUB_ENV", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"):
            assert name not in env, (side, name)
        # #1259 C1: git's configuration from the job goes whole (its header
        # with a token); only the scoped entry is there.
        assert {k: v for k, v in env.items() if k.startswith("GIT_CONFIG_") and k != "GIT_CONFIG_NOSYSTEM"} == {
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.bareRepository", "GIT_CONFIG_VALUE_0": "all"}, side
        assert "AUTHORIZATION: basic secret" not in json.dumps(env), side
        assert env["PATH"]


def test_c2_a_test_failing_at_the_head_stops_the_commits(tmp_path, monkeypatch):
    ap = loaded()
    failing = {"ok": False, "message": "fails at the head", "results": [{"test": "tests/x.spec.ts", "base": "reproduced", "head": "reproduced"}]}
    assert run_it(ap, tmp_path, monkeypatch, RUN_PLAN, failing)[0] == "fail"


def test_a_test_that_could_not_run_here_stops_nothing(tmp_path, monkeypatch):
    ap = loaded()
    limit = {"ok": False, "message": "could not run", "results": [{"test": "tests/x.spec.ts", "base": "limit", "head": "passed"}]}
    assert run_it(ap, tmp_path, monkeypatch, RUN_PLAN, limit)[0] == "pass"


def test_a_feat_with_no_test_stops_the_commits_and_a_chore_runs_nothing(tmp_path, monkeypatch):
    ap = loaded()
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    no_test = {"result": "fail", "reason": "no-test", "type": "feat", "message": "a feat pull request carries no test", "setup": [], "tests": []}
    verdict, text, *_ = run_it(ap, tmp_path / "a", monkeypatch, no_test, {})
    assert verdict == "fail" and "carries no test" in text
    chore = {"result": "pass", "type": "chore", "message": "nothing to run", "setup": [], "tests": []}
    assert run_it(ap, tmp_path / "b", monkeypatch, chore, {})[0] == "pass"


def test_a_repository_that_declares_no_tests_is_not_the_changes_to_fix(tmp_path, monkeypatch):
    ap = loaded()
    undeclared = {"result": "fail", "reason": "declaration", "type": "feat", "message": "declares no `test-first:`", "setup": [], "tests": []}
    assert run_it(ap, tmp_path, monkeypatch, undeclared, {})[0] == "pass"


def test_an_unreadable_plan_is_reported_and_stops_nothing(tmp_path, monkeypatch):
    ap = loaded()
    repo, central, seen, base, head = two_commits(tmp_path)
    (central / "scripts" / "test-first.py").write_text("import sys\nprint('the plan crashed', file=sys.stderr)\nsys.exit(3)\n")
    monkeypatch.chdir(repo)
    verdict, text = ap.run_test_first(base, head, "feat: x", "8", 600, central=str(central), env={**os.environ, "RUNNER_ENVIRONMENT": "github-hosted"})
    assert verdict != "fail" and "the plan crashed" in text and "could not run" in text
    assert not ap.test_first_blocks(None, False, [])


def test_a_plan_that_hangs_is_bounded_without_a_deadline(tmp_path, monkeypatch):
    ap = loaded()
    repo, central, seen, base, head = two_commits(tmp_path)
    (central / "scripts" / "test-first.py").write_text("import time\ntime.sleep(30)\n")
    monkeypatch.chdir(repo)
    assert hasattr(ap, "PLAN_SECONDS"), "a plan has no time limit"
    monkeypatch.setattr(ap, "PLAN_SECONDS", 1)
    verdict, text = ap.run_test_first(base, head, "feat: x", "8", None, central=str(central), env={**os.environ, "RUNNER_ENVIRONMENT": "github-hosted"})
    assert verdict == "skip" and "more than 1 seconds" in text


def test_a_self_hosted_runner_leaves_it_to_the_pull_request(tmp_path, monkeypatch):
    ap = loaded()
    verdict, text, _, seen, _, _ = run_it(ap, tmp_path, monkeypatch, RUN_PLAN, {}, {"RUNNER_ENVIRONMENT": "self-hosted"})
    assert verdict == "skip" and "pull request" in text
    assert not list(seen.iterdir())


def test_the_title_is_the_branch_type_never_the_autopilots_start_commit():
    ap = loaded()
    # Every draft starts with the autopilot's own commit (`chore(autopilot):
    # start on #n`): the type is the branch's, the draft's own.
    assert ap.test_first_title(["chore(autopilot): start on #12", "feat: the thing (C1)"], "feat/12-the-thing") == "feat: 12-the-thing"
    assert ap.test_first_title(["chore(autopilot): start on #3", "fix: the bug (C1)"], "main") == "fix: the bug (C1)"
    assert ap.test_first_title([], "main") == ""
    # A branch whose prefix is no Conventional type says nothing of it.
    assert ap.test_first_title(["fix: the bug (C1)"], "dependabot/npm-x") == "fix: the bug (C1)"


def test_a_draft_starting_with_the_autopilots_commit_runs_its_tests(tmp_path, monkeypatch):
    ap = loaded()
    repo, base = a_repo(tmp_path, "@true")
    git(repo, "commit", "-q", "--allow-empty", "-m", "chore(autopilot): start on #12")
    git(repo, "checkout", "-qb", "feat/12-the-thing")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("DX_BASE", base)
    monkeypatch.delenv("BRANCH", raising=False)
    seen = []
    monkeypatch.setattr(ap, "run_test_first", lambda b, h, title, *a, **k: seen.append(title) or ("pass", ""))
    ap.test_first_here("", git(repo, "rev-parse", "HEAD"))
    assert seen == ["feat: 12-the-thing"]


def test_one_test_that_could_not_run_does_not_hide_one_that_fails():
    ap = loaded()
    plan = {"result": "run"}
    assert ap.test_first_blocks(plan, False, [{"base": "limit", "head": "passed"}, {"base": "reproduced", "head": "reproduced"}])
    assert not ap.test_first_blocks(plan, False, [{"base": "limit", "head": "passed"}, {"base": "passed", "head": "passed"}])
    assert ap.test_first_blocks(plan, False, [{"base": "passed", "head": "passed"}])


def test_a_failed_setup_is_shown_and_stops_nothing(tmp_path, monkeypatch):
    ap = loaded()
    plan = {**RUN_PLAN, "setup": ["echo composer broke >&2; exit 4"]}
    verdict, text, *_ = run_it(ap, tmp_path, monkeypatch, plan, {})
    assert verdict == "skip" and "composer broke" in text and "exit 4" in text


def test_check_prints_why_test_first_could_not_run(tmp_path, monkeypatch):
    ap = loaded()
    repo, base = a_repo(tmp_path, "@true")
    io_dir = tmp_path / "io"
    io_dir.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("DX_BASE", base)
    monkeypatch.setattr(ap, "run_test_first", lambda *a, **k: ("skip", "its setup `composer install` failed"))
    with quiet() as said:
        assert ap.run_pre_pr(str(io_dir)) == 0
    assert "composer install` failed" in said.getvalue()


def test_a_test_first_past_the_deadline_is_deferred_to_verify(tmp_path, monkeypatch):
    ap = loaded()
    repo, base = a_repo(tmp_path, "@true")
    io_dir = tmp_path / "io"
    io_dir.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("DX_BASE", base)
    monkeypatch.setattr(ap, "run_test_first", lambda *a, **k: (ap.TIMEOUT, "ran out of time"))
    with quiet() as said:
        assert ap.run_pre_pr(str(io_dir)) == 0
    assert "it did not fail" in said.getvalue() and "after your step" in said.getvalue()
    monkeypatch.setenv("MODE", "fix")
    with quiet() as said:
        ap.run_pre_pr(str(io_dir))
    assert "once your commits are pushed" in said.getvalue() and "after your step" not in said.getvalue()
    head = git(repo, "rev-parse", "HEAD")
    mark = ap.read_mark(str(io_dir))
    assert mark["rc"] == ap.TIMEOUT
    assert ap.verify_needed([{"kind": "ready"}], True, mark, head)


def a_repo(tmp_path, recipe):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "Makefile").write_text(f"pre-pr:\n\t{recipe}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "chore: base")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "x").write_text("x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "feat: the change (C1)")
    return repo, base


def test_c1_check_fails_and_ready_refuses_on_a_failing_verdict(tmp_path, monkeypatch):
    ap = loaded()
    repo, base = a_repo(tmp_path, "@true")
    io_dir = tmp_path / "io"
    io_dir.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("DX_BASE", base)
    calls = []
    monkeypatch.setattr(ap, "run_test_first", lambda *a, **k: calls.append(a) or ("fail", "broken at the base"))
    with quiet():
        assert ap.run_pre_pr(str(io_dir)) != 0
    assert calls and calls[0][0] == base
    head = git(repo, "rev-parse", "HEAD")
    assert "Test first failed" in ap.pre_pr_refusal(True, ap.read_mark(str(io_dir)), head)
    assert "broken at the base" in (io_dir / ap.TEST_FIRST_NOTE).read_text()
    monkeypatch.setattr(ap, "run_test_first", lambda *a, **k: ("pass", ""))
    with quiet():
        assert ap.run_pre_pr(str(io_dir)) == 0
    assert ap.pre_pr_refusal(True, ap.read_mark(str(io_dir)), head) == ""


def test_check_runs_no_test_first_when_make_pre_pr_failed(tmp_path, monkeypatch):
    ap = loaded()
    repo, base = a_repo(tmp_path, "@exit 3")
    io_dir = tmp_path / "io"
    io_dir.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("DX_BASE", base)
    calls = []
    monkeypatch.setattr(ap, "run_test_first", lambda *a, **k: calls.append(a) or ("pass", ""))
    with quiet():
        assert ap.run_pre_pr(str(io_dir)) != 0
    assert not calls


def test_verify_fails_on_a_failing_verdict_and_keeps_what_it_said(tmp_path, monkeypatch):
    ap = loaded()
    repo, base = a_repo(tmp_path, "@echo checked")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("DX_BASE", base)
    out_dir, gh_out = tmp_path / "verify", tmp_path / "gh-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))
    monkeypatch.setattr(ap, "run_test_first", lambda *a, **k: ("fail", "the test errors at the base"))
    with quiet():
        ap.main(["verify", "run", str(out_dir)])
        ap.main(["verify", "result", str(out_dir)])
    assert "verdict=fail" in gh_out.read_text()
    assert "the test errors at the base" in (out_dir / ap.VERIFY_TAIL).read_text()



def test_verify_never_reads_a_test_first_failure_as_a_missing_command(tmp_path, monkeypatch):
    ap = loaded()
    repo, base = a_repo(tmp_path, "@echo checked")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("DX_BASE", base)
    out_dir, gh_out = tmp_path / "verify", tmp_path / "gh-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))
    monkeypatch.setattr(ap, "run_test_first", lambda *a, **k: ("fail", "sh: 1: wp: not found\nthe test errors at the base"))
    with quiet() as said:
        ap.main(["verify", "run", str(out_dir)])
        ap.main(["verify", "result", str(out_dir)])
    assert "verdict=fail" in gh_out.read_text()
    assert "Test first" in said.getvalue()


def test_the_prompt_says_check_runs_test_first():
    ap = loaded()
    pw = ap.prompt_work("o/r", "7", "8", "feat/7-x", "x", [("C1", "a", None)], False, notes=("wordpress-plugin", ()))
    assert "then the \"Test first\" check as the pull request runs it" in pw
