"""#1072: Test first runs REF's tree from a folder named repro-tree.XXXXXX, so
wp-env mounts a plugin under a name it has nowhere else (WordPress activates
`repro-tree.XXXXXX/diluxone-users.php`, not `diluxone-users/diluxone-users.php`)
and a test can fail there for the harness alone. The tree goes in a folder
named as the checkout's own, inside the temporary one, which is removed.
"""
import json
import os
import shlex
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PASS = '<testsuites><testsuite><testcase name="x" classname="issue-1.spec.ts"/></testsuite></testsuites>'


def git(repo, *args):
    subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                    "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True, capture_output=True)


def checkout(tmp_path, files):
    repo = tmp_path / "diluxone-users"
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    git(repo, "init", "-q", ".")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "test: base")
    return repo


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in ("RUNNER_ENVIRONMENT", "GITHUB_OUTPUT")}
    env.update(extra)
    return env


def test_c1_repro_run_runs_the_way_in_a_folder_named_as_the_checkout(tmp_path):
    test = "tests/e2e/repro/issue-1.spec.ts"
    repo = checkout(tmp_path, {test: "x\n", "diluxone-users.php": "<?php\n"})
    temp = tmp_path / "temp"
    temp.mkdir()
    spec = {
        "setup": ['[ "$(basename "$PWD")" = diluxone-users ]'],
        "run": '[ "$(basename "$PWD")" = diluxone-users ] && test -f diluxone-users.php && printf %s '
               + shlex.quote(PASS) + " > build/j.xml",
        "junit": "build/j.xml",
        "minutes": 1,
        "test": test,
    }
    env = clean_env(DX_REPRO_UNCONFINED="1", REPRO_SPEC=json.dumps(spec), RUNNER_TEMP=str(temp))
    out = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "run-ref", "HEAD", test],
                         cwd=repo, env=env, capture_output=True, text=True)
    outcomes = [line for line in out.stdout.splitlines() if line.startswith("outcome=")]
    assert (outcomes[-1:], out.returncode) == (["outcome=passed"], 0), out.stdout + out.stderr
    # The temporary folder goes with the tree in it.
    assert list(temp.glob("repro-*")) == []


def test_c2_repro_sandbox_extracts_the_tree_in_a_folder_named_as_the_checkout(tmp_path):
    test = "tests/Unit/Repro/Issue1Test.php"
    repo = checkout(tmp_path, {test: "<?php\n", "diluxone-users.php": "<?php\n"})
    (repo / "vendor" / "bin").mkdir(parents=True)
    (repo / "vendor" / "bin" / "phpunit").write_text("")
    temp, stubs = tmp_path / "temp", tmp_path / "stubs"
    temp.mkdir()
    stubs.mkdir()
    # Docker stands in: it notes the folder it is asked to mount as /app.
    log = tmp_path / "docker.log"
    (stubs / "docker").write_text(
        "#!/bin/bash\n"
        '[ "$1" = run ] || exit 0\n'
        f'for a in "$@"; do case "$a" in *:/app:ro) echo "${{a%:/app:ro}}" >> {shlex.quote(str(log))} ;; esac; done\n'
        "echo 'OK (1 test, 1 assertion)'\n")
    (stubs / "docker").chmod(0o755)
    env = clean_env(PATH=f"{stubs}:{os.environ['PATH']}", RUNNER_TEMP=str(temp))
    out = subprocess.run(["bash", str(ROOT / "scripts" / "repro-sandbox.sh"), "run-ref", "HEAD", test],
                         cwd=repo, env=env, capture_output=True, text=True)
    assert out.stdout.splitlines()[-1:] == ["outcome=passed"], out.stdout + out.stderr
    mounted = log.read_text().split()
    assert mounted and all(Path(m).name == "diluxone-users" and Path(m).parent.name.startswith("repro-tree.")
                           for m in mounted), mounted
    assert list(temp.glob("repro-*")) == []
