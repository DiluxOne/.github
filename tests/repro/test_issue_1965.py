"""#1965: "Test first" judges an integration file with a case that only a
network can run. Every case that ran passed: the one a single site skips
passes on the network, the second target of a repository whose integration
targets include it. The file must be `passed` at the head, not `broken`
because one case was skipped on the single site.

Real commits in a `wordpress-plugin` repository, test-first.py's `plan` and
`run` as test-first.yml calls them, `npx` and `npm` stubbed on PATH as a
wp-env that starts as a single site and becomes a network only when
`wp core multisite-convert` runs (what network-setup.sh does)."""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST = "tests/Integration/Repro/Issue7Test.php"
FILE = "/var/www/html/wp-content/plugins/repo/" + TEST

REPORT = ('<testsuites><testsuite name="Issue7Test">'
          f'<testcase name="test_any_site" class="Issue7Test" file="{FILE}"/>'
          f'<testcase name="test_network_only" class="Issue7Test" file="{FILE}">'
          '<skipped message="Needs a multisite network."/></testcase>'
          '</testsuite></testsuites>')
NETWORK_REPORT = ('<testsuites><testsuite name="Issue7Test">'
                  f'<testcase name="test_any_site" class="Issue7Test" file="{FILE}"/>'
                  f'<testcase name="test_network_only" class="Issue7Test" file="{FILE}"/>'
                  '</testsuite></testsuites>')

# wp-env: `start` gives a fresh single site; `wp core multisite-convert` makes
# it a network; PHPUnit skips the network-only case unless it is one.
STUB = r"""#!/usr/bin/env bash
case "$*" in
  "wp-env start"*) rm -f @STATE@ ;;
  *"core is-installed --network"*) [ -f @STATE@ ] ;;
  *"core multisite-convert"*) : > @STATE@ ;;
  "wp-env run tests-cli sh -c "*phpunit*)
    mkdir -p build
    if [ -f @STATE@ ]; then printf '%s' '@NETWORK@' > build/dx-repro-junit.xml
    else printf '%s' '@SINGLE@' > build/dx-repro-junit.xml; fi
    exit 0 ;;
  *) : ;;
esac
"""

CALLER = ("jobs:\n  tests:\n    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7\n"
          "    with:\n      integration-targets: '[\"single\",\"network\"]'\n")


def git(path, *args):
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def commit(path, files, message):
    for name, text in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    git(path, "add", "-A")
    git(path, "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
        "commit", "-qm", message)
    return git(path, "rev-parse", "HEAD")


def test_a_file_whose_network_only_case_passes_on_the_network_is_passed_at_the_head(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", ".")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    text = (STUB.replace("@STATE@", str(tmp_path / "network")).replace("@NETWORK@", NETWORK_REPORT)
            .replace("@SINGLE@", REPORT))
    for name in ("npx", "npm"):
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    title = "fix: sync"
    base = commit(repo, {".github/review-policy.yml": "kind: wordpress-plugin\n", ".github/workflows/tests.yml": CALLER,
                         "plugin.php": "<?php // buggy\n"}, "chore: base")
    head = commit(repo, {"plugin.php": "<?php // fixed\n", TEST: "<?php\n"}, title)
    summary = tmp_path / "summary.md"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "DIR": str(repo), "CENTRAL": str(ROOT), "TITLE": title,
           "BASE": base, "HEAD": head, "NUMBER": "7", "REPO": "Acme/none-such", "GITHUB_STEP_SUMMARY": str(summary),
           "RUNNER_TEMP": str(tmp_path), "DX_REPRO_UNCONFINED": "1"}
    env.pop("GITHUB_OUTPUT", None)
    script = str(ROOT / "scripts" / "test-first.py")
    planned = subprocess.run(["python3", script, "plan"], env=env, cwd=repo, capture_output=True, text=True)
    assert planned.returncode == 0, planned.stdout + planned.stderr
    tests = next(line[len("tests="):] for line in planned.stdout.splitlines() if line.startswith("tests="))
    assert '"way":"integration"' in tests, tests
    ran = subprocess.run(["python3", script, "run"], env={**env, "TESTS": tests, "TYPE": "fix"}, cwd=repo,
                         capture_output=True, text=True, timeout=300)
    said = summary.read_text(encoding="utf-8") if summary.exists() else ""
    row = next((line for line in said.splitlines() if line.startswith(f"| `{TEST}` |")), "")
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert len(cells) == 3, ran.stdout + ran.stderr + said
    assert cells[2] == "passed", f"head: {cells[2]}\n" + said
