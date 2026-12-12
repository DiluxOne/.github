"""#1056: the autopilot reads a failed job's log from the jobs' logs API,
since `gh run view --log-failed` 404s on a job of the organisation's
required workflow (it lives in DiluxOne/.github) and refuses a run still in
progress. The check round's stop (`autopilot.py checks-stop`) quotes what
it could not read, or the review's cap, and never asks for a re-run of an
"empty log"."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NOT_FOUND = "failed to get run: HTTP 404: Not Found (https://api.github.com/repos/o/r/actions/workflows/396457032)"
CAPPED = "5 automatic reviews already ran on this pull request; the verdict from aca2165 stands and auto-merge is off. Add the review:full label for another review."

# gh as the check round calls it: the run's failed jobs, the pull request's
# comments and head, and each job's log, from the API (LOGS: "unread" or
# "capped"); `gh run view` fails as it does on a required workflow's job.
GH = r'''#!{python}
import json, os, sys
a = sys.argv[1:]
line = " ".join(a)
if a[:2] == ["run", "view"]:
    sys.stderr.write({not_found!r} + "\n"); sys.exit(1)
if "/actions/runs/1/jobs" in line:
    print(json.dumps([{{"jobs": [{{"id": 5, "name": "review / Claude review", "conclusion": "failure", "html_url": "https://x/5"}}]}}]))
elif "/issues/8/comments" in line:
    print("[[]]")
elif a[:2] == ["pr", "view"]:
    print(json.dumps({{"headRefOid": "abc"}}))
elif line.endswith("/actions/jobs/5/logs") and os.environ["LOGS"] == "capped":
    print("2026-12-12T04:00:40.1Z ##[group]Run set -euo pipefail\n2026-12-12T04:00:40.2Z ##[endgroup]\n"
          "2026-12-12T04:00:40.3Z ##[warning]" + {capped!r} + "\n2026-12-12T04:00:40.7Z ##[error]Process completed with exit code 1.")
elif line.endswith("/actions/jobs/5/logs"):
    sys.stderr.write("HTTP 410: Gone\n"); sys.exit(1)
else:
    sys.stderr.write("unexpected gh " + line + "\n"); sys.exit(1)
'''


def checks_stop(tmp_path, logs):
    gh = tmp_path / "gh"
    gh.write_text(GH.format(python=sys.executable, not_found=NOT_FOUND, capped=CAPPED), encoding="utf-8")
    gh.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "GITHUB_REPOSITORY": "o/r", "PR": "8",
           "GITHUB_RUN_ID": "1", "LOGS": logs}
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "checks-stop"], env=env,
                          capture_output=True, text=True, timeout=60)


def test_c3_a_log_that_could_not_be_read_stops_quoting_gh_error(tmp_path):
    done = checks_stop(tmp_path, "unread")
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("<!-- dx-autopilot-stop -->")
    assert "could not be read" in done.stdout and "HTTP 410: Gone" in done.stdout
    assert "empty log" not in done.stdout.lower() and "re-run" not in done.stdout.lower()


def test_c3_a_review_that_spent_its_reviews_stops_quoting_its_line(tmp_path):
    done = checks_stop(tmp_path, "capped")
    assert done.returncode == 0, done.stderr
    assert CAPPED in done.stdout and "`review:full`" in done.stdout
    assert "empty log" not in done.stdout.lower() and "re-run" not in done.stdout.lower()


@pytest.mark.parametrize("call", ['"run", "view", "--job"', '"run", "view", str(r["id"])', '"--log-failed"'])
def test_no_round_reads_a_log_with_gh_run_view(call):
    assert call not in (ROOT / "scripts" / "autopilot.py").read_text(encoding="utf-8")


def test_c2_the_queue_reads_each_failed_job_and_says_what_it_could_not(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("autopilot_1056", ROOT / "scripts" / "autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    jobs = {"jobs": [{"id": 1, "name": "E2E", "conclusion": "failure"}, {"id": 2, "name": "Lint", "conclusion": "failure"},
                     {"id": 3, "name": "Build", "conclusion": "success"}]}
    monkeypatch.setattr(ap, "gh", lambda *a, **k: json.dumps([jobs]))
    logs = {1: ("\n".join(f"line {i}" for i in range(1000)) + "\nAssertionError: e2e", ""), 2: ("", NOT_FOUND)}
    monkeypatch.setattr(ap, "job_log", lambda repo, job: logs[job])
    text, error = ap.run_failed_logs("o/r", 5)
    assert error == "" and "AssertionError: e2e" in text and "line 0\n" not in text
    # The note on what could not be read comes last: cutting the run's log to its end keeps it.
    assert text.splitlines()[-1] == f"The log could not be read: gh said: {NOT_FOUND}"
    assert "the log could not be read" in ap.queue_log_text(9, [({"name": "Plugin tests"}, text, error)])[-2000:].lower()
    logs[1] = ("", "HTTP 410: Gone")
    assert ap.run_failed_logs("o/r", 5) == ("", f"E2E: HTTP 410: Gone; Lint: {NOT_FOUND}")
    monkeypatch.setattr(ap, "gh", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("HTTP 404: run")))
    assert ap.run_failed_logs("o/r", 5) == ("", "HTTP 404: run")
    said = ap.queue_log_text(9, [({"name": "Plugin tests"}, "", "HTTP 404: run")])
    assert "The log could not be read: gh said `HTTP 404: run`" in said and "```" not in said


def test_c2_a_run_with_many_failed_jobs_keeps_every_job_within_the_lines(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("autopilot_1056_many", ROOT / "scripts" / "autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    jobs = {"jobs": [{"id": i, "name": f"job {i}", "conclusion": "failure"} for i in range(20)]}
    monkeypatch.setattr(ap, "gh", lambda *a, **k: json.dumps([jobs]))
    monkeypatch.setattr(ap, "job_log", lambda repo, job: ("\n".join(f"line {n}" for n in range(100)), ""))
    text, error = ap.run_failed_logs("o/r", 5)
    assert error == "" and len(text.splitlines()) <= ap.QUEUE_LINES
    said = ap.queue_log_text(9, [({"name": "Plugin tests"}, text, error)])
    assert "=== job 0 ===" in said and "=== job 19 ===" in said
