"""The Release form's "Tried on (WordPress plugins)" (#1128 C4, as the
maintainer answered on 2026-12-16): an optional free-text field, read only by
a kind whose pack says `release: tried-on: true`, quoted in the release notes
when present, and never blocking a release."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "release-issue.py"
GATE = ROOT / "scripts" / "release-gate.py"
WORKFLOW = ROOT / ".github" / "workflows" / "plugin-release-wp.yml"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def answer(body):
    """The GraphQL answer for one release issue a person accepted."""
    node = {
        "number": 7, "title": "Release 1.2.0", "state": "OPEN", "stateReason": None, "body": body,
        "labels": {"nodes": [{"name": "lane:release"}, {"name": "accepted"}]},
        "author": {"login": "soydiloreto"}, "milestone": None,
        "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "createdAt": "2026-12-16T10:00:00Z",
                                     "label": {"name": "accepted"}, "actor": {"__typename": "User", "login": "soydiloreto"}}]},
    }
    return {"data": {"repository": {"issues": {"nodes": [node]}}}}


WITH = ("### Notes\n\n_No response_\n\n### Tried on (WordPress plugins)\n\n"
        "pablodiloreto.com local, 1.2.0-dev.4\nconosur.tech local, 1.2.0-dev.4\n")
WITHOUT = "### Notes\n\n_No response_\n\n### Tried on (WordPress plugins)\n\n_No response_\n"


def test_the_release_form_has_an_optional_tried_on_field():
    form = yaml.safe_load((ROOT / ".github" / "ISSUE_TEMPLATE" / "release.yml").read_text(encoding="utf-8"))
    field = [b for b in form["body"] if b.get("id") == "tried-on"]
    assert len(field) == 1
    assert field[0]["type"] == "textarea"
    assert field[0]["attributes"]["label"] == "Tried on (WordPress plugins)"
    assert field[0]["validations"]["required"] is False
    # The form is written from the schema, never by hand.
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "issue-schema.py"), "form", "--check"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def test_the_query_reads_the_body():
    ri = load("release_issue", SCRIPT)
    assert "body" in ri.QUERY.split()


def test_verify_approves_without_tried_on_as_before():
    ri = load("release_issue", SCRIPT)
    for body in (WITHOUT, "", None, "### Notes\n\nsomething\n"):
        got = ri.verify(answer(body), "1.2.0", role_of=lambda who: "admin", mode="confirm")
        assert got["ok"] is True and got["issue"] == 7
        assert got.get("tried_on") is None


def test_verify_returns_tried_on_when_present():
    ri = load("release_issue", SCRIPT)
    got = ri.verify(answer(WITH), "1.2.0", role_of=lambda who: "admin", mode="confirm")
    assert got["ok"] is True
    assert got.get("tried_on") == "pablodiloreto.com local, 1.2.0-dev.4\nconosur.tech local, 1.2.0-dev.4"


def test_release_gate_goes_on_both(tmp_path):
    ri = load("release_issue", SCRIPT)
    for body in (WITH, WITHOUT):
        result = ri.verify(answer(body), "1.2.0", role_of=lambda who: "admin", mode="confirm")
        issue = tmp_path / "issue.json"
        issue.write_text(json.dumps(result), encoding="utf-8")
        env_file = tmp_path / "environment.json"
        env_file.write_text('{"protection_rules": []}', encoding="utf-8")
        out = tmp_path / "gate.out"
        env = dict(os.environ, PRIVATE="false", MODE="approve", VERSION="1.2.0", RELEASE_ISSUE_FILE=str(issue),
                   ENVIRONMENT_FILE=str(env_file), WAITING_FILE="", GITHUB_OUTPUT=str(out))
        subprocess.run([sys.executable, str(GATE)], env=env, capture_output=True, text=True, check=True)
        assert "go=true" in out.read_text(encoding="utf-8").splitlines()


def tried_on(tmp_path, result, kind):
    repo = tmp_path / "repo"
    (repo / ".github").mkdir(parents=True, exist_ok=True)
    (repo / ".github" / "review-policy.yml").write_text(f"kind: {kind}\n", encoding="utf-8")
    path = tmp_path / "release-issue.json"
    path.write_text(json.dumps(result) if result is not None else "", encoding="utf-8")
    env = dict(os.environ, ROOT=str(repo), CENTRAL=str(ROOT))
    out = subprocess.run([sys.executable, str(SCRIPT), "tried-on", str(path)], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_tried_on_is_quoted_for_a_kind_that_reads_it(tmp_path):
    assert (yaml.safe_load((ROOT / "kinds" / "wordpress-plugin" / "pack.yml").read_text(encoding="utf-8"))["release"] or {}).get("tried-on") is True
    text = tried_on(tmp_path, {"ok": True, "issue": 7, "tried_on": "site.example local, 1.2.0-dev.4\n`x` $(y)"}, "wordpress-plugin")
    assert "Tried on" in text
    assert "> site.example local, 1.2.0-dev.4" in text
    assert "> `x` $(y)" in text


def test_tried_on_says_nothing_otherwise(tmp_path):
    assert tried_on(tmp_path, {"ok": True, "issue": 7}, "wordpress-plugin") == ""
    assert tried_on(tmp_path, {"ok": True, "issue": 7, "tried_on": "x"}, "static-site") == ""
    assert tried_on(tmp_path, None, "wordpress-plugin") == ""


def test_the_workflow_quotes_it_into_the_notes():
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    version = wf["jobs"]["version"]
    assert "release-issue" in version["outputs"]
    steps = wf["jobs"]["release"]["steps"]
    quoting = [s for s in steps if "release-issue.py tried-on" in (s.get("run") or "")]
    assert len(quoting) == 1
    step = quoting[0]
    # Untrusted text goes through env:, never ${{ }} in the script.
    assert "${{" not in step["run"]
    assert "needs.version.outputs.release-issue" in json.dumps(step.get("env") or {})
    assert '>> "$RUNNER_TEMP/notes.md"' in step["run"]
    names = [s.get("name") for s in steps]
    assert names.index(step["name"]) > names.index("This version's changelog")
    assert names.index(step["name"]) < names.index("Only the plugin ships")
