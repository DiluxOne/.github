"""#1255: the pre-pr sync also lists dx.mk in a repository's .distignore, so
a plugin's zip never ships the organisation's make pre-pr."""
import importlib.util
import inspect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def pre_pr():
    spec = importlib.util.spec_from_file_location("pre_pr_1255", ROOT / "scripts" / "pre-pr.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert "distignore" in inspect.signature(mod.wanted).parameters, "wanted() takes no .distignore"
    return mod


def test_c1_distignore_gets_dx_mk():
    out = pre_pr().wanted("wordpress-plugin", None, None, distignore="/.github\nMakefile\n")
    assert out.get(".distignore") == "/.github\nMakefile\ndx.mk\n", out.get(".distignore")


def test_c2_listed_already_leaves_it():
    mod = pre_pr()
    for listed in ("Makefile\ndx.mk\n", "/dx.mk\n"):
        assert ".distignore" not in mod.wanted("wordpress-plugin", None, None, distignore=listed)
    assert ".distignore" not in mod.wanted("wordpress-plugin", None, None)
