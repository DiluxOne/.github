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


def script(own):
    """The bash script of the pack's dx.mk (the gate left out), $ undoubled."""
    text = pre_pr().render(make(), gate=False, own=own)
    return text.split("define DX_PRE_PR\n", 1)[1].split("\nendef\n", 1)[0].replace("$$", "$")


WP_ENV = ("npm ci", "offline-setup", "wp-env start", "wp-env destroy")


def test_c2_no_wp_env_when_integration_and_e2e_are_own():
    lean = script(["integration", "e2e"])
    assert [line for line in lean.split("\n") if any(text in line for text in WP_ENV)] == []
    # The other steps stay.
    for text in ("composer lint", 'unit-suite.py" run', 'plugin-i18n.sh" check', "review-rules.php", "i18n make-pot"):
        assert text in lean, text


def test_c3_wp_env_kept_without_own_steps():
    wp_env = (make().get("needed-by") or {}).get("wp-env") or {}
    named = [str(x) for x in (wp_env.get("run") or []) + (wp_env.get("finally") or [])]
    assert named, "the pack names its wp-env setup and teardown in `needed-by`"
    for own in ([], ["e2e"], ["integration"], ["lint", "unit"]):
        full = script(own)
        assert [text for text in WP_ENV if text not in full] == [], own
        assert [text for text in named if text not in full] == [], own
    # With no `pre-pr-own`, every line of the pack is there, as before #1226.
    full = script([])
    assert [line for line in make()["run"] + make()["finally"] if str(line) not in full] == []
