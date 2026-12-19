"""#1347 C3: an accepted issue with an open dependency waits for it, and
when the dependency closes as completed the autopilot starts it with no
person's step: the triage's `unblock` job finds the accepted issue it
blocked, sees no other open blocker, and asks for the sweep, whose start
pass starts it because next-step answers a start once nothing blocks it.

Driven through the workflow's steps with a stub `gh`, and next-step on the
state the sweep's start pass builds."""
import json
import subprocess
import sys

from steps import ROOT, run, step, workflow

TRIAGE = "issue-triage.yml"
AUTOPILOT = ROOT / "scripts" / "autopilot.py"

# #7 just closed; it blocked #5, accepted, which nothing else blocks now.
GH = r"""
case "$*" in
  "api repos/o/r/issues/7/dependencies/blocking --jq .[] | select(.state == \"open\") | .number") echo 5 ;;
  "api repos/o/r/issues/5 --jq [.labels[].name] | join(\",\")") echo "accepted,type:feature" ;;
  "api repos/o/r/issues/5/dependencies/blocked_by --jq [.[] | {number, state}]") echo '[{"number": 7, "state": "closed"}]' ;;
  *"repos/o/r/issues/5/comments"*) echo '[[]]' ;;
esac
"""


def next_step(state):
    out = subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_an_open_dependency_holds_the_start():
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": [7]}, "repo": "o/r",
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    step_ = next_step(state)
    assert (step_["action"], step_["for"], step_["who"]) == ("wait", "dependency", "#7")
    assert "https://github.com/o/r/issues/7" in step_["why"]
    # Once it closed, nothing blocks it: next-step starts it.
    assert next_step({**state, "issue": {**state["issue"], "blocked_by": []}})["action"] == "spec"


def test_the_dependency_closing_asks_for_the_sweep(tmp_path):
    s = step(TRIAGE, "unblocked", job="unblock")
    ran = run(s, tmp_path, stubs={"gh": GH}, env={"GH_TOKEN": "t", "NUMBER": "7", "DX_BOT_APP": "dilux-bot",
                                                  "RECEIPTS_FIXTURE": str(tmp_path / "receipts")})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output.get("start", "").split() == ["5"], ran.stdout
    d = step(TRIAGE, "Ask for the sweep of what it unblocked", job="unblock")
    ran = run(d, tmp_path / "d", stubs={"gh": ""}, env={"GH_TOKEN": "t", "REPO": "o/r", "START": "5",
                                                        "WORKFLOW_REF": "o/r/.github/workflows/issues.yml@refs/heads/main"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ["workflow", "run", "autopilot-sweep.yml", "--repo", "o/.github", "--ref", "main", "-f", "repo=o/r", "-f", "number=5"] in ran.of("gh")


def test_no_person_step_between_the_close_and_the_start():
    job = workflow(TRIAGE)["jobs"]["unblock"]
    names = [s.get("id") or s.get("name") for s in job["steps"]]
    assert "unblocked" in names and "Ask for the sweep of what it unblocked" in names
    # Every place that builds next-step's state for a start reads the blockers.
    sweep = step("autopilot-sweep.yml", "Start a missed one")["run"]
    edit = step(TRIAGE, "step", job="edit-start")["run"]
    for text in (sweep, edit):
        assert "autopilot.py blockers" in text and "blocked_by:" in text
    start = (ROOT / ".github" / "workflows" / "autopilot.yml").read_text(encoding="utf-8")
    assert "autopilot.py blockers" in start
