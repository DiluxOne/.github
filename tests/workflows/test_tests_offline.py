"""#1147: a plugin's tests never reach the internet.

kinds/wordpress-plugin/offline-setup.sh mounts a must-use plugin through
.wp-env.override.json before every wp-env the engine starts (`apply`) and
closes it after the start (`block`, #1211): the suites of plugin-tests-wp.yml,
the browser ways of Test first, the autopilot's `make pre-pr`.
"""
import json
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
SCRIPT = KIND / "offline-setup.sh"
PACK = yaml.safe_load((KIND / "pack.yml").read_text(encoding="utf-8"))
MOUNT = {"wp-content/mu-plugins/dx-offline.php": "./build/dx-offline/dx-offline.php",
         "wp-content/dx-offline": "./build/dx-offline/state"}


def apply(where, policy=None, override=None):
    if policy is not None:
        (where / ".github").mkdir(parents=True, exist_ok=True)
        (where / ".github" / "review-policy.yml").write_text(policy, encoding="utf-8")
    if override is not None:
        (where / ".wp-env.override.json").write_text(json.dumps(override), encoding="utf-8")
    return subprocess.run(["bash", str(SCRIPT), "apply"], cwd=where, capture_output=True, text=True)


def test_c1_the_block_is_mounted_with_the_local_hosts_only(tmp_path):
    done = apply(tmp_path)
    assert done.returncode == 0, done.stderr
    assert json.loads((tmp_path / ".wp-env.override.json").read_text()) == {"mappings": MOUNT}
    assert (tmp_path / "build/dx-offline/state/hosts").read_text() == ""
    assert (tmp_path / "build/dx-offline/dx-offline.php").read_bytes() == (KIND / "offline-mu-plugin.php").read_bytes()


def test_c1_every_wp_env_the_engine_starts_is_offline():
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / "plugin-tests-wp.yml").read_text(encoding="utf-8"))
    jobs = [j for j in flow["jobs"].values() if any("wp-env start" in str(s.get("run", "")) for s in j.get("steps", []))]
    assert len(jobs) >= 2
    for job in jobs:
        runs = [str(s.get("run", "")) for s in job["steps"]]
        assert any(r.endswith("offline-setup.sh apply") for r in runs), job.get("name")
        assert any(r.endswith("offline-setup.sh block") for r in runs), job.get("name")
        # The organisation's checkout that holds the script, whenever the suite runs.
        central = [s for s in job["steps"] if (s.get("with") or {}).get("path") == ".dx-central"]
        assert central and central[0].get("if") == "env.GO == 'true'", job.get("name")
    finally_ = [str(x) for x in PACK["pre-pr-make"]["finally"]]
    restore = next(i for i, x in enumerate(finally_) if "offline-setup.sh" in x and "restore" in x)
    # After the pre-pr's own wp-env is destroyed (#1203).
    assert restore > next(i for i, x in enumerate(finally_) if "wp-env destroy" in x)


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
    assert (ok / "build/dx-offline/state/hosts").read_text() == "api.example.com\n"
    assert apply(star, 'test-hosts: ["*.example.com"]\n').returncode != 0
    assert apply(url, 'test-hosts: ["https://example.com"]\n').returncode != 0


def test_c3_the_repositorys_override_keys_stay_and_come_back(tmp_path):
    own = {"port": 8890, "multisite": True, "mappings": {"wp-content/plugins/base": "/x"}, "config": {"WP_DEBUG": True}}
    assert apply(tmp_path, override=own).returncode == 0
    merged = json.loads((tmp_path / ".wp-env.override.json").read_text())
    assert merged == {**own, "mappings": {**own["mappings"], **MOUNT}}
    subprocess.run(["bash", str(SCRIPT), "restore"], cwd=tmp_path, check=True)
    assert json.loads((tmp_path / ".wp-env.override.json").read_text()) == own
    assert not (tmp_path / "build" / "dx-offline").exists()
