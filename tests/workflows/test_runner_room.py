"""#1138: the autopilot's `make pre-pr` ran out of disk on a GitHub-hosted
runner (DiluxOne/diluxone-users-pro-wordpress#67). The work and verify jobs
make room first (scripts/runner-room.sh), before the tools make pre-pr needs."""
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/runner-room.sh"


def test_c1_both_jobs_make_room_before_the_tools():
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())["jobs"]
    seen = 0
    for job in jobs.values():
        names = [s.get("name", "") for s in job.get("steps", [])]
        if "The tools make pre-pr needs" in names:
            seen += 1
            assert "Room on the runner's disk" in names, names
            assert names.index("Room on the runner's disk") < names.index("The tools make pre-pr needs")
    assert seen == 2, seen


def test_c1_c2_hosted_loses_the_toolchains_self_hosted_nothing(tmp_path):
    assert SCRIPT.is_file(), "nothing makes room on the runner"
    (tmp_path / "usr/share/dotnet/x").mkdir(parents=True)
    run = lambda where: subprocess.run(["bash", str(SCRIPT)], env={**os.environ, "ROOT": str(tmp_path), "RUNNER_ENVIRONMENT": where},
                                       check=True, capture_output=True, text=True)
    run("self-hosted")
    assert (tmp_path / "usr/share/dotnet").is_dir()
    run("github-hosted")
    assert not (tmp_path / "usr/share/dotnet").exists()
