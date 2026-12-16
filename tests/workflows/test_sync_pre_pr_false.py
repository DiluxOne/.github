"""#1238: `sync-repos.py pre-pr` opens nothing in a repository whose
repos.yml entry says `pre-pr: false` (diluxone-test, security): sync_files
returns before it reads anything, with gh stood in."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def sync():
    spec = importlib.util.spec_from_file_location("sync_repos_1238", ROOT / "scripts" / "sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c1_pre_pr_false_reads_and_opens_nothing(capsys):
    mod = sync()

    def gh(*args, **kwargs):
        raise AssertionError(f"it read GitHub: gh {' '.join(args)}")

    mod.gh = gh
    mod.sync_files({"name": "t"}, {"repos": {"t": {"pre-pr": False}}}, "", False, part="pre-pr")
    assert "pre-pr: false" in capsys.readouterr().out
