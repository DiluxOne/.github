"""#1363 C1: A, B blocked by A and C blocked by B, accepted at once. When A
closes as completed, B starts with no person's step, and C does not until
B closes.

The relation is GitHub's alone (`blocked_by`), read and judged by
scripts/depends.py through `autopilot.py blockers`, with GitHub's API
stood in for by DX_API_FIXTURE; next-step decides the start on what it
returns, and the triage's `unblock` job asks for the sweep of B alone."""
import json
import os
import subprocess
import sys

from accepted_fx import graphql_case, person_issue, seal, write_issues
from steps import ROOT, run, step

AUTOPILOT = ROOT / "scripts" / "autopilot.py"


def issue(n, state="open", reason=None):
    return {"number": n, "state": state, "state_reason": reason, "repository_url": "https://api.github.com/repos/o/r", "id": 1000 + n}


def api(a_state, a_reason=None, b_state="open", b_reason=None):
    a, b = issue(1, a_state, a_reason), issue(2, b_state, b_reason)
    return {
        "repos/o/r": {"private": False},
        "repos/o/r/issues/1": a, "repos/o/r/issues/2": b, "repos/o/r/issues/3": issue(3),
        "repos/o/r/issues/2/dependencies/blocked_by?per_page=100": [a],
        "repos/o/r/issues/3/dependencies/blocked_by?per_page=100": [b],
        "repos/o/r/issues/1/sub_issues?per_page=100": [], "repos/o/r/issues/2/sub_issues?per_page=100": [],
    }


def blockers(tmp_path, fixture, number):
    path = tmp_path / f"api-{number}.json"
    path.write_text(json.dumps(fixture), encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER=str(number), DX_API_FIXTURE=str(path),
               RECEIPTS_FIXTURE=str(tmp_path / "receipts"))
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def next_step(blocked):
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": blocked}, "repo": "o/r",
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    out = subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_while_a_is_open_b_and_c_wait(tmp_path):
    b = blockers(tmp_path, api("open"), 2)
    assert [e["ref"] for e in b] == ["o/r#1"]
    step_ = next_step(b)
    assert (step_["action"], step_["for"], step_["who"]) == ("wait", "dependency", "#1")
    assert "https://github.com/o/r/issues/1" in step_["why"]
    assert next_step(blockers(tmp_path, api("open"), 3))["action"] == "wait"


def test_a_closed_starts_b_and_c_still_waits_for_b(tmp_path):
    fx = api("closed", "completed")
    assert blockers(tmp_path, fx, 2) == []
    assert next_step([])["action"] == "spec"
    c = blockers(tmp_path, fx, 3)
    assert [e["ref"] for e in c] == ["o/r#2"]
    assert next_step(c)["action"] == "wait"
    # B closes as completed: C starts.
    assert blockers(tmp_path, api("closed", "completed", "closed", "completed"), 3) == []


GH = r"""
case "$*" in
  *"issues/1/dependencies/blocking"*) printf 'o/r#2\n' ;;
{graphql}esac
"""


def test_a_closing_asks_for_the_sweep_of_b_alone(tmp_path):
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(api("closed", "completed")), encoding="utf-8")
    s = step("issue-triage.yml", "unblocked", job="unblock")
    # #1438: #2 is accepted by the one predicate (a person's `accepted`, its seal).
    seal(tmp_path / "receipts", 2)
    gh = GH.replace("{graphql}", graphql_case(write_issues(tmp_path / "gql", {2: person_issue(2)})))
    ran = run(s, tmp_path, stubs={"gh": gh}, env={"GH_TOKEN": "t", "NUMBER": "1", "GITHUB_REPOSITORY": "o/r", "DX_API_FIXTURE": str(fx),
                                                  "RECEIPTS_FIXTURE": str(tmp_path / "receipts")})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output.get("start", "").split() == ["o/r#2"], ran.stdout + ran.stderr
    d = step("issue-triage.yml", "Ask for the sweep of what it unblocked", job="unblock")
    ran = run(d, tmp_path / "d", stubs={"gh": ""}, env={"GH_TOKEN": "t", "REPO": "o/r", "START": "o/r#2",
                                                        "WORKFLOW_REF": "o/r/.github/workflows/issues.yml@refs/heads/main"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ["workflow", "run", "autopilot-sweep.yml", "--repo", "o/.github", "--ref", "main", "-f", "repo=o/r", "-f", "number=2"] in ran.of("gh")
