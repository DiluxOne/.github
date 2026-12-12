"""#1056: the fix round reads a failed job's log of the required workflow.

`gh run view --job <id> --log-failed` looks the run's workflow up in the
caller repository and 404s when it lives in DiluxOne/.github, so the round
saw an empty log. `gh` is stood in: that command fails as the report shows,
and the jobs' logs endpoint answers.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FAKE_GH = r'''#!{python}
import json, sys
a = sys.argv[1:]
line = " ".join(a)
if a[:2] == ["run", "view"]:
    sys.stderr.write("failed to get run: HTTP 404: Not Found (https://api.github.com/repos/acme/app/actions/workflows/396457032)\n")
    sys.exit(1)
if a[:1] == ["api"] and "/actions/runs/77/jobs" in line:
    job = {{"id": 4242, "name": "test-first / Test first", "conclusion": "failure",
           "html_url": "https://github.com/acme/app/actions/runs/77/job/4242"}}
    print(json.dumps([{{"jobs": [job]}}]))
elif a[:1] == ["api"] and "/issues/5/comments" in line:
    print("[[]]")
elif a[:1] == ["api"] and line.rstrip().endswith("/actions/jobs/4242/logs"):
    print("2026-01-01T00:00:00Z ##[group]Run the test\\nAssertionError: the test passes at the base\\n##[error]Process completed with exit code 1.")
elif a[:2] == ["pr", "view"]:
    print(json.dumps({{"headRefOid": "abc123", "body": "Closes #1"}}))
else:
    sys.stderr.write("unexpected gh call: " + line + "\n")
    sys.exit(1)
'''


def test_the_fix_round_reads_the_log_of_a_failed_job_of_the_required_workflow(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable))
    gh.chmod(0o755)
    io = tmp_path / "io"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_REPOSITORY": "acme/app",
        "GITHUB_RUN_ID": "77",
        "PR": "5",
        "NUMBER": "",
        "BODY": "",
        "QUEUE": "",
        "DX_IO": str(io),
    }
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "inputs", "fix"],
                         capture_output=True, text=True, cwd=ROOT, env=env)
    checks = io / "checks.md"
    text = checks.read_text(encoding="utf-8") if checks.exists() else ""
    assert "AssertionError: the test passes at the base" in text, (out.returncode, out.stdout, out.stderr, text)
