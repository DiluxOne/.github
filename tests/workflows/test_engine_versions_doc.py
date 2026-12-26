"""The page about the engine's versions names the past releases that asked
callers for a new permission, what a caller that pins a version adds, and
that dilux-gate is this repository's alone (#1732, C7)."""
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs/versioning.md"
TITLE = "## Past releases that asked callers for more"
PAST = {
    ("v7.8.0", "v7.9.0"): {"`pull-requests: read`": ["issue-triage.yml", "issue-claim.yml", "autopilot.yml"]},
    ("v7.18.0", "v7.19.0"): {"`checks: read`": ["auto-merge.yml"]},
}


def sections(text):
    """{heading line: its body} of the page's `## ` sections, read by the
    headings' structure rather than cut between two sentences."""
    parts = re.split(r"^(## .*)$", text, flags=re.MULTILINE)
    return {head.strip(): body for head, body in zip(parts[1::2], parts[2::2])}


def section():
    found = sections(PAGE.read_text(encoding="utf-8"))
    assert TITLE in found, f"docs/versioning.md has no section {TITLE!r}"
    return " ".join(found[TITLE].split())


def test_sections_reads_each_heading_up_to_the_next():
    got = sections("intro\n## A\none\n### sub\ntwo\n## B\nthree\n")
    assert list(got) == ["## A", "## B"]
    assert "one" in got["## A"] and "two" in got["## A"] and "three" not in got["## A"]
    assert "three" in got["## B"]


def test_c7_the_page_names_each_release_its_permission_and_the_workflows():
    body = section()
    for (before, release), asked in PAST.items():
        line = next((l for l in body.split(" - ") if f"**{release}**" in l), "")
        assert line, f"{release} is not named in its own line"
        assert f"compared with {before}" in line, release
        for perm, workflows in asked.items():
            assert perm in line, (release, perm)
            for wf in workflows:
                assert f"`{wf}`" in line, (release, wf)


def test_c7_the_page_says_what_a_caller_that_pins_a_version_adds_and_for_those_releases_alone():
    body = section()
    assert "pins a version" in body
    assert "to the `permissions:` of the job that calls" in body
    assert "those releases alone" in body and "a later one may ask for less" in body
    assert "the workflows' own `permissions:` at each tag" in body


def test_c7_the_page_says_dilux_gate_is_this_repositorys_alone():
    body = section()
    assert "`dilux-gate` (v7.54.0)" in body
    assert "this repository's alone" in body
    assert "policy/installation.yml" in body


def test_c7_the_page_explains_the_check_and_the_patch_rule():
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    assert "Engine API (callers)" in text and "scripts/engine-api.py" in text
    assert "closes only Bugs" in text and "adds nothing a caller can use" in text

