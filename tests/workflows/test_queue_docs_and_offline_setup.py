"""#1211: the merge queue skips the slow suites for a change without code,
and a wp-env site's own setup runs online before the tests are cut off.

C1/C2 run scripts/changes.sh as the `merge_group` run of "What changed"
does: a git repository whose HEAD is the group's commit and HEAD^1 its base,
the organisation's checkout under .dx-central. C3/C4 read where the engine
starts wp-env (plugin-tests-wp.yml, Test first's ways, `make pre-pr`) and
run offline-setup.sh `block` against a stubbed `npx`.
"""
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"
SCRIPT = KIND / "offline-setup.sh"
PACK = yaml.safe_load((KIND / "pack.yml").read_text(encoding="utf-8"))
FLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "plugin-tests-wp.yml").read_text(encoding="utf-8"))


def git(repo, *args):
    subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   cwd=repo, check=True, capture_output=True)


def queue_run(tmp_path, changed):
    """What changed, on a `merge_group` run whose group adds `changed` over its base."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / ".github").mkdir()
    (repo / ".github" / "review-policy.yml").write_text("kind: wordpress-plugin\n")
    (repo / "plugin.php").write_text("<?php\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "roadmap.md").write_text("# Roadmap\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: base")
    for path, text in changed.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "the group")
    (repo / ".dx-central").symlink_to(ROOT)
    out = tmp_path / "out"
    out.write_text("")
    env = {**os.environ, "EVENT": "merge_group", "HEAD_SHA": "", "GH_TOKEN": "", "GITHUB_OUTPUT": str(out),
           "RUNNER_TEMP": str(tmp_path), "DEFAULT_POLICY": str(ROOT / "policy" / "review-policy.default.yml")}
    done = subprocess.run(["bash", str(ROOT / "scripts" / "changes.sh")], cwd=repo, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line), done.stdout


def test_c1_queue_docs_only_runs_no_slow_suites(tmp_path):
    answer, said = queue_run(tmp_path, {"docs/roadmap.md": "# Roadmap\n\nNext.\n"})
    assert answer.get("code") == "false", said
    assert answer.get("plugin_check") == "false", said
    # The suites read that answer: no code, no Integration or E2E run.
    for name in ("integration", "e2e"):
        assert "needs.changes.outputs.code != 'false'" in FLOW["jobs"][name]["env"]["GO"], name


def test_c2_queue_code_change_runs_them(tmp_path):
    answer, said = queue_run(tmp_path, {"includes/a.php": "<?php\n"})
    assert answer.get("code") == "true", said
    # Decided from the group's paths, not from the event alone.
    assert answer.get("reasons") == "code changed: includes/a.php", said


def setups():
    """Every list of commands in which the engine starts wp-env before a test."""
    for name, job in FLOW["jobs"].items():
        runs = [str(s.get("run", "")) for s in job.get("steps", [])]
        if any("wp-env start" in r for r in runs):
            # The steps up to the suite's own run (the first test).
            first = next(i for i, s in enumerate(job["steps"]) if s.get("name") in ("Run the suite", "Run the integration suite")
                         or "phpunit" in str(s.get("run", "")) or "e2e-run.sh" in str(s.get("run", "")))
            yield f"plugin-tests-wp.yml {name}", runs[:first]
    for name in ("browser", "browser-network", "browser-single"):
        yield f"way {name}", [str(x) for x in PACK["repro"]["ways"][name]["setup"]]
    run = [str(x) for x in PACK["pre-pr-make"]["run"]]
    yield "make pre-pr", run[:next(i for i, x in enumerate(run) if "phpunit" in x)]


def test_c3_after_start_runs_online_then_blocked():
    found = list(setups())
    assert len(found) == 6, [n for n, _ in found]
    for name, lines in found:
        start = next(i for i, x in enumerate(lines) if "wp-env start" in x)
        # Nothing cuts the site off before its start, whose afterStart
        # (.wp-env.json's lifecycleScripts) downloads from wordpress.org.
        assert not any("offline-setup.sh" in x for x in lines[:start]), name
        # And the block is there after it, before the first test.
        assert any("offline-setup.sh" in x and x.rstrip().endswith(" block") for x in lines[start + 1:]), name


def test_c4_tests_stay_blocked(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "npx").write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$LOG"\n')
    (bin_dir / "npx").chmod(0o755)
    repo = tmp_path / "repo"
    (repo / ".github").mkdir(parents=True)
    (repo / ".github" / "review-policy.yml").write_text("test-hosts: [api.example.com]\n")
    log = tmp_path / "log"
    log.write_text("")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "LOG": str(log)}
    done = subprocess.run(["bash", str(SCRIPT), "block"], cwd=repo, env=env, capture_output=True, text=True)
    calls = log.read_text().splitlines()
    assert done.returncode == 0, done.stderr
    for site in ("cli", "tests-cli"):
        assert f"wp-env run {site} wp config set WP_HTTP_BLOCK_EXTERNAL true --raw --type=constant" in calls, calls
        # Every host but the local ones and `test-hosts` stays blocked.
        assert f"wp-env run {site} wp config set WP_ACCESSIBLE_HOSTS localhost,127.0.0.1,api.example.com --type=constant" in calls, calls
    # And the PHPUnit library's copy of the tests site's config, which wp-env
    # makes during the start, for a suite that boots through WP_TESTS_DIR.
    copy = "--config-file=/wordpress-phpunit/wp-tests-config.php"
    assert f"wp-env run tests-cli wp config set WP_HTTP_BLOCK_EXTERNAL true --raw --type=constant {copy}" in calls, calls
    # Nothing in the checkout carries the block into the next start.
    assert not (repo / ".wp-env.override.json").exists()


def test_c5_the_autopilot_is_told_what_the_queue_runs():
    import importlib.util
    spec = importlib.util.spec_from_file_location("autopilot_queue_1211", ROOT / "scripts" / "autopilot.py")
    autopilot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(autopilot)
    said = autopilot.prompt_fix("DiluxOne/p", 8, 1, 3, queue=True) + autopilot.queue_log_text(8, [])
    # Not every suite whole (#1146): the mapped specs, and nothing slow
    # without code (#1211).
    assert "every suite whole" not in said
    assert "maps to" in said and "no slow suite when it changes no `code` path" in said
