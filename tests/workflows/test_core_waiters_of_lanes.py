"""#1231: an issue a lane accepted by policy (no `accepted` label, only its
`lane:<name>`) that waits on the core starts once the core is free, like a
person's accepted issue. autopilot-sweep.yml's "Bring each one in step" run
with gh stood in and scripts/receipts.py's fixture boards."""
import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def sweep_run():
    wf = yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))
    return next(s for s in wf["jobs"]["sweep"]["steps"] if s.get("name") == "Bring each one in step")["run"]


class World:
    """o/r whose only open issue, #9, carries LABEL; no open autopilot pull
    request: a gh that logs every call."""

    def __init__(self, tmp_path, label):
        self.fx = tmp_path / "fx"
        self.fx.mkdir(parents=True)
        (tmp_path / ".dx-central").symlink_to(ROOT)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        self.log = tmp_path / "calls.log"
        self.log.write_text("")
        (bin_dir / "gh").write_text(
            "#!/bin/bash\n"
            f'echo "gh $*" >> "{self.log}"\n'
            'case "$*" in\n'
            "  'search prs'*) ;;\n"
            f"  'search issues'*'--label {label} '*) echo 'o/r 9' ;;\n"
            "  'search issues'*) ;;\n"
            f"  *'search/issues'*'label:\"{label}\"'*) echo 1 ;;\n"
            "  *'search/issues'*) echo 0 ;;\n"
            "  *'--json body'*) echo body ;;\n"
            "esac\n")
        (bin_dir / "gh").chmod(0o755)
        self.tmp = tmp_path
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path), GITHUB_REPOSITORY="o/r",
                        RECEIPTS_FIXTURE=str(self.fx), OWNER="o", REPO="o/r", DX_BOT_APP="dilux-bot", DX_BOT_LOGIN="dilux-bot[bot]")
        self.env.pop("DX_IO", None)

    def run(self, run, **env):
        done = subprocess.run(["bash", "-c", run], env=dict(self.env, **env), capture_output=True, text=True, timeout=120, cwd=self.tmp)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    def started(self):
        return re.findall(r"gh issue edit (\d+) --repo o/r --add-label autopilot:continue", self.log.read_text())


def test_c1_a_reproduced_bug_waiting_on_a_free_core_starts(tmp_path):
    w = World(tmp_path, "lane:bugfix-reproduced")
    w.run("python3 .dx-central/scripts/receipts.py state set core_wait=5", NUMBER="9")
    out = w.run(sweep_run())
    assert w.started() == ["9"], out


def test_c2_it_searches_accepted_and_each_policy_lane_never_a_persons_lane(tmp_path):
    w = World(tmp_path, "accepted")
    w.run(sweep_run())
    searched = set(re.findall(r"gh search issues .*?--label (\S+)", w.log.read_text()))
    assert {"accepted", "lane:bugfix-reproduced", "lane:platform", "lane:org-sync", "lane:security-carry"} <= searched
    assert not searched & {"lane:release", "lane:adopt"}
