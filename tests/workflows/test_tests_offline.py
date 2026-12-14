"""#1147: a plugin's tests never reach the internet.

kinds/wordpress-plugin/offline-setup.sh `block` writes WP_HTTP_BLOCK_EXTERNAL
and WP_ACCESSIBLE_HOSTS into both wp-env sites after every wp-env the engine
starts (#1211): the suites of plugin-tests-wp.yml, the browser ways of Test
first, the autopilot's `make pre-pr`.
"""
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
SCRIPT = KIND / "offline-setup.sh"
PACK = yaml.safe_load((KIND / "pack.yml").read_text(encoding="utf-8"))

STUB = '#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$LOG"\n'


def block(where, policy=None):
    bin_dir = where / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "npx").write_text(STUB)
    (bin_dir / "npx").chmod(0o755)
    repo = where / "repo"
    repo.mkdir(exist_ok=True)
    if policy is not None:
        (repo / ".github").mkdir(parents=True, exist_ok=True)
        (repo / ".github" / "review-policy.yml").write_text(policy, encoding="utf-8")
    log = where / "log"
    log.write_text("")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "LOG": str(log)}
    done = subprocess.run(["bash", str(SCRIPT), "block"], cwd=repo, env=env, capture_output=True, text=True)
    return done, log.read_text().splitlines()


def hosts_set(calls):
    return {c.split()[2]: c.split()[7] for c in calls if "config set WP_ACCESSIBLE_HOSTS" in c}


def test_c1_external_http_is_blocked_with_the_local_hosts_only(tmp_path):
    done, calls = block(tmp_path)
    assert done.returncode == 0, done.stderr
    assert {c.split()[2] for c in calls if "config set WP_HTTP_BLOCK_EXTERNAL true --raw" in c} == {"cli", "tests-cli"}
    assert hosts_set(calls) == {"cli": "localhost,127.0.0.1", "tests-cli": "localhost,127.0.0.1"}


def test_c1_every_wp_env_the_engine_starts_is_offline():
    flow = yaml.safe_load((ROOT / ".github" / "workflows" / "plugin-tests-wp.yml").read_text(encoding="utf-8"))
    jobs = [j for j in flow["jobs"].values() if any("wp-env start" in str(s.get("run", "")) for s in j.get("steps", []))]
    assert len(jobs) >= 2
    for job in jobs:
        runs = [str(s.get("run", "")) for s in job["steps"]]
        assert any("offline-setup.sh block" in r for r in runs), job.get("name")
        # The organisation's checkout that holds the script, whenever the suite runs.
        central = [s for s in job["steps"] if (s.get("with") or {}).get("path") == ".dx-central"]
        assert central and central[0].get("if") == "env.GO == 'true'", job.get("name")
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
    done, calls = block(ok, "test-hosts: [api.example.com]\n")
    assert done.returncode == 0, done.stderr
    assert set(hosts_set(calls).values()) == {"localhost,127.0.0.1,api.example.com"}
    done, calls = block(star, 'test-hosts: ["*.example.com"]\n')
    assert done.returncode != 0 and calls == []
    done, calls = block(url, 'test-hosts: ["https://example.com"]\n')
    assert done.returncode != 0 and calls == []


def test_c3_restore_gives_the_sites_their_network_back_before_they_stop():
    finally_ = [str(x) for x in PACK["pre-pr-make"]["finally"]]
    restore = next(i for i, x in enumerate(finally_) if "offline-setup.sh" in x and "restore" in x)
    stop = next(i for i, x in enumerate(finally_) if "wp-env stop" in x)
    assert restore < stop
