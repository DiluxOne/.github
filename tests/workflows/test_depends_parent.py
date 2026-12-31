"""#1363 C4: a parent split into parts, with no pull request of its own.
When it closes as completed, what it blocked starts.

depends.py reads a closed blocker's closing pull requests; with none, its
sub-issues, each judged as a blocker: the parent is done when it is closed
as completed and every part is done, a part closed as not planned aside:
it counts for nothing."""
import json
import os
import subprocess
import sys

from steps import ROOT

AUTOPILOT = ROOT / "scripts" / "autopilot.py"


def part(n, state="closed", reason="completed"):
    return {"number": n, "state": state, "state_reason": reason, "repository_url": "https://api.github.com/repos/o/r"}


def blockers(tmp_path, parts, prs=()):
    parent = part(7)
    api = {"repos/o/r": {"private": False}, "repos/o/r/issues/7": parent,
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [parent],
           "repos/o/r/issues/7/sub_issues?per_page=100": parts, "closing o/r#7": list(prs)}
    for p in parts:
        api[f"repos/o/r/issues/{p['number']}"] = p
        api[f"repos/o/r/issues/{p['number']}/sub_issues?per_page=100"] = []
        api[f"closing o/r#{p['number']}"] = [{"number": 100 + p["number"], "merged": True, "title": "feat: a part", "labels": ["autopilot"]}]
    path = tmp_path / "api.json"
    path.write_text(json.dumps(api), encoding="utf-8")
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", DX_API_FIXTURE=str(path), RECEIPTS_FIXTURE=str(tmp_path / "receipts"))
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def next_step(blocked):
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": blocked}, "repo": "o/r",
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    out = subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True)
    return json.loads(out.stdout)


def test_a_parent_done_through_its_parts_starts_what_it_blocked(tmp_path):
    got = blockers(tmp_path, [part(8), part(9)])
    assert got == []
    assert next_step(got)["action"] == "spec"


def test_a_part_still_open_holds_it(tmp_path):
    got = blockers(tmp_path, [part(8), part(9, "open", None)])
    assert [(e["ref"], e["why"]) for e in got] == [("o/r#7", "open")]
    assert next_step(got)["action"] == "wait"


def test_a_dropped_part_counts_for_nothing(tmp_path):
    got = blockers(tmp_path, [part(8), part(9, reason="not_planned")])
    assert got == []
    assert next_step(got)["action"] == "spec"


def test_a_parent_whose_parts_were_all_dropped_starts_what_it_blocked(tmp_path):
    got = blockers(tmp_path, [part(8, reason="not_planned"), part(9, reason="not_planned")])
    assert got == []
    assert next_step(got)["action"] == "spec"


def test_a_part_still_open_beside_a_dropped_one_holds_it(tmp_path):
    got = blockers(tmp_path, [part(8, reason="not_planned"), part(9, "open", None)])
    assert [(e["ref"], e["why"]) for e in got] == [("o/r#7", "open")]
    assert next_step(got)["action"] == "wait"


def test_a_part_closed_as_a_duplicate_still_asks(tmp_path):
    got = blockers(tmp_path, [part(8), part(9, reason="duplicate")])
    assert [(e["ref"], e["why"], e["ask"]) for e in got] == [("o/r#7", "not planned", "o/r#7")]
    assert next_step(got)["action"] == "wait"


def test_an_autopilot_pull_request_of_its_own_must_be_merged(tmp_path):
    got = blockers(tmp_path, [], prs=[{"number": 40, "merged": False, "title": "feat: x", "labels": ["autopilot"]}])
    assert [(e["ref"], e["why"]) for e in got] == [("o/r#7", "pull request")]
