"""The auto-merge's merge method (#1267): read from the base branch's rules
or the repository's settings by scripts/merge-method.py, never left out;
when it cannot be read, no merge is tried and the pull request's board says
it waits on a person; a merge that fails is named on the board, and the
waiting view reads it ahead of "checks running". `gh` is a fake on PATH
that logs its calls and answers from files; the board is receipts.py's
fixture (RECEIPTS_FIXTURE)."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "merge-method.py"
WORKFLOW = ROOT / ".github" / "workflows" / "auto-merge.yml"
HEAD = "a" * 40

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["FAKE_GH"]
args = sys.argv[1:]
with open(os.path.join(d, "calls.jsonl"), "a") as f:
    f.write(json.dumps(args) + "\n")
def answer(name):
    p = os.path.join(d, name)
    if os.path.exists(p + ".fail"):
        sys.stderr.write(open(p + ".fail").read())
        sys.exit(1)
    if os.path.exists(p):
        sys.stdout.write(open(p).read())
        sys.exit(0)
    sys.stderr.write("gh: Not Found (HTTP 404)\n")
    sys.exit(1)
if args[:2] == ["pr", "merge"]:
    answer("merge")
if args[:1] == ["api"]:
    path = next(a for a in args[1:] if not a.startswith("-") and a.startswith("repos/"))
    answer("rules" if "/rules/branches/" in path else "settings")
sys.stderr.write("fake gh: unexpected call\n")
sys.exit(1)
'''


def fake(tmp_path, rules=None, rules_fail=None, settings=None, merge_fail=None):
    gh = tmp_path / "gh-dir"
    gh.mkdir()
    (gh / "gh").write_text(FAKE_GH)
    (gh / "gh").chmod(0o755)
    if rules is not None:
        (gh / "rules").write_text("".join(json.dumps(r) + "\n" for r in rules))
    if rules_fail is not None:
        (gh / "rules.fail").write_text(rules_fail)
    if settings is not None:
        (gh / "settings").write_text(json.dumps(settings))
    (gh / "merge").write_text("")
    if merge_fail is not None:
        (gh / "merge.fail").write_text(merge_fail)
    fixture = tmp_path / "receipts"
    fixture.mkdir()
    return gh, fixture


def run_merge(gh, fixture):
    env = dict(os.environ, PATH=f"{gh}{os.pathsep}{os.environ['PATH']}", FAKE_GH=str(gh), RECEIPTS_FIXTURE=str(fixture),
               GITHUB_REPOSITORY="o/r", PR="12", HEAD=HEAD, BODY="the body", BASE_REF="main", GH_TOKEN="x")
    return subprocess.run([sys.executable, str(SCRIPT), "merge"], env=env, capture_output=True, text=True)


def calls(gh):
    path = gh / "calls.jsonl"
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


def merges(gh):
    return [c for c in calls(gh) if c[:2] == ["pr", "merge"]]


def test_a_ruleset_that_allows_only_squash_merges_with_squash(tmp_path):
    gh, fixture = fake(tmp_path, rules=[{"type": "pull_request", "parameters": {"allowed_merge_methods": ["squash"]}}])
    r = run_merge(gh, fixture)
    assert r.returncode == 0, r.stdout + r.stderr
    assert merges(gh) == [["pr", "merge", "12", "--repo", "o/r", "--auto", "--squash", "--match-head-commit", HEAD, "--body", "the body"]]


def test_a_merge_queue_holds_the_method(tmp_path):
    gh, fixture = fake(tmp_path, rules=[{"type": "merge_queue", "parameters": {"merge_method": "SQUASH"}},
                                        {"type": "pull_request", "parameters": {"allowed_merge_methods": ["squash"]}}])
    r = run_merge(gh, fixture)
    assert r.returncode == 0, r.stdout + r.stderr
    assert merges(gh) == [["pr", "merge", "12", "--repo", "o/r", "--auto", "--match-head-commit", HEAD, "--body", "the body"]]


def test_with_no_rule_the_settings_give_it(tmp_path):
    gh, fixture = fake(tmp_path, rules=[], settings={"allow_squash_merge": False, "allow_merge_commit": False, "allow_rebase_merge": True})
    r = run_merge(gh, fixture)
    assert r.returncode == 0, r.stdout + r.stderr
    assert merges(gh)[0][6] == "--rebase"


def test_every_auto_merge_of_the_workflow_goes_through_the_script():
    text = WORKFLOW.read_text(encoding="utf-8")
    lines = [l for l in text.splitlines() if "gh pr merge" in l and "--disable-auto" not in l and not l.strip().startswith("#")]
    assert lines == []
    calls_ = [l for l in text.splitlines() if "merge-method.py\" merge" in l]
    assert len(calls_) == 5
    assert all(re.search(r'\bHEAD="\$HEAD(_SHA)?"', l) for l in calls_)
    assert "METHOD:" not in text


def board(fixture):
    """The pull request's board state, as receipts.py reads it."""
    env = dict(os.environ, RECEIPTS_FIXTURE=str(fixture), GITHUB_REPOSITORY="o/r", NUMBER="12", ITEM="pr")
    env.pop("BODY", None)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "receipts.py"), "state", "get"], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout or "{}") or {}


def load_waiting(monkeypatch, state):
    import importlib.util
    spec = importlib.util.spec_from_file_location("waiting_1267", ROOT / "scripts" / "waiting.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "board_of", lambda item, read_all=None: (dict(state) if item.get("number") == 12 else {}, True))
    return mod


def pending_pr(head=HEAD):
    return {"number": 12, "isDraft": False, "author": {"login": "someone"}, "labels": {"nodes": []},
            "closingIssuesReferences": {"nodes": []}, "reviewThreads": {"nodes": []},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": "PENDING"}}}]}}


def test_a_method_that_cannot_be_read_merges_nothing_and_waits_on_a_person(tmp_path, monkeypatch):
    gh, fixture = fake(tmp_path, rules_fail="gh: Resource not accessible by integration (HTTP 403)\n")
    r = run_merge(gh, fixture)
    assert merges(gh) == []
    assert "could not be read" in r.stdout
    state = board(fixture)
    assert state.get("merge_failed_head") == HEAD
    assert str(state.get("merge_failed", "")).startswith("the merge waits on a person: ")
    assert "rules could not be read" in state["merge_failed"]
    waiting = load_waiting(monkeypatch, state)
    assert waiting.blocker(pending_pr()) == (state["merge_failed"], waiting.MAINTAINER)


def test_the_waiting_board_is_written_after_the_merge_decision():
    import yaml
    for name in ("org-pull-request.yml", "pull-request-engine.yml"):
        job = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))["jobs"]["waiting"]
        assert "auto-merge" in job["needs"] and "review" in job["needs"], name
        assert job["if"].startswith("always()"), name


def test_a_merge_that_fails_is_named_on_the_board_instead_of_checks_running(tmp_path, monkeypatch):
    gh, fixture = fake(tmp_path, rules=[{"type": "pull_request", "parameters": {"allowed_merge_methods": ["squash"]}}],
                       merge_fail="GraphQL: Merge method merge commits are not allowed on this repository (enablePullRequestAutoMerge)\nmore\n")
    r = run_merge(gh, fixture)
    assert r.returncode != 0
    assert len(merges(gh)) == 1
    state = board(fixture)
    assert state.get("merge_failed_head") == HEAD
    assert state.get("merge_failed") == "the merge failed: GraphQL: Merge method merge commits are not allowed on this repository (enablePullRequestAutoMerge)"
    assert "::error::" in r.stdout
    waiting = load_waiting(monkeypatch, state)
    assert waiting.blocker(pending_pr()) == (state["merge_failed"], waiting.MAINTAINER)
    assert waiting.blocker(pending_pr(head="b" * 40)) == ("checks running", waiting.CHECKS)


def test_a_merge_that_succeeds_clears_the_failure(tmp_path):
    gh, fixture = fake(tmp_path, rules=[{"type": "pull_request", "parameters": {"allowed_merge_methods": ["squash"]}}],
                       merge_fail="gh: Something went wrong\n")
    assert run_merge(gh, fixture).returncode != 0
    assert board(fixture).get("merge_failed")
    (gh / "merge.fail").unlink()
    assert run_merge(gh, fixture).returncode == 0
    state = board(fixture)
    assert "merge_failed" not in state and "merge_failed_head" not in state


def test_the_workflow_reads_contents_raw_and_decodes_nothing():
    """The decode behind "base64: error: invalid input": `--jq .content`
    prints line-wrapped base64, or an error body on a 404. Every contents
    read of auto-merge.yml asks for the raw file instead."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "base64 -d" not in text and "--jq .content" not in text
    reads = [l for l in text.splitlines() if re.search(r"gh api [^|]*/contents/", l)]
    assert len(reads) >= 5
    assert all('-H "Accept: application/vnd.github.raw"' in l for l in reads), reads
