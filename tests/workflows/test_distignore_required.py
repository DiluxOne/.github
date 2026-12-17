"""#1288: every wordpress-plugin repository has a .distignore. The pre-pr
sync writes the pack's default one into a repository that has none (C1),
keeps a repository's own lines where it has one (C2), and the kind's
`make pre-pr` fails a plugin without one, naming the file and the command
that adds it (C3)."""
import importlib.util
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def pre_pr():
    spec = importlib.util.spec_from_file_location("pre_pr_1288", ROOT / "scripts" / "pre-pr.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pack():
    return pre_pr().policy.load_yaml(str(ROOT / "kinds" / "wordpress-plugin" / "pack.yml"))


def default_text():
    name = pack().get("distignore")
    assert name, "the wordpress-plugin pack names no default .distignore (`distignore:`)"
    return (ROOT / "kinds" / "wordpress-plugin" / name).read_text(encoding="utf-8")


def test_c1_sync_adds_the_default():
    mod = pre_pr()
    text = default_text()
    assert "dx.mk" in {line.strip().lstrip("/") for line in text.splitlines()}, "the default does not list dx.mk"
    # The sync reads a .distignore that is missing as None: wanted() then
    # proposes the pack's default in the same pull request as dx.mk.
    out = mod.wanted("wordpress-plugin", None, None, distignore=None)
    assert out.get(".distignore") == text, out.get(".distignore")
    in_step = mod.wanted("wordpress-plugin", mod.render_kind("wordpress-plugin"), "include dx.mk\n", distignore=None)
    assert in_step == {".distignore": text}, in_step
    # A kind whose pack names no default gets none.
    assert ".distignore" not in mod.wanted("ai-agent-plugin", None, None, distignore=None)
    # The sync passes None for a .distignore the repository does not have.
    sync = (ROOT / "scripts" / "sync-repos.py").read_text(encoding="utf-8")
    assert re.search(r'distignore=read\("\.distignore"\) if "\.distignore" in names else None', sync)


def test_c2_own_lines_are_kept():
    mod = pre_pr()
    default = default_text()
    own = "# ours\n/assets/src\nnode_modules\n"
    out = mod.wanted("wordpress-plugin", None, None, distignore=own)
    # Its lines, in its order, and only the engine's missing line after them:
    # none of the default's other lines are merged in.
    assert out.get(".distignore") == own + "dx.mk\n", out.get(".distignore")
    added = set(out[".distignore"].splitlines()) - set(own.splitlines())
    assert added == {"dx.mk"}, added
    assert out[".distignore"] != default
    # One that lists dx.mk already is left as it is, whatever else it lacks.
    for listed in ("/assets/src\ndx.mk\n", "/dx.mk", ""):
        got = mod.wanted("wordpress-plugin", None, None, distignore=listed).get(".distignore")
        assert got == (None if "dx.mk" in listed else "dx.mk\n"), (listed, got)
