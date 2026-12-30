"""#1784: accepting an issue again resumes the autopilot's ready pull request
that waits for that acceptance.

The step "May it start" of autopilot.yml is run with `bash -c`. `gh` is a stub
that serves issue #7 (accepted again, closed by the autopilot's open pull
request #9) and logs its calls. The gates that pass before the check for an
open pull request (holder, taken, lane, may-start, the seal) are stubbed; the
rest of the engine's scripts (`reaccepted`, `state get`, ...) run for real,
with the boards served from a RECEIPTS_FIXTURE directory. Pull request #9's
board asks a maintainer for `accepted`.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

GH = '''#!{py}
import json, os, subprocess, sys
a = sys.argv[1:]
open(os.environ["GH_LOG"], "a").write(" ".join(a) + "\\n")
board = open(os.environ["BOARD_FILE"]).read()
issue = {{"state": "OPEN", "labels": [{{"name": "accepted"}}], "comments": [], "closedByPullRequestsReferences": [{{"number": 9}}], "type": None}}
pr = {{"number": 9, "state": "OPEN", "isDraft": False, "body": "Closes #7", "labels": [{{"name": "autopilot"}}],
       "comments": [{{"author": {{"login": "soydiloreto"}}, "body": "Go with the second option.", "createdAt": "2026-12-27T04:21:00Z"}},
                    {{"author": {{"login": "dilux-bot"}}, "body": board, "createdAt": "2026-12-27T04:22:00Z"}}]}}
data = issue if a[:2] in (["issue", "view"], ["api", "repos/o/r/issues/7"]) else pr if a[:2] == ["pr", "view"] else None
if data is None:
    sys.exit(0)
if "--json" in a:
    data = {{k: data.get(k) for k in a[a.index("--json") + 1].split(",")}}
if "--jq" in a:
    sys.stdout.write(subprocess.run(["jq", "-r", a[a.index("--jq") + 1]], input=json.dumps(data), capture_output=True, text=True).stdout)
else:
    print(json.dumps(data))
'''

PYTHON = '''#!{py}
import os, sys
a = sys.argv[1:]
fake = {{("autopilot.py", "holder"): "", ("autopilot.py", "taken"): "", ("autopilot.py", "lane"): "human-issue",
        ("autopilot.py", "may-start"): "", ("autopilot.py", "unlinked-pr"): "", ("autopilot.py", "blockers"): "[]",
        ("receipts.py", "verify-prd"): "match"}}
key = (os.path.basename(a[0]), a[1] if len(a) > 1 else "") if a else None
if key in fake:
    print(fake[key])
    sys.exit(0)
os.execv("{py}", ["{py}"] + a)
'''


def board_comment(state):
    text = json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    state = dict(state, sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())
    return "<!-- dx-board -->\n<!-- dx-state v1 " + json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + " -->"


def test_accepting_again_resumes_the_ready_autopilot_pull_request_that_waits_for_accepted(tmp_path):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "autopilot.yml").read_text(encoding="utf-8"))
    step = next(s for s in wf["jobs"]["prep"]["steps"] if s.get("id") == "may")
    waits = {"role": "a maintainer", "who": ["soydiloreto"], "what": "Add `accepted` to https://github.com/o/r/issues/7",
             "step": "an acceptance@1784"}
    board = board_comment({"waits": waits, "runs": [{"n": 1, "free": False}]})

    work, stubs, fixture = tmp_path / "work", tmp_path / "bin", tmp_path / "fixture"
    work.mkdir()
    stubs.mkdir()
    (fixture / "comments" / "9").mkdir(parents=True)
    (fixture / "comments" / "9" / "board.md").write_text(board, encoding="utf-8")
    (work / ".dx-central").symlink_to(ROOT)
    (tmp_path / "board.md").write_text(board, encoding="utf-8")
    for name, body in (("gh", GH), ("python3", PYTHON)):
        (stubs / name).write_text(body.format(py=sys.executable), encoding="utf-8")
        (stubs / name).chmod(0o755)

    env = {k: "" for k in step["env"]}
    env.update(
        PATH=f"{stubs}:/usr/bin:/bin", HOME=str(tmp_path), GH_TOKEN="x", GITHUB_REPOSITORY="o/r",
        GITHUB_OUTPUT=str(tmp_path / "out"), RUNNER_TEMP=str(tmp_path), RECEIPTS_FIXTURE=str(fixture),
        GH_LOG=str(tmp_path / "gh.log"), BOARD_FILE=str(tmp_path / "board.md"),
        MODE="start", AS="start", ISSUE="7", PR="", QUEUE="false", SWEPT_QUEUE="false",
    )
    (tmp_path / "out").write_text("", encoding="utf-8")
    (tmp_path / "gh.log").write_text("", encoding="utf-8")
    done = subprocess.run(["bash", "-c", step["run"]], env=env, cwd=work, capture_output=True, text=True)

    output = (tmp_path / "out").read_text(encoding="utf-8")
    calls = (tmp_path / "gh.log").read_text(encoding="utf-8").splitlines()
    continued = any(c.startswith("issue edit 7") and "--add-label autopilot:continue" in c for c in calls)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "go=true" in output.splitlines() or continued, (
        "no round started on the autopilot's ready pull request #9 that waits for `accepted`: "
        + done.stdout + "\n" + output + "\n" + "\n".join(calls))
