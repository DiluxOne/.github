"""A rehearsing plugin still publishes its development build (#1162): `dry-run`
guards the tag, the GitHub release and wordpress.org (#562), never the
pre-release on the moving tag `dev`, which a maintainer installs on the local
copies of their sites before deciding to release."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ".github/workflows/plugin-release-wp.yml"


def load(path):
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


def step(job, name):
    return next(s for s in job["steps"] if s.get("name") == name)


def test_c1_the_development_build_publishes_whatever_dry_run_says():
    job = load(WF)["jobs"]["development-build"]
    assert "dry-run" not in str(job.get("if", ""))
    publish = step(job, "Publish the pre-release on the moving tag")
    assert "dry-run" not in str(publish.get("if", ""))
    assert not [s["name"] for s in job["steps"] if "dry-run" in str(s.get("if", ""))]


def test_c2_a_rehearsal_still_makes_no_tag_no_release_and_no_app_token():
    job = load(WF)["jobs"]["release"]
    for name in ("The release App's token", "GitHub release, and the tag with it"):
        assert "!inputs.dry-run" in str(step(job, name)["if"]), name


def test_c3_nothing_says_a_rehearsal_publishes_no_development_build():
    said = re.compile(r"rehears\w*[^.]*\b(nothing is published|publishes nothing|no pre-release)", re.I | re.S)
    for path in (WF, "workflow-templates/release-wp.yml", "docs/workflows.md", "docs/migrating.md"):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert not said.search(text), (path, said.search(text).group(0))
    template = (ROOT / "workflow-templates/release-wp.yml").read_text(encoding="utf-8")
    assert re.search(r"dry-run: true #.*development build", template)
