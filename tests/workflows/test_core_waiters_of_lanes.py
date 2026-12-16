"""#1231: an issue a lane accepted by policy (no `accepted` label, only its
`lane:<name>`) that waits on the core is found by the sweep once the core is
free, like a person's accepted issue. autopilot-sweep.yml's search of the
core's waiters, run with gh stood in."""
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def search_block():
    wf = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))
    for job in wf["jobs"].values():
        for step in job.get("steps", []):
            run = step.get("run") or ""
            if "core-labels.txt" in run:
                start = run.index('if [ -n "$REPO" ]; then scope=')
                end = run.index('sort -u "$RUNNER_TEMP/core-found.txt" > "$RUNNER_TEMP/core.txt"')
                return run[start:end] + 'sort -u "$RUNNER_TEMP/core-found.txt" > "$RUNNER_TEMP/core.txt"\n'
    raise AssertionError("no step searches the core's waiters by label")


def run(tmp_path, found):
    central = tmp_path / ".dx-central"
    central.mkdir()
    (central / "scripts").symlink_to(ROOT / "scripts")
    (central / "policy").symlink_to(ROOT / "policy")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "gh.log"
    gh = bin_ / "gh"
    gh.write_text(
        "#!/bin/bash\n"
        f'echo "$*" >> {log}\n'
        'if [ "$1" = search ]; then for a in "$@"; do [ "$prev" = --label ] && label=$a; prev=$a; done\n'
        f'  case $label in {found}) echo "DiluxOne/.github 1059";; esac; exit 0; fi\n'
        'echo 1\n'
    )
    gh.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path), "REPO": "DiluxOne/.github", "OWNER": "DiluxOne"}
    script = 'set -euo pipefail\nwhere=(--repo "$REPO")\n' + search_block()
    out = subprocess.run(["bash", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return (tmp_path / "core.txt").read_text().split("\n"), log.read_text()


def test_a_reproduced_bug_waiting_on_the_core_is_found(tmp_path):
    core, log = run(tmp_path, "lane:bugfix-reproduced")
    assert "DiluxOne/.github 1059" in core
    assert "--label accepted" in log and "--label lane:bugfix-reproduced" in log


def test_a_lane_a_person_accepts_is_not_searched_by_its_label(tmp_path):
    _, log = run(tmp_path, "accepted")
    assert "--label lane:release" not in log and "--label lane:adopt" not in log
