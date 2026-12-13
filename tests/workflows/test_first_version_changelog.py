"""Before a plugin's first version its changelog is hand-written (#1150):
with no X.Y.Z tag, the readme check accepts readme.txt's changelog written by
hand, and the release takes it and ignores changelog.d/. From the first tag
on, both work as before (#452). The workflow steps are run here, not read."""
import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
README = "=== P ===\nStable tag: 0.0.0\n\n== Changelog ==\n\n= 1.0.0 =\nUnreleased.\n\n* First.\n"


def step(workflow, job, name):
    steps = yaml.safe_load((WF / workflow).read_text(encoding="utf-8"))["jobs"][job]["steps"]
    found = [s for s in steps if s.get("name") == name]
    assert found, f"no step {name!r} in {workflow} {job}"
    return found[0]["run"]


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def plugin(tmp_path, tags=()):
    """A plugin's checkout: a base commit, then a pull request that writes
    the changelog by hand; .dx-central is this repository."""
    repo = tmp_path / "plugin"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    (repo / "readme.txt").write_text(README)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    for tag in tags:
        git(repo, "tag", tag)
    (repo / "readme.txt").write_text(README.replace("* First.\n", "* First.\n* Written by hand.\n"))
    git(repo, "commit", "-qam", "head")
    (repo / ".dx-central").symlink_to(ROOT)
    return repo


def run(script, cwd, env):
    return subprocess.run(["bash", "-c", script], cwd=cwd, env={**os.environ, **env}, capture_output=True, text=True)


def fake_gh(tmp_path, names):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    (tmp_path / "tags").write_text("".join(n + "\n" for n in names))
    (bin_dir / "gh").write_text(f"#!/usr/bin/env bash\ncat {tmp_path / 'tags'}\n")
    (bin_dir / "gh").chmod(0o755)
    return {"PATH": f"{bin_dir}:{os.environ['PATH']}"}


def checks(tmp_path, tags):
    """The readme job's two steps, on a pull request that writes the
    changelog by hand, in a repository whose tags are `tags`."""
    repo = plugin(tmp_path)
    env_file = tmp_path / "github_env"
    env_file.write_text("")
    env = {**fake_gh(tmp_path, tags), "GITHUB_ENV": str(env_file), "GITHUB_REPOSITORY": "DiluxOne/p",
           "RUNNER_TEMP": str(tmp_path), "EVENT": "pull_request", "GH_TOKEN": "x"}
    first = run(step("plugin-checks-wp.yml", "readme", "Whether a version was released (#1150)"), repo, env)
    assert first.returncode == 0, first.stdout + first.stderr
    env.update(line.split("=", 1) for line in env_file.read_text().splitlines() if "=" in line)
    return run(step("plugin-checks-wp.yml", "readme", "Changelog fragments"), repo, env)


def test_c2_a_hand_written_changelog_passes_before_the_first_version(tmp_path):
    done = checks(tmp_path, ["dev", "1.0.0-dev.2"])
    assert done.returncode == 0, done.stdout + done.stderr
    assert "written by hand until the first one" in done.stdout


def test_c3_after_the_first_version_a_hand_written_changelog_fails(tmp_path):
    done = checks(tmp_path, ["dev", "1.0.0"])
    assert done.returncode != 0
    assert "changed by hand" in done.stderr


def test_c1_the_release_takes_the_readme_and_ignores_the_fragments(tmp_path):
    repo = plugin(tmp_path, tags=["dev"])
    (repo / "readme.txt").write_text(README.replace("Unreleased.\n\n", ""))
    (repo / "changelog.d").mkdir()
    (repo / "changelog.d/7.md").write_text("* From a fragment.\n")
    env = {"VERSION": "1.0.0", "RUNNER_TEMP": str(tmp_path)}
    done = run(step("plugin-release-wp.yml", "release", "This version's changelog"), repo, env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "notes.md").read_text().strip() == "* First."


def test_c3_after_the_first_version_a_fragment_still_holds_the_release(tmp_path):
    repo = plugin(tmp_path, tags=["1.0.0"])
    (repo / "readme.txt").write_text(README.replace("= 1.0.0 =\nUnreleased.\n\n", "= 1.1.0 =\n"))
    (repo / "changelog.d").mkdir()
    (repo / "changelog.d/7.md").write_text("* From a fragment.\n")
    done = run(step("plugin-release-wp.yml", "release", "This version's changelog"), repo, {"VERSION": "1.1.0", "RUNNER_TEMP": str(tmp_path)})
    assert done.returncode != 0


def test_c1_the_release_pull_request_is_prepared_from_the_readme(tmp_path):
    accepted = (WF / "issue-accepted.yml").read_text(encoding="utf-8")
    lines = [l.strip() for l in accepted.splitlines() if l.strip().startswith("FIRST_VERSION=$(jq")]
    assert len(lines) == 1, "the release pull request is not told whether a version was released"
    line = lines[0]
    for last, want in (("0.0.0", "true"), ("1.0.0", "false")):
        (tmp_path / "next.json").write_text(json.dumps({"last": last}))
        done = run(line + '; echo "$FIRST_VERSION"', tmp_path, {"RUNNER_TEMP": str(tmp_path)})
        assert done.stdout.strip() == want, done.stderr


def test_c1_the_version_job_holds_nothing_on_a_fragment_before_the_first_version(tmp_path):
    """The version job reads the hold after it says whether a version was
    released: the line that says it, run, and its place before the hold."""
    jobs = yaml.safe_load((WF / "plugin-release-wp.yml").read_text(encoding="utf-8"))["jobs"]
    runs = [s["run"] for s in jobs["version"]["steps"] if "release-ready.sh readme.txt" in s.get("run", "") and "held=true" in s.get("run", "")]
    assert len(runs) == 1, "no step of the version job reads the hold"
    lines = runs[0].splitlines()
    says = [i for i, l in enumerate(lines) if "export FIRST_VERSION" in l]
    hold = [i for i, l in enumerate(lines) if "held=true" in l]
    assert says and hold and says[0] < hold[0], "the hold is read before the job says whether a version was released"
    (tmp_path / "readme.txt").write_text(README.replace("Unreleased.\n\n", ""))
    (tmp_path / "changelog.d").mkdir()
    (tmp_path / "changelog.d/7.md").write_text("* From a fragment.\n")
    for last, held in (("0.0.0", "false"), ("1.0.0", "true")):
        snippet = f'last={last}; {lines[says[0]].strip()}\nheld=false\nrc=0; bash {ROOT}/scripts/release-ready.sh readme.txt >/dev/null || rc=$?\n[ "$rc" != 1 ] || held=true\necho "$held"'
        done = run(snippet, tmp_path, {})
        assert done.stdout.strip() == held, done.stderr


def test_c1_the_release_proof_runs_the_command_as_it_was_opened(tmp_path):
    """auto-merge.yml proves a release pull request by running the kind's
    command again on the base: it must get the FIRST_VERSION
    issue-accepted.yml gave it, or the fragments are written in there and
    the trees differ."""
    jobs = yaml.safe_load((WF / "auto-merge.yml").read_text(encoding="utf-8"))["jobs"]
    runs = [s["run"] for job in jobs.values() for s in job.get("steps", []) if '"${cmd[@]}"' in s.get("run", "")]
    assert len(runs) == 1, "no step runs the kind's release command again"
    lines = runs[0].splitlines()
    says = [i for i, l in enumerate(lines) if "export FIRST_VERSION" in l]
    ran = [i for i, l in enumerate(lines) if '"${cmd[@]}"' in l]
    assert says and says[0] < ran[0], "the release command runs again without FIRST_VERSION"
    central = tmp_path / "central"
    central.symlink_to(ROOT)
    for tags, want in ((["dev"], "true"), (["dev", "1.0.0"], "false")):
        env = {**fake_gh(tmp_path / want, tags), "RUNNER_TEMP": str(tmp_path), "GITHUB_REPOSITORY": "DiluxOne/p"}
        snippet = 'person() { echo "PERSON $1"; exit 0; }\n' + "\n".join(l.strip() for l in lines[says[0] - 1:says[0] + 1]) + '\necho "$FIRST_VERSION"'
        done = run(snippet, tmp_path, env)
        assert done.stdout.strip() == want, done.stdout + done.stderr
