"""The family list's reader, as this repository carries it (#1367).

dilux-agentic-workflow owns the one reader of `families.yml`, its schema and
its shared examples (its docs/FAMILY-FORMAT.md is the format); this
repository carries a copy under scripts/families/, pinned by version and
hash (scripts/families/PIN.yml). C1: every shared example gives, with this
copy, the result its `expected.json` says. C3: a repository in two families
is refused, and the refusal names it."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT / "scripts" / "families"
READER = HOME / "reader.py"
EXAMPLES = HOME / "examples"
DEFAULT_HOLDER = "acme/factory"


def need(path):
    """An assertion, not a crash, when a file the feature adds is missing."""
    assert path.exists(), f"{path.relative_to(ROOT)} is missing"


def cases():
    found = sorted(p.name for p in EXAMPLES.iterdir() if (p / "family.yml").is_file()) if EXAMPLES.is_dir() else []
    return found


def holder_args(case):
    """`--holder` for a case: acme/factory, or its `holder` file (empty: none)."""
    path = EXAMPLES / case / "holder"
    holder = path.read_text(encoding="utf-8").strip() if path.is_file() else DEFAULT_HOLDER
    return ["--holder", holder] if holder else []


def run_reader(case):
    return subprocess.run([sys.executable, str(READER)] + holder_args(case) + [str(EXAMPLES / case / "family.yml")],
                          capture_output=True, text=True, timeout=60)


def test_c1_the_copy_and_its_examples_are_there():
    need(READER)
    need(HOME / "schema.json")
    need(EXAMPLES)
    names = cases()
    # The shared examples hold both kinds, and the duplicate C3 is about.
    assert any(n.startswith("valid-") for n in names), names
    assert any(n.startswith("invalid-") for n in names), names
    assert "invalid-duplicate-across" in names, names


def test_c1_each_shared_example_gives_the_result_it_says():
    need(READER)
    names = cases()
    assert names, "no shared example"
    for case in names:
        want = json.loads((EXAMPLES / case / "expected.json").read_text(encoding="utf-8"))
        got = run_reader(case)
        if case.startswith("valid-"):
            assert got.returncode == 0, (case, got.stdout, got.stderr)
            assert json.loads(got.stdout) == want, case
        else:
            assert got.returncode == 1, (case, got.stdout, got.stderr)
            errors = json.loads(got.stdout)["errors"]
            assert [{"code": e["code"], "line": e["line"]} for e in errors] == \
                [{"code": e["code"], "line": e["line"]} for e in want["errors"]], case


def test_c1_the_copy_runs_alone_with_the_standard_library():
    """The reader imports nothing of this repository: it is the upstream file."""
    need(READER)
    text = READER.read_text(encoding="utf-8")
    for name in ("http_retry", "autopilot", "families_wrapper", "import yaml"):
        assert name not in text, name
