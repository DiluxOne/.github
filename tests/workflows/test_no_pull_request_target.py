"""No workflow of the organisation declares `pull_request_target` (#1043 C1).

GitHub blocks the event in public repositories unless an Actions policy
allows it, and every `Issues` run on it ended in `startup_failure` (#1041):
the engine stops using it. No workflow or template here declares it,
`caller-contract.py check` (the scripts job) refuses one that does, and
`sync-repos.py` rewrites an adopted `issues.yml` that still declares it and
reports it as drift until then."""
import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_").replace(".py", "") + "_1043", ROOT / "scripts" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def events(doc):
    on = doc.get(True, doc.get("on")) if isinstance(doc, dict) else None
    if isinstance(on, str):
        return [on]
    return list(on or [])


def test_no_workflow_or_template_declares_pull_request_target():
    paths = sorted((ROOT / ".github/workflows").glob("*.yml")) + sorted((ROOT / "workflow-templates").glob("*.yml"))
    assert paths
    declaring = [str(p.relative_to(ROOT)) for p in paths if "pull_request_target" in events(yaml.safe_load(p.read_text(encoding="utf-8")))]
    assert declaring == []


def test_the_contract_check_refuses_pull_request_target_in_every_form(tmp_path):
    cc = load("caller-contract.py")
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (tmp_path / "workflow-templates").mkdir()
    forms = {
        "string.yml": "on: pull_request_target\njobs:\n  a:\n    runs-on: x\n    steps: []\n",
        "list.yml": "on: [issues, pull_request_target]\njobs:\n  a:\n    runs-on: x\n    steps: []\n",
        "mapping.yml": "on:\n  pull_request_target:\n    types: [opened]\njobs:\n  a:\n    runs-on: x\n    steps: []\n",
    }
    for name, text in forms.items():
        (wf / name).write_text(text, encoding="utf-8")
    (tmp_path / "workflow-templates" / "tpl.yml").write_text(forms["mapping.yml"], encoding="utf-8")
    (wf / "clean.yml").write_text("on: pull_request\njobs:\n  a:\n    runs-on: x\n    steps: []\n", encoding="utf-8")
    got = cc.check(str(tmp_path), "O/.github")
    for rel in (".github/workflows/string.yml", ".github/workflows/list.yml", ".github/workflows/mapping.yml", "workflow-templates/tpl.yml"):
        assert any(line.startswith(rel + ":") and "pull_request_target" in line for line in got), (rel, got)
    assert not any("clean.yml" in line for line in got), got


def test_the_sync_drops_pull_request_target_from_an_adopted_issues_caller():
    sr = load("sync-repos.py")
    retired = getattr(sr, "RETIRED_TRIGGERS", {}).get("issues.yml")
    assert retired == ["pull_request_target"]
    tpl = (ROOT / "workflow-templates/issues.yml").read_text(encoding="utf-8")
    on = events(yaml.safe_load(tpl))
    assert "pull_request" in on and "pull_request_target" not in on
    # An adopted caller as the sync wrote it before #1043.
    old = tpl.replace("\n  pull_request:\n", "\n  pull_request_target:\n")
    assert "pull_request_target" in events(yaml.safe_load(old))
    new = sr.with_triggers(old, tpl, "main", retired)
    assert new is not None
    got = yaml.safe_load(new)
    assert "pull_request_target" not in events(got) and got[True]["pull_request"]["types"] == ["opened", "reopened", "synchronize", "closed"]
    # Already in step: left as it is.
    assert sr.with_triggers(new, tpl, "main", retired) == new


def test_the_drift_check_reports_a_caller_that_still_declares_it():
    sr = load("sync-repos.py")
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    tpl = (ROOT / "workflow-templates/issues.yml").read_text(encoding="utf-8")
    old = tpl.replace("\n  pull_request:\n", "\n  pull_request_target:\n")
    found = [f for n, p, fs in sr.callers_drift({".github/workflows/issues.yml": old}, conf) if n == "issues.yml" for f in fs]
    assert any("retired trigger `pull_request_target`" in f for f in found), found
    # And nothing asks a person to bring it in step by hand: the sync does.
    assert not any("pull_request_target" in f and "by hand" in f for f in found), found
    clean = [f for n, p, fs in sr.callers_drift({".github/workflows/issues.yml": tpl}, conf) if n == "issues.yml" for f in fs]
    assert not any("pull_request" in f for f in clean), clean
