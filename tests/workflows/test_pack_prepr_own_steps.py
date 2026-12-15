"""#1226: the wordpress-plugin pack's `make pre-pr` checks the plugin's
translations as the pull request's i18n check does, and a repository that
runs its integration and E2E suites itself gets no wp-env in its dx.mk."""
import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "kinds" / "wordpress-plugin" / "pack.yml"

pytestmark = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("git")), reason="bash and git run the steps")

# A template out of the form that merges (#452): a source reference.
OUT_OF_FORM = """msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"

#: my-plugin.php:12
msgid "Hello"
msgstr ""
"""


def pre_pr():
    spec = importlib.util.spec_from_file_location("pre_pr_1226", ROOT / "scripts" / "pre-pr.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make():
    return yaml.safe_load(PACK.read_text())["pre-pr-make"]


def plugin(tmp_path):
    work = tmp_path / "my-plugin"
    (work / "languages").mkdir(parents=True)
    (work / "languages" / "my-plugin.pot").write_text(OUT_OF_FORM)
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    return work


def test_c1_translations_step_checks_the_catalogue(tmp_path):
    work = plugin(tmp_path)
    steps = make()["steps"]["translations"]
    lines = [line for line in make()["run"] if any(text in line for text in steps)]
    assert len(lines) == 1, lines
    step = subprocess.run(["bash", "-c", f"central={ROOT}\n{lines[0]}"], cwd=work, capture_output=True, text=True)
    # The pull request's i18n check (plugin-checks-wp.yml).
    pr = subprocess.run(["bash", str(ROOT / "scripts" / "plugin-i18n.sh"), "check", "."], cwd=work, capture_output=True, text=True)
    assert pr.returncode != 0, pr.stdout + pr.stderr
    assert step.returncode == pr.returncode, (step.returncode, step.stdout, step.stderr)
    assert "my-plugin.pot" in step.stderr, step.stderr
