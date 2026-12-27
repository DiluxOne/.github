"""#1311: the autopilot's `verify` job runs Test first after `make pre-pr`
and must take the change's type from the pull request's title (`test(...)`),
not from the branch name (`fix/322-...`)."""
import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TITLE = "test(tests): cover the users"
BRANCH = "fix/322-users-tests"

# Stands in for scripts/test-first.py in a copy of the engine: imported, it is
# the real module; run as `plan` or `run`, it logs the TITLE it was given.
STUB = '''import json, os, sys
real = os.environ["REAL_TEST_FIRST"]
if __name__ == "__main__" and sys.argv[1:2] in (["plan"], ["run"]):
    with open(os.environ["STUB_LOG"], "a") as fh:
        fh.write(sys.argv[1] + " " + os.environ.get("TITLE", "<unset>") + "\\n")
    if sys.argv[1] == "plan":
        with open(os.environ["PLAN_FILE"], "w") as fh:
            json.dump({"result": "pass", "message": "stub"}, fh)
    sys.exit(0)
__file__ = real
exec(compile(open(real, encoding="utf-8").read(), real, "exec"), globals())
'''


def step(workflow, job, name):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))
    return next(s for s in wf["jobs"][job]["steps"] if s.get("name") == name or s.get("id") == name)


def git(cwd, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout.strip()


def test_verify_takes_test_firsts_type_from_the_pull_requests_title_not_the_branch(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    git(work, "init", "-q")
    (work / "Makefile").write_text("pre-pr:\n\t@echo pre-pr passed\n", encoding="utf-8")
    git(work, "add", "Makefile")
    git(work, "commit", "-q", "-m", "chore: base")
    base = git(work, "rev-parse", "HEAD")
    git(work, "checkout", "-q", "-b", BRANCH)
    (work / "tests").mkdir()
    (work / "tests" / "test_users.py").write_text("def test_it():\n    assert True\n", encoding="utf-8")
    git(work, "add", "tests")
    git(work, "commit", "-q", "-m", "chore(autopilot): start on #322")

    # The engine as the job has it (.dx-central), with Test first's script stubbed.
    central = work / ".dx-central"
    (central / "scripts").mkdir(parents=True)
    for entry in ROOT.iterdir():
        if entry.name not in (".git", ".dx-central", "scripts", "tests"):
            (central / entry.name).symlink_to(entry)
    for entry in (ROOT / "scripts").iterdir():
        if entry.name != "test-first.py":
            (central / "scripts" / entry.name).symlink_to(entry)
    (central / "scripts" / "test-first.py").write_text(STUB, encoding="utf-8")
    git(work, "config", "core.excludesFile", "/dev/null")
    (work / ".git" / "info" / "exclude").write_text("/.dx-central/\n/.dx-verify/\n/.dx-io/\n", encoding="utf-8")

    # The pull request's title, as `gh` says it, and the title the agent queued.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(
        '#!/bin/sh\necho "$@" >> "$STUB_GH_LOG"\n'
        'case "$*" in *--jq*) echo "$STUB_TITLE";; *) printf \'{"title": "%s"}\\n\' "$STUB_TITLE";; esac\n',
        encoding="utf-8",
    )
    gh.chmod(0o755)
    io = work / ".dx-io"
    io.mkdir()
    (io / "outbox.jsonl").write_text(json.dumps({"kind": "title", "text": TITLE}) + "\n", encoding="utf-8")

    script = step("autopilot.yml", "verify", "make pre-pr")["run"]
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "GITHUB_REPOSITORY": "Acme/widget",
        "GITHUB_OUTPUT": str(tmp_path / "out"),
        "DX_BASE": base,
        "DX_IO": str(io),
        "NUMBER": "322",
        "PR": "323",
        "BRANCH": BRANCH,
        # #1439: the step's time limit, which its env gives the deadline.
        "STEP_MINUTES": "80",
        "REAL_TEST_FIRST": str(ROOT / "scripts" / "test-first.py"),
        "STUB_LOG": str(tmp_path / "test-first.log"),
        "STUB_GH_LOG": str(tmp_path / "gh.log"),
        "STUB_TITLE": TITLE,
    }
    done = subprocess.run(["bash", "-c", script], env=env, cwd=work, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    result = json.loads((work / ".dx-verify" / "verify.json").read_text(encoding="utf-8"))
    assert result.get("rc") == 0, result  # make pre-pr passed, so Test first ran after it
    plans = [line for line in (tmp_path / "test-first.log").read_text(encoding="utf-8").splitlines() if line.startswith("plan ")]
    assert plans, done.stdout + done.stderr
    assert plans == [f"plan {TITLE}"], plans
