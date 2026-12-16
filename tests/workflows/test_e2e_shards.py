"""Playwright in shards, behind a setting (#1179): plugin-tests-wp.yml's
`e2e-shards`. Unset or 1, the plan, its jobs and their check names are
those of before; at N, each suite runs in N jobs and an aggregator named
"E2E (<name>)" passes only when every shard left its marker of success; a
value outside 1 to 8 fails the plan, naming the setting. The plan runs as
the `changes` job runs it, the marker step as written, and
scripts/e2e-run.sh aggregate on what that step writes."""
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from steps import run, step, workflow

ROOT = Path(__file__).resolve().parents[2]
SUITES = json.dumps([{"name": "single", "site": "single", "run": "npx playwright test"},
                     {"name": "network", "site": "network", "run": "npx playwright test -c playwright.network.config.ts", "results": "build/e2e-network-results", "timeout": 40}])


def plan(tmp_path, **env):
    """test-targets.py as the plan step runs it: (exit code, stdout, outputs)."""
    out = tmp_path / "output"
    out.write_text("")
    full = {k: v for k, v in os.environ.items() if not k.startswith("E2E")}
    full.update(env, GITHUB_OUTPUT=str(out))
    proc = subprocess.run(["python3", str(ROOT / "scripts/test-targets.py")], env=full, capture_output=True, text=True, timeout=60)
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return proc.returncode, proc.stdout, {k: json.loads(v) for k, v in outputs.items()}


def need_shards():
    """The change is there: at the base, an assertion that says so, never
    a KeyError."""
    wf = workflow("plugin-tests-wp.yml")
    assert "e2e-shards" in wf.get("on", wf.get(True))["workflow_call"]["inputs"], "no input e2e-shards"
    assert "e2e-result" in wf["jobs"], "no job e2e-result"


# Today's plan, entry for entry: what a ruleset requires and each job reads.
BEFORE_LEGACY = [{"check": "E2E (Playwright)", "name": "playwright", "site": "single", "run": "npx playwright test", "results": "build/e2e-results",
                  "artifact": "playwright-results", "timeout": 25, "enabled": True}]
BEFORE_SUITES = [{"check": "E2E (single)", "name": "single", "site": "single", "run": "npx playwright test", "results": "build/e2e-results",
                  "artifact": "playwright-results-single", "timeout": 25, "enabled": True},
                 {"check": "E2E (network)", "name": "network", "site": "network", "run": "npx playwright test -c playwright.network.config.ts",
                  "results": "build/e2e-network-results", "artifact": "playwright-results-network", "timeout": 40, "enabled": True}]


@pytest.mark.parametrize("shards", [None, "", "1"])
@pytest.mark.parametrize("suites,before", [(None, BEFORE_LEGACY), (SUITES, BEFORE_SUITES)])
def test_c4_unset_or_one_is_the_plan_of_before(tmp_path, shards, suites, before):
    need_shards()
    env = {k: v for k, v in (("E2E_SHARDS", shards), ("E2E_SUITES", suites)) if v is not None}
    code, _, out = plan(tmp_path, **env)
    assert code == 0
    assert out["e2e"] == before
    assert out["integration"] == [{"check": "Integration tests (wp-env)", "site": "network", "timeout": 40, "enabled": True}]
    assert out["e2e-shards"] == [] and out["sharded"] is False


def test_c4_the_jobs_keep_their_names_and_the_aggregator_is_skipped_unsharded():
    need_shards()
    jobs = workflow("plugin-tests-wp.yml")["jobs"]
    assert jobs["e2e"]["name"] == "${{ matrix.suite.check }}"
    assert "needs.changes.outputs.e2e ||" in jobs["e2e"]["strategy"]["matrix"]["suite"]
    agg = jobs["e2e-result"]
    assert agg["name"] == "${{ matrix.suite.check }}"
    assert agg["needs"] == ["changes", "e2e"]
    # Skipped at the job, before its matrix expands, unless the plan is sharded.
    assert agg["if"] == "${{ !cancelled() && needs.changes.outputs.sharded == 'true' }}"
    outputs = jobs["changes"]["outputs"]
    assert outputs["e2e-shards"] == "${{ steps.plan.outputs.e2e-shards }}" and outputs["sharded"] == "${{ steps.plan.outputs.sharded }}"
    assert step("plugin-tests-wp.yml", "plan", "changes")["env"]["E2E_SHARDS"] == "${{ inputs.e2e-shards }}"
    wf = workflow("plugin-tests-wp.yml")
    assert wf.get("on", wf.get(True))["workflow_call"]["inputs"]["e2e-shards"]["default"] == ""


def test_three_shards_plan_three_jobs_per_suite_and_one_aggregator(tmp_path):
    need_shards()
    code, _, out = plan(tmp_path, E2E_SHARDS="3", E2E_SUITES=SUITES)
    assert code == 0 and out["sharded"] is True
    assert [e["check"] for e in out["e2e"]] == [f"E2E ({n}) shard {i}/3" for n in ("single", "network") for i in (1, 2, 3)]
    assert {e["marker"] for e in out["e2e"]} == {f"e2e-shard-{n}-{i}" for n in ("single", "network") for i in (1, 2, 3)}
    assert out["e2e-shards"] == [{"check": "E2E (single)", "name": "single", "shards": 3}, {"check": "E2E (network)", "name": "network", "shards": 3}]


@pytest.mark.parametrize("value", ["0", "9", "-1", "3.5", "two"])
def test_c6_a_value_outside_one_to_eight_fails_the_plan_naming_it(tmp_path, value):
    need_shards()
    code, stdout, out = plan(tmp_path, E2E_SHARDS=value)
    assert code != 0 and not out
    assert "e2e-shards" in stdout and "1 to 8" in stdout


def marker(tmp_path, entry, status="success"):
    """The e2e job's marker step, run as written for ENTRY, its job ending
    in STATUS: the folder it writes."""
    s = step("plugin-tests-wp.yml", "The shard's result", "e2e")
    ran = run(s, tmp_path, exprs={"matrix.suite.marker": entry["marker"], "matrix.suite.name": entry["name"], "matrix.suite.shard": entry["shard"],
                                  "job.status": status})
    assert ran.code == 0, ran.stderr
    return ran.temp / "dx-shard"


def aggregate(folder, name="single", shards=3):
    env = dict(os.environ, NAME=name, SHARDS=str(shards), DIR=str(folder))
    return subprocess.run(["bash", str(ROOT / "scripts/e2e-run.sh"), "aggregate"], env=env, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("left_out", [None, 1, 2, 3])
def test_c5_the_aggregator_passes_only_with_every_shard(tmp_path, left_out):
    need_shards()
    _, _, out = plan(tmp_path, E2E_SHARDS="3", E2E_SUITES=SUITES)
    folder = tmp_path / "markers"
    folder.mkdir()
    for entry in out["e2e"]:
        if entry["name"] != "single" or entry["shard"] == f"{left_out}/3":
            continue
        # A shard that never ran leaves no marker.
        written = marker(tmp_path / entry["marker"], entry)
        for f in written.iterdir():
            (folder / f.name).write_text(f.read_text())
    done = aggregate(folder)
    if left_out is None:
        assert done.returncode == 0, done.stdout
    else:
        assert done.returncode == 1 and f"shard {left_out}/3" in done.stdout
        assert all(f"shard {i}/3" not in done.stdout for i in (1, 2, 3) if i != left_out)


@pytest.mark.parametrize("status", ["failure", "cancelled"])
def test_c5_a_shard_that_failed_or_was_cancelled_fails_the_check_even_after_an_older_success(tmp_path, status):
    need_shards()
    _, _, out = plan(tmp_path, E2E_SHARDS="3")
    folder = tmp_path / "markers"
    folder.mkdir()
    for entry in out["e2e"]:
        # Attempt 1: all passed; attempt 2 of shard 2 ends in STATUS and
        # replaces its marker.
        for f in marker(tmp_path / f"{entry['marker']}-1", entry).iterdir():
            (folder / f.name).write_text(f.read_text())
        if entry["shard"] == "2/3":
            for f in marker(tmp_path / f"{entry['marker']}-2", entry, status).iterdir():
                (folder / f.name).write_text(f.read_text())
    done = aggregate(folder, name="playwright")
    assert done.returncode == 1 and "shard 2/3" in done.stdout and "shard 1/3" not in done.stdout


def test_c5_every_shard_writes_its_result_on_every_attempt_and_its_suite_finds_it():
    need_shards()
    jobs = workflow("plugin-tests-wp.yml")["jobs"]
    steps = jobs["e2e"]["steps"]
    upload = steps[-1]
    assert steps[-2]["name"] == "The shard's result"
    assert steps[-2]["env"]["STATUS"] == "${{ job.status }}"
    assert steps[-2]["if"] == upload["if"] == "always() && matrix.suite.shard"
    assert upload["uses"].startswith("actions/upload-artifact@") and upload["with"]["name"] == "${{ matrix.suite.marker }}" and upload["with"]["overwrite"] is True
    down = next(s for s in jobs["e2e-result"]["steps"] if str(s.get("uses", "")).startswith("actions/download-artifact@"))
    assert down["with"]["pattern"] == "e2e-shard-${{ matrix.suite.name }}-*" and down["with"]["merge-multiple"] is True
    last = jobs["e2e-result"]["steps"][-1]
    assert last["run"] == "bash .dx-central/scripts/e2e-run.sh aggregate"
    assert last["env"] == {"NAME": "${{ matrix.suite.name }}", "SHARDS": "${{ matrix.suite.shards }}", "DIR": "${{ runner.temp }}/dx-shards"}
    # Pinned to a full commit SHA, and no permission added.
    assert all(re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", s["uses"]) for s in jobs["e2e-result"]["steps"] if "uses" in s)
    assert "permissions" not in jobs["e2e-result"]


def test_the_suite_gets_its_shard():
    need_shards()
    s = step("plugin-tests-wp.yml", "Run the suite", "e2e")
    assert s["env"]["SHARD"] == "${{ matrix.suite.shard }}"


def test_own_checks_never_require_a_shard():
    spec = importlib.util.spec_from_file_location("sync_repos_1179", ROOT / "scripts/sync-repos.py")
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    names = ["tests / E2E (single) shard 1/3", "tests / E2E (single) shard 2/3", "tests / E2E (single)", "tests / Integration (network)"]
    assert sync.own_contexts(names, {"jobs": ["tests"]}) == ["tests / E2E (single)", "tests / Integration (network)"]
