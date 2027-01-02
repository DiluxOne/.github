"""Two pull requests that touch the same description both keep what they wrote
(#1372, #2042): `autopilot.py merge-main` merges openspec/specs/*/spec.md by
requirement and scenario (scripts/openspec.py `merge`), never by line, and
leaves the agent only what both sides changed differently, with main's text
saved for it. Every case that merges runs the command on a scratch
repository. That a requirement gone is never silent is
test_openspec_check.py's."""
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "autopilot.py"
BOT = {"DX_BOT_LOGIN": "dilux-bot[bot]", "DX_BOT_APP": "dilux-bot"}
SPEC = "openspec/specs/greeting/spec.md"
HEAD = "# greeting\n\n## Purpose\n\nHow the app greets.\n\n## Requirements\n"


def scenario(name, then="it does"):
    return f"\n#### Scenario: {name}\n- **WHEN** someone comes\n- **THEN** {then}\n- **TEST** tests/test_app.py::test_it\n"


def requirement(name, *scenarios, says="The app SHALL do it."):
    return f"\n### Requirement: {name}\n{says}\n" + "".join(scenarios or [scenario(f"{name}, once")])


GREETS, LEAVES, WAVES, BOWS = (requirement(f"It {word}") for word in ("greets", "leaves", "waves", "bows"))
BASE = HEAD + GREETS + LEAVES


def module(name, monkeypatch=None):
    for key, value in BOT.items() if monkeypatch else ():
        monkeypatch.setenv(key, value)
    spec = importlib.util.spec_from_file_location(f"{name}_2042", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def merge(base, ours, theirs):
    mod = module("openspec")
    assert hasattr(mod, "merge"), "scripts/openspec.py: nothing merges two versions of a description"
    return mod.merge(base, ours, theirs)


def git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def write(root, files):
    for path, text in files.items():
        target = root / path
        if text is None:
            target.unlink()
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))


def repo(tmp_path, base, ours, theirs):
    """A checkout on a branch that changed BASE to OURS, where origin/main
    changed it to THEIRS since ({path: text}, None to delete it)."""
    root = tmp_path / "product"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "t")
    git(root, "config", "user.email", "t@t")
    git(root, "config", "commit.gpgsign", "false")
    (root / ".git" / "info" / "exclude").write_text("/.dx-io/\n", encoding="utf-8")
    write(root, {"README.md": "Hi.\n", **base})
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    for branch, files in (("feat/2-b", ours), ("main", theirs)):
        git(root, "checkout", "-q", *(["-b"] if branch != "main" else []), branch)
        write(root, files)
        git(root, "add", "-A")
        git(root, "commit", "-q", "--allow-empty", "-m", branch)
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    git(root, "checkout", "-q", "feat/2-b")
    return root


def merge_main(root, *more):
    """(exit code, what it left, stderr) of `merge-main`."""
    got = subprocess.run([sys.executable, str(SCRIPT), "merge-main", "main", *more], cwd=root, capture_output=True, text=True, env={**os.environ, **BOT})
    return got.returncode, json.loads(got.stdout) if got.returncode == 1 else None, got.stderr


def saved(root, path=SPEC):
    at = root / ".dx-io" / "merged" / path
    return at.read_text(encoding="utf-8") if at.is_file() else None


def settled(root, want):
    """The merge is committed, and the description is WANT."""
    code, left, err = merge_main(root)
    assert code == 0, (left, err)
    assert (root / SPEC).read_text(encoding="utf-8") == want
    assert len(git(root, "log", "-1", "--format=%P").split()) == 2 and git(root, "status", "--porcelain") == ""
    assert saved(root) is None, "nothing is left for the agent"


# --- C7: the second pull request keeps what the first one wrote -----------------

def test_c7_both_add_a_requirement_and_both_stay(tmp_path):
    """And one both added is there once."""
    settled(repo(tmp_path, {SPEC: BASE}, {SPEC: BASE + WAVES}, {SPEC: BASE + BOWS}), BASE + WAVES + BOWS)
    again = tmp_path / "again"
    again.mkdir()
    nods = requirement("It nods")
    settled(repo(again, {SPEC: BASE}, {SPEC: BASE + WAVES + nods}, {SPEC: BASE + BOWS + WAVES}), BASE + BOWS + WAVES + nods)


def test_c7_a_scenario_main_added_stays_in_its_own_requirement(tmp_path):
    """By line, main's scenario ended up under the requirement the branch
    added below, in silence."""
    more = scenario("Twice")
    settled(repo(tmp_path, {SPEC: BASE}, {SPEC: BASE + WAVES}, {SPEC: BASE + more}), BASE + more + WAVES)


def test_c7_what_one_side_changed_beside_the_others_change_is_settled(tmp_path):
    """Neighbouring lines, which git calls a conflict."""
    def text(test, name):
        return HEAD + "\n### Requirement: It greets\nIt SHALL.\n\n#### Scenario: Once\n- **TEST** a.py::" + test + f"\n#### Scenario: {name}\n- **TEST** a.py::test_b\n"
    settled(repo(tmp_path, {SPEC: text("test_a", "Twice")}, {SPEC: text("test_ours", "Twice")}, {SPEC: text("test_a", "Again")}), text("test_ours", "Again"))


def test_c7_both_reword_the_same_scenario_and_it_is_left_named(tmp_path):
    def text(then, *more):
        return HEAD + requirement("It greets", scenario("Once", then)) + LEAVES + "".join(more)
    root = repo(tmp_path, {SPEC: text("it greets")}, {SPEC: text("it greets ours", WAVES)}, {SPEC: text("it greets theirs", BOWS)})
    head = git(root, "rev-parse", "HEAD")
    write(root, {f".dx-io/merged/{SPEC}": "old\n", ".dx-io/merged/openspec/specs/gone/spec.md": "old\n"})
    code, left, err = merge_main(root, "--dry-run")
    assert code == 1 and saved(root) == "old\n", "a dry run writes nothing"
    code, again, err = merge_main(root)
    assert code == 1 and again == left, err
    assert [(f["path"], f.get("names")) for f in left] == [(SPEC, ["Once"])] and left[0]["hunks"], left
    # The branch is as it was; main's text, with the branch's own requirement, waits.
    assert git(root, "rev-parse", "HEAD") == head and git(root, "status", "--porcelain") == ""
    assert saved(root) == text("it greets theirs", WAVES, BOWS)
    assert saved(root, "openspec/specs/gone/spec.md") is None, "an older merge's goes"


def test_c7_a_description_merged_whole_beside_another_conflict_is_saved(tmp_path):
    root = repo(tmp_path, {SPEC: BASE, "app.py": "x = 0\n"}, {SPEC: BASE + WAVES, "app.py": "x = 1\n"}, {SPEC: BASE + BOWS, "app.py": "x = 2\n"})
    code, left, err = merge_main(root)
    assert code == 1 and [f["path"] for f in left] == ["app.py"] and "names" not in left[0], (left, err)
    assert saved(root) == BASE + WAVES + BOWS and (root / SPEC).read_text(encoding="utf-8") == BASE + WAVES


def test_c7_a_new_description_on_both_sides(tmp_path):
    root = repo(tmp_path, {}, {SPEC: HEAD + GREETS + WAVES}, {SPEC: HEAD + GREETS + BOWS})
    settled(root, HEAD + GREETS + WAVES + BOWS)
    again = tmp_path / "again"
    again.mkdir()
    other = HEAD.replace("How the app greets.", "What the app says.")
    root = repo(again, {}, {SPEC: HEAD + GREETS}, {SPEC: other + BOWS})
    code, left, err = merge_main(root)
    assert code == 1 and left[0].get("names") == ["Purpose"], (left, err)
    assert saved(root) == other + GREETS + BOWS


def test_c7_what_cannot_be_merged_by_requirement_is_left_whole(tmp_path):
    """A deletion against a change, a link, bytes that are no text."""
    for n, (ours, theirs) in enumerate((({SPEC: None}, {SPEC: BASE + BOWS}), ({SPEC: BASE + WAVES}, {SPEC: None}))):
        (tmp_path / str(n)).mkdir()
        root = repo(tmp_path / str(n), {SPEC: BASE}, ours, theirs)
        code, left, err = merge_main(root)
        assert code == 1 and left == [{"path": SPEC, "hunks": []}] and saved(root) is None, (left, err)
    binary = tmp_path / "binary"
    binary.mkdir()
    root = repo(binary, {SPEC: BASE}, {SPEC: BASE + WAVES}, {SPEC: BASE + BOWS})
    git(root, "checkout", "-q", "main")
    (root / SPEC).write_bytes(BASE.encode() + b"\xff\n")
    git(root, "commit", "-q", "-am", "bytes")
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    git(root, "checkout", "-q", "feat/2-b")
    code, left, err = merge_main(root)
    assert code == 1 and [f["path"] for f in left] == [SPEC] and "names" not in left[0] and saved(root) is None, (left, err)
    # With both sides a link, git's own answer: never read, never written through.
    links = tmp_path / "links"
    links.mkdir()
    (links / "out.md").write_text(BASE, encoding="utf-8")
    root = repo(links, {}, {}, {})
    for branch, to in (("feat/2-b", "../../../../out.md"), ("main", "/dev/null")):
        git(root, "checkout", "-q", branch)
        (root / SPEC).parent.mkdir(parents=True)
        (root / SPEC).symlink_to(to)
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "link")
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    git(root, "checkout", "-q", "feat/2-b")
    code, left, err = merge_main(root)
    assert code == 1 and [f["path"] for f in left] == [SPEC] and "names" not in left[0], (left, err)
    assert (links / "out.md").read_text(encoding="utf-8") == BASE and saved(root) is None


def test_c7_a_link_where_the_text_is_saved_is_not_followed(tmp_path):
    root = repo(tmp_path, {SPEC: BASE, "app.py": "x = 0\n"}, {SPEC: BASE + WAVES, "app.py": "x = 1\n"}, {SPEC: BASE + BOWS, "app.py": "x = 2\n"})
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / ".dx-io").mkdir()
    (root / ".dx-io" / "merged").symlink_to(outside)
    assert merge_main(root)[0] == 1
    assert saved(root) == BASE + WAVES + BOWS and list(outside.iterdir()) == []


def test_c7_a_file_outside_the_descriptions_merges_as_before(tmp_path):
    """The same text, somewhere else: by line, ours and then theirs."""
    other = "docs/spec.md"
    more = scenario("Twice")
    root = repo(tmp_path, {other: BASE, SPEC: BASE}, {other: BASE + WAVES, SPEC: BASE + WAVES}, {other: BASE + more, SPEC: BASE + more})
    code, left, err = merge_main(root)
    assert code == 0, (left, err)
    assert (root / other).read_text(encoding="utf-8") == BASE + WAVES + more
    assert (root / SPEC).read_text(encoding="utf-8") == BASE + more + WAVES


# --- what the agent and the stop say ----------------------------------------------

def test_c7_both_conflict_notes_say_to_keep_what_main_has(monkeypatch):
    ap = module("autopilot", monkeypatch)
    for work in (True, False):
        note = ap.conflict_note(True, "trunk", work=work)
        assert "Main does not merge cleanly" in note and "`openspec/specs/`" in note, note
        assert "`.dx-io/merged/" in note and "eep every requirement and scenario main has" in note, note
    assert ap.conflict_note(False, "trunk") == ""


def test_c7_the_stop_names_the_requirements_within_its_caps(monkeypatch):
    ap = module("autopilot", monkeypatch)
    hunks = [{"ours": [1, 2], "theirs": [1, 1], "base": [1, 1]}]
    said = ap.conflict_stop_body([{"path": SPEC, "hunks": hunks, "names": ["It greets `a`\n@someone", "Once"]}], "", "main")
    line = next(line for line in said.splitlines() if SPEC in line)
    assert "``It greets `a` @someone``" in line and "`Once`" in line, said
    many = [{"path": f"openspec/specs/{n}/spec.md", "hunks": [], "names": ["x" * 500] * 40} for n in range(50)]
    said = ap.conflict_stop_body(many, "", "main")
    assert len(said) < 6000 and "and 30 more" in said and "more file(s)" in said, said
    # An entry with no names, or with something else there, is said as before.
    for odd in ({}, {"names": None}, {"names": "x"}):
        assert "on the branch" in ap.conflict_stop_body([{"path": "a.py", "hunks": hunks, **odd}], "", "main")


# --- the contract: merge(base, ours, theirs) -> (text, conflicts) -------------------

def test_merge_settles_what_one_side_changed():
    reworded = BASE.replace("The app SHALL do it.", "The app SHALL do it well.", 1)
    for ours, theirs, want in ((BASE, BASE, BASE), (reworded, BASE, reworded), (BASE, reworded, reworded), (reworded, reworded, reworded),
                               (reworded, BASE + BOWS, reworded + BOWS), (HEAD + LEAVES, BASE + BOWS, HEAD + LEAVES + BOWS),
                               (BASE + BOWS, HEAD + LEAVES, HEAD + LEAVES + BOWS), (BASE + BOWS, BASE + BOWS, BASE + BOWS)):
        assert merge(BASE, ours, theirs) == (want, [])


@pytest.mark.parametrize("way", ["both", "ours", "theirs"])
def test_merge_names_what_both_changed_and_keeps_theirs(way):
    ours = HEAD + requirement("It greets", says="The app SHALL greet.") + LEAVES + WAVES
    theirs = HEAD + requirement("It greets", says="The app SHALL say hello.") + LEAVES + BOWS
    want = theirs.replace(LEAVES, LEAVES + WAVES)
    if way == "ours":  # took it out
        ours = HEAD + LEAVES + WAVES
    if way == "theirs":
        theirs, want = HEAD + LEAVES + BOWS, HEAD + LEAVES + WAVES + BOWS
    assert merge(BASE, ours, theirs) == (want, ["It greets"])


def test_merge_leaves_one_heading_of_each():
    """Whatever the two sides did, a requirement is there once, and each one
    either side has is there unless the other took it out unchanged."""
    parse = module("openspec").parse
    versions = [HEAD + "".join(parts) for parts in ((), (GREETS,), (LEAVES, GREETS), (GREETS, WAVES, LEAVES), (BOWS, GREETS),
                                                    (requirement("It greets", scenario("New"), says="Other."), LEAVES, WAVES))]
    for base in ["", *versions]:
        for ours in versions:
            for theirs in versions:
                text, conflicts = merge(base, ours, theirs)
                was, mine, main, got = ([r["name"] for r in parse(t)] for t in (base, ours, theirs, text))
                assert len(got) == len(set(got)) and set(mine) & set(main) <= set(got) <= set(mine) | set(main)
                assert (set(mine) | set(main)) - set(was) <= set(got)
                assert set(main) <= set(got) | (set(was) - set(mine))
                assert [line for line in text.split("\n") if re.match(r"#{1,2} ", line)] == ["# greeting", "## Purpose", "## Requirements"]
                assert conflicts == [] or ours != theirs


def test_merge_this_repositorys_descriptions_are_themselves():
    for path in sorted((ROOT / "openspec/specs").glob("*/spec.md")):
        text = path.read_text(encoding="utf-8")
        assert merge(text, text, text) == (text, []) and merge("", text, text) == (text, []), path
        assert merge(text, text + BOWS, text) == (text + BOWS, []), path
