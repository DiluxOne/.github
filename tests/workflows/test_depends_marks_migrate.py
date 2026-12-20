"""#1363 C9: an issue whose dependency was written by #1347 as a mark (a
`dx-depends` line in the bot's G1 comment). When this is released, it is
in GitHub's relation and the issue still waits.

The hourly sweep finds the marks in an accepted issue's G1 comment and
runs `depends.py migrate`: each mark linked as `blocked_by`, the relation
sealed with it, the marks taken off the comment. Only that one-off reader
knows the mark's pattern: `autopilot.py blockers` reads none."""
import json
import os
import subprocess
import sys

from steps import ROOT, step

AUTOPILOT = ROOT / "scripts" / "autopilot.py"
DEPENDS = ROOT / "scripts" / "depends.py"
G1 = "<!-- dx-g1 -->\n<!-- dx-fit: " + "0" * 64 + " -->\n<!-- dx-depends: #7 -->\n**Issue complete (G1):** it depends on #7.\n"


def write_api(tmp_path, linked):
    blocker = {"number": 7, "id": 70007, "state": "open", "repository_url": "https://api.github.com/repos/o/r"}
    api = {"repos/o/r": {"private": False}, "repos/o/r/issues/7": blocker, "repos/o/r/issues/7/sub_issues?per_page=100": [],
           "repos/o/r/issues/5/dependencies/blocked_by?per_page=100": [blocker] if linked else []}
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")


def env(tmp_path, **more):
    return dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="5", DX_API_FIXTURE=str(tmp_path / "api.json"),
                DX_API_CALLS=str(tmp_path / "calls.jsonl"), RECEIPTS_FIXTURE=str(tmp_path / "receipts"), **more)


def calls(tmp_path):
    path = tmp_path / "calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_a_mark_becomes_the_relation_and_the_issue_still_waits(tmp_path):
    write_api(tmp_path, linked=False)
    # Before the migration, the mark alone is no blocker: nothing reads it.
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env(tmp_path), capture_output=True, text=True)
    assert json.loads(out.stdout) == []
    ran = subprocess.run([sys.executable, str(DEPENDS), "migrate"], env=env(tmp_path, COMMENT_ID="99", COMMENT_BODY=G1),
                         capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    done = calls(tmp_path)
    assert ["POST", "repos/o/r/issues/5/dependencies/blocked_by", "issue_id=70007"] in done
    patched = next(c for c in done if c[:2] == ["PATCH", "repos/o/r/issues/comments/99"])
    assert "dx-depends" not in patched[2] and "**Issue complete (G1):**" in patched[2]
    seals = list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))
    assert len(seals) == 1 and json.loads(seals[0].read_text())["blocked_by"] == ["o/r#7"]
    # GitHub now has the link: the issue waits for #7, its relation the sealed one.
    write_api(tmp_path, linked=True)
    out = subprocess.run([sys.executable, str(AUTOPILOT), "blockers"], env=env(tmp_path), capture_output=True, text=True)
    assert [(e["ref"], e["why"]) for e in json.loads(out.stdout)] == [("o/r#7", "open")]


def test_no_mark_nothing_to_do(tmp_path):
    write_api(tmp_path, linked=False)
    ran = subprocess.run([sys.executable, str(DEPENDS), "migrate"], env=env(tmp_path, COMMENT_ID="99", COMMENT_BODY="<!-- dx-g1 -->\nok\n"),
                         capture_output=True, text=True)
    assert ran.returncode == 0 and calls(tmp_path) == []


def test_the_sweep_migrates_before_it_guards_and_starts():
    text = step("autopilot-sweep.yml", "Start a missed one")["run"]
    assert text.index("depends.py migrate") < text.index("depends.py guard") < text.index("autopilot.py blockers")
    # No other reader of the marks is left.
    for path in ("scripts/autopilot.py", "scripts/prd-fit.py", ".github/workflows/issue-accepted.yml",
                 ".github/workflows/autopilot.yml", ".github/workflows/issue-triage.yml"):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert "dx-depends: #(" not in text and "dx-depends: #[0-9]" not in text, path


def test_a_pending_change_by_another_is_not_sealed(tmp_path):
    """The review of #1394: the migration sealed the live relation, and with
    it a blocker someone who does not decide here had just added."""
    write_api(tmp_path, linked=False)
    api = json.loads((tmp_path / "api.json").read_text())
    other = {"number": 8, "id": 70008, "state": "open", "repository_url": "https://api.github.com/repos/o/r"}
    api["repos/o/r/issues/5/dependencies/blocked_by?per_page=100"] = [other]
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")
    seal = tmp_path / "receipts" / "issues" / "5" / "prd-2026-12-01T00:00:00Z.json"
    seal.parent.mkdir(parents=True, exist_ok=True)
    seal.write_text(json.dumps({"kind": "prd-seal", "issue": 5, "prd_sha256": "x", "at": "2026-12-01T00:00:00Z", "blocked_by": []}))
    ran = subprocess.run([sys.executable, str(DEPENDS), "migrate"], env=env(tmp_path, COMMENT_ID="99", COMMENT_BODY=G1),
                         capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    seals = list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))
    assert len(seals) == 1 and json.loads(seals[0].read_text())["blocked_by"] == ["o/r#7"]


def test_a_refused_link_keeps_the_mark_and_the_issue_waits(tmp_path):
    """The review of #1394: GitHub refuses the link (the case #1347 kept a
    mark for). migrate fails, the mark stays on the comment, and the sweep
    does not go on to start the issue, which nothing else holds."""
    write_api(tmp_path, linked=False)
    api = json.loads((tmp_path / "api.json").read_text())
    api["POST repos/o/r/issues/5/dependencies/blocked_by"] = None
    (tmp_path / "api.json").write_text(json.dumps(api), encoding="utf-8")
    ran = subprocess.run([sys.executable, str(DEPENDS), "migrate"], env=env(tmp_path, COMMENT_ID="99", COMMENT_BODY=G1),
                         capture_output=True, text=True)
    assert ran.returncode != 0
    assert not [c for c in calls(tmp_path) if c[0] == "PATCH"]
    assert not list((tmp_path / "receipts" / "issues" / "5").glob("depends-*.json"))
    text = step("autopilot-sweep.yml", "Start a missed one")["run"]
    after = text[text.index("depends.py migrate"):text.index("depends.py guard")]
    assert "continue" in after.split("||", 1)[1]
