"""#1246: the Dependabot sync writes a repository's own `ignore` entries as
block YAML, one key per line, like the template around them; the plugins'
own tests read their PHPUnit cap that way."""
import importlib.util
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = """version: 2
updates:
  - package-ecosystem: composer
    directories: ["/"]
    schedule:
      interval: daily
"""


def sync():
    spec = importlib.util.spec_from_file_location("sync_repos_1246", ROOT / "scripts" / "sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c1_ignore_entries_are_block_yaml():
    entry = {"dependency-name": "phpunit/phpunit", "versions": [">=13"]}
    extra = {"composer": {"ignore": [entry]}}
    out = sync().render_dependabot(TEMPLATE, {"composer": ["/"]}, extra, default_text=TEMPLATE)
    assert re.search(r'- dependency-name: "phpunit/phpunit"\n\s+versions: \[ ?">=13" ?\]', out), out
    assert yaml.safe_load(out)["updates"][0]["ignore"] == [entry]
