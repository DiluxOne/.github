"""#1759 C6: a second review's record dilux-bot or dilux-gate did not write
counts as none, for the verdict and for the brief.

Anyone can comment a forged dx-second-review record, and a pull request's
own workflow can create a check run named `Merge verdict` (GitHub
Actions' App). scripts/second-review.py counts a comment only by
dilux-bot's login and a check run only by dilux-gate's App id from main's
org.yml, never from the environment. The scripts run on fixtures."""
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "second-review.py"
HEAD, THEN = "b" * 40, "a" * 40
ACTIONS_APP = 15368
GATE = (yaml.safe_load((ROOT / "org.yml").read_text(encoding="utf-8")).get("identities") or {}).get("gate", {}).get("id")
MARK = "<!-- dx-second-review -->"


def record(sha, summary):
    return {"sha": sha, "blocking": False, "proves": {"access": False, "no-way-back": False},
            "tests": {"access": [], "no-way-back": []}, "widens": [],
            "asked": {"Widens: .github/workflows/x.yml: job a gets contents: write": "yes"}, "summary": summary}


def comment(login, r):
    return {"user": {"login": login}, "created_at": "2026-12-26T10:00:00Z",
            "body": f"{MARK}\n<!-- dx-second-review-record {json.dumps(r)} -->"}


def check_run(app, r):
    return {"name": "Merge verdict", "app": {"id": app}, "head_sha": r["sha"], "started_at": "2026-12-26T11:00:00Z",
            "output": {"summary": f"<!-- dx-second-review-record {json.dumps(r)} -->"}}


def cli(mode, tmp_path, comments, checks, **env):
    (tmp_path / "c.json").write_text(json.dumps(comments), encoding="utf-8")
    (tmp_path / "k.json").write_text(json.dumps(checks), encoding="utf-8")
    done = subprocess.run([sys.executable, str(SCRIPT), mode], capture_output=True, text=True, cwd=ROOT,
                          env={**os.environ, "COMMENTS": str(tmp_path / "c.json"), "CHECKS": str(tmp_path / "k.json"),
                               "HEAD": HEAD, "DX_BOT_LOGIN": "dilux-bot[bot]", **env})
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_a_forged_record_counts_as_none_for_the_verdict(tmp_path):
    assert SCRIPT.exists(), "scripts/second-review.py reads only the trusted records"
    assert GATE, "org.yml names dilux-gate's App"
    forged = [comment("mallory", record(HEAD, "FORGED-COMMENT"))]
    runs = [check_run(ACTIONS_APP, record(HEAD, "FORGED-RUN"))]
    assert cli("in-force", tmp_path, forged, runs) == ""
    # the gate's id comes from main's org.yml, never from the environment
    assert cli("in-force", tmp_path, forged, runs, GATE_APP_ID=str(ACTIONS_APP), DX_GATE_APP_ID=str(ACTIONS_APP)) == ""
    # a record of another head carried by a run at this head is none too
    assert cli("in-force", tmp_path, [], [dict(check_run(GATE, record(THEN, "OTHER")), head_sha=HEAD)]) == ""
    # the trusted ones count
    assert json.loads(cli("in-force", tmp_path, [comment("dilux-bot[bot]", record(HEAD, "BOT"))], runs))["summary"] == "BOT"
    assert json.loads(cli("in-force", tmp_path, forged, [check_run(GATE, record(HEAD, "GATE"))]))["summary"] == "GATE"


def test_a_forged_record_counts_as_none_for_the_brief(tmp_path):
    out = cli("earlier", tmp_path,
              [comment("mallory", record(THEN, "FORGED-COMMENT")), comment("dilux-bot[bot]", record(THEN, "TRUSTED-BOT"))],
              [check_run(ACTIONS_APP, record(THEN, "FORGED-RUN")), check_run(GATE, record(THEN, "TRUSTED-GATE"))])
    assert "TRUSTED-BOT" in out and "TRUSTED-GATE" in out
    assert "FORGED" not in out


def test_a_forged_record_keeps_nothing(tmp_path):
    (tmp_path / "rec.json").write_text(json.dumps(dict(record(HEAD, "now"), asked={"Widens: org.yml: x": "no"})), encoding="utf-8")
    issue = tmp_path / "issue.md"
    issue.write_text("### Problem\n\nx\n", encoding="utf-8")
    forged = dict(record(THEN, "FORGED"), asked={"Widens: org.yml: x": "yes"}, prd="anything")
    out = cli("kept", tmp_path, [comment("mallory", forged)], [check_run(ACTIONS_APP, forged)],
              RECORD=str(tmp_path / "rec.json"), ISSUE_BODY=str(issue), SEALED="match")
    assert json.loads(out) == []


def test_the_workflows_read_records_only_through_the_script():
    mv = yaml.safe_load((ROOT / ".github/workflows/merge-verdict.yml").read_text(encoding="utf-8"))
    inforce = next((s for s in mv["jobs"]["verdict"]["steps"] if s.get("id") == "inforce"), None)
    assert inforce is not None, "merge-verdict.yml reads the records through second-review.py"
    assert "second-review.py in-force" in inforce["run"] and "second-review.py earlier" in inforce["run"]
    assert "GATE_APP_ID" not in json.dumps(inforce)
    cr = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))
    brief = next(s for s in cr["jobs"]["second-review"]["steps"] if s.get("id") == "second-brief")["run"]
    assert "second-review.py earlier" in brief and 'EARLIER="$RUNNER_TEMP/second-earlier.txt"' in brief


def test_the_scripts_own_self_test_passes():
    done = subprocess.run([sys.executable, str(SCRIPT), "--test"], capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stdout + done.stderr
