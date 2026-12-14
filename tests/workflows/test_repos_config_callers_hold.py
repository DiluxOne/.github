"""#1175 C7: repos.yml's `callers-hold-release` is true or false, and
`repos-config.py check` names any other value with its repository."""
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def checkout(tmp_path, value):
    """A copy of what repos-config.py reads, with LISTED's entry given
    `callers-hold-release: VALUE`."""
    for d in ("scripts", "kinds", "design-systems"):
        shutil.copytree(ROOT / d, tmp_path / d)
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    conf["repos"]["dilux-agentic-workflow"]["callers-hold-release"] = value
    (tmp_path / "repos.yml").write_text(yaml.safe_dump(conf), encoding="utf-8")
    return subprocess.run([sys.executable, str(tmp_path / "scripts" / "repos-config.py"), "check"], capture_output=True, text=True)


def test_c7_a_value_but_true_or_false_fails_naming_the_repository_and_value(tmp_path):
    out = checkout(tmp_path, "maybe")
    assert out.returncode == 1
    assert "repos.dilux-agentic-workflow.callers-hold-release: 'maybe' is not true or false" in out.stdout


def test_true_and_false_hold(tmp_path):
    for value in (True, False):
        d = tmp_path / str(value)
        d.mkdir()
        out = checkout(d, value)
        assert out.returncode == 0, out.stdout
