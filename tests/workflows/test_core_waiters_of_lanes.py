"""#1231: an issue a lane accepted by policy (no `accepted` label, only its
`lane:<name>`) that waits on the core starts once the core is free, like a
person's accepted issue. autopilot-sweep.yml's "Bring each one in step" run
with gh stood in and scripts/receipts.py's fixture boards. #1438: the
candidates are autopilot.py accept-queries' searches, and the one
predicate (autopilot.py accepted) says it is accepted."""
import os
import re
import subprocess
from pathlib import Path

import yaml

from accepted_fx import graphql_case, lane_issue, lane_run, search_arm, seal, write_issues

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
        issue = lane_issue(9, label[len("lane:"):]) if label.startswith("lane:") else None
        if issue:
            seal(self.fx, 9, issue["body"])
        (bin_dir / "gh").write_text(
            "#!/bin/bash\n"
            f'echo "gh $*" >> "{self.log}"\n'
            'case "$*" in\n'
            + (graphql_case(write_issues(tmp_path, {9: issue})) if issue else "") +
            search_arm([9], when=f"'label:\"{label}\"'") + search_arm() +
            "  'search prs'*) ;;\n"
            "  'search issues'*) ;;\n"
            "  *'--json body'*) echo body ;;\n"
            "esac\n")
        (bin_dir / "gh").chmod(0o755)
        self.tmp = tmp_path
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path), GITHUB_REPOSITORY="o/r",
                        RECEIPTS_FIXTURE=str(self.fx), OWNER="o", REPO="o/r", DX_BOT_APP="dilux-bot", DX_BOT_LOGIN="dilux-bot[bot]",
                        LANE_RUN=str(lane_run(tmp_path, "issue-repro.yml")))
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
    searched = set(re.findall(r'gh api -X GET search/issues -f q=is:issue is:open (.*?) repo:o/r', w.log.read_text()))
    assert {'label:"accepted"', 'label:"lane:bugfix-reproduced"', 'label:"lane:platform"', 'label:"lane:org-sync"',
            'label:"lane:security-carry"', "has:parent-issue"} <= searched
    assert not searched & {'label:"lane:release"', 'label:"lane:adopt"', 'label:"lane:human-issue"'}
