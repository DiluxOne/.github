"""#1148: the tests run on a fixed WordPress, raised on purpose."""
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
SCRIPT = KIND / "wp-core.sh"


def core(tmp_path, wp_env=None, override=None):
    assert SCRIPT.is_file(), "nothing fixes the WordPress the sites run"
    if wp_env is not None:
        (tmp_path / ".wp-env.json").write_text(wp_env)
    if override is not None:
        (tmp_path / ".wp-env.override.json").write_text(override)
    done = subprocess.run(["bash", str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True, env=dict(os.environ))
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def fixed():
    pack = yaml.safe_load((KIND / "pack.yml").read_text())
    version = ((pack.get("settings") or {}).get("wordpress") or {}).get("core")
    assert version, "the pack fixes no WordPress"
    return f"https://wordpress.org/wordpress-{version}.zip"


def test_c1_core_null_runs_the_fixed_wordpress(tmp_path):
    assert core(tmp_path, '{"core": null, "plugins": ["."]}') == fixed()


def test_c3_a_pinned_core_stays(tmp_path):
    assert core(tmp_path, '{"core": "WordPress/WordPress#6.8"}') == ""
    (tmp_path / "o").mkdir()
    assert core(tmp_path / "o", '{"core": null}', '{"core": "WordPress/WordPress#6.9"}') == ""


def test_c1_every_place_the_engine_starts_wp_env_takes_it():
    pack = yaml.safe_load((KIND / "pack.yml").read_text())
    ways = pack["repro"]["ways"]
    starts = [c for w in ways.values() for c in (w.get("setup") or []) if "wp-env start" in c]
    assert starts and all(c.startswith("core=$(bash {kind}/wp-core.sh) && WP_ENV_CORE=$core ") for c in starts), starts
    run = pack["pre-pr-make"]["run"]
    start = run.index("npx wp-env start")
    assert any("WP_ENV_CORE=$(bash" in c and "wp-core.sh" in c for c in run[:start]), run[:start]
    flow = yaml.safe_load((ROOT / ".github/workflows/plugin-tests-wp.yml").read_text())
    for name in ("integration", "e2e"):
        steps = flow["jobs"][name]["steps"]
        start = next(i for i, s in enumerate(steps) if s.get("run") == "npx wp-env start")
        fix = [s for s in steps[:start] if "wp-core.sh" in (s.get("run") or "")]
        assert fix, f"{name} starts wp-env on whatever WordPress is newest"


def test_c2_the_weekly_run_takes_the_newest():
    flow = yaml.safe_load((ROOT / ".github/workflows/plugin-tests-wp.yml").read_text())
    for name in ("integration", "e2e"):
        fix = [s for s in flow["jobs"][name]["steps"] if "wp-core.sh" in (s.get("run") or "")]
        assert fix and "github.event_name != 'schedule'" in fix[0]["if"], fix


def test_c1_each_job_checks_out_the_organisation_before_it_reads_the_script():
    flow = yaml.safe_load((ROOT / ".github/workflows/plugin-tests-wp.yml").read_text())
    for name in ("integration", "e2e"):
        steps = flow["jobs"][name]["steps"]
        fix = next(i for i, s in enumerate(steps) if "wp-core.sh" in (s.get("run") or ""))
        central = [s for s in steps[:fix] if (s.get("with") or {}).get("path") == ".dx-central"]
        assert central, f"{name} reads wp-core.sh with no .dx-central"
        assert central[0]["if"] == "env.GO == 'true'", f"{name} checks out .dx-central only when {central[0]['if']}"


def test_c3_a_core_pinned_in_an_environment_stays(tmp_path):
    assert core(tmp_path, '{"core": null, "env": {"tests": {"core": "WordPress/WordPress#6.7"}}}') == ""
