"""The engine's `read` of a pull request's run (#1610 C6).

A fork's pull request: its `pull_request` runs hold no secret (C1), and the
engine, which holds them, runs nothing for it: `pr-run.py read` refuses a run
whose head repository is not this one, whatever its artifact says, and every
job of the engine that holds a secret waits on `read`'s `go`. Its review is
skipped, as before #1610: `mirror` says so on its head.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
SCRIPT = ROOT / "scripts/pr-run.py"
SHA = "f" * 40


def read(tmp_path, run, record=None, pr=None, jobs=()):
    """`pr-run.py read` on the workflow_run RUN, with gh stood in."""
    assert SCRIPT.is_file(), "no scripts/pr-run.py"
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"workflow_run": run, "repository": {"full_name": "o/r"}}), encoding="utf-8")
    art = tmp_path / "art.txt"
    if record is not None:
        art.write_bytes(record)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    calls = tmp_path / "calls"
    (bin_ / "gh").write_text(f"""#!/usr/bin/env bash
echo "$*" >> {calls}
case "$*" in
  *"/jobs?"*) echo '[{{"jobs": {json.dumps(list(jobs))}}}]' ;;
  *"/pulls/"*) echo '{json.dumps(pr or {})}' ;;
esac
""", encoding="utf-8")
    (bin_ / "gh").chmod(0o755)
    out = tmp_path / "out"
    env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", GITHUB_EVENT_PATH=str(event), GITHUB_OUTPUT=str(out),
               GITHUB_REPOSITORY="o/r", DX_BOT_LOGIN="bot[bot]")
    env.pop("GITHUB_STEP_SUMMARY", None)
    done = subprocess.run([sys.executable, str(SCRIPT), "read", str(art)], capture_output=True, text=True, env=env, timeout=60)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from steps import outputs
    got = outputs(out.read_text(encoding="utf-8")) if out.exists() else {}
    return done, got, (calls.read_text(encoding="utf-8") if calls.exists() else "")


def test_c6_a_forks_run_is_refused_whatever_its_record_says(tmp_path):
    run = {"id": 5, "name": "Pull request", "event": "pull_request", "head_sha": SHA, "head_repository": {"full_name": "someone/r"}}
    for i, record in enumerate((None, b"12\nopened\n", b"$(id)\nopened\n")):
        d = tmp_path / str(i)
        d.mkdir()
        done, got, calls = read(d, run, record)
        assert done.returncode == 0, done.stdout + done.stderr
        assert (got.get("go"), got.get("fork"), got.get("head-sha")) == ("false", "true", SHA), got
        # The pull request is never read for it: nothing of it is acted on.
        assert "/pulls/" not in calls


def test_c6_a_branch_of_the_repository_is_read_from_the_api(tmp_path):
    run = {"id": 5, "name": "Pull request", "event": "pull_request", "head_sha": SHA, "head_repository": {"full_name": "o/r"}}
    pr = {"number": 12, "state": "open", "draft": False, "title": "t", "user": {"login": "alice", "type": "User"}, "labels": [],
          "head": {"sha": SHA, "ref": "feat/12-x", "repo": {"full_name": "o/r"}}, "base": {"sha": "b" * 40, "ref": "main"}}
    jobs = [{"name": n, "conclusion": "success"} for n in ("conventions / Conventions (branch, title, commits)", "actionlint",
                                                           "Scripts (self-tests)", "security-gate / Security gate")]
    done, got, calls = read(tmp_path, run, b"12\nopened\n", pr, jobs)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (got["go"], got["fork"], got["review"], got["number"]) == ("true", "false", "true", "12")
    assert "repos/o/r/pulls/12" in calls
    # A pull request the API says comes from a fork is refused too.
    d = tmp_path / "forked"
    d.mkdir()
    _, got, _ = read(d, run, b"12\nopened\n", dict(pr, head=dict(pr["head"], repo={"full_name": "someone/r"})), jobs)
    assert (got["go"], got["fork"]) == ("false", "true")


def test_c6_every_job_of_the_engine_that_holds_a_secret_waits_on_go():
    jobs = yaml.safe_load((WF / "pull-request-engine.yml").read_text(encoding="utf-8"))["jobs"]
    held = [n for n, j in jobs.items() if "secrets" in j or "secrets." in yaml.safe_dump(j)]
    assert set(held) == {"assignee", "review", "auto-merge", "autopilot-fix", "waiting", "screenshots", "merged-note"}, held
    for name in held:
        if name == "merged-note":
            # #1421 C8: the run of a push to main, never a pull request's.
            cond = str(jobs[name]["if"])
            assert "workflow_run.event == 'push'" in cond and "workflow_run.head_branch == 'main'" in cond, cond
            continue
        assert "needs.read.outputs.go == 'true'" in str(jobs[name]["if"]), name
    # The jobs that run on a fork's run hold none and run none of its code.
    for name in ("read", "mirror"):
        assert name not in held
        for s in jobs[name]["steps"]:
            if str(s.get("uses", "")).startswith("actions/checkout@"):
                assert "ref" not in s["with"], name


def test_c6_its_review_is_skipped_as_before():
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("pr_run_c6", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    calls = m.fork_payloads(SHA, True, "https://github.com/o/r/actions/runs/1", 1)
    assert [(b["name"], b["conclusion"], b["head_sha"]) for _, _, b in calls] == [("review / Claude review", "skipped", SHA)]
    mirror = yaml.safe_load((WF / "pull-request-engine.yml").read_text(encoding="utf-8"))["jobs"]["mirror"]
    assert "needs.read.outputs.fork == 'true'" in mirror["if"]
