"""A new WordPress release is known ahead (#1068 C4): the day it ships,
dilux-bot opens the issue to raise `Tested up to` (after running the suites
against it) in every WordPress plugin repository behind it, once."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "wordpress-release.py"
WORKFLOW = ROOT / ".github" / "workflows" / "wordpress-release.yml"


def load():
    assert SCRIPT.exists(), "no scripts/wordpress-release.py"
    spec = importlib.util.spec_from_file_location("wordpress_release_c4", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_plugin_behind_the_release_gets_one_issue():
    wr = load()
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    plugins = wr.plugin_repos(conf)
    assert "diluxone-offload-wordpress" in plugins and "diluxone-test" not in plugins
    calls = []

    def gh(*args):
        calls.append(args)
        if args[1].endswith("/contents/readme.txt"):
            return "=== Plugin ===\nTested up to: 7.1\n"
        if args[:4] == ("api", "-X", "GET", "search/issues"):
            return json.dumps({"items": []})
        if args[1].endswith("/issues"):
            owner, name = args[1].removeprefix("repos/").removesuffix("/issues").split("/")
            return f"https://github.com/{owner}/{name}/issues/1\n"
        return ""

    with contextlib.redirect_stdout(io.StringIO()):
        opened = wr.run_all("DiluxOne", conf, {"offers": [{"version": "7.2"}]}, run=gh)
    created = [a for a in calls if a[0] == "api" and a[1].endswith("/issues")]
    assert sorted(a[1] for a in created) == sorted(f"repos/DiluxOne/{p}/issues" for p in plugins)
    assert len(opened) == len(plugins)
    body = next(x[len("body="):] for x in created[0] if str(x).startswith("body="))
    assert body.startswith("<!-- dx-wordpress-release: 7.2 -->")
    assert "type=Task" in created[0]


def test_it_is_opened_once_and_passes_g1():
    wr = load()
    title, body = wr.issue_text("7.2", "7.1")
    spec = importlib.util.spec_from_file_location("issue_schema_c4", ROOT / "scripts" / "issue-schema.py")
    schema = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(schema)
    got = schema.g1(body)
    assert (got["ok"], got["errors"]) == (True, [])

    def gh(*args):
        if args[:4] == ("api", "-X", "GET", "search/issues"):
            return json.dumps({"items": [{"body": body, "user": {"type": "Bot"}}]})
        if args[1].endswith("/contents/readme.txt"):
            return "Tested up to: 7.1\n"
        raise AssertionError(f"nothing is opened: {args[:2]}")

    conf = {"repos": {"p-wordpress": {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}]}}}
    with contextlib.redirect_stdout(io.StringIO()):
        assert wr.run_all("DiluxOne", conf, {"offers": [{"version": "7.2.1"}]}, run=gh) == []


def test_the_bot_runs_it_daily():
    assert WORKFLOW.exists(), "no wordpress-release.yml"
    flow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    on = flow.get(True) or flow.get("on") or {}
    assert [c["cron"].split()[2:] for c in on.get("schedule") or []] == [["*", "*", "*"]]
    steps = flow["jobs"]["issues"]["steps"]
    assert any("api.wordpress.org/core/version-check/1.7/" in str(s.get("run")) for s in steps)
    assert any("wordpress-release.py run" in str(s.get("run")) for s in steps)
