"""The release reads its version and its notes from `== Changelog ==` alone
(#1169): an Upgrade Notice before the changelog is never taken for it."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README = """=== P ===

== Upgrade Notice ==

= 3.0.0 =
Needs PHP 8.3.

= 2.0.0 =
Old.

== Changelog ==

= 3.0.0 =
* New.

= 2.0.0 =
* Older.
"""


def ready(tmp_path, *args):
    (tmp_path / "readme.txt").write_text(README)
    done = subprocess.run(["bash", str(ROOT / "scripts/release-ready.sh"), *args[:1], str(tmp_path / "readme.txt"), *args[1:]],
                          capture_output=True, text=True)
    return done.returncode, done.stdout


def test_c1_the_version_is_the_changelogs(tmp_path):
    assert ready(tmp_path, "--newest") == (0, "3.0.0\n")


def test_c2_the_notes_are_the_changelogs_entry_alone(tmp_path):
    rc, out = ready(tmp_path, "--notes", "3.0.0")
    assert rc == 0 and "* New." in out and "PHP 8.3" not in out


def test_c3_the_release_step_reads_through_the_script():
    wf = (ROOT / ".github/workflows/plugin-release-wp.yml").read_text(encoding="utf-8")
    assert "release-ready.sh --newest readme.txt" in wf and "release-ready.sh --notes readme.txt" in wf
    assert "grep -m1 -oP '^= " not in wf
