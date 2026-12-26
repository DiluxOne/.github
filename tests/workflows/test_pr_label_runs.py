"""#1740: no workflow of this repository that starts on `pull_request` may
start a new run on the same head for a label or an edit, unless it is on the
list below with its reason. A run a label or an edit starts supersedes the
check suite of its workflow, and a check the engine published in that suite
(the review's) stops counting: GitHub then holds the pull request blocked
with every required check green (seen on #1739)."""
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"

# GitHub's types for `pull_request` when none are listed.
DEFAULT_TYPES = ["opened", "synchronize", "reopened"]
# The types that start a run with no new commit: a label or an edit.
SAME_HEAD = ("labeled", "unlabeled", "edited")

# (workflow, type) -> why it may start again on the same head.
ALLOWED = {
    ("pull-request-edited.yml", "edited"):
        "the conventions and Test first must see a new title; it ran when #1737 merged "
        "with the review in the `Pull request` suite, and it has no label type",
    ("org-pull-request.yml", "edited"):
        "its jobs skip DiluxOne/.github, and in the products the required-workflow "
        "ruleset ignores `edited`",
}


def pull_request_types(doc):
    """The `pull_request` types a workflow starts on, or None when it does not
    start on `pull_request`."""
    if not isinstance(doc, dict):
        return None
    on = doc.get("on", doc.get(True))  # YAML 1.1 reads a bare `on` as True
    if on == "pull_request":
        return list(DEFAULT_TYPES)
    if isinstance(on, list):
        return list(DEFAULT_TYPES) if "pull_request" in on else None
    if isinstance(on, dict) and "pull_request" in on:
        types = (on["pull_request"] or {}).get("types")
        if types is None:
            return list(DEFAULT_TYPES)
        return [types] if isinstance(types, str) else list(types)
    return None


def same_head_runs(root=WORKFLOWS):
    """Each (workflow, type) that a label or an edit would start again."""
    found = []
    for path in sorted([*root.glob("*.yml"), *root.glob("*.yaml")]):
        types = pull_request_types(yaml.safe_load(path.read_text()))
        for t in types or ():
            if t in SAME_HEAD:
                found.append((path.name, t))
    return found


@pytest.mark.parametrize("text,types", [
    ("on: pull_request\n", DEFAULT_TYPES),
    ("on: [push, pull_request]\n", DEFAULT_TYPES),
    ("on:\n  pull_request:\n", DEFAULT_TYPES),
    ("on:\n  pull_request:\n    branches: [main]\n", DEFAULT_TYPES),
    ("on:\n  pull_request:\n    types: labeled\n", ["labeled"]),
    ("on:\n  pull_request:\n    types: [opened, edited]\n", ["opened", "edited"]),
    ("on:\n  push:\n", None),
    ("on: [push]\n", None),
])
def test_c3_the_types_are_read_with_githubs_default(text, types):
    assert pull_request_types(yaml.safe_load(text)) == types


def test_c3_a_label_type_is_named(tmp_path):
    (tmp_path / "a.yml").write_text("on:\n  pull_request:\n    types: [opened, labeled, unlabeled]\n")
    (tmp_path / "b.yaml").write_text("on: pull_request\n")
    (tmp_path / "c.yml").write_text("on:\n  pull_request:\n    types: [edited]\n")
    assert same_head_runs(tmp_path) == [("a.yml", "labeled"), ("a.yml", "unlabeled"), ("c.yml", "edited")]


def test_c3_no_workflow_starts_again_on_the_same_head_unless_listed_with_its_reason():
    found = same_head_runs()
    print("Started again on the same head by a label or an edit:",
          ", ".join(f"{w} on {t}" for w, t in found) or "none")
    unlisted = [f"{w} on `{t}`" for w, t in found if not ALLOWED.get((w, t), "").strip()]
    assert not unlisted, (
        "These start a new run on the same head when a label or an edit lands, superseding the check "
        "suite a published check went in (#1740): " + ", ".join(unlisted)
        + ". Drop the type, or add it to ALLOWED with its reason.")


def test_c3_the_list_holds_only_what_still_starts_again():
    stale = sorted(set(ALLOWED) - set(same_head_runs()))
    assert not stale, f"ALLOWED lists what no longer starts on the same head: {stale}"
