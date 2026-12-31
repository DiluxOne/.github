"""#2014: an issue that got its turn on the core and found no place
(`core_started` and `capacity_wait` on its board) is started by the sweep's
"Start a missed one" step once a place is free."""
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

PYTHON_STUB = r"""#!/bin/bash
echo "$*" >> "$STUB_DIR/python.log"
case "$(basename "$1") ${2:-}" in
  "autopilot.py candidates") echo "DiluxOne/.github 1984" ;;
  "receipts.py state") [ "${3:-}" != get ] || cat "$STUB_DIR/board.json" ;;
  "receipts.py verify-prd") echo ok ;;
  "autopilot.py accepted") echo accepted ;;
  "autopilot.py may-start") echo ok ;;
  "autopilot.py closed-hold") exit 1 ;;
  "autopilot.py blockers") echo '[]' ;;
  "autopilot.py runs-in-use") echo '{"repo": 0, "org": 0}' ;;
  "autopilot.py next-step") cat > /dev/null; echo '{"action": "draft"}' ;;
  "autopilot.py sweep") cat > /dev/null; printf 'start\tthere is a place\n' ;;
esac
exit 0
"""

GH_STUB = r"""#!/bin/bash
echo "$*" >> "$STUB_DIR/gh.log"
case "$*" in
  *contents*) ;;
  "api repos/"*"/issues/1984 "*) echo Bug ;;
  "issue view"*) echo '{"body": "x", "labels": [{"name": "accepted"}]}' ;;
  "pr list"*) echo '[]' ;;
esac
exit 0
"""


def step(workflow, job, name):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))
    return next(s for s in wf["jobs"][job]["steps"] if s.get("name") == name or s.get("id") == name)


def test_the_sweep_starts_an_issue_that_had_its_turn_and_found_no_place(tmp_path):
    script = step("autopilot-sweep.yml", "sweep", "Start a missed one")["run"]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("python3", PYTHON_STUB), ("gh", GH_STUB)):
        (bin_dir / name).write_text(body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    (tmp_path / "board.json").write_text(
        '{"core_started": "2026-12-31T05:54:06Z", "capacity_wait": "2 of 2 runs are in use"}', encoding="utf-8"
    )
    runner_temp = tmp_path / "runner"
    runner_temp.mkdir()
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "STUB_DIR": str(tmp_path),
        "RUNNER_TEMP": str(runner_temp),
        "GH_TOKEN": "x",
        "OWNER": "DiluxOne",
        "REPO": ".github",
        "DX_AUTOPILOT": "true",
        "FAMILY_TOKEN": "",
        "ORG_IN_USE": "0",
        "DX_BOT_APP": "dilux-bot",
        "GITHUB_OUTPUT": str(tmp_path / "out"),
    }
    subprocess.run(["bash", "-c", script], env=env, cwd=tmp_path, capture_output=True, text=True)
    gh_log = (tmp_path / "gh.log").read_text(encoding="utf-8") if (tmp_path / "gh.log").exists() else ""
    assert "issue edit 1984 --repo DiluxOne/.github --add-label autopilot:continue" in gh_log
