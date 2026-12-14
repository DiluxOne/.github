"""#1200: the whole engine shares one App budget. A burst of the drift
check stopped every repository's flow for up to an hour, and a rate-limit
answer was mistaken for a permission one. Each test is one criterion."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import evaluate, run as steps_run  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SYNC = ROOT / "scripts" / "sync-repos.py"
FLOWS = ROOT / ".github" / "workflows"


def outputs(path):
    return dict(l.split("=", 1) for l in path.read_text().splitlines() if "=" in l) if path.exists() else {}


def guard(tmp_path, *extra):
    out = tmp_path / "output"
    out.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update({"GITHUB_OUTPUT": str(out), "PATH": f"{tmp_path / 'nogh'}:{os.environ['PATH']}"})
    ran = subprocess.run([sys.executable, str(SYNC), "guard", "--file", str(tmp_path / "last-run"), *extra],
                         capture_output=True, text=True, env=env, timeout=60)
    return ran, outputs(out)


def test_c1_drift_twice_within_an_hour_writes_nothing(tmp_path):
    # No gh at all: the guard never calls the API, read or write.
    nogh = tmp_path / "nogh"
    nogh.mkdir()
    (nogh / "gh").write_text("#!/bin/sh\necho \"gh $*\" >> \"$(dirname \"$0\")/calls\"\nexit 1\n")
    (nogh / "gh").chmod(0o755)

    # The first run: no run before it, it goes, and it stamps its end.
    ran, out = guard(tmp_path)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert out.get("go") == "true"
    ran, _ = guard(tmp_path, "--stamp")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    finished = int((tmp_path / "last-run").read_text().strip())
    assert abs(finished - time.time()) < 60

    # Dispatched again within the hour: it does not go, and says when it may.
    ran, out = guard(tmp_path)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert out.get("go") == "false"
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(finished + 3600))
    assert out.get("next") == when
    assert f"the next may run from {when}" in ran.stdout
    assert not (nogh / "calls").exists(), "the guard called the API"

    # An hour after the last one finished, it goes again: it only delays.
    (tmp_path / "last-run").write_text(str(int(time.time()) - 3601))
    _, out = guard(tmp_path)
    assert out.get("go") == "true"
    # A guard file that is not a time never stops the sync.
    (tmp_path / "last-run").write_text("soon")
    _, out = guard(tmp_path)
    assert out.get("go") == "true"

    # The workflow, run as the runner does: the stamp of one run stops the
    # next within the hour, and then no step that reads or writes through
    # the API runs; the end is kept in the cache for the next run.
    wf = yaml.safe_load((FLOWS / "org-drift.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["drift"]["steps"]
    where = {x.get("id"): i for i, x in enumerate(steps) if x.get("id")}
    assert "guard" in where, "org-drift.yml has no hourly guard"
    at, stamp = where["guard"], where["stamp"]
    restore, save = steps[at - 1], steps[stamp + 1]
    assert restore["uses"].startswith("actions/cache/restore@")
    assert save["uses"].startswith("actions/cache/save@")
    assert save["with"]["path"] == restore["with"]["path"] == "${{ runner.temp }}/drift-guard"

    job = tmp_path / "job"
    (job / "work").mkdir(parents=True)
    (job / "work" / "scripts").symlink_to(ROOT / "scripts")
    first = steps_run(steps[at], job)
    assert (first.code, first.output.get("go")) == (0, "true"), first.stdout + first.stderr
    ended = steps_run(steps[stamp], job)
    assert ended.code == 0, ended.stdout + ended.stderr
    again = steps_run(steps[at], job)
    assert (again.code, again.output.get("go")) == (0, "false"), again.stdout + again.stderr
    assert "the next may run from " in again.stdout

    ctx = {"steps.guard.outputs.go": "false", "github.ref": "refs/heads/main",
           "steps.sync.outputs.token": "t", "steps.callers.outputs.token": "t"}
    past = steps[at + 1:]

    def runs(x):
        return "if" not in x or evaluate(x["if"], ctx)

    assert [x.get("name") for x in past if runs(x)] == [], "past the guard, these still run"
    ctx["steps.guard.outputs.go"] = "true"
    assert all(runs(x) for x in past)
