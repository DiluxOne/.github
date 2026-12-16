"""#1241: the Dependabot file the sync writes for diluxone-slider-wordpress
and diluxone-multisite-user-sync-wordpress keeps their cap on PHPUnit from
13, which their unit tests assert. scripts/sync-repos.py's render, from
repos.yml and the kind's template, with no call to GitHub."""
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def sync():
    spec = importlib.util.spec_from_file_location("sync_repos_1241", ROOT / "scripts" / "sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rendered(mod, name):
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    extra = mod.repos_conf.value(conf, name, "dependabot") or {}
    text = (ROOT / "kinds/wordpress-plugin/dependabot.yml").read_text(encoding="utf-8")
    out = mod.render_dependabot(text, mod.dependabot_ecosystems({"composer.json", "package.json"}, extra), extra)
    return yaml.safe_load(out)


def test_c1_the_two_plugins_keep_their_phpunit_cap():
    mod = sync()
    for name in ("diluxone-slider-wordpress", "diluxone-multisite-user-sync-wordpress"):
        composer = next(u for u in rendered(mod, name)["updates"] if u["package-ecosystem"] == "composer")
        assert {"dependency-name": "phpunit/phpunit", "versions": [">=13"]} in composer.get("ignore", []), name


def test_another_plugin_keeps_every_dependency_current():
    composer = next(u for u in rendered(sync(), "diluxone-help-wordpress")["updates"] if u["package-ecosystem"] == "composer")
    assert not composer.get("ignore")
