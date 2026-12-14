"""#1146: a change whose every path is mapped, to entries with no specs (a unit
test, a workflow), runs only the smoke set in the merge queue's group, never
the whole E2E suite; a path nothing maps still runs it whole. The plan comes
from scripts/repro-ways.py affected and is read by scripts/e2e-run.sh; npx is
stood in."""
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SMOKE = "tests/e2e/specs/smoke.spec.ts"


def plan(paths, tmp_path):
    policy = tmp_path / "policy.yml"
    policy.write_text("repro:\n  affected:\n    - paths: ['tests/Unit/**', '.github/workflows/**']\n      tests: []\n")
    out = subprocess.run(["python3", str(ROOT / "scripts/repro-ways.py"), "affected"], input="\n".join(paths), text=True,
                         capture_output=True, cwd=tmp_path, env=dict(os.environ, DIR=str(tmp_path), REPO_POLICY=str(policy)))
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1].split("=", 1)[1] if out.stdout.startswith("plan=") else out.stdout)
    got["smoke"] = [SMOKE]
    return got


def queue_run(the_plan, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "npx").write_text('#!/bin/sh\necho "npx $*" >> calls.log\nexit 0\n')
    (bin_dir / "npx").chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", RUN="npx playwright test", TARGETED=json.dumps(the_plan),
               SITE="single", LEVEL="queue", CENTRAL=str(ROOT))
    ran = subprocess.run(["bash", str(ROOT / "scripts/e2e-run.sh"), "run"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    return (tmp_path / "calls.log").read_text()


def test_c3_every_path_mapped_to_no_spec_runs_the_smoke_set_alone(tmp_path):
    the_plan = plan(["tests/Unit/AccountTest.php", ".github/workflows/ci.yml"], tmp_path)
    assert the_plan["mapped"] is True and the_plan["targeted"] is False
    calls = queue_run(the_plan, tmp_path)
    assert SMOKE in calls


def test_c2_a_path_nothing_maps_runs_the_whole_suite(tmp_path):
    the_plan = plan(["tests/Unit/AccountTest.php", "includes/account.php"], tmp_path)
    assert the_plan["mapped"] is False
    calls = queue_run(the_plan, tmp_path)
    assert SMOKE not in calls
