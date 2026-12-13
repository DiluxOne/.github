"""A plugin's changelog and translations never conflict between pull requests
(#452): the readme job holds the fragments, the translations job holds the
form that merges, and every tree that runs or ships the plugin compiles its
.mo, which nobody commits."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"


def steps(workflow, job):
    return yaml.safe_load((WF / workflow).read_text(encoding="utf-8"))["jobs"][job]["steps"]


def test_the_readme_job_holds_the_fragments_against_the_base():
    readme = steps("plugin-checks-wp.yml", "readme")
    checkout = readme[0]
    assert checkout["with"]["fetch-depth"] == 2
    step = next(s for s in readme if s.get("name") == "Changelog fragments")
    run = step["run"]
    assert "changelog-fragments.sh check ." in run
    # The decision (only the release writes readme.txt's changelog) is the
    # script's, tested there: the workflow hands it the diff against the base.
    assert "git diff --name-status --no-renames HEAD^1 HEAD -- changelog.d" in run
    assert "changelog-fragments.sh pull-request" in run
    # #1150: and the last release, from the API (the checkout has no tags),
    # so the script knows when there is none yet.
    assert 'last=$(jq -r .last <<<"$next")' in run
    assert 'pull-request "$RUNNER_TEMP/base-readme.txt" . "$last"' in run


def test_the_translations_job_holds_the_form_that_merges():
    job = steps("plugin-checks-wp.yml", "translations")
    names = [s.get("name") for s in job]
    assert names.index("In the form that merges") < names.index("Every shipped locale complete")
    central = next(s for s in job if s.get("with", {}).get("repository") == "DiluxOne/.github")
    assert "scripts/plugin-i18n.sh" in central["with"]["sparse-checkout"]


def test_every_tree_that_ships_or_runs_the_plugin_compiles_its_mo():
    release = (WF / "plugin-release-wp.yml").read_text(encoding="utf-8")
    # The development build and the release zip.
    assert release.count("plugin-i18n.sh compile .") == 2
    zip_job = yaml.safe_load(release)["jobs"]
    release_steps = [s.get("name") for job in zip_job.values() for s in job.get("steps", [])]
    assert release_steps.index("The compiled translations") < release_steps.index("Only the plugin ships")
    tests = (WF / "plugin-tests-wp.yml").read_text(encoding="utf-8")
    # Both suites (integration and end to end), before the site starts.
    assert tests.count("- name: The compiled translations") == 2
    # Inline: the organisation's scripts are checked out there only when the
    # plugin requires others.
    assert tests.count('msgfmt --check -o "${po%.po}.mo" "$po"') == 2


def test_the_unit_tests_run_with_the_compiled_mo():
    # #473: a unit test that reads a .mo finds it, as the suites do; since
    # #1069 through the kind's declared unit suite, whose preparation
    # compiles them (tests/workflows/test_unit_suite_declaration.py runs it).
    unit = steps("plugin-checks-wp.yml", "unit")
    names = [s.get("name") or s.get("run") for s in unit]
    assert names.index("The organisation's scripts, out of the tree") < names.index("The unit suite's tools") < names.index("The unit suite")
    step = next(s for s in unit if s.get("name") == "The unit suite")
    assert step["env"]["KIND"] == "wordpress-plugin"
    assert 'scripts/unit-suite.py" run' in step["run"]
