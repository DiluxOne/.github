"""Nothing private gets out (#1367 C6).

A run on a public repository of a family with a private one: neither its log
(the gate's and the daily check's stdout), its summary, its board (the
reason the start waits) nor the comments the engine posts (engine-post.py)
name the private repository. families.redact hides a private name, whole
names only."""
import importlib.util
import io
import json
import os
import subprocess
import sys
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
    mod = load("families_c6", "families.py")
    assert hasattr(mod, "redact"), "families.redact"
    return mod


def test_c6_redact_hides_whole_private_names_only():
    f = families()
    text = f"It needs DiluxOne/{SECRET}, so {SECRET} changes; {SECRET}-docs and shop-web stay."
    got = f.redact(text, [f"DiluxOne/{SECRET}"])
    assert f"DiluxOne/{SECRET}" not in got
    assert f" {SECRET} " not in got and f"so {SECRET}," not in got
    assert f"{SECRET}-docs" in got and "shop-web" in got
    assert f.PRIVATE in got
    assert f.redact(text, []) == text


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


def test_c6_the_engines_comments_go_through_redact(tmp_path):
    names = tmp_path / "private.txt"
    names.write_text(f"DiluxOne/{SECRET}\n", encoding="utf-8")
    env = dict(os.environ, DX_FAMILY_PRIVATE=str(names))
    got = subprocess.run([sys.executable, str(SCRIPTS / "engine-post.py"), "redact"], input=f"It waits on {SECRET}.\n",
                         capture_output=True, text=True, env=env, timeout=60)
    assert got.returncode == 0, got.stderr
    assert SECRET not in got.stdout and "It waits on" in got.stdout
    # No names known: the text as it is.
    got = subprocess.run([sys.executable, str(SCRIPTS / "engine-post.py"), "redact"], input=f"It waits on {SECRET}.\n",
                         capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "DX_FAMILY_PRIVATE"}, timeout=60)
    assert got.stdout == f"It waits on {SECRET}.\n"


def test_c6_an_issue_naming_a_private_repository_is_not_posted(tmp_path, monkeypatch):
    names = tmp_path / "private.txt"
    names.write_text(f"DiluxOne/{SECRET}\n", encoding="utf-8")
    monkeypatch.setenv("DX_FAMILY_PRIVATE", str(names))
    post = load("engine_post_c6", "engine-post.py")
    body = ("### Problem\n\nIt breaks with " + SECRET + ".\n\n### Scope\n\n- Fix it.\n\n### Out of scope\n\nNothing.\n\n"
            "### Acceptance criteria\n\nC1: Given a, when b, then c.\n\n### Criticality\n\nNormal\n")
    with pytest.raises(RuntimeError) as err:
        post.refuse("issue", body)
    assert SECRET not in str(err.value) and "private repository" in str(err.value)
