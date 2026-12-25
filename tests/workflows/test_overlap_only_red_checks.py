"""#1582: a file two autopilot pull requests share blocks only in the case
the rule was made for (#1462): the other one is another accepted issue's
fix of a red check, which the round wrote on the issue's board
(`red_checks_elsewhere`). Any other shared file outside the Spec is a minor
finding. What a later commit took back raises nothing, and the Spec's globs
and folders allow what they name."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import run, step  # noqa: E402
from test_review_scope_overlap import ISSUE, OTHERS, SCRIPT, git, history  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ELSEWHERE = [{"check": "kill map", "issue": 181, "pr": 190, "files": ["scripts/mutate.py"]}]
FILE = "scripts/mutate.py"


def findings(repo, base, head, elsewhere, issue=ISSUE, others=OTHERS, threads=()):
    d = repo.parent
    (d / "issue.md").write_text(issue)
    (d / "others.json").write_text(json.dumps(others))
    (d / "elsewhere.json").write_text(elsewhere if isinstance(elsewhere, str) else json.dumps(elsewhere))
    (d / "open.json").write_text(json.dumps(list(threads)))
    out = subprocess.run([sys.executable, str(SCRIPT), "findings", "--spec", str(d / "issue.md"), "--base", base, "--head", head, "--others",
                          str(d / "others.json"), "--pr", "8", "--bot", "dilux-bot[bot]", "--elsewhere", str(d / "elsewhere.json"),
                          "--open", str(d / "open.json"), "--stale-out", str(d / "stale.txt")], cwd=repo, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def blocks(found):
    return subprocess.run([sys.executable, str(ROOT / "scripts/review-count.py"), "blocking"], input=json.dumps({"blocking": False, "findings": found}),
                          capture_output=True, text=True, check=True).stdout.strip() == "true"


def seen(found):
    return [(f["severity"], f["file"]) for f in found]


def test_c1_a_shared_file_with_no_red_check_elsewhere_does_not_block(tmp_path):
    got = findings(*history(tmp_path), [])
    assert seen(got) == [("minor", FILE)] and not blocks(got), got
    assert "#190" in got[0]["title"]


def test_c1_one_minor_for_a_file_however_many_commits(tmp_path):
    repo, base, _ = history(tmp_path)
    (repo / FILE).write_text("c\n")
    git(repo, "commit", "-qam", "fix(mutate): again")
    assert seen(findings(repo, base, git(repo, "rev-parse", "HEAD"), [])) == [("minor", FILE)]


def test_c2_the_file_of_a_red_check_fixed_elsewhere_blocks(tmp_path):
    repo, base, head = history(tmp_path)
    got = findings(repo, base, head, ELSEWHERE)
    assert seen(got) == [("blocker", FILE)] and blocks(got), got
    assert "#190" in got[0]["title"] and head[:7] in got[0]["title"]


def test_c2_another_red_checks_files_do_not_make_this_one_block(tmp_path):
    got = findings(*history(tmp_path), [{"check": "lint", "issue": 5, "pr": 77, "files": ["lint.cfg"]}])
    assert seen(got) == [("minor", FILE)], got


@pytest.mark.parametrize("unread", ["", "null", "{}", "not json"], ids=["empty", "null", "an object", "not JSON"])
def test_c3_a_board_that_cannot_be_read_blocks(tmp_path, unread):
    assert seen(findings(*history(tmp_path), unread)) == [("blocker", FILE)]


def test_c4_a_change_taken_back_raises_nothing(tmp_path):
    repo, base, _ = history(tmp_path)
    (repo / FILE).write_text("a\n")
    git(repo, "commit", "-qam", "revert: the kill map as it was")
    assert findings(repo, base, git(repo, "rev-parse", "HEAD"), ELSEWHERE) == []


SPEC = "### Spec: files\n\n- docs/shots/*.png\n- `docs/{a,b}.md`, the two pages\n- docs/media/\n"
IN = ["docs/shots/x.png", "docs/a.md", "docs/b.md", "docs/media/deep/y.png"]
OUT = ["docs/shots/deep/x.png", "docs/c.md", "docs/mediax.png", "docs/shots/x.pngx"]


def shared(tmp_path, spec, files):
    repo, _, base = history(tmp_path)
    for f in files:
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text("x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "docs: the pages")
    others = [{"number": 9, "author": {"login": "app/dilux-bot"}, "files": [{"path": f} for f in files]}]
    return sorted(f["file"] for f in findings(repo, base, git(repo, "rev-parse", "HEAD"), [], issue=spec, others=others))


def test_c5_globs_braces_and_folders_allow_what_they_name(tmp_path):
    assert shared(tmp_path, SPEC, IN + OUT) == sorted(OUT)


def test_c5_two_stars_reach_every_level(tmp_path):
    assert shared(tmp_path, "### Spec: files\n\n- docs/**/*.md\n", ["docs/a.md", "docs/x/y/b.md", "other/a.md"]) == ["other/a.md"]


@pytest.mark.parametrize("path", ["**", "*", "**/*", "/", "./", "*/", "{*,**}", "?*"])
def test_c6_only_wildcards_allow_nothing(tmp_path, path):
    assert shared(tmp_path, f"### Spec: files\n\n- `{path}`\n- src/a.php\n", ["docs/a.md", "b.md"]) == ["b.md", "docs/a.md"]


def test_c8_the_thread_of_a_blocker_that_is_minor_now_is_resolved(tmp_path):
    repo, base, head = history(tmp_path)
    was = findings(repo, base, head, ELSEWHERE)[0]
    thread = {"id": "T1", "path": FILE, "finding": f"**blocker**: {was['title']}\n\n{was['detail']}"}
    assert findings(repo, base, head, ELSEWHERE, threads=[thread])[0].get("earlier") is True
    assert (tmp_path / "stale.txt").read_text() == ""
    findings(repo, base, head, [], threads=[thread])
    assert (tmp_path / "stale.txt").read_text().split() == ["T1"]


# --- the review's step, with the issue's board read by receipts.py.

def review_step(tmp_path, state, rc):
    """The step on issue #7, receipts.py's `state get` answering STATE with
    exit RC; everything else of the scripts is the head's."""
    repo, base, head = history(tmp_path)
    central = repo / ".dx-central" / "scripts"
    central.mkdir(parents=True)
    for f in (ROOT / "scripts").glob("*.py"):
        if f.name != "receipts.py":
            (central / f.name).write_bytes(f.read_bytes())
    (central / "receipts.py").write_text("import os, sys\nassert sys.argv[1:] == ['state', 'get'] and os.environ['NUMBER'] == '7'\n"
                                         f"print({json.dumps(state)!r})\nsys.exit({rc})\n")
    temp = tmp_path / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "issue-body.md").write_text(ISSUE)
    (temp / "issue-number.txt").write_text("7\n")
    ran = run(step("claude-review.yml", "overlap"), tmp_path, stubs={"gh": f"echo '{json.dumps(OTHERS)}'"},
              env={"PR": "8", "BASE": base, "HEAD": head, "BOT": "dilux-bot[bot]", "GH_TOKEN": "x"})
    assert ran.code == 0, ran.stderr
    return seen(json.loads((ran.temp / "scope-overlap.json").read_text()))


@pytest.mark.parametrize("state,rc,severity", [
    ({"runs": 2}, 0, "minor"), ({"red_checks_elsewhere": ELSEWHERE}, 0, "blocker"), ({"runs": 2}, 3, "blocker"), ({}, 1, "blocker")],
    ids=["C1: none elsewhere", "C2: one elsewhere", "C3: edited by hand", "C3: unread"])
def test_the_review_reads_the_issues_board(tmp_path, state, rc, severity):
    assert review_step(tmp_path, state, rc) == [(severity, FILE)]


def test_c7_the_brief_leaves_the_overlap_to_the_engine():
    general = (ROOT / "review-profiles" / "general.md").read_text(encoding="utf-8")
    said = [p for p in re.split(r"\n(?=- |\n)", general) if "other open autopilot pull request" in " ".join(p.split())]
    assert len(said) == 1 and "never raise it yourself" in " ".join(said[0].split()), said
