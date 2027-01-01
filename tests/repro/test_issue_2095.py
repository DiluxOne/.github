"""#2095: the end of an autopilot start whose Spec step was cut by its time
limit (`##[error]The action has timed out.` in the Spec job's log) is an
infrastructure failure: the issue's board gets `infra_rerun` for the hourly
sweep and the issue gets no `needs-human`. Runs `autopilot.py end` as the
workflow's "The end rule" step does, with a fake `gh` on PATH."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

GH_STUB = '''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(a) + "\\n")
if a[:2] in (["issue", "view"], ["pr", "view"]) and "comments" in a:
    print(json.dumps({"comments": []}))
elif a[:2] == ["issue", "view"]:
    print(json.dumps({"body": "", "labels": [{"name": "accepted"}], "comments": []}))
elif a[:1] == ["api"] and a[1].endswith("/actions/runs/55/attempts/1/jobs"):
    print(json.dumps({"jobs": [{"id": 901, "name": "Autopilot / Autopilot · the Spec", "conclusion": "failure"}]}))
elif a[:1] == ["api"] and a[1].endswith("/actions/jobs/901/logs"):
    print("2027-01-01T18:40:00.0000000Z Claude writes the Spec")
    print("2027-01-01T19:01:05.0000000Z ##[error]The action has timed out.")
'''


def test_a_spec_step_cut_by_its_time_limit_is_rerun_and_not_sent_to_a_person(tmp_path):
    stub = tmp_path / "bin" / "gh"
    stub.parent.mkdir()
    stub.write_text(GH_STUB, encoding="utf-8")
    stub.chmod(0o755)
    fx = tmp_path / "fx"
    fx.mkdir()
    log = tmp_path / "gh.log"
    env = {
        "PATH": f"{stub.parent}:/usr/local/bin:/usr/bin:/bin", "HOME": str(tmp_path), "GH_LOG": str(log),
        "RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": "o/r", "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]",
        "NUMBER": "7", "MODE": "start", "RUN_URL": "https://github.com/o/r/actions/runs/55", "RUNNER_TEMP": str(tmp_path),
        "GITHUB_RUN_ID": "55", "GITHUB_RUN_ATTEMPT": "1", "SPEC_RESULT": "failure", "SPEC_AGENT": "failure",
        "SPEC_OUTCOME": "failure", "FAILED": "spec", "WORK_RESULT": "skipped",
        "GITHUB_OUTPUT": str(tmp_path / "out.txt"), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
    }
    done = subprocess.run([sys.executable, "scripts/autopilot.py", "end"], env=env, cwd=ROOT, capture_output=True, text=True)
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    labelled = [c for c in calls if c[1:2] == ["edit"] and "needs-human" in c]
    board = subprocess.run([sys.executable, "scripts/receipts.py", "state", "get"],
                           env=dict(env, ITEM="issue"), cwd=ROOT, capture_output=True, text=True)
    state = json.loads(board.stdout or "{}")
    assert state.get("infra_rerun") == 55, (state, done.stdout, done.stderr)
    assert not labelled, (labelled, done.stdout)
