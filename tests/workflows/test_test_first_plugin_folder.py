"""#1136: Test first ran each tree in a folder named as the repository, so
wp-env mounted Multisite User Sync as its repository's name and
`wp plugin deactivate wpm-user-sync` found no plugin. The tree's folder is
now the plugin's slug, its main file's name (the pack's `test-first.folder`)."""
import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("test_first_folder", ROOT / "scripts/test-first.py")
TF = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TF)
RULE = {"glob": "*.php", "pattern": r"(?m)^[ \t/*#@]*Plugin Name:"}


def repo(tmp_path, files):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    run = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    run("add", "-A")
    run("-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "x", "--no-verify")
    return str(tmp_path)


def test_c1_the_folder_is_the_main_files_name(tmp_path):
    assert hasattr(TF, "folder_of"), "Test first names no folder but the checkout's"
    root = repo(tmp_path, {"wpm-user-sync.php": "<?php\n/**\n * Plugin Name: Multisite User Sync\n */\n", "uninstall.php": "<?php\n"})
    assert TF.folder_of(root, "HEAD", RULE) == "wpm-user-sync"


def test_c2_no_main_file_or_two_keep_the_checkouts(tmp_path):
    assert hasattr(TF, "folder_of"), "Test first names no folder but the checkout's"
    two = repo(tmp_path / "a", {"a.php": "<?php // Plugin Name: A\n", "b.php": "<?php // Plugin Name: B\n"})
    assert TF.folder_of(two, "HEAD", RULE) == ""
    none = repo(tmp_path / "b", {"x.php": "<?php\n"})
    assert TF.folder_of(none, "HEAD", RULE) == ""
    assert TF.folder_of(none, "HEAD", None) == ""


def test_the_pack_and_the_runners_use_it():
    import yaml
    pack = yaml.safe_load((ROOT / "kinds/wordpress-plugin/pack.yml").read_text())
    assert pack["test-first"].get("folder") == RULE, pack["test-first"].get("folder")
    for script in ("repro-run.sh", "repro-sandbox.sh"):
        assert "TREE_NAME" in (ROOT / "scripts" / script).read_text(), script
