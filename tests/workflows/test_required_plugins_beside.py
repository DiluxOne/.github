"""#1506: the plugins of `requires-plugins-from` are checked out beside the
plugin (`../<repo>`, where a Pro plugin's own .wp-env.json points) before
WordPress starts, in "Test first" and in `make pre-pr`."""
import json
import os
import subprocess
from pathlib import Path

import yaml

from steps import run, step, steps_of

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
STEP = "The plugins it requires (requires-plugins-from)"
FREE = "diluxone-users-wordpress"
MAIN = "diluxone-users.php"
REQUIRES = f"diluxone-users=DiluxOne/{FREE}@main"
PASS = '<testsuites><testsuite><testcase name="x" classname="issue-1.spec.ts"/></testsuite></testsuites>'


def git(cwd, *args):
    subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t",
                    "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True, text=True)


def org(tmp_path):
    """A scratch organisation holding the free plugin; its GIT_BASE."""
    repo = tmp_path / "git" / "DiluxOne" / FREE
    repo.mkdir(parents=True)
    git(repo, "init", "-q", ".")
    (repo / MAIN).write_text("<?php\n/* Plugin Name: DiluxOne Users */\n")
    (repo / "README.md").write_text("notes\n")
    (repo / ".distignore").write_text("README.md\n.distignore\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "feat: free")
    git(repo, "branch", "-q", "-M", "main")
    return f"file://{tmp_path / 'git'}"


def caller(requires=REQUIRES):
    """The plugin's caller of plugin-tests-wp.yml, naming REQUIRES (or not)."""
    given = {"integration": True}
    if requires is not None:
        given["requires-plugins-from"] = requires
    return yaml.safe_dump({"on": "pull_request", "jobs": {"tests": {
        "uses": "DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7", "with": given}}})


def plugin(path, requires=REQUIRES):
    """A Pro plugin's committed tree at PATH."""
    path.mkdir(parents=True)
    git(path, "init", "-q", ".")
    (path / ".github" / "workflows").mkdir(parents=True)
    (path / ".github" / "workflows" / "tests.yml").write_text(caller(requires))
    (path / ".wp-env.json").write_text(json.dumps({"plugins": [".", f"../{FREE}"]}))
    (path / "pro.php").write_text("<?php\n/* Plugin Name: Pro */\n")
    (path / "tests" / "repro").mkdir(parents=True)
    (path / "tests" / "repro" / "issue-1.spec.ts").write_text("x\n")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "feat: pro")
    return path


def run_ref(work, beside, setup, rt):
    """repro-run.sh run-ref HEAD of WORK with BESIDE, a way whose setup is
    SETUP; its outcome and what the tree's parent held during setup."""
    spec = {"setup": setup, "run": f"printf %s '{PASS}' > build/j.xml", "junit": "build/j.xml", "minutes": 1,
            "test": "tests/repro/issue-1.spec.ts"}
    env = {**os.environ, "DX_REPRO_UNCONFINED": "1", "SPEC": json.dumps(spec), "GITHUB_OUTPUT": "", "RUNNER_TEMP": str(rt),
           "BESIDE": str(beside) if beside else ""}
    done = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "run-ref", "HEAD", "tests/repro/issue-1.spec.ts"],
                          cwd=work, env=env, capture_output=True, text=True, timeout=120)
    outcome = [line for line in done.stdout.splitlines() if line.startswith("outcome=")]
    return (outcome[-1] if outcome else f"no outcome ({done.returncode}): {done.stderr[-2000:]}"), done


def test_c1_test_first_has_the_step_after_the_organisations_checkout_before_the_tests():
    for job in ("run", "again"):
        order = [s for _, s in steps_of("test-first.yml", job)]
        names = [s.get("name") for s in order]
        assert STEP in names, f"{job} has no step that brings the required plugins"
        at = names.index(STEP)
        central = [i for i, s in enumerate(order) if (s.get("with") or {}).get("path") == ".dx-central"]
        assert central and central[0] < at, f"{job} reads the declaration before the organisation's checkout"
        setup = names.index("Setup (the declaration's, at the base)")
        assert setup < at < names.index("Each test at the base and at the head"), job
        assert "secrets." not in json.dumps(order[at]) and "GH_TOKEN" not in json.dumps(order[at]), "no token in Test first"


def test_c1_test_first_fetches_the_required_plugin_beside_and_wp_envs_setup_finds_it(tmp_path):
    base = org(tmp_path)
    s = step("test-first.yml", STEP, job="run")
    ran = run(s, tmp_path / "step", env={"GIT_BASE": base},
              exprs={"github.repository_owner": "DiluxOne"},
              files={".github/workflows/tests.yml": caller()})
    assert ran.code == 0, ran.stdout + ran.stderr
    beside = ran.temp / "dx-beside"
    assert (beside / FREE / MAIN).is_file(), list(beside.rglob("*")) if beside.exists() else "nothing fetched"
    assert not (beside / FREE / "README.md").exists() and not (beside / FREE / ".git").exists(), "the shipped tree only"
    assert f"BESIDE={beside}" in (tmp_path / "step" / "env").read_text().splitlines()

    work = plugin(tmp_path / "w" / "diluxone-users-pro-wordpress")
    rt = tmp_path / "rt"
    rt.mkdir()
    outcome, done = run_ref(work, beside, [f"test -f ../{FREE}/{MAIN}", "test -f pro.php"], rt)
    assert outcome == "outcome=passed", done.stdout[-2000:] + done.stderr[-2000:]
    assert not [p for p in rt.iterdir() if p.name.startswith("repro-")], "the temporary parent and its siblings go"


def test_c1_run_ref_never_copies_over_the_trees_own_folder(tmp_path):
    beside = tmp_path / "beside"
    (beside / "diluxone-users-pro-wordpress").mkdir(parents=True)
    (beside / "diluxone-users-pro-wordpress" / "planted").write_text("x")
    work = plugin(tmp_path / "w" / "diluxone-users-pro-wordpress")
    rt = tmp_path / "rt"
    rt.mkdir()
    outcome, done = run_ref(work, beside, ["test ! -e planted", "test -f pro.php"], rt)
    assert outcome == "outcome=passed", done.stdout[-2000:] + done.stderr[-2000:]


def test_c1_beside_fetches_into_its_folder_and_refuses_another_owner(tmp_path):
    base = org(tmp_path)
    env = {**os.environ, "REQUIRES": REQUIRES, "OWNER": "DiluxOne", "GIT_BASE": base}
    env.pop("GH_TOKEN", None)
    done = subprocess.run(["bash", str(ROOT / "scripts" / "required-plugins.sh"), "beside", str(tmp_path / "out")],
                          env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "out" / FREE / MAIN).is_file()
    env["REQUIRES"] = f"diluxone-users=Other/{FREE}@main"
    done = subprocess.run(["bash", str(ROOT / "scripts" / "required-plugins.sh"), "beside", str(tmp_path / "out2")],
                          env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and not (tmp_path / "out2" / FREE).exists()
    env["REQUIRES"] = "diluxone-users=DiluxOne/no-such-repo@main"
    done = subprocess.run(["bash", str(ROOT / "scripts" / "required-plugins.sh"), "beside", str(tmp_path / "out3")],
                          env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and "DiluxOne/no-such-repo@main" in done.stderr
