"""#1809 C4: repos.yml says which checks dilux-agentic-workflow's default
branch requires, under its entry's `required-checks` (#842): exactly the
six of the issue, none of its `mutations` checks, and the ai-agent-plugin
pack gets no default list."""
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SIX = ["suite (ubuntu-latest, python 3.11)", "suite (ubuntu-latest, python 3.12)",
       "suite (macos-latest, python 3.11)", "suite (macos-latest, python 3.12)",
       "checks / Manifests of every tool", "checks / Review rules (ai-agent-plugin)"]


def entry():
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    return conf["repos"]["dilux-agentic-workflow"]


def test_c4_its_required_checks_are_exactly_the_six():
    got = entry().get("required-checks")
    assert got == SIX


def test_c4_none_of_them_is_a_mutations_check():
    got = entry().get("required-checks") or []
    assert got, "no `required-checks`"
    assert not any("mutation" in c.lower() for c in got)


def test_c4_the_sync_reads_them_as_its_required_checks():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("sync_repos_c4", ROOT / "scripts" / "sync-repos.py")
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    assert sync.required_checks_of("dilux-agentic-workflow") == SIX


def test_c4_the_kinds_pack_gets_no_default_list():
    pack = (ROOT / "kinds" / "ai-agent-plugin" / "pack.yml").read_text(encoding="utf-8")
    assert "required-checks" not in pack
    assert not any(c in pack for c in SIX)


def test_c4_repos_yml_still_passes_its_check():
    import subprocess
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "repos-config.py"), "check"], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stdout + out.stderr
