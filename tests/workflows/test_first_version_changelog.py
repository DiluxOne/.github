"""Before a plugin's first version (#1150) its changelog is written by hand:
with no X.Y.Z tag the release keeps the readme's own entry and drops the
fragments of changelog.d/, and the readme check accepts a changelog edited
by hand. From the first tag on, both work as before."""
import subprocess
from pathlib import Path

from steps import run, step

ROOT = Path(__file__).resolve().parents[2]
MARKERS = ROOT / "scripts/release-markers.sh"
FRAGMENTS = ROOT / "scripts/changelog-fragments.sh"

MAIN = "<?php\n/**\n * Plugin Name: My Plugin\n * Version: 0.1.0\n */\n\ndefine( 'MY_VERSION', '0.1.0' );\n"
README = (
    "=== My Plugin ===\nStable tag: 0.1.0\n\n== Changelog ==\n\n"
    "= Unreleased =\nUnreleased.\n\n* Written by hand.\n* And its second line.\n"
)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


def plugin(tmp_path, tag=None):
    p = tmp_path / "p"
    (p / "changelog.d").mkdir(parents=True)
    (p / "my-plugin.php").write_text(MAIN, encoding="utf-8")
    (p / "readme.txt").write_text(README, encoding="utf-8")
    (p / "changelog.d/7.md").write_text("* From a fragment.\n", encoding="utf-8")
    (p / "changelog.d/9.md").write_text("* From another fragment.\n", encoding="utf-8")
    git(p, "init", "-q")
    git(p, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", ".")
    git(p, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "init")
    if tag:
        git(p, "tag", tag)
    return p


def entry(readme, heading):
    lines, inside = [], False
    for line in readme.splitlines():
        if line == heading:
            inside = True
            continue
        if inside and line.startswith("= "):
            break
        if inside and line.strip():
            lines.append(line)
    return lines


def prepare(p, version="1.0.0"):
    return subprocess.run(
        ["bash", str(MARKERS), "prepare", str(p), version, "my-plugin.php", "MY_VERSION"],
        capture_output=True, text=True,
    )


def test_c1_no_tag_the_release_keeps_the_hand_written_entry(tmp_path):
    p = plugin(tmp_path)
    r = prepare(p)
    assert r.returncode == 0, r.stdout + r.stderr
    readme = (p / "readme.txt").read_text(encoding="utf-8")
    assert entry(readme, "= 1.0.0 =") == ["* Written by hand.", "* And its second line."]
    assert "fragment" not in readme
    assert not list((p / "changelog.d").glob("*.md"))


def test_c1_with_a_tag_the_fragments_are_still_written_in(tmp_path):
    p = plugin(tmp_path, tag="1.0.0")
    r = prepare(p, "1.1.0")
    assert r.returncode == 0, r.stdout + r.stderr
    readme = (p / "readme.txt").read_text(encoding="utf-8")
    assert entry(readme, "= 1.1.0 =") == [
        "* From a fragment.", "* From another fragment.", "* Written by hand.", "* And its second line.",
    ]


BASE_README = "== Changelog ==\n\n= Unreleased =\nUnreleased.\n\n* Old.\n"


def readme_check(tmp_path, last):
    base = tmp_path / "base.txt"
    base.write_text(BASE_README, encoding="utf-8")
    head = tmp_path / "h"
    (head / "changelog.d").mkdir(parents=True)
    (head / "readme.txt").write_text(BASE_README.replace("* Old.\n", "* Old.\n* New by hand.\n"), encoding="utf-8")
    return subprocess.run(
        ["bash", str(FRAGMENTS), "pull-request", str(base), str(head), last],
        input="M\treadme.txt\n", capture_output=True, text=True,
    )


def test_c2_no_release_yet_the_readme_check_accepts_a_hand_written_changelog(tmp_path):
    r = readme_check(tmp_path, "0.0.0")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "No release yet" in r.stdout


def run_readme_step(tmp_path, next_version):
    """The readme job's "Changelog fragments" step, run on a pull request whose
    head adds a bullet to readme.txt's changelog by hand, with next-version.py
    replaced by NEXT_VERSION (the body of a Python script)."""
    work = tmp_path / "work"
    scripts = work / ".dx-central/scripts"
    scripts.mkdir(parents=True)
    (scripts / "changelog-fragments.sh").symlink_to(FRAGMENTS)
    (scripts / "next-version.py").write_text(next_version, encoding="utf-8")
    (work / "readme.txt").write_text(BASE_README, encoding="utf-8")
    (work / ".gitignore").write_text(".dx-central\n", encoding="utf-8")
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    git(work, "init", "-q")
    git(work, *ident, "add", ".")
    git(work, *ident, "commit", "-qm", "base")
    (work / "readme.txt").write_text(BASE_README + "* New by hand.\n", encoding="utf-8")
    git(work, *ident, "commit", "-qam", "head")
    s = step("plugin-checks-wp.yml", "Changelog fragments", job="readme")
    return run(s, tmp_path, central=False, exprs={"github.event_name": "pull_request", "github.token": "t",
                                                  "github.event.repository.default_branch": "main"})


def test_c2_the_readme_job_passes_the_last_release(tmp_path):
    ran = run_readme_step(tmp_path, 'import json\nprint(json.dumps({"last": "0.0.0", "next": "0.1.0", "pending": True}))\n')
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "No release yet" in ran.stdout


def test_c3_the_readme_job_refuses_a_hand_edit_after_a_release(tmp_path):
    ran = run_readme_step(tmp_path, 'import json\nprint(json.dumps({"last": "1.0.0", "next": "1.1.0", "pending": True}))\n')
    assert ran.code == 1
    assert "changed by hand" in ran.stderr


def test_the_readme_job_fails_when_it_cannot_read_the_last_release(tmp_path):
    ran = run_readme_step(tmp_path, "import sys\nsys.exit(3)\n")
    assert ran.code != 0
    assert "No release yet" not in ran.stdout


def test_the_release_prepares_in_a_checkout_with_every_tag():
    # A shallow checkout has no tags and would count as "no release yet".
    import yaml

    wf = yaml.safe_load((ROOT / ".github/workflows/issue-accepted.yml").read_text(encoding="utf-8"))
    own = [s for s in wf["jobs"]["release"]["steps"]
           if "actions/checkout" in s.get("uses", "") and "repository" not in s.get("with", {})]
    assert own and all(s["with"]["fetch-depth"] == 0 for s in own)


def test_c3_after_the_first_tag_a_hand_written_changelog_still_fails(tmp_path):
    r = readme_check(tmp_path, "1.0.0")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "The changelog in readme.txt changed by hand" in r.stderr
