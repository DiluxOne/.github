"""#1062 C2: once the cap is reached on the autopilot's pull request, a review
whose blocking findings repeat the previous review's (none fixed, none new)
stops the loop: the review step adds `needs-human` and posts a stop that
says the review and the fix are going round in circles, with the repeated
finding. The comparison is `review-count.py circles`, pure; the stop's body
is autopilot.py's formatter."""
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COUNT = ROOT / "scripts/review-count.py"
AUTOPILOT = ROOT / "scripts/autopilot.py"


def finding(title, file="scripts/a.py", severity="major", **more):
    return {"severity": severity, "file": file, "title": title, **more}


def circles(tmp_path, previous, current):
    p, c = tmp_path / "prev.json", tmp_path / "cur.json"
    p.write_text(json.dumps(previous))
    c.write_text(json.dumps(current))
    r = subprocess.run([sys.executable, str(COUNT), "circles", str(p), str(c)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_the_same_blocking_findings_again_are_circles(tmp_path):
    prev = {"blocking": True, "findings": [finding("The cap is never read"), finding("A minor", severity="minor")]}
    cur = {"blocking": True, "findings": [finding("the cap is never  read.")]}
    out = circles(tmp_path, prev, cur)
    assert "scripts/a.py" in out and "the cap is never" in out.lower()


def test_a_fixed_finding_is_progress(tmp_path):
    prev = {"blocking": True, "findings": [finding("One"), finding("Two")]}
    cur = {"blocking": True, "findings": [finding("One")]}
    assert circles(tmp_path, prev, cur) == ""


def test_a_new_finding_is_not_circles(tmp_path):
    prev = {"blocking": True, "findings": [finding("One")]}
    cur = {"blocking": True, "findings": [finding("One"), finding("Three", file="b.py")]}
    assert circles(tmp_path, prev, cur) == ""


def test_the_rule_names_a_finding_whatever_its_title(tmp_path):
    prev = {"blocking": True, "findings": [finding("Unpinned action", rule="pin-sha")]}
    cur = {"blocking": True, "findings": [finding("The action is not pinned", rule="pin-sha")]}
    assert "pin" in circles(tmp_path, prev, cur).lower()


def test_no_previous_record_or_no_blocking_is_not_circles(tmp_path):
    assert circles(tmp_path, None, {"blocking": True, "findings": [finding("One")]}) == ""
    assert circles(tmp_path, {"findings": []}, {"findings": []}) == ""
    pre = finding("Old", pre_existing=True)
    assert circles(tmp_path, {"findings": [pre]}, {"findings": [pre]}) == ""


def test_the_stop_says_round_in_circles_with_the_finding():
    env = dict(os.environ, WHY="The review and the fix are going round in circles. The repeated finding: `scripts/a.py`: The cap is never read",
               LOG_LINE="::error::The review and the fix are going round in circles", ACTION="Take the pull request over.",
               RUN_URL="https://github.com/o/r/actions/runs/1")
    r = subprocess.run([sys.executable, str(AUTOPILOT), "stop-body"], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("<!-- dx-autopilot-stop -->")
    assert "going round in circles" in r.stdout and "The cap is never read" in r.stdout
    assert "> Log: " in r.stdout and r.stdout.count("**Next:**") == 1


def verdict():
    job = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))["jobs"]["review"]
    return next(s for s in job["steps"] if s.get("id") == "verdict")


def test_the_review_step_stops_the_loop_on_circles():
    step = verdict()
    run = step["run"]
    assert "review-count.py circles" in run
    assert "going round in circles" in run
    assert "--add-label needs-human" in run
    assert "autopilot.py stop-body" in run
    # Only on the autopilot's own pull request, read by the scope step.
    assert "OWN" in step["env"] and "steps.scope.outputs.own" in step["env"]["OWN"]
    # The stop comes before the blocking exit, which would skip it.
    assert run.index("review-count.py circles") < run.index("The review found a blocking problem")
