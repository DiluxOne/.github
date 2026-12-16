"""#1138: the autopilot's `make pre-pr` ran out of disk on a GitHub-hosted
runner (DiluxOne/diluxone-users-pro-wordpress#67). The work and verify jobs
make room first (scripts/runner-room.sh), before the tools make pre-pr needs."""
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/runner-room.sh"


def test_c1_both_jobs_make_room_before_the_tools():
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())["jobs"]
    seen = 0
    for job in jobs.values():
        names = [s.get("name", "") for s in job.get("steps", [])]
        if "The tools make pre-pr needs" in names:
            seen += 1
            assert "Room on the runner's disk" in names, names
            assert names.index("Room on the runner's disk") < names.index("The tools make pre-pr needs")
    assert seen == 2, seen


def test_c1_c2_hosted_loses_its_kinds_list_self_hosted_nothing(tmp_path):
    assert SCRIPT.is_file(), "nothing makes room on the runner"
    fs, repo = tmp_path / "fs", tmp_path / "repo"
    (fs / "usr/share/dotnet/x").mkdir(parents=True)
    (repo / ".github").mkdir(parents=True)
    (repo / ".github/review-policy.yml").write_text("kind: wordpress-plugin\n")
    run = lambda where: subprocess.run(["bash", str(SCRIPT), str(ROOT)], cwd=repo, env={**os.environ, "ROOT": str(fs), "RUNNER_ENVIRONMENT": where},
                                       check=True, capture_output=True, text=True)
    run("self-hosted")
    assert (fs / "usr/share/dotnet").is_dir()
    run("github-hosted")
    assert not (fs / "usr/share/dotnet").exists()


def test_a_kind_that_lists_nothing_keeps_its_toolchains(tmp_path):
    assert SCRIPT.is_file(), "nothing makes room on the runner"
    fs, repo = tmp_path / "fs", tmp_path / "repo"
    (fs / "usr/share/dotnet/x").mkdir(parents=True)
    (repo / ".github").mkdir(parents=True)
    (repo / ".github/review-policy.yml").write_text("kind: none-such\n")
    subprocess.run(["bash", str(SCRIPT), str(ROOT)], cwd=repo, env={**os.environ, "ROOT": str(fs), "RUNNER_ENVIRONMENT": "github-hosted"}, check=True)
    assert (fs / "usr/share/dotnet").is_dir()


# #1140: the runners' python3 has no PyYAML (the engine reads YAML there with
# yq, scripts/policy.py load_yaml), so the step that makes room failed every
# autopilot run in a repository of a kind. The tests below run the script on a
# PATH as the runner's: a python3 that cannot import yaml, and yq or not.
TOOLS = ("bash", "sed", "head", "df", "awk", "rm", "dirname", "cat")


def runner_path(tmp_path, with_yq):
    import shutil
    import sys
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for tool in TOOLS:
        (bin_ / tool).symlink_to(shutil.which(tool))
    shim = bin_ / "python3"
    shim.write_text(
        "#!/usr/bin/env bash\n"
        "for a in \"$@\"; do case $a in *'import'*yaml*) "
        "echo \"ModuleNotFoundError: No module named 'yaml'\" >&2; exit 1;; esac; done\n"
        f"exec {sys.executable} \"$@\"\n")
    shim.chmod(0o755)
    if with_yq:
        yq = bin_ / "yq"
        yq.write_text(
            f"#!{sys.executable}\n"
            f"import sys; sys.path[:0] = {sys.path!r}\n"
            "import json, yaml\n"
            "args = sys.argv[1:]\n"
            "assert '-o=json' in args, args\n"
            "data = yaml.safe_load(open(args[-1])) or {}\n"
            "expr = [a for a in args[:-1] if a != '-o=json']\n"
            "if expr and 'runner-room' in expr[0]:\n"
            "    data = data.get('runner-room') or []\n"
            "print(json.dumps(data))\n")
        yq.chmod(0o755)
    return str(bin_)


def run_as_runner(tmp_path, kind, with_yq):
    fs, repo = tmp_path / "fs", tmp_path / "repo"
    for path in ("usr/share/dotnet/x", "opt/ghc", "usr/bin/php"):
        (fs / path).mkdir(parents=True)
    (repo / ".github").mkdir(parents=True)
    (repo / ".github/review-policy.yml").write_text(f"kind: {kind}\n")
    env = {"PATH": runner_path(tmp_path, with_yq), "HOME": str(tmp_path), "ROOT": str(fs), "RUNNER_ENVIRONMENT": "github-hosted"}
    done = subprocess.run(["bash", str(SCRIPT), str(ROOT)], cwd=repo, env=env, capture_output=True, text=True)
    return fs, done


def test_c1_the_runners_python3_without_pyyaml_reads_the_list_with_yq(tmp_path):
    fs, done = run_as_runner(tmp_path, "wordpress-plugin", with_yq=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (fs / "usr/share/dotnet").exists() and not (fs / "opt/ghc").exists()
    assert (fs / "usr/bin/php").is_dir()


def test_c1_the_test_repositorys_kind_passes_on_the_runner(tmp_path):
    fs, done = run_as_runner(tmp_path, "engine-test", with_yq=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (fs / "usr/share/dotnet").is_dir()


def test_c1_an_unreadable_list_removes_nothing_and_warns(tmp_path):
    fs, done = run_as_runner(tmp_path, "wordpress-plugin", with_yq=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (fs / "usr/share/dotnet").is_dir() and (fs / "opt/ghc").is_dir()
    assert "::warning::" in done.stdout + done.stderr
