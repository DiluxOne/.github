"""#1363 C2: a blocker in another repository of the organisation. When it
closes as completed, the issue that waited starts.

The blocker's repository is kept when the relation is read (its
`repository_url`), it is read with the second, read-only token
(DEPS_TOKEN) that autopilot.yml mints for the repositories the relation
names, and the triage's `unblock` job of the blocker's repository asks for
the sweep of the dependent's."""
import json
import os
import subprocess
import sys

from steps import ROOT, run, step, workflow

AUTOPILOT = ROOT / "scripts" / "autopilot.py"
DEPENDS = ROOT / "scripts" / "depends.py"


def api(state, reason=None):
    blocker = {"number": 7, "state": state, "state_reason": reason, "repository_url": "https://api.github.com/repos/o/x"}
    return {
        "repos/o/r": {"private": False}, "repos/o/x": {"private": False},
        "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [blocker],
        "repos/o/x/issues/7": blocker, "repos/o/x/issues/7/sub_issues?per_page=100": [],
    }


def call(tmp_path, script, args, fixture, **env):
    path = tmp_path / "api.json"
    path.write_text(json.dumps(fixture), encoding="utf-8")
    full = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", DX_API_FIXTURE=str(path),
                RECEIPTS_FIXTURE=str(tmp_path / "receipts"), **env)
    return subprocess.run([sys.executable, str(script)] + args, env=full, capture_output=True, text=True)


def next_step(blocked):
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": blocked}, "repo": "o/r",
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    out = subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    return json.loads(out.stdout)


def test_an_open_blocker_of_another_repository_holds_it(tmp_path):
    out = call(tmp_path, AUTOPILOT, ["blockers"], api("open"))
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert [e["ref"] for e in got] == ["o/x#7"]
    step_ = next_step(got)
    assert (step_["action"], step_["who"]) == ("wait", "o/x#7")
    assert "https://github.com/o/x/issues/7" in step_["why"]


def test_it_closed_as_completed_starts_it(tmp_path):
    out = call(tmp_path, AUTOPILOT, ["blockers"], api("closed", "completed"))
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == []
    assert next_step([])["action"] == "spec"


def test_its_repository_is_named_for_the_second_token(tmp_path):
    out = call(tmp_path, DEPENDS, ["repos"], api("open"))
    assert (out.returncode, out.stdout.strip()) == (0, "x")
    # The token: issues read alone, for those repositories, for the start's step.
    steps = workflow("autopilot.yml")["jobs"]["prep"]["steps"]
    tok = next(s for s in steps if s.get("id") == "deptoken")
    assert tok["with"]["repositories"] == "${{ steps.deprepos.outputs.names }}"
    assert {k for k in tok["with"] if k.startswith("permission-")} == {"permission-issues", "permission-pull-requests"}
    assert all(v == "read" for k, v in tok["with"].items() if k.startswith("permission-"))
    may = next(s for s in steps if s.get("name") == "May it start")
    assert may["env"]["DEPS_TOKEN"] == "${{ steps.deptoken.outputs.token }}"


def test_the_other_repository_is_read_with_the_second_token(tmp_path):
    """Without a fixture, depends.py calls gh: the blocker's repository
    with DEPS_TOKEN, the issue's own with GH_TOKEN."""
    bin_dir, log = tmp_path / "bin", tmp_path / "log"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text('#!/bin/bash\necho "$GH_TOKEN $*" >> "%s"\n'
                                'case "$*" in *blocked_by*) echo \'[{"number": 7, "state": "open", "repository_url": "https://api.github.com/repos/o/x"}]\' ;;'
                                ' *) echo \'{"private": false, "state": "open"}\' ;; esac\n' % log)
    (bin_dir / "gh").chmod(0o755)
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", GH_TOKEN="home", DEPS_TOKEN="deps",
               PATH=f"{bin_dir}:{os.environ['PATH']}", RECEIPTS_FIXTURE=str(tmp_path / "receipts"))
    env.pop("DX_API_FIXTURE", None)
    out = subprocess.run([sys.executable, str(DEPENDS), "blockers"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    calls = log.read_text().splitlines()
    assert any(c.startswith("home ") and "repos/o/r/issues/5/dependencies" in c for c in calls), calls
    assert any(c.startswith("deps ") and "repos/o/x/issues/7" in c for c in calls), calls
    assert not any(c.startswith("home ") and "repos/o/x" in c for c in calls), calls


GH = r"""
case "$*" in
  *"issues/7/dependencies/blocking"*) printf 'o/r#5\nz/y#1\n' ;;
esac
"""


def test_its_close_asks_for_the_sweep_of_the_other_repository(tmp_path):
    s = step("issue-triage.yml", "unblocked", job="unblock")
    ran = run(s, tmp_path, stubs={"gh": GH}, env={"GH_TOKEN": "t", "NUMBER": "7", "GITHUB_REPOSITORY": "o/x"})
    assert ran.code == 0, ran.stdout + ran.stderr
    # Outside the organisation, nothing is asked for.
    assert ran.output.get("start", "").split() == ["o/r#5"], ran.stdout
    d = step("issue-triage.yml", "Ask for the sweep of what it unblocked", job="unblock")
    ran = run(d, tmp_path / "d", stubs={"gh": ""}, env={"GH_TOKEN": "t", "REPO": "o/x", "START": "o/r#5",
                                                        "WORKFLOW_REF": "o/x/.github/workflows/issues.yml@refs/heads/main"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ["workflow", "run", "autopilot-sweep.yml", "--repo", "o/.github", "--ref", "main", "-f", "repo=o/r", "-f", "number=5"] in ran.of("gh")
