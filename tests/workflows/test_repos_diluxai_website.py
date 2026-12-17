"""#1294: DiluxOne/diluxai-website (diluxai.com) is in repos.yml, unclassified
like diluxone-website, with its own Project, so the sync and the drift check
cover it."""
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import repos_conf  # noqa: E402

NAME = "diluxai-website"


def conf():
    return yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))


def test_c1_listed_unclassified_with_a_project():
    c = conf()
    found = repos_conf.entry(c, NAME)
    assert found, "repos.yml has no diluxai-website entry"
    assert found.get("kinds") == []
    project = repos_conf.value(c, NAME, "project")
    assert isinstance(project, int) and not isinstance(project, bool) and project > 0
    assert NAME not in (c.get("exclude") or [])
    assert NAME not in (c.get("no-workflows") or [])
