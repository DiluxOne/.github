"""#1438: one predicate of acceptance, read by every path that starts or
resumes work (the triage's `unblock` and `edit-start`, the sweep's core
queue and its missed start): `autopilot.py accepted`, whose pure core is
`acceptance(lane, why, seal)`. An issue is accepted when which_lane gives it
a lane (a person's `accepted`, a lane autonomy.lane_accepts verifies, its
parent for the delegated lane, an own-Bug seal) and its seal matches; a
delegated sub-issue still unsealed is accepted too (nothing seals it before
its first run). No path reads the retired `accepted-by:policy`.

Driven through the workflows' steps with a stub `gh` (tests/workflows/
steps.py) and the receipts' fixture."""
import importlib.util
import json
import os
import subprocess
import sys

from accepted_fx import graphql_case, person_issue, seal, sub_issue, write_issues
from steps import ROOT, run, step

TRIAGE = "issue-triage.yml"
AUTOPILOT = ROOT / "scripts" / "autopilot.py"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_one_predicate", AUTOPILOT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def accepted(tmp_path, number, issues, sealed=()):
    """`autopilot.py accepted` for NUMBER, with ISSUES ({n: issue}) read
    through a stub gh and SEALED the issues whose PRD is sealed."""
    fx = tmp_path / "fx"
    fx.mkdir(parents=True, exist_ok=True)
    for n in sealed:
        seal(fx, n)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / "gh").write_text('#!/bin/bash\ncase "$*" in\n' + graphql_case(write_issues(tmp_path, issues)) + "  *) exit 1 ;;\nesac\n")
    (bin_dir / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_"))}
    env.update(PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", GITHUB_REPOSITORY="o/r", NUMBER=str(number), RECEIPTS_FIXTURE=str(fx))
    return subprocess.run([sys.executable, str(AUTOPILOT), "accepted"], env=env, capture_output=True, text=True, timeout=60)


# --- C1: a delegated sub-issue blocked by an open issue starts once the
# blocker closes as completed, with no person's step.

def test_c1_acceptance_takes_a_delegated_sub_issue_unsealed():
    ap = autopilot()
    assert ap.acceptance("delegated", "a sub-issue of o/r#1", "unsealed")[0] is True
    assert ap.acceptance("delegated", "a sub-issue of o/r#1", "match")[0] is True
    # Any other lane needs its seal to match; a changed PRD is no acceptance.
    assert ap.acceptance("human-issue", "a person accepted it", "unsealed")[0] is False
    assert ap.acceptance("delegated", "a sub-issue of o/r#1", "changed")[0] is False
    assert ap.acceptance("human-issue", "a person accepted it", "")[0] is False
    assert ap.acceptance("human-issue", "a person accepted it", "match")[0] is True
    ok, why = ap.acceptance(None, "nobody accepted it", "match")
    assert ok is False and "nobody accepted it" in why


def test_c1_the_command_accepts_a_sub_issue_through_its_parent(tmp_path):
    done = accepted(tmp_path / "sub", 5, {5: sub_issue(5)})
    assert done.returncode == 0, done.stdout + done.stderr
    assert "delegated" in done.stdout
    # A person's issue, sealed, is accepted; unsealed it is not yet.
    assert accepted(tmp_path / "p", 6, {6: person_issue(6)}, sealed=[6]).returncode == 0
    assert accepted(tmp_path / "u", 6, {6: person_issue(6)}).returncode == 1
    # An issue with no `accepted`, no lane and no parent is not.
    none = accepted(tmp_path / "n", 8, {8: person_issue(8, labels=())}, sealed=[8])
    assert none.returncode == 1, none.stdout + none.stderr
    # One that cannot be read is neither.
    assert accepted(tmp_path / "x", 9, {}).returncode == 2


def test_c1_the_unblock_step_starts_a_delegated_sub_issue(tmp_path):
    files = write_issues(tmp_path, {5: sub_issue(5)})
    gh = ('case "$*" in\n' + graphql_case(files) +
          '  *"issues/7/dependencies/blocking"*) echo \'o/r#5\' ;;\n'
          "esac\n")
    api = {"repos/o/r": {"private": False},
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [{"number": 7, "state": "closed", "state_reason": "completed"}],
           "repos/o/r/issues/7": {"number": 7, "state": "closed", "state_reason": "completed"},
           "repos/o/r/issues/7/sub_issues?per_page=100": []}
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(api), encoding="utf-8")
    ran = run(step(TRIAGE, "unblocked", job="unblock"), tmp_path / "run", stubs={"gh": gh},
              env={"GH_TOKEN": "t", "NUMBER": "7", "DX_BOT_APP": "dilux-bot", "GITHUB_REPOSITORY": "o/r",
                   "DX_API_FIXTURE": str(fx), "RECEIPTS_FIXTURE": str(tmp_path / "receipts")})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output.get("start", "").split() == ["o/r#5"], ran.stdout + ran.stderr


def test_c1_the_edit_start_reads_the_predicate_not_labels():
    import yaml
    job = yaml.safe_load((ROOT / ".github" / "workflows" / TRIAGE).read_text(encoding="utf-8"))["jobs"]["edit-start"]
    assert "labels.*.name, 'accepted'" not in job["if"]
    assert "lane:release" in job["if"] and "edited" in job["if"]
    assert "autopilot.py accepted" in step(TRIAGE, "step", job="edit-start")["run"]
