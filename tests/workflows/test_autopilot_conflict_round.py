"""A fix round on a pull request in conflict with main (#1292): the engine
merges main first and keeps both sides where both only added lines (C1);
a conflict it cannot resolve ends the round with a stop that names the
files and hunks (C2); a ready pull request whose check failed after main
moved gets a fix round from the sweep (C3). Each test fails at the base
(C4): no `merge-main`, no `conflict_left`, no `checks_failed` in the sweep."""
import importlib.util
import inspect
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "autopilot.py"
FLOWS = ROOT / ".github" / "workflows"
BOT = "dilux-bot[bot]"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1292", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load()


def need(ap, name, param=None):
    """At the base the helper, or its argument, is missing: an assertion
    says so, rather than an AttributeError or a TypeError (Test first)."""
    assert hasattr(ap, name), f"autopilot.py has no {name}"
    if param:
        assert param in inspect.signature(getattr(ap, name)).parameters, f"{name} takes no {param}"


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def repo_in_conflict(tmp_path, base, ours, theirs, name="notes.txt"):
    """A clone whose branch and `origin/main` changed `name` from `base`
    each its own way."""
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "t")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "commit.gpgsign", "false")
    (r / name).write_text(base, encoding="utf-8")
    (r / "other.txt").write_text("same\n", encoding="utf-8")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "base")
    git(r, "checkout", "-q", "-b", "fix/1-x")
    (r / name).write_text(ours, encoding="utf-8")
    git(r, "commit", "-q", "-am", "ours")
    git(r, "checkout", "-q", "main")
    (r / name).write_text(theirs, encoding="utf-8")
    git(r, "commit", "-q", "-am", "theirs")
    git(r, "update-ref", "refs/remotes/origin/main", "main")
    git(r, "checkout", "-q", "fix/1-x")
    return r


def merge_main(r, *extra):
    env = dict(os.environ, DX_BOT_LOGIN=BOT, DX_BOT_APP="dilux-bot")
    return subprocess.run(["python3", str(SCRIPT), "merge-main", "main", *extra], cwd=r, capture_output=True, text=True, env=env)


def work_step(sid):
    jobs = yaml.safe_load((FLOWS / "autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    return next(s for s in jobs["work"]["steps"] if s.get("id") == sid)


# C1 ------------------------------------------------------------------------


def test_c1_both_sides_added_lines_merge_commit_keeps_both(tmp_path):
    r = repo_in_conflict(tmp_path, "one\ntwo\n", "one\ntwo\nours-a\nours-b\n", "one\ntwo\ntheirs-a\n")
    out = merge_main(r)
    assert out.returncode == 0, out.stdout + out.stderr
    parents = git(r, "log", "-1", "--format=%P").split()
    assert len(parents) == 2
    assert git(r, "rev-parse", "origin/main").strip() in parents
    text = (r / "notes.txt").read_text(encoding="utf-8")
    assert text == "one\ntwo\nours-a\nours-b\ntheirs-a\n"
    for mark in ("<<<<<<<", "=======", ">>>>>>>", "|||||||"):
        assert mark not in text
    assert git(r, "status", "--porcelain") == ""
    assert git(r, "log", "-1", "--format=%s").strip() == "Merge origin/main"
    assert "Assisted-by:" in git(r, "log", "-1", "--format=%B")


def test_c1_a_clean_merge_and_one_already_in_are_merged_too(tmp_path):
    r = repo_in_conflict(tmp_path, "one\ntwo\nthree\n", "zero\none\ntwo\nthree\n", "one\ntwo\nthree\nfour\n")
    out = merge_main(r)
    assert out.returncode == 0, out.stdout + out.stderr
    assert (r / "notes.txt").read_text(encoding="utf-8") == "zero\none\ntwo\nthree\nfour\n"
    head = git(r, "rev-parse", "HEAD")
    again = merge_main(r)
    assert again.returncode == 0 and git(r, "rev-parse", "HEAD") == head


def test_c1_the_task_step_calls_merge_main():
    run = work_step("task")["run"]
    assert 'autopilot.py merge-main "$DEFAULT"' in run
    assert "git merge -q --no-edit" not in run


# C2 ------------------------------------------------------------------------


def test_c2_a_changed_line_is_left_listed_and_the_merge_aborted(tmp_path):
    r = repo_in_conflict(tmp_path, "one\ntwo\nthree\n", "one\nTWO-ours\nthree\n", "one\nTWO-theirs\nthree\n")
    head = git(r, "rev-parse", "HEAD")
    out = merge_main(r)
    assert out.returncode == 1, out.stdout + out.stderr
    left = json.loads(out.stdout)
    assert left == [{"path": "notes.txt", "hunks": [{"ours": [2, 2], "theirs": [2, 2], "base": [2, 2]}]}]
    # Aborted: the branch as it was, nothing half-merged.
    assert git(r, "rev-parse", "HEAD") == head
    assert git(r, "status", "--porcelain") == ""
    dry = merge_main(r, "--dry-run")
    assert dry.returncode == 1 and json.loads(dry.stdout) == left


@pytest.mark.parametrize("pushed", [False, True])
def test_c2_a_conflict_left_stops_whether_or_not_it_pushed(ap, pushed):
    need(ap, "end_verdict", "conflict_left")
    v = ap.end_verdict("fix", "8", False, False, 0, 0, False, 1, 5, pushed=pushed, conflict_left=True)
    assert v == "stopped"
    # A draft with every box ticked and green: stopped too, never ready.
    assert ap.end_verdict("continue", "8", True, False, 2, 2, False, 1, 5, prepr_passed=True, conflict_left=True) == "stopped"
    # Without it, as before.
    assert ap.end_verdict("fix", "8", False, False, 0, 0, False, 1, 5, pushed=pushed) == ("ready" if pushed else "silent")


def test_c2_the_stop_names_the_files_and_hunks(ap):
    need(ap, "conflict_stop_body")
    body = ap.conflict_stop_body([{"path": "src/a`b.php", "hunks": [{"ours": [12, 14], "theirs": [12, 12], "base": [12, 13]}]},
                                  {"path": "img.png", "hunks": []}], "https://github.com/o/r/actions/runs/55", "main")
    assert body.startswith(ap.STOP)
    assert "``src/a`b.php``" in body
    assert "12–14" in body and "12–13" in body
    assert "`img.png`" in body
    assert "https://github.com/o/r/actions/runs/55" in body
    assert "origin/main" in body
    # Capped, whatever the branch holds.
    many = [{"path": f"f{i}.txt", "hunks": [{"ours": [1, 1], "theirs": [1, 1], "base": [1, 1]}] * 50} for i in range(200)]
    assert len(ap.conflict_stop_body(many, "", "main")) < 6000


def end_rule(tmp_path, monkeypatch, ap, contains, conflicts=True):
    """`end` on issue #7's ready pull request #8 after a fix round that
    started in conflict and pushed: its comments, as gh was asked."""
    fx = tmp_path / "fx"
    fx.mkdir()
    out = tmp_path / ".dx-out"
    out.mkdir()
    left = [{"path": "notes.txt", "hunks": [{"ours": [2, 2], "theirs": [2, 3], "base": [2, 2]}]}]
    if conflicts:
        (out / "conflicts.json").write_text(json.dumps(left), encoding="utf-8")
    for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("NUMBER", "7"), ("PR", "8"), ("MODE", "fix"), ("RUNS", "2"),
                 ("RUN_URL", "https://github.com/o/r/actions/runs/55"), ("RUNNER_TEMP", str(tmp_path)), ("GITHUB_RUN_ID", "55"),
                 ("GITHUB_RUN_ATTEMPT", "1"), ("WORK_RESULT", "success"), ("AGENT_OUTCOME", "success"), ("HEAD_BEFORE", "b" * 40),
                 ("CONFLICTED", "true"), ("MAIN_AT", "c" * 40), ("CONFLICTS_FILE", str(out / "conflicts.json")), ("DEFAULT", "main"),
                 ("GITHUB_OUTPUT", str(tmp_path / "out.txt"))):
        monkeypatch.setenv(k, v)
    for k in ("DX_IO", "REPO_AUTONOMY", "PREPR", "WHY", "HELD", "CORE", "REFUSED", "WORK_LOG", "BRANCH", "FAILED", "STARTED", "WORK_OUTCOME",
              "PREPR_PASSED", "SPEC_RESULT", "SPEC_AGENT", "VERIFY_RESULT", "VERIFY_VERDICT", "PREPR_TAIL", "CHECK_LOG"):
        monkeypatch.delenv(k, raising=False)
    ap.set_board("o/r", 8, "pr", runs=[{"n": 1, "free": False}, {"n": 2, "free": False}])
    calls = []

    def fake_gh(*args, input_text=None):
        a = [str(x) for x in args]
        calls.append(a)
        if a[:2] == ["pr", "view"] and "comments" in a:
            return json.dumps({"comments": []})
        if a[:2] == ["issue", "view"]:
            return json.dumps({"body": "", "labels": [{"name": "accepted"}], "comments": []})
        if a[:2] == ["pr", "view"]:
            return json.dumps({"body": "- [x] **C1** x\n", "isDraft": False, "headRefOid": "a" * 40, "headRefName": "fix/7-x"})
        if a[:1] == ["api"] and "/compare/" in a[1]:
            return "ahead\n" if contains else "diverged\n"
        if a[:1] == ["api"] and a[1].endswith("/jobs"):
            return json.dumps({"jobs": []})
        return ""

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
    ap.main(["end"])
    return calls, (tmp_path / "out.txt").read_text(encoding="utf-8")


def test_c2_the_end_rule_posts_the_conflict_stop(tmp_path, monkeypatch, ap):
    calls, said = end_rule(tmp_path, monkeypatch, ap, contains=False)
    assert "verdict=stopped" in said
    bodies = [c[c.index("--body") + 1] for c in calls if c[:2] == ["pr", "comment"]]
    assert len(bodies) == 1 and "`notes.txt`" in bodies[0] and "2–3" in bodies[0]
    assert ["pr", "edit", "8", "--repo", "o/r", "--add-label", "needs-human"] in calls


def test_c2_main_merged_in_the_end_rule_says_ready(tmp_path, monkeypatch, ap):
    calls, said = end_rule(tmp_path, monkeypatch, ap, contains=True)
    assert "verdict=ready" in said
    assert not [c for c in calls if c[:2] == ["pr", "comment"]]
    # It was asked: the head holds main as the work saw it.
    assert [c for c in calls if c[:1] == ["api"] and c[1] == f"repos/o/r/compare/{'c' * 40}...{'a' * 40}"]


def test_c2_the_workflow_hands_the_conflict_to_the_end():
    flow = yaml.safe_load((FLOWS / "autopilot.yml").read_text(encoding="utf-8"))
    jobs = flow["jobs"]
    run = work_step("task")["run"]
    assert "conflicted=true" in run and 'main=$(git rev-parse "origin/$DEFAULT")' in run
    assert jobs["work"]["outputs"]["conflicted"] == "${{ steps.task.outputs.conflicted }}"
    assert jobs["work"]["outputs"]["main"] == "${{ steps.task.outputs.main }}"
    env = next(s for s in jobs["apply"]["steps"] if s.get("id") == "end")["env"]
    assert env["CONFLICTED"] == "${{ needs.work.outputs.conflicted }}"
    assert env["MAIN_AT"] == "${{ needs.work.outputs.main }}"
    assert env["CONFLICTS_FILE"] == ".dx-out/conflicts.json"


# C3 ------------------------------------------------------------------------

READY = {"number": 8, "isDraft": False, "mergeStateStatus": "BLOCKED", "labels": [{"name": "autopilot"}], "headRefOid": "a" * 40,
         "author": {"login": BOT}}


def test_c3_a_red_check_after_main_moved_starts_a_fix_round(ap):
    need(ap, "sweep_step", "main_moved")
    what, why = ap.sweep_step(READY, [], checks_failed=True, main_moved=True)
    assert what == "continue", why
    # Main did not move: the pipeline's own round has it (#741).
    assert ap.sweep_step(READY, [], checks_failed=True, main_moved=False)[0] == ""
    # Nothing failed: nothing to do.
    assert ap.sweep_step(READY, [], checks_failed=False, main_moved=True)[0] == ""
    # A wait stays a wait.
    held = dict(READY, labels=[{"name": "autopilot"}, {"name": "needs-human"}])
    assert ap.sweep_step(held, [], checks_failed=True, main_moved=True)[0] == ""
    assert ap.sweep_step(READY, ["autopilot:continue"], checks_failed=True, main_moved=True)[0] == ""


def test_c3_the_gates_that_count_are_the_fix_rounds_not_the_review(ap):
    need(ap, "failed_gates")
    jobs = [{"name": "test-first / test-first", "conclusion": "failure"}, {"name": "review / review", "conclusion": "failure"},
            {"name": "Plugin Check", "conclusion": "failure"}]
    assert [j["name"] for j in ap.failed_gates(jobs)] == ["test-first / test-first"]
    assert ap.failed_gates([{"name": "review / review", "conclusion": "failure"}]) == []


def test_c3_the_sweep_command_reads_both(monkeypatch, ap):
    monkeypatch.setattr(ap, "red_closed_of", lambda *a, **k: False)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps({"pr": READY, "issue_labels": [], "checks_failed": True, "main_moved": True})))
    printed = []
    monkeypatch.setattr("builtins.print", lambda *a, **k: printed.append(" ".join(map(str, a))))
    assert ap.main(["sweep"]) == 0
    assert printed[-1].startswith("continue\t")


def test_c3_the_sweep_workflow_passes_both_and_counts_the_round():
    sweep = yaml.safe_load((FLOWS / "autopilot-sweep.yml").read_text(encoding="utf-8"))
    run = next(s for s in sweep["jobs"]["sweep"]["steps"] if s.get("name") == "Bring each one in step")["run"]
    assert "autopilot.py head-gates-failed" in run
    assert "/compare/" in run
    assert "--argjson failed \"$checks_failed\" --argjson moved \"$main_moved\"" in run
    assert "checks_failed: $failed, main_moved: $moved" in run
    # Not free: a round of an agent, counted as any (no `catchup`).
    assert 'catchup=true' in run and '[ "$free" = true ]' in run


def test_c3_the_continue_runs_it_as_a_fix_round_from_the_failed_jobs(ap):
    jobs = yaml.safe_load((FLOWS / "autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    what = next(s for s in jobs["prep"]["steps"] if s.get("id") == "what")["run"]
    assert "autopilot.py head-gates-failed" in what
    assert "checks_failed: $checks_failed" in what
    task = next(s for s in jobs["prep"]["steps"] if s.get("id") == "task")
    assert task["env"]["CHECKS_AT_HEAD"] == "${{ steps.what.outputs.checks_failed }}"
    state = {"issue": {"state": "OPEN", "labels": []}, "lane": "checked below", "runs": 0,
             "pr": {"author_is_bot": True, "draft": False, "head": "a" * 40, "merge": "blocked", "record": None, "labels": ["autopilot"],
                    "body": "", "answered": False, "workflows": None, "checks_failed": True}}
    assert ap.next_step(state)["as"] == "fix"


def test_c3_a_fix_round_at_the_head_reads_the_heads_failed_jobs(monkeypatch, ap):
    monkeypatch.setenv("GITHUB_RUN_ID", "55")
    monkeypatch.setenv("CHECKS_AT_HEAD", "true")
    monkeypatch.setattr(ap, "head_failed_jobs", lambda repo, head: [{"id": 3, "name": "test-first / test-first", "conclusion": "failure"}])
    monkeypatch.setattr(ap, "run_jobs", lambda repo, run: [])
    monkeypatch.setattr(ap, "issue_comments", lambda repo, pr: [])
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"headRefOid": "a" * 40})
    assert [j["id"] for j in ap.failed_checks_of("o/r", "8")] == [3]


def test_1308_c4_the_stop_asks_for_an_answer_in_words_never_a_step_on_the_branch(ap):
    """#1308 C4: a hunk the round could not resolve outside the workflows:
    the stop names the files and line ranges, asks how each hunk should end,
    in words, for the next round, and asks nobody to merge, rebase or
    resolve on the branch, or to take the pull request over."""
    need(ap, "conflict_stop_body")
    body = ap.conflict_stop_body([{"path": "src/a.php", "hunks": [{"ours": [12, 14], "theirs": [12, 12], "base": [12, 13]}]}],
                                 "https://github.com/o/r/actions/runs/55", "main")
    assert "`src/a.php`" in body and "12–14" in body
    nxt = [line for line in body.splitlines() if line.startswith("**Next:**")]
    assert len(nxt) == 1 and "in words" in nxt[0] and "next round" in nxt[0], nxt
    for banned in ("Merge `origin/main`", "rebase", "Rebase", "resolve these hunks", "take the pull request over", "by hand"):
        assert banned not in body, banned
    assert not re.search(r"(?:^|[.:!]\s+|\*\*Next:\*\*\s*)(?:Merge|Rebase|Resolve|Take)\b", body, re.M)
