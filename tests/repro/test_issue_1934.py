"""#1934: the hourly sweep reads a ready autopilot pull request whose head has a
red job of a run that is still going. Its step says `rerun`, GitHub refuses the
re-run ("already running", nothing to ask), and the merge queue's drop of the
pull request is never read, so no round is asked for until that run ends.

The test runs the sweep's step "Bring each one in step" with `bash -c`, a fake
`gh`, and a fake `python3` that answers the engine's reads (the checks at the
head, the queue's drop) and runs the engine's real `head-checks --apply`, whose
re-run the fake `gh` refuses as GitHub does.
"""
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/dilux-agentic-workflow"
RUN = 52712148477

PR = {
    "number": 217, "isDraft": False, "mergeStateStatus": "CLEAN", "headRefOid": "a" * 40, "baseRefName": "main",
    "labels": [{"name": "autopilot"}], "author": {"login": "dilux-bot"}, "body": "Closes #200",
    "closingIssuesReferences": [{"number": 200}], "headRefName": "fix/200-x", "isCrossRepository": False,
}
STEPS = [{"step": "rerun", "check": "mutations / job 1", "id": RUN, "target": "failed", "why": "a job of `mutations` is red"}]

GH = """#!/bin/bash
echo "gh $*" >> "$DX_LOG"
case "$1 $2" in
  "search prs") echo "$DX_REPO 217" ;;
  "pr view") cat "$DX_PR" ;;
  "issue view") echo '["accepted"]' ;;
  "api -X") case "$*" in *rerun*) echo "gh: This workflow is already running (HTTP 403)" >&2; exit 1 ;; esac ;;
esac
exit 0
"""

PYTHON3 = """#!/bin/bash
echo "python3 $*" >> "$DX_LOG"
script=${1##*/}; cmd=${2:-}
if [ "$script" = autopilot.py ]; then
  case $cmd in
    in-merge-queue|head-gates-failed) echo false ;;
    head-checks) if [[ " $* " == *" --apply "* ]]; then exec "$DX_REAL_PYTHON" "$@"; fi; cat "$DX_STEPS" ;;
    sweep) printf 'rerun\\tred at its head\\n' ;;
    queue-dropped) echo "the merge queue dropped it at its head"; exit 0 ;;
    queue-answer) echo "its round is asked for"; exit 0 ;;
  esac
elif [ "$script" = receipts.py ] && [ "$cmd" = state ] && [ "${3:-}" = get ]; then
  echo '{}'
fi
exit 0
"""


def step(name):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "autopilot-sweep.yml").read_text(encoding="utf-8"))
    return next(s for s in wf["jobs"]["sweep"]["steps"] if s.get("name") == name)


def test_a_dropped_pull_request_gets_its_round_while_its_red_job_run_still_goes(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("gh", GH), ("python3", PYTHON3)):
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    (tmp_path / "pr.json").write_text(json.dumps(PR), encoding="utf-8")
    (tmp_path / "steps.json").write_text(json.dumps(STEPS), encoding="utf-8")
    (tmp_path / ".dx-central").symlink_to(ROOT, target_is_directory=True)
    (tmp_path / "runner").mkdir()
    log = tmp_path / "calls.log"
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path), "DX_LOG": str(log), "DX_REPO": REPO,
        "DX_PR": str(tmp_path / "pr.json"), "DX_STEPS": str(tmp_path / "steps.json"), "DX_REAL_PYTHON": sys.executable,
        "GH_TOKEN": "x", "OWNER": "DiluxOne", "REPO": REPO, "RUNNER_TEMP": str(tmp_path / "runner"),
        "GITHUB_OUTPUT": str(tmp_path / "out"), "POOL_QUEUED": "0", "DX_AUTOPILOT": "",
    }
    done = subprocess.run(["bash", "-c", step("Bring each one in step")["run"]], env=env, cwd=tmp_path, capture_output=True, text=True)
    calls = log.read_text(encoding="utf-8").splitlines()
    assert any(f"actions/runs/{RUN}/rerun" in c for c in calls), f"the re-run was never asked for:\n{done.stdout}\n{done.stderr}"
    answers = [c for c in calls if "autopilot.py queue-answer" in c]
    assert len(answers) == 1, f"the merge queue's drop was not answered (asked {len(answers)} times):\n{done.stdout}\n{done.stderr}"
