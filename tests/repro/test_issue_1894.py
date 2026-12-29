"""#1894: a round whose machine GitHub shut down (the work job and its agent's
step end `cancelled`, the log says "The runner has received a shutdown signal")
is taken as the infrastructure's failure by the end: run again, no
`needs-human`, no comment that the round left conflicts unresolved.

Runs `scripts/autopilot.py end` as a command, with a fake `gh` on PATH and the
board in a RECEIPTS_FIXTURE directory.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHUTDOWN = "2026-12-29T15:48:05.1234567Z ##[error]The runner has received a shutdown signal. This can happen when the runner service is stopped."
BODY = """## 🎯 Acceptance criteria

<!-- dx-checklist -->
- [ ] **C1** Given a thing, when it runs, then it works.
  Test: tests/test_x.py
<!-- /dx-checklist -->
"""

GH_STUB = f"""#!{sys.executable}
import json, os, sys
a = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(a) + "\\n")
if a[:2] == ["pr", "view"] and "comments" in a:
    print(json.dumps({{"comments": []}}))
elif a[:2] == ["issue", "view"]:
    print(json.dumps({{"body": "", "labels": [{{"name": "accepted"}}], "comments": []}}))
elif a[:2] == ["pr", "view"]:
    print(json.dumps({{"body": os.environ["PR_BODY"], "isDraft": True, "headRefOid": "a" * 40}}))
elif a[:1] == ["api"] and a[1] == "repos/o/r/actions/runs/55/attempts/1/jobs":
    print(json.dumps({{"jobs": [
        {{"id": 900, "name": "Autopilot / Autopilot (continue) · the work", "conclusion": "cancelled"}},
        {{"id": 901, "name": "Autopilot / Autopilot · the Spec", "conclusion": "skipped"}}]}}))
elif a[:2] == ["api", "repos/o/r/actions/jobs/900/logs"]:
    print(os.environ["JOB_LOG"])
"""


def test_a_round_whose_runner_was_shut_down_is_run_again_not_a_conflict_left(tmp_path):
    fx = tmp_path / "fx"
    fx.mkdir()
    stub = tmp_path / "bin" / "gh"
    stub.parent.mkdir()
    stub.write_text(GH_STUB, encoding="utf-8")
    stub.chmod(0o755)
    log = tmp_path / "gh.log"
    out = tmp_path / "out.txt"
    env = {
        "PATH": f"{stub.parent}:/usr/local/bin:/usr/bin:/bin", "HOME": str(tmp_path),
        "GH_LOG": str(log), "PR_BODY": BODY, "JOB_LOG": SHUTDOWN, "RECEIPTS_FIXTURE": str(fx),
        "GITHUB_REPOSITORY": "o/r", "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]",
        "NUMBER": "7", "PR": "8", "MODE": "continue", "RUNS": "1",
        "RUN_URL": "https://github.com/o/r/actions/runs/55", "RUNNER_TEMP": str(tmp_path),
        "GITHUB_RUN_ID": "55", "GITHUB_RUN_ATTEMPT": "1",
        # The work job and its agent's step ended cancelled, nobody cancelled the run.
        "WORK_RESULT": "cancelled", "AGENT_OUTCOME": "cancelled",
        # The round started in conflict with main and never merged it.
        "CONFLICTED": "true", "MAIN_AT": "b" * 40,
        "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
    }
    board = dict(env, ITEM="pr", NUMBER="8")
    set_board = subprocess.run(
        [sys.executable, "scripts/receipts.py", "state", "set", 'runs=[{"n": 1, "free": false}]'],
        env=board, cwd=ROOT, capture_output=True, text=True)
    assert set_board.returncode == 0, set_board.stderr

    done = subprocess.run([sys.executable, "scripts/autopilot.py", "end"], env=env, cwd=ROOT, capture_output=True, text=True)

    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    comments = [c[c.index("--body") + 1] for c in calls if c[:2] in (["pr", "comment"], ["issue", "comment"]) and "--body" in c]
    verdict = re.search(r"^verdict=(.*)$", out.read_text(encoding="utf-8") if out.exists() else "", re.M)
    detail = (done.stdout + done.stderr)[-1500:]

    # The infrastructure's failure: run again by the sweep (verdict `rerun`), nobody asked.
    assert verdict and verdict.group(1) == "rerun", detail
    assert not [c for c in calls if c[1:2] == ["edit"] and "needs-human" in c], calls
    assert not [b for b in comments if "unresolved" in b], comments
