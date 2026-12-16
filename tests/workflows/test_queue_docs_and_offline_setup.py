"""#1211: the merge queue skips the slow suites for a change without code,
and a wp-env site's own setup runs online before the tests are cut off.

C1/C2 run scripts/changes.sh as the `merge_group` run of "What changed"
does: a git repository whose HEAD is the group's commit and HEAD^1 its base,
the organisation's checkout under .dx-central. C3/C4 read where the engine
starts wp-env (plugin-tests-wp.yml, Test first's ways, `make pre-pr`) and
run offline-setup.sh against a stubbed `npx` and its must-use plugin in a
WordPress of stubs (php).
"""
import json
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


# A WordPress of stubs around the must-use plugin: the filter WordPress runs
# before every outgoing request, from WP-CLI or not, for each URL given.
HARNESS = r"""<?php
class WP_Error { public $code; function __construct( $c = '', $m = '' ) { $this->code = $c; } function get_error_code() { return $this->code; } }
$GLOBALS['dx_filters'] = array();
function add_filter( $h, $f, $p = 10, $n = 1 ) { $GLOBALS['dx_filters'][ $h ] = $f; }
function wp_parse_url( $u, $c = -1 ) { return parse_url( $u, $c ); }
function home_url() { return 'http://localhost:8889'; }
function site_url() { return 'http://localhost:8889'; }
define( 'WP_CONTENT_DIR', $argv[1] );
if ( '1' === $argv[2] ) { define( 'WP_CLI', true ); }
require $argv[3];
$out = array();
foreach ( array_slice( $argv, 4 ) as $url ) {
	$pre = 'mocked' === $url ? array( 'body' => 'a test supplies it' ) : false;
	$r = $GLOBALS['dx_filters']['pre_http_request']( $pre, array(), 'mocked' === $url ? 'https://api.wordpress.org/' : $url );
	$out[ $url ] = $r instanceof WP_Error ? $r->get_error_code() : ( false === $r ? 'network' : 'supplied' );
}
echo json_encode( $out );
"""


def requests(tmp_path, repo, cli, *urls):
    harness = tmp_path / "harness.php"
    harness.write_text(HARNESS)
    content = repo / "build" / "dx-offline" / "wp-content"
    content.mkdir(parents=True, exist_ok=True)
    # wp-env mounts build/dx-offline/state as wp-content/dx-offline.
    link = content / "dx-offline"
    if not link.exists():
        link.symlink_to(repo / "build" / "dx-offline" / "state")
    done = subprocess.run(["php", str(harness), str(content), "1" if cli else "0", str(repo / "build" / "dx-offline" / "mu-plugins" / "dx-offline.php"), *urls],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout)


def offline(repo, step, stub_dir=None):
    env = dict(os.environ)
    if stub_dir:
        env["PATH"] = f"{stub_dir}:{env['PATH']}"
        env["LOG"] = str(stub_dir / "log")
    return subprocess.run(["bash", str(SCRIPT), step], cwd=repo, env=env, capture_output=True, text=True)


def stub_npx(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "npx").write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$LOG"\n')
    (bin_dir / "npx").chmod(0o755)
    return bin_dir


def test_c3_after_start_runs_online_then_blocked(tmp_path):
    found = list(setups())
    assert len(found) == 6, [n for n, _ in found]
    for name, lines in found:
        start = next(i for i, x in enumerate(lines) if "wp-env start" in x)
        # Before the start, the block is only mounted, never closed: the
        # start's afterStart (.wp-env.json's lifecycleScripts) downloads from
        # wordpress.org with WP-CLI.
        assert not any("offline-setup.sh" in x and not x.rstrip().endswith(" apply") for x in lines[:start]), name
        assert any("offline-setup.sh" in x and x.rstrip().endswith(" apply") for x in lines[:start]), name
        # And closed after it, before the first test.
        # (The pre-pr's runs it in a subshell, from its own wp-env's folder, #1203.)
        assert any("offline-setup.sh" in x and x.rstrip().rstrip(")").endswith(" block") for x in lines[start + 1:]), name
    repo = tmp_path / "repo"
    repo.mkdir()
    assert offline(repo, "apply").returncode == 0
    # During the start: `wp language core install` reaches wordpress.org.
    assert requests(tmp_path, repo, True, "https://api.wordpress.org/translations/core/1.0/") == {
        "https://api.wordpress.org/translations/core/1.0/": "network"}
    bin_dir = stub_npx(tmp_path)
    done = offline(repo, "block", bin_dir)
    assert done.returncode == 0, done.stderr
    # After `block`, WP-CLI does not either, and both sites were checked.
    assert requests(tmp_path, repo, True, "https://api.wordpress.org/") == {"https://api.wordpress.org/": "dx_offline"}
    checked = (bin_dir / "log").read_text()
    assert "wp-env run cli wp eval" in checked and "wp-env run tests-cli wp eval" in checked


def test_c4_tests_stay_blocked(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".github").mkdir(parents=True)
    (repo / ".github" / "review-policy.yml").write_text("test-hosts: [api.example.com]\n")
    assert offline(repo, "apply").returncode == 0
    # A test (PHPUnit, a page the browser opens): no WP-CLI, even before `block`.
    seen = requests(tmp_path, repo, False, "https://api.wordpress.org/", "http://localhost:8889/wp-cron.php",
                    "http://127.0.0.1/", "https://api.example.com/v1", "https://evil.api.example.com/", "mocked")
    assert seen == {"https://api.wordpress.org/": "dx_offline", "http://localhost:8889/wp-cron.php": "network",
                    "http://127.0.0.1/": "network", "https://api.example.com/v1": "network",
                    "https://evil.api.example.com/": "dx_offline", "mocked": "supplied"}
    # `block` fails the step when a site is not offline (fail closed).
    bin_dir = stub_npx(tmp_path)
    (bin_dir / "npx").write_text('#!/usr/bin/env bash\ncase "$*" in *" wp eval "*) exit 1 ;; esac\n')
    assert offline(repo, "block", bin_dir).returncode != 0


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
