"""#1363 C7: someone who does not decide there takes a blocker off an
accepted issue. Then the issue does not start, and the next sweep puts it
back.

The relation is sealed at the acceptance (receipts.py, `blocked_by`).
GitHub starts no workflow when it changes, so the start reads it again
(`autopilot.py blockers` says `changed` while it differs from the seal,
and next-step waits), and the sweep's guard (`depends.py guard`) reads the
timeline's actor: a decider's change is sealed, any other undone."""
import json
import os
import subprocess
import sys

from steps import ROOT, step

AUTOPILOT = ROOT / "scripts" / "autopilot.py"
DEPENDS = ROOT / "scripts" / "depends.py"


def env(tmp_path, actor, key="blocking_issue"):
    blocker = {"number": 7, "id": 70007, "state": "open", "repository_url": "https://api.github.com/repos/o/r"}
    api = {"repos/o/r": {"private": False}, "repos/o/r/issues/7": blocker,
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [],
           "repos/o/r/issues/5/timeline?per_page=100": [
               {"event": "labeled", "actor": {"login": "boss"}},
               {"event": "blocked_by_removed", "actor": {"login": actor}, key: blocker}]}
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")
    seal = tmp_path / "receipts" / "issues" / "5" / "prd-2026-12-01T00:00:00Z.json"
    seal.parent.mkdir(parents=True, exist_ok=True)
    seal.write_text(json.dumps({"kind": "prd-seal", "issue": 5, "prd_sha256": "x", "at": "2026-12-01T00:00:00Z", "blocked_by": ["o/r#7"]}))
    fx = tmp_path / "deciders.json"
    fx.write_text(json.dumps({"roles": {"boss": "admin", "eve": "triage"}, "codeowners": None, "files": []}), encoding="utf-8")
    org = tmp_path / "org.yml"
    org.write_text("{}\n", encoding="utf-8")
    return dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", DX_API_FIXTURE=str(tmp_path / "api.json"),
                DX_API_CALLS=str(tmp_path / "calls.jsonl"), RECEIPTS_FIXTURE=str(tmp_path / "receipts"),
                DECIDERS_FIXTURE=str(fx), DX_ORG_YML=str(org), DX_REPOS_YML=str(org))


def calls(tmp_path):
    path = tmp_path / "calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_the_issue_does_not_start_while_its_relation_is_not_the_sealed_one(tmp_path):
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env(tmp_path, "eve"), capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    blocked = json.loads(out.stdout)
    assert [b["why"] for b in blocked] == ["changed"]
    state = {"issue": {"state": "OPEN", "labels": ["accepted"], "blocked_by": blocked}, "repo": "o/r",
             "lane": "human-issue", "may_start": [True, "ok"], "seal": "match", "spec": False, "prs": []}
    step_ = json.loads(subprocess.run([sys.executable, str(AUTOPILOT), "next-step"], input=json.dumps(state), capture_output=True, text=True).stdout)
    assert (step_["action"], step_["for"]) == ("wait", "dependency")


def test_the_sweep_puts_it_back(tmp_path):
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=env(tmp_path, "eve"), capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert ["POST", "repos/o/r/issues/5/dependencies/blocked_by", "issue_id=70007"] in calls(tmp_path)
    assert "eve does not decide here" in ran.stdout
    # Nothing new is sealed: the seal still holds the blocker.
    assert not list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))


def test_a_deciders_change_is_sealed(tmp_path):
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=env(tmp_path, "boss"), capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert not [c for c in calls(tmp_path) if c[0] in ("POST", "DELETE")]
    seals = list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))
    assert len(seals) == 1 and json.loads(seals[0].read_text())["blocked_by"] == []


def test_a_deciders_change_in_the_rest_shape_is_sealed(tmp_path):
    """#1766: GitHub's REST timeline names the other issue `blocked_by`;
    read there, a decider's change is sealed, not undone."""
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=env(tmp_path, "boss", key="blocked_by"), capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert not [c for c in calls(tmp_path) if c[0] in ("POST", "DELETE")]
    seals = list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))
    assert len(seals) == 1 and json.loads(seals[0].read_text())["blocked_by"] == []


def test_the_sweep_runs_the_guard_before_the_start():
    text = step("autopilot-sweep.yml", "Start a missed one")["run"]
    assert text.index("depends.py guard") < text.index("autopilot.py blockers")


def busy(tmp_path, actor, second_page=True):
    """A busy issue: 100 events on the first page, the relation's change on
    the second (the review of #1394: an unpaginated read undid it)."""
    e = env(tmp_path, actor)
    api = json.loads((tmp_path / "api.json").read_text())
    change = api["repos/o/r/issues/5/timeline?per_page=100"][-1]
    api["repos/o/r/issues/5/timeline?per_page=100"] = [{"event": "commented", "actor": {"login": "someone"}}] * 100
    if second_page:
        api["repos/o/r/issues/5/timeline?per_page=100&page=2"] = [change]
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")
    return e


def test_a_deciders_change_past_the_first_100_events_is_sealed(tmp_path):
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=busy(tmp_path, "boss"), capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert not [c for c in calls(tmp_path) if c[0] in ("POST", "DELETE")]
    assert ["GET", "repos/o/r/issues/5/timeline?per_page=100&page=2"] in calls(tmp_path)
    seals = list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))
    assert len(seals) == 1 and json.loads(seals[0].read_text())["blocked_by"] == []


def test_a_timeline_not_read_whole_undoes_nothing(tmp_path):
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=busy(tmp_path, "boss", second_page=False), capture_output=True, text=True)
    assert ran.returncode == 2
    assert "nothing is undone" in ran.stderr
    assert not [c for c in calls(tmp_path) if c[0] in ("POST", "DELETE")]
    assert not list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))


def test_an_answers_reseal_without_a_relation_does_not_switch_the_guard_off(tmp_path):
    """A decider's answer re-seals the PRD with no `blocked_by` (how:
    answer): the guard still reads the acceptance's relation and undoes a
    non-decider's removal."""
    e = env(tmp_path, "eve")
    later = tmp_path / "receipts" / "issues" / "5" / "prd-2026-12-02T00:00:00Z.json"
    later.write_text(json.dumps({"kind": "prd-seal", "issue": 5, "prd_sha256": "y", "at": "2026-12-02T00:00:00Z", "how": "answer"}))
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=e, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert ["POST", "repos/o/r/issues/5/dependencies/blocked_by", "issue_id=70007"] in calls(tmp_path)
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=e, capture_output=True, text=True)
    assert [b["why"] for b in json.loads(out.stdout)] == ["changed"]


def test_an_unreadable_who_decides_undoes_nothing(tmp_path):
    """The review of #1394: a failed read of who decides (deciders.py exit
    2, 3 or 64) is no answer, not a "does not decide": a decider's change
    is neither undone nor sealed, and the start still waits."""
    e = env(tmp_path, "boss")
    (tmp_path / "deciders.json").write_text("{not json", encoding="utf-8")
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=e, capture_output=True, text=True)
    assert ran.returncode == 2
    assert "could not be guarded" in ran.stderr
    assert not [c for c in calls(tmp_path) if c[0] in ("POST", "DELETE")]
    assert not list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))


def test_an_unknown_who_decides_setting_undoes_nothing(tmp_path):
    e = env(tmp_path, "boss")
    (tmp_path / "org.yml").write_text("who-decides: nobody-knows\n", encoding="utf-8")
    ran = subprocess.run([sys.executable, str(DEPENDS), "guard"], env=e, capture_output=True, text=True)
    assert ran.returncode == 2
    assert not [c for c in calls(tmp_path) if c[0] in ("POST", "DELETE")]
    assert not list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))
