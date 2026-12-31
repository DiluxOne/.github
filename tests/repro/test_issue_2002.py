"""#2002: the release pull request names the commit the tag will point at, so
the review does not take main's moved head (or the release commit's parent)
for what the version includes."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# The commit the scenarios tried: below main's head, which has moved on.
TRIED = "797a74dd" + "0123456789abcdef0123456789ab"
PLAN = {"release": True, "version": "v7.71.0", "previous": "v7.70.2", "major": "v7", "breaking": False,
        "why": "minor since v7.70.2", "sha": TRIED}


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_release_pull_request_body_names_the_previous_version_and_the_commit_it_tags():
    assert len(TRIED) == 40
    body = load("release-lane").release_pull(PLAN)["body"]
    assert "v7.70.2" in body
    assert TRIED in body


def test_the_release_pull_request_body_says_what_merged_after_that_commit_goes_in_the_next_version():
    body = load("release-lane").release_pull(PLAN)["body"].lower()
    assert "after" in body and "next version" in body
