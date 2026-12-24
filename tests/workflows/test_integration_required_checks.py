"""#1517 C3: a wordpress-plugin repository that runs the integration jobs
gets them as required checks of main. scripts/sync-repos.py own-checks reads
the repository's caller of plugin-tests-wp.yml (its job id and its `with:`),
names its integration checks with the plan CI reads
(scripts/pre-pr.py integration_checks, through scripts/test-targets.py),
and adds those "own checks" lacks: in the ruleset it creates, and in the
one that exists, in a single PUT that only adds. A repository whose
repos.yml `required-checks` says exactly what it requires is left as it is,
and each integration check that list leaves out is printed."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SINGLE = "tests / Integration (single site)"
NETWORK = "tests / Integration (network)"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def caller(with_lines, job="tests"):
    return ("name: Tests\non: [pull_request, merge_group]\njobs:\n"
            f"  {job}:\n    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7\n"
            + (f"    with:\n{with_lines}" if with_lines else "")
            + "    secrets: inherit\n")


CHECKS = ("name: Checks\non: [pull_request]\njobs:\n  checks:\n"
          "    uses: DiluxOne/.github/.github/workflows/plugin-checks-wp.yml@v7\n")
BOTH = caller("      integration-targets: '[\"single\",\"network\"]'\n")


def test_the_check_names_follow_the_callers_plan():
    pre_pr = load("pre_pr_1517", "pre-pr.py")
    assert hasattr(pre_pr, "integration_checks"), "scripts/pre-pr.py names no integration checks"
    assert pre_pr.integration_checks({"integration-targets": '["single","network"]'}, "tests") == [SINGLE, NETWORK]
    assert pre_pr.integration_checks({"integration-targets": ["single"]}, "tests") == [SINGLE]
    assert pre_pr.integration_checks({"integration-targets": [{"name": "network", "timeout": 60}]}, "suites") == [
        "suites / Integration (network)"]
    # Left out: the one legacy job, on the network or a single site.
    assert pre_pr.integration_checks({}, "tests") == ["tests / Integration tests (wp-env)"]
    assert pre_pr.integration_checks({"multisite": False}, "tests") == ["tests / Integration tests (wp-env)"]
    # Off: no integration job runs a test, none is required.
    assert pre_pr.integration_checks({"integration": False, "integration-targets": '["single"]'}, "tests") == []


def test_the_caller_is_found_in_the_workflow_texts():
    sync = load("sync_repos_1517_caller", "sync-repos.py")
    assert hasattr(sync, "caller_of") and hasattr(sync, "integration_checks_of"), "sync-repos.py reads no caller"
    assert sync.caller_of([CHECKS, BOTH], "plugin-tests-wp.yml") == ("tests", {"integration-targets": '["single","network"]'})
    assert sync.caller_of([CHECKS], "plugin-tests-wp.yml") is None
    assert sync.caller_of([caller("", job="suite")], "plugin-tests-wp.yml") == ("suite", {})
    assert sync.integration_checks_of([CHECKS, BOTH]) == [SINGLE, NETWORK]
    assert sync.integration_checks_of([CHECKS, caller("      integration-targets: '[\"single\"]'\n")]) == [SINGLE]
    assert sync.integration_checks_of([CHECKS]) == []
    assert sync.integration_checks_of(["not: [yaml"]) == []


OWN = {"id": 7, "name": "own checks", "target": "branch", "enforcement": "active", "bypass_actors": [],
       "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
       "rules": [{"type": "required_status_checks", "parameters": {
           "strict_required_status_checks_policy": True, "do_not_enforce_on_create": False,
           "required_status_checks": [{"context": c} for c in ["checks / PHPStan", "tests / E2E (Playwright)"]]}}]}
REPO = {"name": "diluxone-users-wordpress", "defaultBranchRef": {"name": "main"}}


def stubbed(monkeypatch, texts, mine, required=None, recent=()):
    sync = load("sync_repos_1517", "sync-repos.py")
    writes = []

    def gh(*args, input_text=None):
        if "PUT" in args or "POST" in args:
            writes.append((args, json.loads(input_text)))
        return type("R", (), {"stdout": "[]", "returncode": 0, "stderr": ""})()

    monkeypatch.setattr(sync, "gh", gh)
    monkeypatch.setattr(sync, "required_checks_of", lambda name: required)
    monkeypatch.setattr(sync, "required_verdict", lambda name: None)
    monkeypatch.setattr(sync, "own_checks_spec", lambda *a: {"callers-of": ["plugin-checks-wp.yml", "plugin-tests-wp.yml"],
                                                             "jobs": ["checks", "tests"], "skip": ["What changed"]})
    monkeypatch.setattr(sync, "workflow_texts", lambda full: texts)
    monkeypatch.setattr(sync, "rulesets", lambda full: [json.loads(json.dumps(r)) for r in mine])
    monkeypatch.setattr(sync, "pipeline_jobs", lambda: set())
    monkeypatch.setattr(sync, "repo_kind", lambda full, default: "wordpress-plugin")
    monkeypatch.setattr(sync, "php_floor_of", lambda full, default: None)
    monkeypatch.setattr(sync, "pack_php_minimum", lambda full, default: None)
    monkeypatch.setattr(sync, "recent_check_names", lambda full: set(recent))
    monkeypatch.setattr(sync, "report_pack_checks", lambda *a: None)
    monkeypatch.setattr(sync, "superseded", lambda *a: [])
    monkeypatch.setattr(sync, "org_rulesets", lambda: [])
    return sync, writes


def contexts(body):
    rule = [r for r in body["rules"] if r["type"] == "required_status_checks"][0]["parameters"]
    return [c["context"] for c in rule["required_status_checks"]]


def test_an_existing_own_checks_gains_the_integration_checks_in_one_put(monkeypatch, capsys):
    sync, writes = stubbed(monkeypatch, [CHECKS, BOTH], [OWN])
    sync.sync_own_checks(REPO, False)
    assert len(writes) == 1, writes
    args, body = writes[0]
    assert "PUT" in args and "repos/DiluxOne/diluxone-users-wordpress/rulesets/7" in args
    assert contexts(body) == ["checks / PHPStan", "tests / E2E (Playwright)", SINGLE, NETWORK]
    rule = [r for r in body["rules"] if r["type"] == "required_status_checks"][0]["parameters"]
    assert rule["strict_required_status_checks_policy"] is True
    assert body["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    out = capsys.readouterr().out
    assert SINGLE in out and NETWORK in out, out


def test_one_already_required_is_not_written_again(monkeypatch):
    have = json.loads(json.dumps(OWN))
    have["rules"][0]["parameters"]["required_status_checks"] += [{"context": SINGLE}, {"context": NETWORK}]
    sync, writes = stubbed(monkeypatch, [CHECKS, BOTH], [have])
    sync.sync_own_checks(REPO, False)
    assert writes == []
    sync, writes = stubbed(monkeypatch, [CHECKS, caller("      integration-targets: '[\"single\"]'\n")], [OWN])
    sync.sync_own_checks(REPO, False)
    assert len(writes) == 1 and contexts(writes[0][1])[-1:] == [SINGLE], writes


def test_a_dry_run_says_what_it_would_add_and_writes_nothing(monkeypatch, capsys):
    sync, writes = stubbed(monkeypatch, [CHECKS, BOTH], [OWN])
    sync.sync_own_checks(REPO, True)
    assert writes == []
    out = capsys.readouterr().out
    assert "would" in out and SINGLE in out and NETWORK in out, out


def test_a_new_own_checks_requires_them(monkeypatch):
    sync, writes = stubbed(monkeypatch, [CHECKS, BOTH], [], recent={"checks / PHPStan", "tests / What changed"})
    sync.sync_own_checks(REPO, False)
    assert len(writes) == 1 and "POST" in writes[0][0], writes
    assert sorted(contexts(writes[0][1])) == sorted(["checks / PHPStan", SINGLE, NETWORK])


def test_a_repos_yml_list_is_left_as_it_is_and_what_it_leaves_out_is_said(monkeypatch, capsys):
    sync, writes = stubbed(monkeypatch, [CHECKS, BOTH], [OWN], required=["checks / PHPStan", SINGLE])
    called = []
    monkeypatch.setattr(sync, "sync_required_checks", lambda full, ctx, mine, dry, verdict=None: called.append(list(ctx)))
    sync.sync_own_checks(REPO, False)
    assert called == [["checks / PHPStan", SINGLE]] and writes == []
    out = capsys.readouterr().out
    assert f"\"{NETWORK}\"" in out and f"\"{SINGLE}\"" not in out, out


def test_a_repository_whose_integration_is_off_gains_nothing(monkeypatch):
    sync, writes = stubbed(monkeypatch, [CHECKS, caller("      integration: false\n")], [OWN])
    sync.sync_own_checks(REPO, False)
    assert writes == []


def test_the_drift_names_a_missing_integration_check():
    sync = load("sync_repos_1517_drift", "sync-repos.py")
    assert hasattr(sync, "integration_checks_missing"), "sync-repos.py's drift names no integration check"
    assert sync.integration_checks_missing([OWN], [CHECKS, BOTH]) == [SINGLE, NETWORK]
    have = json.loads(json.dumps(OWN))
    have["rules"][0]["parameters"]["required_status_checks"] += [{"context": SINGLE}]
    assert sync.integration_checks_missing([have], [CHECKS, BOTH]) == [NETWORK]
    assert sync.integration_checks_missing([], [CHECKS, BOTH]) == []


def test_a_repos_yml_list_is_written_when_the_workflows_cannot_be_read(monkeypatch, capsys):
    sync, writes = stubbed(monkeypatch, [], [OWN], required=["checks / PHPStan"])

    def unreadable(full):
        raise RuntimeError("could not list its workflows: 502")
    monkeypatch.setattr(sync, "workflow_texts", unreadable)
    called = []
    monkeypatch.setattr(sync, "sync_required_checks", lambda full, ctx, mine, dry, verdict=None: called.append(list(ctx)))
    sync.sync_own_checks(REPO, False)
    assert called == [["checks / PHPStan"]]
    assert "could not be read" in capsys.readouterr().out
