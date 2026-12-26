"""Nothing private gets out (#1367 C6).

A run on a public repository of a family with a private one: neither its log
(the gate's and the daily check's stdout), its summary, its board (the
reason the start waits) nor the comments the engine posts (engine-post.py)
name the private repository. It holds by construction: the list is read
only by the gate and the daily check, and neither prints anything of it."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
SECRET = "secret-billing"
LIST = f"version: 1\nfamilies:\n  shop:\n    repos: [shop-web, {SECRET}]\n"
REFUSED = f"version: 1\nfamilies:\n  shop:\n    repos: [shop-web, {SECRET}]\n  other:\n    repos: [{SECRET}]\n"


def load(name, file):
    path = SCRIPTS / file
    assert path.exists(), f"scripts/{file} is missing"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def families():
    return load("families_c6", "families.py")


@pytest.mark.parametrize("listing", [LIST, REFUSED])
def test_c6_the_gate_says_nothing_of_the_list(listing, monkeypatch, capsys):
    f = families()
    monkeypatch.setattr(f, "fetch", lambda *a, **k: ("found", listing))
    monkeypatch.setenv("SECTION", "yes")
    monkeypatch.setenv("FAMILIES_TOKEN", "t")
    monkeypatch.setenv("OWNER", "DiluxOne")
    assert f.main(["gate"]) == 0
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err
    verdict = json.loads(out.out)
    # The board's reason, from may-start, is the gate's own.
    ap = load("autopilot_c6", "autopilot.py")
    ok, why = ap.may_start({"autopilot": True, "lanes": {ap.LANE: {"enabled": True}}},
                           "### Problem\n\nIt breaks.\n\n### Scope\n\n- Fix it.\n\n### Out of scope\n\nNothing.\n\n"
                           "### Acceptance criteria\n\nC1: Given a, when b, then c.\n\n### Criticality\n\nNormal\n",
                           "on", family=(verdict["verdict"], verdict["why"]))
    assert SECRET not in why


def test_c6_the_daily_checks_log_and_summary_name_nothing(tmp_path, monkeypatch, capsys):
    f = families()
    monkeypatch.setattr(f, "daily", lambda *a, **k: (False, [f"DiluxOne/{SECRET}, of the family `shop`, does not exist"]))
    report = tmp_path / "families.md"
    assert f.main(["daily", "--report", str(report)]) == 1
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err
    # The private repository's issue says what failed.
    assert SECRET in report.read_text(encoding="utf-8")


def _steps(file, job):
    import yaml
    data = yaml.safe_load((ROOT / ".github" / "workflows" / file).read_text(encoding="utf-8"))
    return data["jobs"][job]["steps"]


def test_c6_a_crash_that_reads_the_list_never_reaches_the_public_log():
    # A traceback of the gate or the daily check could quote the list: their
    # stderr never goes to the job's log (the review of #1572).
    gate = next(s for s in _steps("autopilot.yml", "prep") if s.get("id") == "famgate")["run"]
    assert "families.py gate 2>/dev/null)" in gate, gate
    daily = next(s for s in _steps("org-drift.yml", "families") if s.get("id") == "check")["run"]
    assert "families.py daily" in daily and '2>"$RUNNER_TEMP/families.err"' in daily, daily
    assert 'head -c 20000 "$RUNNER_TEMP/families.err"' in daily and '>> "$RUNNER_TEMP/families.md"' in daily, daily
