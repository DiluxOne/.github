"""#1072: run-ref extracts the tree into repro-tree.XXXXXX, so the plugin runs
under a directory name it has nowhere else. The way's commands are expected to
run in a directory named after the checkout (its plugin slug).
"""
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PASS = '<testsuites><testsuite><testcase name="x" classname="issue-1.spec.ts"/></testsuite></testsuites>'
TEST = "tests/repro/issue-1.spec.ts"


def test_run_ref_runs_the_way_in_a_directory_named_after_the_checkout(tmp_path):
    repo, temp = tmp_path / "diluxone-users", tmp_path / "temp"
    (repo / "tests" / "repro").mkdir(parents=True)
    temp.mkdir()
    (repo / TEST).write_text("x\n")
    git = ["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", "."], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(git + ["commit", "-qm", "test: base"], cwd=repo, check=True)
    # Passes only when the command runs in a directory called diluxone-users.
    run = f'[ "$(basename "$PWD")" = diluxone-users ] && printf %s \'{PASS}\' > build/j.xml'
    spec = json.dumps({"run": run, "junit": "build/j.xml", "minutes": 1, "test": TEST})
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "RUNNER_TEMP": str(temp),
           "DX_REPRO_UNCONFINED": "1", "SPEC": spec, "GITHUB_OUTPUT": ""}
    out = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "run-ref", "HEAD", TEST],
                         cwd=repo, env=env, capture_output=True, text=True)
    outcome = [line for line in out.stdout.splitlines() if line.startswith("outcome=")][-1:]
    assert outcome == ["outcome=passed"], (out.stdout, out.stderr)
