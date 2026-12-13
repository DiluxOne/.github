"""#1146: a pull request runs the tests its change can break; the whole
regression runs on the release and the nightly run; the checks that guard
security never narrow."""
import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LEVEL = ROOT / "scripts" / "test-level.py"
WAYS = ROOT / "scripts" / "repro-ways.py"
PACK = ROOT / "kinds" / "wordpress-plugin" / "pack.yml"
TESTS = ROOT / ".github" / "workflows" / "plugin-tests-wp.yml"
CHECKS = ROOT / ".github" / "workflows" / "plugin-checks-wp.yml"
TEMPLATE = ROOT / "workflow-templates" / "plugin-checks-wp.yml"
WP = {"release-marker": {"file": "readme.txt", "line": "^Stable tag:"}}


def level(tmp_path, event, queue="on", stable="1.0.0"):
    assert LEVEL.is_file(), "nothing says how much of the regression a run holds"
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_OUTPUT"}
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    repo = tmp_path / "repo"
    if not repo.exists():
        repo.mkdir()
        subprocess.run(git + ["init", "-q"], cwd=repo, check=True)
        (repo / "readme.txt").write_text("=== P ===\nStable tag: 1.0.0\n")
        subprocess.run(git + ["add", "-A"], cwd=repo, check=True)
        subprocess.run(git + ["commit", "-qm", "a"], cwd=repo, check=True)
    (repo / "readme.txt").write_text(f"=== P ===\nStable tag: {stable}\n* x {event}{queue}\n")
    subprocess.run(git + ["commit", "-qam", "b"], cwd=repo, check=True)
    out = subprocess.run(["python3", str(LEVEL)], cwd=repo, capture_output=True, text=True, check=True,
                         env={**env, "EVENT": event, "QUEUE": queue, "SETTINGS": json.dumps(WP)}).stdout
    return dict(line.split("=", 1) for line in out.split())


def test_c1_a_pull_request_runs_its_level_on_two_phps(tmp_path):
    assert level(tmp_path, "pull_request") == {"release": "false", "e2e": "pr", "php": "ends"}


def test_c3_the_queue_runs_the_pull_requests_map_not_every_suite(tmp_path):
    assert level(tmp_path, "merge_group") == {"release": "false", "e2e": "queue", "php": "ends"}


def test_c4_the_release_and_the_nightly_run_everything(tmp_path):
    assert level(tmp_path, "merge_group", stable="1.1.0") == {"release": "true", "e2e": "whole", "php": "whole"}
    assert level(tmp_path, "schedule")["e2e"] == "whole"
    assert level(tmp_path, "pull_request", queue="off", stable="1.2.0")["e2e"] == "whole"


def affected(tmp_path, files, changed):
    assert WAYS.is_file()
    repo = tmp_path / "plugin"
    (repo / ".github").mkdir(parents=True)
    (repo / ".github" / "review-policy.yml").write_text("kind: wordpress-plugin\n")
    for f in files:
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text("x")
    done = subprocess.run(["python3", str(WAYS), "affected"], cwd=repo, input="\n".join(changed), text=True,
                          capture_output=True, check=True, env={**os.environ, "DIR": ".", "REPO": "Acme/none-such"})
    return json.loads(done.stdout)


SPECS = ["tests/e2e/network/account-dark-mode.spec.ts", "tests/e2e/specs/account-dark-mode.spec.ts",
         "tests/e2e/specs/signin-card.spec.ts", "tests/e2e/support/ui.ts"]


def test_c1_the_pack_maps_a_plugin_by_convention(tmp_path):
    plan = affected(tmp_path, SPECS + ["templates/account/dark-mode.php"], ["templates/account/dark-mode.php", "readme.txt", "tests/Unit/AThing.php"])
    assert plan["targeted"] is True, plan
    assert sorted(plan["tests"]) == ["tests/e2e/network/account-dark-mode.spec.ts", "tests/e2e/specs/account-dark-mode.spec.ts"]


def test_c2_a_path_nothing_maps_runs_every_suite(tmp_path):
    plan = affected(tmp_path, SPECS + ["includes/billing.php"], ["includes/billing.php"])
    assert plan["targeted"] is False, plan
    assert affected(tmp_path / "b", SPECS, ["tests/e2e/support/ui.ts"])["targeted"] is False


def test_c1_the_pack_marks_the_release():
    settings = yaml.safe_load(PACK.read_text())["settings"]
    assert settings.get("release-marker") == WP["release-marker"]


def test_the_suites_and_the_php_jobs_read_the_level():
    tests, checks = TESTS.read_text(), CHECKS.read_text()
    assert "scripts/test-level.py" in tests and "needs.changes.outputs.e2e-level" in tests
    assert "PHP_LEVEL: ${{ steps.level.outputs.php }}" in checks
    assert checks.count("contains(fromJSON(needs.php.outputs.between || '[]'), matrix.php) }}") == 4


def test_c5_the_whole_regression_runs_every_night():
    on = yaml.safe_load(TEMPLATE.read_text())[True]
    assert on["schedule"] == [{"cron": "17 6 * * *"}]


def test_c6_the_security_checks_never_read_the_level():
    checks = yaml.safe_load(CHECKS.read_text())["jobs"]
    for job in ("plugin-check", "codeql", "static"):
        assert "between" not in json.dumps(checks[job]) and "level" not in json.dumps(checks[job].get("if", "")), job
