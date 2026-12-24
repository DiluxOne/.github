"""#1445 C2: given a script that asks `gh` for a field it does not know,
when CI runs, then a check fails.

scripts/gh-fields.py finds every `gh <cmd> --json <fields>` the scripts ask
(Python argv lists, shell lines in scripts/*.sh and the workflows' `run:`
steps), reads the fields `gh` knows live from `gh <cmd> --json` with no
field, and fails naming each script, command and field it does not know; a
field built at run time it cannot read fails too, never skipped. The job
`gh-fields` of pull-request.yml runs it on both images the jobs run on:
`ubuntu-latest` and the organisation's runner image. A fake `gh` on PATH
stands for the real one here; no call reaches GitHub."""
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "gh-fields.py"
PIPELINE = ROOT / ".github" / "workflows" / "pull-request.yml"

FAKE_GH = """#!/bin/sh
# gh <cmd> <sub> --json: the fields it knows, as gh prints them.
if [ "$3" = "--json" ] && [ $# -eq 3 ]; then
  echo 'Specify one or more comma-separated fields for `--json`:' >&2
  case "$1 $2" in
    "pr view"|"pr list") printf '  body\\n  headRefName\\n  number\\n  title\\n' >&2 ;;
    "run list") printf '  conclusion\\n  status\\n  url\\n' >&2 ;;
    *) echo "unknown command $1 $2" >&2; exit 2 ;;
  esac
  exit 1
fi
echo "unexpected: $*" >&2
exit 3
"""


def tree(tmp_path, files):
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text))
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "gh").write_text(FAKE_GH)
    (bin_ / "gh").chmod(0o755)
    return tmp_path


def check(root):
    env = {**os.environ, "PATH": f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run([sys.executable, str(SCRIPT), "check", "--root", str(root)], capture_output=True, text=True, env=env, timeout=120)


def test_a_field_gh_does_not_know_fails_naming_the_script_the_command_and_the_field(tmp_path):
    root = tree(tmp_path, {"scripts/a.py": """
        def read(run, repo):
            return run("pr", "view", "1", "--repo", repo, "--json", "number,title,notAField")
    """})
    got = check(root)
    assert got.returncode != 0
    assert "scripts/a.py" in got.stdout + got.stderr
    assert "pr view" in got.stdout + got.stderr
    assert "notAField" in got.stdout + got.stderr


def test_a_shell_line_and_a_workflow_step_are_read_too(tmp_path):
    root = tree(tmp_path, {
        "scripts/b.sh": 'gh run list --repo "$repo" --json status,bogus --jq .\n',
        ".github/workflows/w.yml": """
            on: push
            jobs:
              j:
                runs-on: ubuntu-latest
                steps:
                  - run: |
                      gh pr list --repo "$R" --json number,nope
        """})
    out = check(root)
    said = out.stdout + out.stderr
    assert out.returncode != 0
    assert "bogus" in said and "scripts/b.sh" in said
    assert "nope" in said and ".github/workflows/w.yml" in said


def test_a_field_built_at_run_time_fails_as_unreadable(tmp_path):
    root = tree(tmp_path, {"scripts/c.py": """
        def read(run, repo, fields):
            return run("pr", "view", "1", "--repo", repo, "--json", fields)
    """})
    got = check(root)
    assert got.returncode != 0
    assert "scripts/c.py" in got.stdout + got.stderr


def test_every_field_known_passes(tmp_path):
    root = tree(tmp_path, {"scripts/d.py": """
        def read(run, repo, pr):
            fields = "number,body" + (",title" if pr else ",headRefName")
            what = "pr" if pr else "pr"
            return run(what, "list", "--repo", repo, "--json", fields)
    """, "scripts/e.sh": "gh run list --json conclusion,url\n"})
    got = check(root)
    assert got.returncode == 0, got.stdout + got.stderr


def test_its_self_test_passes():
    got = subprocess.run([sys.executable, str(SCRIPT), "--test"], capture_output=True, text=True, timeout=120)
    assert got.returncode == 0, got.stdout + got.stderr


@pytest.mark.skipif(shutil.which("gh") is None, reason="no gh on this machine")
def test_this_repositorys_scripts_ask_only_fields_the_installed_gh_knows():
    got = subprocess.run([sys.executable, str(SCRIPT), "check"], capture_output=True, text=True, cwd=ROOT, timeout=600)
    assert got.returncode == 0, got.stdout + got.stderr


def test_the_pipeline_runs_it_on_both_images_and_its_self_test():
    wf = yaml.safe_load(PIPELINE.read_text())
    assert {"gh-fields", "gh-fields-runner-image"} <= set(wf["jobs"]), "no gh fields jobs"
    hosted, image = wf["jobs"]["gh-fields"], wf["jobs"]["gh-fields-runner-image"]
    for job in (hosted, image):
        assert any("scripts/gh-fields.py check" in str(st.get("run") or "") for st in job["steps"])
        assert job["runs-on"] == "ubuntu-latest"
        assert job.get("permissions") == {"contents": "read"}
        # No secret reaches it.
        assert "secrets." not in yaml.safe_dump(job)
    assert "container" not in hosted
    assert image["container"]["image"] == "ghcr.io/diluxone/runner:stable"
    every = [str(st.get("run") or "") for j in wf["jobs"].values() for st in j.get("steps") or []]
    assert any(r.strip() == "python3 scripts/gh-fields.py --test" for r in every)
