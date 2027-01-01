"""The controls #2027, #2028 and #2029 add (the facts, their boundary, the
longest times, the table of the next step, its data and what carries its step
out) are a person's, as the others are: `person-only` in policy/autonomy.yml
and lines of their own in this repository's CODEOWNERS.
The sync writes that file from repos.yml in every repository, so these lines
are declared in this repository's entry there (`code-owners`): the sync keeps
them, puts back one that is taken off, its lane merges that and nothing
less, and no other repository's file changes."""
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
OWNERS = ".github/CODEOWNERS"
CONTROLS = ("scripts/facts.py", "scripts/facts-boundary.py", "scripts/step_table.py", "scripts/step_run.py", "policy/waits.yml", "tests/table/retired.yml", "tests/table/bugs.yml")
SHARED, OWN = "* @boss\n", ["/a.py @boss", "/b/ @boss"]
CONF = {"files": {OWNERS: SHARED}, "repos": {".github": {"kinds": [], "code-owners": OWN}, "other": {"kinds": []}}}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def sync():
    return load("sync_repos_owners", "scripts/sync-repos.py")


@pytest.fixture(scope="module")
def replace():
    return load("replace_stale", "tests/workflows/test_sync_replace_stale.py")


def files_of(conf, name):
    found = getattr(load("repos_conf_owners", "scripts/repos_conf.py"), "files_of", None)
    assert callable(found), "repos_conf.py has no files_of(conf, name): a repository cannot have CODEOWNERS lines of its own"
    return found(conf, name)


@pytest.fixture(scope="module")
def conf():
    return yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))


def repository(name):
    return {"name": name, "visibility": "PRIVATE", "defaultBranchRef": {"name": "main"}}


def test_the_controls_are_a_persons_and_owned(conf):
    deciders = load("deciders_owners", "scripts/deciders.py")
    policy = load("autonomy_owners", "scripts/autonomy.py")
    person_only = policy.load(str(ROOT / "policy/autonomy.yml"))["person-only"]
    here = (ROOT / OWNERS).read_text(encoding="utf-8")
    assert here == files_of(conf, ".github")[OWNERS], "CODEOWNERS is not what the sync writes: it would be written back"
    rules = deciders.parse_codeowners(here)
    for path in CONTROLS:
        assert (ROOT / path).exists(), path
        assert any(policy.path_matches(path, pattern) for pattern in person_only), f"{path} is not `person-only`"
        # A rule of its own, with the owner the rest of the repository has.
        mine = [(pattern, owners) for pattern, owners in rules if pattern != "*" and deciders.matches(pattern, path)]
        assert mine and all(owners == deciders.catch_all(rules) for _, owners in mine), path


@pytest.mark.parametrize("path", CONTROLS)
def test_c14_a_change_to_one_of_them_is_judged_as_a_change_to_a_control(path):
    """#2028 C14: with nothing else changed or widened, the merge asks the
    second review for that file as a control; a file that is none asks
    nothing, and the engine's rule never lets it merge on the first review."""
    autonomy = load("autonomy_c14", "scripts/autonomy.py")
    here = autonomy.merge(autonomy.load(str(ROOT / "policy/autonomy.yml")), {}, autonomy.CENTRAL)
    assert autonomy.engine_asks(here, ["docs/workflows.md", path], []) == [f"{autonomy.ENGINE_CONTROLS}{path}"], f"{path} merges as any other file"
    assert autonomy.engine_asks(here, ["docs/workflows.md"], []) == []
    # Changed with what carries its step out, each of the two is asked for.
    both = {path, "scripts/step_run.py"}
    assert set(autonomy.engine_asks(here, sorted(both), [])) == {f"{autonomy.ENGINE_CONTROLS}{one}" for one in both}


def test_every_other_repositorys_file_stays_as_it_is(conf):
    others = [name for name in conf["repos"] if name != ".github"]
    assert others and all(files_of(conf, name) == conf["files"] for name in [*others, "one-not-listed"])
    assert files_of({}, "r") == {} and files_of({"files": None}, "r") == {}
    assert files_of(CONF, "other") == {OWNERS: SHARED}
    text = files_of(CONF, ".github")[OWNERS]
    assert text.startswith(SHARED) and [l for l in text.splitlines() if l.startswith("/")] == OWN and text.endswith("\n")
    assert CONF["files"] == {OWNERS: SHARED}, "the shared text itself is left alone"


def written(sync, replace, monkeypatch, name, text, block):
    """What a shared-files run writes for repository NAME whose CODEOWNERS is
    TEXT: {path: text}."""
    got = {}
    held = {OWNERS: text, "AGENTS.md": sync.with_block("# AGENTS.md\n", block), "CLAUDE.md": "@AGENTS.md\n"}

    def gh(*args, check=True, input_text=None):
        path = re.sub(r".*/contents/([^?]*).*", r"\1", args[1]) if args[0] == "api" else ""
        return replace.Out(held[path]) if path in held else replace.Out("[]")
    monkeypatch.setattr(sync, "gh", gh)
    monkeypatch.setattr(sync, "open_shared_files", lambda repo, default, wanted, exclude=(): got.update(wanted))
    sync.sync_files(repository(name), CONF, block, False)
    return got


def test_the_sync_keeps_the_lines_and_puts_back_one_taken_off(sync, replace, monkeypatch):
    whole = files_of(CONF, ".github")[OWNERS]
    run = lambda name, text: written(sync, replace, monkeypatch, name, text, replace.BLOCK)
    assert run(".github", whole) == {}
    for text in (SHARED, whole.replace(OWN[0] + "\n", ""), whole.replace(OWN[1], "/b/ @someone")):
        assert run(".github", text) == {OWNERS: whole}
    assert run("other", SHARED) == {}
    assert run("other", whole) == {OWNERS: SHARED}


def test_an_open_pull_request_is_stale_when_its_own_lines_changed(sync, replace, monkeypatch):
    """The sync's test and its lane's are one: a change of this repository's
    lines makes a run written before it stale here, and nowhere else."""
    assert files_of(CONF, ".github") != files_of(CONF, "other")
    differ = sync.autonomy.files_sources_differ
    before = {"files": CONF["files"], "repos": {".github": {"code-owners": OWN[:1]}}}
    assert differ(before, "x", CONF, "x", ".github") and not differ(before, "x", CONF, "x", "other")
    assert not differ(CONF, "x", CONF, "x", ".github") and differ(CONF, "x", CONF, "y", "other")
    for name, stale in ((".github", True), ("other", False)):
        head = {OWNERS: files_of(CONF, name)[OWNERS]}
        replace.stand_in(sync, monkeypatch, head)
        real = sync.gh
        monkeypatch.setattr(sync, "gh", lambda *args, **more: real(*[a.replace(f"o/{name}", "o/r") for a in args], **more))
        monkeypatch.setattr(sync, "files_sources", lambda sha: {**before, "agents-block.md": replace.BLOCK})
        view = {"number": 6, "headRefName": replace.BRANCH, "body": "Closes #5\n", "files": [{"path": OWNERS}]}
        said = sync.stale_shared_files(f"o/{name}", view, head, CONF, replace.BLOCK)
        assert said.startswith("stale: written from") if stale else said == "keep", said


def test_the_sources_at_a_commit_hold_the_own_lines(sync, replace, monkeypatch, tmp_path):
    (tmp_path / "repos.yml").write_text(json.dumps(CONF), encoding="utf-8")
    (tmp_path / "agents-block.md").write_text(replace.BLOCK, encoding="utf-8")
    replace.git(tmp_path, "init", "-q")
    replace.git(tmp_path, "add", ".")
    sha = replace.git(tmp_path, "commit", "-q", "-m", "x")
    monkeypatch.setattr(sync, "CENTRAL", str(tmp_path))
    assert files_of(CONF, ".github") != files_of(CONF, "other")
    then = sync.files_sources(sha)
    assert not sync.autonomy.files_sources_differ(then, then["agents-block.md"], CONF, replace.BLOCK, ".github")


def test_the_lane_merges_the_file_with_its_lines_and_nothing_less(sync):
    """In any repository with lines of its own: the lane never applies to
    DiluxOne/.github, whose changes a person accepts."""
    autonomy = sync.autonomy
    sha, block = "0123456789abcdef0123456789abcdef01234567", "x\n"
    conf = {**CONF, "repos": {"mine": {"kinds": [], "code-owners": OWN}, "other": {"kinds": []}}}
    policy = autonomy.merge(autonomy.load(str(ROOT / "policy/autonomy.yml")), {})
    app = autonomy.lane_app(policy["lanes"]["org-sync"]["origin"]) or "dilux-bot"
    held = {"repos.yml": json.dumps(conf), "agents-block.md": block, "templates": {}}

    def merges(name, text, main=None):
        change = {"files": [{"status": "modified", "path": OWNERS}], "head": {OWNERS: text}, "base": {OWNERS: "* @old\n"}}
        issue = {"number": 7, "author": {"login": app}, "lastEditedAt": None, "issueType": {"name": "Task"},
                 "body": f"Shared.\n\n{autonomy.sync_marker('org-sync', f'DiluxOne/{name}', 'files', sha, change['head'])}",
                 "labels": {"nodes": [{"name": "lane:org-sync"}]},
                 "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:org-sync"}, "actor": {"__typename": "Bot", "login": app}}]}}
        facts = {**held, "merged": True, "main": {**held, "repos.yml": json.dumps(main or conf)}}
        run = {"pr": {"number": 8, "author": {"login": app}, "headRefName": "chore/7-org-shared-files"}, "change": lambda: change,
               "org": lambda _sha, _contents=False: facts}
        green = {"risk": "low", "complexity": "low", "blocking": "false", "description_ok": "true"}
        return autonomy.sync_merge(policy, issue, f"DiluxOne/{name}", "", run, green)
    whole = files_of(conf, "mine")[OWNERS]
    ok, why = merges("other", SHARED)
    assert ok, why
    assert "is not what repos.yml holds" in merges("other", whole)[1]
    ok, why = merges("mine", whole)
    assert ok, why
    assert "is not what repos.yml holds" in merges("mine", SHARED)[1]
    later = {**conf, "repos": {"mine": {"kinds": [], "code-owners": OWN[:1]}, "other": {"kinds": []}}}
    assert "stale" in merges("mine", whole, later)[1] and merges("other", SHARED, later)[0]


def test_repos_yml_refuses_a_line_that_is_no_rule():
    config = load("repos_config_owners", "scripts/repos-config.py")
    said = lambda lines, files=CONF["files"]: config.problems({"files": files, "repos": {"r": {"kinds": [], "code-owners": lines}}}, set(), set())
    assert said(OWN) == []
    # With no shared CODEOWNERS to follow, the sync would drop them unsaid.
    for none in ({}, None):
        assert len(said(OWN, none)) == 1 and said(OWN, none)[0].startswith("repos.r.code-owners") and OWNERS in said(OWN, none)[0]
    for wrong in ("/a.py @boss", [], ["/a.py"], ["* @other"], ["/a.py boss"], ["/a.py @boss", "/a.py @boss"], ["/a.py @boss\n* @other"], [3], ["# a comment @x"]):
        assert len(said(wrong)) == 1 and said(wrong)[0].startswith("repos.r.code-owners"), wrong
