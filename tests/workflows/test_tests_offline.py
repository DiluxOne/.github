"""#1147: a plugin's tests never reach the internet.

kinds/wordpress-plugin/offline-setup.sh merges WP_HTTP_BLOCK_EXTERNAL and
WP_ACCESSIBLE_HOSTS into .wp-env.override.json before every wp-env the
engine starts: the suites of plugin-tests-wp.yml, the browser ways of Test
first, the autopilot's `make pre-pr`.
"""
import json
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
SCRIPT = KIND / "offline-setup.sh"
PACK = yaml.safe_load((KIND / "pack.yml").read_text(encoding="utf-8"))


def apply(where, policy=None, override=None):
    assert SCRIPT.is_file(), "nothing keeps the tests offline"
    if policy is not None:
        (where / ".github").mkdir(parents=True, exist_ok=True)
        (where / ".github" / "review-policy.yml").write_text(policy, encoding="utf-8")
    if override is not None:
        (where / ".wp-env.override.json").write_text(json.dumps(override), encoding="utf-8")
    return subprocess.run(["bash", str(SCRIPT), "apply"], cwd=where, capture_output=True, text=True)


def offline_before_start(lines):
    lines = [str(x) for x in lines]
    starts = [i for i, x in enumerate(lines) if "wp-env start" in x]
    offs = [i for i, x in enumerate(lines) if "offline-setup.sh" in x and x.rstrip().endswith("apply")]
    return bool(starts) and all(any(o < s for o in offs) for s in starts)


def test_c1_external_http_is_blocked_with_the_local_hosts_only(tmp_path):
    done = apply(tmp_path)
    assert done.returncode == 0, done.stderr
    config = json.loads((tmp_path / ".wp-env.override.json").read_text())["config"]
    assert config == {"WP_HTTP_BLOCK_EXTERNAL": True, "WP_ACCESSIBLE_HOSTS": "localhost,127.0.0.1"}


def test_c1_every_wp_env_the_engine_starts_is_offline():
    assert SCRIPT.is_file(), "nothing keeps the tests offline"
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / "plugin-tests-wp.yml").read_text(encoding="utf-8"))
    jobs = [j for j in flow["jobs"].values() if any("wp-env start" in str(s.get("run", "")) for s in j.get("steps", []))]
    assert len(jobs) >= 2
    for job in jobs:
        assert offline_before_start([s.get("run", "") for s in job["steps"]]), job.get("name")
        # The organisation's checkout that holds the script, whenever the suite runs.
        central = [s for s in job["steps"] if (s.get("with") or {}).get("path") == ".dx-central"]
        assert central and central[0].get("if") == "env.GO == 'true'", job.get("name")
    for name in ("browser", "browser-network", "browser-single"):
        assert offline_before_start(PACK["repro"]["ways"][name]["setup"]), name
    assert offline_before_start(PACK["pre-pr-make"]["run"])
    assert any("offline-setup.sh" in x and "restore" in x for x in PACK["pre-pr-make"]["finally"])


def test_c1_a_reproductions_theme_is_installed_from_a_file_the_runner_fetched():
    theme = PACK["repro"]["ways"]["browser"]["theme"]
    assert "wp theme install {theme}" not in theme and ".zip" in theme, theme
    # A theme the site bundles is already installed: replaced, then active.
    assert "--force" in theme and "--activate" in theme, theme


def test_c2_the_repositorys_hosts_and_only_plain_names(tmp_path):
    ok, star, url = tmp_path / "ok", tmp_path / "star", tmp_path / "url"
    for d in (ok, star, url):
        d.mkdir()
    assert apply(ok, "test-hosts: [api.example.com]\n").returncode == 0
    hosts = json.loads((ok / ".wp-env.override.json").read_text())["config"]["WP_ACCESSIBLE_HOSTS"]
    assert hosts == "localhost,127.0.0.1,api.example.com"
    assert apply(star, 'test-hosts: ["*.example.com"]\n').returncode != 0
    assert apply(url, 'test-hosts: ["https://example.com"]\n').returncode != 0


def test_c3_the_repositorys_override_keys_stay_and_come_back(tmp_path):
    own = {"port": 8890, "multisite": True, "config": {"WP_DEBUG": True}}
    assert apply(tmp_path, override=own).returncode == 0
    merged = json.loads((tmp_path / ".wp-env.override.json").read_text())
    assert merged["port"] == 8890 and merged["multisite"] is True and merged["config"]["WP_DEBUG"] is True
    assert merged["config"]["WP_HTTP_BLOCK_EXTERNAL"] is True
    subprocess.run(["bash", str(SCRIPT), "restore"], cwd=tmp_path, check=True)
    assert json.loads((tmp_path / ".wp-env.override.json").read_text()) == own
