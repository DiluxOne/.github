"""#1175: the release lane does not move `v7` while an adopted repository's
callers are behind the candidate's templates. `release-lane.py callers`
reads the verdicts `sync-repos.py callers --dry-run --json` printed, and
`act --callers` releases only when the `callers` job succeeded; the wiring
is read from release-lane.yml."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "release-lane.py"
FLOW = ROOT / ".github" / "workflows" / "release-lane.yml"
REPO = "diluxone-mail-wordpress"
URL = f"https://github.com/DiluxOne/{REPO}"


def gate(tmp_path, verdicts, config=None):
    """`release-lane.py callers` on VERDICTS: (exit code, its JSON, the summary)."""
    path = tmp_path / "verdicts.json"
    path.write_text(json.dumps(verdicts), encoding="utf-8")
    summary = tmp_path / "summary.md"
    argv = [sys.executable, str(SCRIPT), "callers", "--verdicts", str(path)] + (["--config", str(config)] if config else [])
    out = subprocess.run(argv, capture_output=True, text=True, env=dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)))
    return out.returncode, json.loads(out.stdout or "null"), summary.read_text(encoding="utf-8") if summary.exists() else ""


def test_c1_a_repository_behind_holds_and_is_named_with_its_url(tmp_path):
    code, got, summary = gate(tmp_path, [{"repo": REPO, "verdict": "behind", "why": "would open an issue and a pull request for: .github/workflows/issues.yml"},
                                         {"repo": "diluxone-users-plus-wordpress", "verdict": "in-step", "why": "callers in step"}])
    assert code == 1
    assert got["hold"] == [REPO] and got["behind"] == [REPO] and got["left_out"] == []
    assert URL in summary and "would open an issue" in summary


def test_c2_callers_hold_release_false_leaves_it_out(tmp_path):
    config = tmp_path / "central"
    config.mkdir()
    shutil.copy(ROOT / "org.yml", config / "org.yml")
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    conf["repos"][REPO]["callers-hold-release"] = False
    (config / "repos.yml").write_text(yaml.safe_dump(conf), encoding="utf-8")
    code, got, summary = gate(tmp_path, [{"repo": REPO, "verdict": "behind", "why": "x"}], config)
    assert code == 0
    assert got["hold"] == [] and got["left_out"] == [REPO]
    assert "Left out" in summary and URL in summary and "callers-hold-release: false" in summary


def test_c3_an_unknown_verdict_holds_and_is_named(tmp_path):
    code, got, summary = gate(tmp_path, [{"repo": REPO, "verdict": "unknown", "why": "could not list its workflows: HTTP 403"}])
    assert code == 1
    assert got["hold"] == [REPO] and got["unknown"] == [REPO]
    assert URL in summary and "403" in summary


def test_c5_no_workflows_github_and_the_test_repository_never_hold(tmp_path):
    code, got, _ = gate(tmp_path, [{"repo": n, "verdict": "behind", "why": "x"} for n in ("diluxone-wp-test", ".github", "diluxone-test")])
    assert code == 0
    assert got["hold"] == [] and got["behind"] == []


def test_no_verdicts_at_all_holds(tmp_path):
    path = tmp_path / "verdicts.json"
    path.write_text("not json", encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "callers", "--verdicts", str(path)], capture_output=True, text=True)
    assert out.returncode == 1


def recording(tmp_path):
    """A `gh` and a `git` on PATH that only record their calls."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    calls = tmp_path / "calls"
    for name in ("gh", "git"):
        f = bin_ / name
        f.write_text(f"#!/usr/bin/env bash\necho \"{name} $*\" >> {calls}\n")
        f.chmod(0o755)
    return dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}"), calls


def test_c8_act_with_the_callers_failed_releases_nothing(tmp_path):
    env, calls = recording(tmp_path)
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"release": True, "version": "v7.10.1", "previous": "v7.10.0", "major": "v7", "breaking": False, "why": "patch", "sha": "p1"}))
    results = tmp_path / "results.md"
    results.write_text('<!-- dx-scenarios [{"id": "a", "ok": true}] -->\n')
    out = subprocess.run([sys.executable, str(SCRIPT), "act", "--plan", str(plan), "--results", str(results), "--repo", "DiluxOne/.github",
                          "--callers", "failure", "--callers-behind", '["a"]'], capture_output=True, text=True, env=env, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got["do"] == "none" and got["behind"] == ["a"] and got["callers"] == "failure"
    assert "https://github.com/DiluxOne/a" in got["why"]
    recorded = calls.read_text() if calls.exists() else ""
    assert "git tag" not in recorded and "git push" not in recorded and "gh pr create" not in recorded


def lane():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("release_lane_1175", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_act_releases_on_success_or_with_no_callers_given(monkeypatch):
    mod = lane()
    monkeypatch.setattr(mod, "release", lambda *a, **k: {"version": "v7.10.1", "moved_at": ""})
    p = {"release": True, "version": "v7.10.1", "previous": "v7.10.0", "major": "v7", "breaking": False, "sha": "p1"}
    rows = [{"id": "a", "ok": True}]
    for callers in ("success", None):
        assert mod.act(p, rows, "O/.github", run=mod.Fake(), callers=callers)["do"] == "release", callers
    for callers in ("failure", "cancelled", "skipped", ""):
        assert mod.act(p, rows, "O/.github", run=mod.Fake(), callers=callers)["do"] == "none", callers


def test_act_still_files_the_scenarios_bugs_when_the_callers_failed():
    mod = lane()
    p = {"release": True, "version": "v7.10.1", "previous": "v7.10.0", "major": "v7", "breaking": False, "sha": "p1"}
    fake = mod.Fake({"gh issue list": "[]", "gh issue create": "https://github.com/O/.github/issues/5\n"})
    d = mod.act(p, [{"id": "a", "ok": False, "why": ["no"], "run": "", "class": "engine"}], "O/.github", run=fake, callers="failure")
    assert d["do"] == "bug"


def test_c6_the_wiring():
    jobs = yaml.safe_load(FLOW.read_text(encoding="utf-8"))["jobs"]
    job = jobs["callers"]
    assert "environment" not in job
    assert job["permissions"] == {"contents": "read"}
    assert job["needs"] in ("plan", ["plan"])
    assert job["if"] == "needs.plan.outputs.release == 'true'"
    tokens = [s.get("with") or {} for s in job["steps"] if "create-github-app-token" in str(s.get("uses"))]
    assert tokens, "the callers job mints an App token"
    perms = {k: v for t in tokens for k, v in t.items() if k.startswith("permission-")}
    assert perms and set(perms.values()) == {"read"}, perms
    act = jobs["act"]
    assert "callers" in act["needs"]
    outside = {k: v for k, v in act.items() if k != "steps"}
    outside["steps"] = [{k: v for k, v in s.items() if k != "env"} for s in act["steps"]]
    assert "needs.callers" not in json.dumps(outside)
    step = next(s for s in act["steps"] if s.get("id") == "act")
    assert step["env"]["CALLERS"] == "${{ needs.callers.result }}"
    assert re.search(r'--callers "\$CALLERS"', step["run"])


def test_c6_the_self_test_passes():
    out = subprocess.run([sys.executable, str(SCRIPT), "--test"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout[-3000:]
