"""A public wordpress-plugin repository's README says where its development
build is and how to install it (#1128 C3): sync-repos.py keeps a block
between dx:dev-build markers in its README.md, from the pack's
`readme-block`, as it keeps the dx:org block in AGENTS.md."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
START = "<!-- dx:dev-build:start"
END = "<!-- dx:dev-build:end -->"


def load():
    spec = importlib.util.spec_from_file_location("sync_repos", ROOT / "scripts" / "sync-repos.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


BLOCK = "<!-- dx:org:start (x) -->\nRULES\n<!-- dx:org:end -->\n"


def run(sync, monkeypatch, readme, kind="wordpress-plugin", visibility="PUBLIC"):
    """What sync_files proposes for one repository: {path: content}, or None
    when it opens nothing."""
    agents = sync.with_block("# AGENTS.md\n", BLOCK)
    files = {"AGENTS.md": agents, "CLAUDE.md": "@AGENTS.md\n", "README.md": readme}

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        if args[:2] == ("pr", "list"):
            return Out("[]")
        for path, text in files.items():
            if joined.startswith(f"api repos/o/r/contents/{path}?ref=main"):
                return Out(text) if text is not None else Out("", 1, "HTTP 404")
        return Out("", 1, "HTTP 404")

    opened = []
    monkeypatch.setattr(sync, "ORG", "o")
    monkeypatch.setattr(sync, "gh", fake)
    monkeypatch.setattr(sync, "listed", lambda name: {"kinds": [{"kind": kind}]} if kind else {})
    monkeypatch.setattr(sync, "open_change", lambda repo, default, wanted, *a, **k: opened.append(wanted))
    repo = {"name": "r", "visibility": visibility, "defaultBranchRef": {"name": "main"}}
    sync.sync_files(repo, {"files": {}}, BLOCK, False)
    return opened[0] if opened else None


README = "# My plugin\n\nWhat it does.\n"


def test_a_public_plugin_gets_the_block_between_its_markers(monkeypatch):
    sync = load()
    wanted = run(sync, monkeypatch, README)
    assert wanted and list(wanted) == ["README.md"], wanted
    text = wanted["README.md"]
    assert text.startswith(README.rstrip("\n"))
    assert text.count(START) == 1 and text.count(END) == 1
    inside = text[text.find(START):text.find(END)]
    for words in ("Releases", "`dev`", "Upload Plugin", "X.Y.Z-dev.N"):
        assert words in inside, words


def test_a_second_run_changes_nothing_and_a_new_block_replaces_the_old(monkeypatch):
    sync = load()
    first = run(sync, monkeypatch, README)
    assert first and "README.md" in first, first
    once = first["README.md"]
    assert run(load(), monkeypatch, once) is None
    old = once.replace("Upload Plugin", "Old words")
    second = run(load(), monkeypatch, old)
    assert second and "README.md" in second, second
    again = second["README.md"]
    assert again == once and again.count(START) == 1


@pytest.mark.parametrize("kind,visibility", [("wordpress-plugin", "PRIVATE"), ("wordpress-plugin", "INTERNAL"),
                                             ("ai-agent-plugin", "PUBLIC"), (None, "PUBLIC")])
def test_a_private_repository_or_another_kind_gets_nothing(monkeypatch, kind, visibility):
    assert run(load(), monkeypatch, README, kind=kind, visibility=visibility) is None


def test_no_readme_is_never_created(monkeypatch, capsys):
    assert run(load(), monkeypatch, None) is None
    assert "no README.md" in capsys.readouterr().out


def test_a_broken_pair_of_markers_raises(monkeypatch):
    try:
        run(load(), monkeypatch, README + START + " -->\nhalf\n")
    except ValueError as e:
        raised = str(e)
    else:
        raised = None
    assert raised and "README.md has a broken dx:dev-build block" in raised, raised


def test_the_pack_names_its_block():
    sync = load()
    pack = sync.pack_of("wordpress-plugin") or {}
    assert pack.get("readme-block"), "the pack names no readme-block"
    text = (ROOT / "kinds" / "wordpress-plugin" / pack["readme-block"]).read_text(encoding="utf-8")
    assert text.startswith(START) and text.rstrip().endswith(END)


def test_the_block_has_no_relative_link():
    """The block is checked by the docs' link check here, in DiluxOne/.github,
    where a link relative to the plugin's repository (`../../releases/...`)
    names no file and fails it: every link it holds is absolute."""
    import re

    sync = load()
    pack = sync.pack_of("wordpress-plugin") or {}
    text = (ROOT / "kinds" / "wordpress-plugin" / pack["readme-block"]).read_text(encoding="utf-8")
    relative = [t for t in re.findall(r"\]\(([^)]+)\)", text) if not re.match(r"https?://", t)]
    assert not relative, relative
