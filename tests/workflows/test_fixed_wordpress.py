"""#1148: the tests run on a fixed WordPress, raised on purpose."""
import os
import subprocess
from pathlib import Path

import yaml

from steps import evaluate, run, step, steps_of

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


# What `npx wp-env start` saw of WP_ENV_CORE: a stub npx records it.
NPX = 'if [ "$1 $2" = "wp-env start" ]; then printf %s "${WP_ENV_CORE-}" > "$DX_STARTED"; fi\n'


def started(tmp_path, lines, env=None):
    """Run LINES in bash -e from a plugin checkout whose .wp-env.json leaves
    core null, with stub npx, npm and composer; what wp-env start saw."""
    work, bin_dir = tmp_path / "work", tmp_path / "bin"
    work.mkdir(parents=True)
    bin_dir.mkdir()
    (work / ".wp-env.json").write_text('{"core": null, "plugins": ["."]}')
    (work / ".distignore").write_text("/tests\n/dx.mk\n")  # a plugin has one (#1288)
    for name, body in {"npx": NPX, "npm": "", "composer": "", "php": ""}.items():
        (bin_dir / name).write_text(f"#!/usr/bin/env bash\n{body}")
        (bin_dir / name).chmod(0o755)
    seen = tmp_path / "started"
    script = tmp_path / "lines.sh"
    script.write_text("\n".join(lines) + "\n")
    full = {**os.environ, **(env or {}), "DX_STARTED": str(seen), "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    full.pop("WP_ENV_CORE", None)
    done = subprocess.run(["bash", "-e", str(script)], cwd=work, env=full, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert seen.exists(), "wp-env never started"
    return seen.read_text()


def test_c1_test_firsts_ways_start_wp_env_on_the_fixed_wordpress(tmp_path):
    ways = yaml.safe_load((KIND / "pack.yml").read_text())["repro"]["ways"]
    browsers = [w for w in ways.values() if w.get("layer") == "browser"]
    assert len(browsers) == 3, [*ways]
    for i, way in enumerate(browsers):
        lines = [c.replace("{kind}", str(KIND)) for c in way["setup"]]
        start = [c for c in lines if c.split()[-3:] == ["npx", "wp-env", "start"]]
        assert len(start) == 1, lines
        assert started(tmp_path / str(i), start) == fixed(), way["noun"]


def test_c1_make_pre_pr_starts_wp_env_on_the_fixed_wordpress(tmp_path):
    # Every line of the pack's `pre-pr-make`, as the target runs them, with a
    # central whose other scripts do nothing and stub tools.
    central = tmp_path / "central"
    (central / "scripts").mkdir(parents=True)
    for name in ("e2e-run.sh", "unit-suite.py", "repro-ways.py", "stage-plugin.sh"):
        (central / "scripts" / name).write_text("")
    for name in ("pre-pr.py", "policy.py", "repos_conf.py", "test-targets.py"):
        (central / "scripts" / name).write_text((ROOT / "scripts" / name).read_text())
    (central / "kinds").symlink_to(ROOT / "kinds")
    lines = yaml.safe_load((KIND / "pack.yml").read_text())["pre-pr-make"]["run"]
    assert all(isinstance(line, str) for line in lines), [line for line in lines if not isinstance(line, str)]
    assert started(tmp_path / "w", lines, env={"DX_CENTRAL": str(central)}) == fixed()


def test_c1_the_suites_start_wp_env_on_the_fixed_wordpress(tmp_path):
    for name in ("integration", "e2e"):
        order = [s for _, s in steps_of("plugin-tests-wp.yml", name)]
        fix = step("plugin-tests-wp.yml", "The WordPress the site runs", job=name)
        assert order.index(fix) < [s.get("run") for s in order].index("npx wp-env start"), name
        ran = run(fix, tmp_path / name, files={".wp-env.json": '{"core": null}'})
        assert ran.code == 0, ran.stderr
        assert (tmp_path / name / "env").read_text().strip() == f"WP_ENV_CORE={fixed()}", name


def test_c2_the_weekly_run_takes_the_newest():
    for name in ("integration", "e2e"):
        fix = step("plugin-tests-wp.yml", "The WordPress the site runs", job=name)
        when = lambda event: evaluate(fix["if"], {"env.GO": "true", "github.event_name": event})
        assert not when("schedule") and when("pull_request") and when("merge_group") and when("push"), name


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
