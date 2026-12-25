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

from accepted_fx import graphql_case, person_issue, seal, write_issues
from steps import ROOT, run, step, workflow

TRIAGE = "issue-triage.yml"
AUTOPILOT = ROOT / "scripts" / "autopilot.py"

# #7 just closed; it blocked #5, accepted, which nothing else blocks now
# (#1363: the relation alone, read by depends.py from DX_API_FIXTURE).
# #1438: whether #5 is accepted is `autopilot.py accepted`, read from
# GitHub's GraphQL (a person's `accepted`) and its seal.
GH = r"""
case "$*" in
{graphql}  *"issues/7/dependencies/blocking"*) echo 'o/r#5' ;;
esac
"""
API = {"repos/o/r": {"private": False},
       "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [{"number": 7, "state": "closed", "state_reason": "completed"}],
       "repos/o/r/issues/7": {"number": 7, "state": "closed", "state_reason": "completed"},
       "repos/o/r/issues/7/sub_issues?per_page=100": []}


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
    fx = tmp_path / "api.json"
    fx.write_text(json.dumps(API), encoding="utf-8")
    seal(tmp_path / "receipts", 5)
    gh = GH.replace("{graphql}", graphql_case(write_issues(tmp_path / "gql", {5: person_issue(5)})))
    ran = run(s, tmp_path, stubs={"gh": gh}, env={"GH_TOKEN": "t", "NUMBER": "7", "DX_BOT_APP": "dilux-bot", "GITHUB_REPOSITORY": "o/r",
                                                  "DX_API_FIXTURE": str(fx), "RECEIPTS_FIXTURE": str(tmp_path / "receipts")})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output.get("start", "").split() == ["o/r#5"], ran.stdout
    d = step(TRIAGE, "Ask for the sweep of what it unblocked", job="unblock")
    ran = run(d, tmp_path / "d", stubs={"gh": ""}, env={"GH_TOKEN": "t", "REPO": "o/r", "START": "o/r#5",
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


def start_script(tmp_path, blocked, left):
    """autopilot.yml's "May it start" on #5, a start, with BLOCKED the open
    issues it depends on and LEFT the `dependency` key on its board."""
    import os
    import yaml
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    script = next(s["run"] for s in jobs["prep"]["steps"] if s.get("name") == "May it start")
    bin_dir, log, out = tmp_path / "bin", tmp_path / "calls.log", tmp_path / "out"
    bin_dir.mkdir(parents=True)
    (tmp_path / ".dx-central" / "scripts").mkdir(parents=True)
    (tmp_path / ".dx-central" / "scripts" / "autopilot.py").write_text("def open_blockers():\n    pass\n")
    (bin_dir / "python3").write_text(
        "#!/bin/bash\n"
        f'echo "python3 $*" >> "{log}"\n'
        'case "$2 $3 $4" in\n'
        '  "lane  ") echo human-issue ;;\n'
        '  "may-start  ") echo ready ;;\n'
        '  "blockers  ") echo "$FAKE_BLOCKED" ;;\n'
        '  "next-step  ") cat >/dev/null; echo \'{"who": "#7", "why": "it depends on #7"}\' ;;\n'
        '  "state get dependency") echo "$FAKE_LEFT" ;;\n'
        '  "state get held") echo null ;;\n'
        '  "verify-prd --wait 12") echo match ;;\n'
        '  "holder  ") echo "nobody holds it" ;;\n'
        'esac\n')
    (bin_dir / "gh").write_text(f'#!/bin/bash\necho "gh $*" >> "{log}"\ncase "$*" in *closedByPullRequestsReferences*) echo 0 ;; api*) echo Feature ;; esac\nexit 0\n')
    for f in ("python3", "gh"):
        (bin_dir / f).chmod(0o755)
    out.write_text("")
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path), GITHUB_OUTPUT=str(out),
               GITHUB_REPOSITORY="o/r", MODE="start", AS="start", ISSUE="5", PR="", ROUND="1", RUNS="1", LANE="human-issue",
               FAKE_BLOCKED=blocked, FAKE_LEFT=left)
    done = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=60, cwd=tmp_path)
    return done, log.read_text() if log.exists() else ""


def test_the_start_clears_a_stale_dependency_wait(tmp_path):
    """#1347: a start that finds no open blocker takes a `dependency` key
    left on the board off; one that finds one writes it, and none is
    cleared when there is no key."""
    done, calls = start_script(tmp_path / "stale", "[]", '"#7"')
    assert done.returncode == 0, done.stdout + done.stderr
    assert "python3 .dx-central/scripts/receipts.py state set dependency=\n" in calls, calls
    done, calls = start_script(tmp_path / "none", "[]", "null")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "state set dependency" not in calls, calls
    done, calls = start_script(tmp_path / "open", "[7]", "null")
    assert 'state set dependency="#7"' in calls, calls
    assert "state set dependency=\n" not in calls, calls
