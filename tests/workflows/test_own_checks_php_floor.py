"""#1108 raised the pack's PHP floor to 8.3: the plugins' matrix no longer
runs "checks / PHP 7.4 syntax" .. "8.2 unit tests", but their "own checks"
ruleset, written once by sync-repos.py, still required them, so every pull
request stayed BLOCKED waiting for checks that never come
(DiluxOne/diluxone-slider-wordpress#65). The sync drops from an existing
"own checks" the matrix's checks below the floor, keeping the rest of the
ruleset as it was."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    spec = importlib.util.spec_from_file_location("sync_repos", ROOT / "scripts/sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


REQUIRED = ["checks / PHP 7.4 syntax", "checks / PHP 8.2 unit tests", "checks / PHP 8.3 syntax",
            "checks / PHP 8.5 unit tests", "checks / PHPStan", "tests / E2E (Playwright)"]
OWN = {"id": 7, "name": "own checks", "target": "branch", "enforcement": "active", "bypass_actors": [],
       "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
       "rules": [{"type": "required_status_checks", "parameters": {
           "strict_required_status_checks_policy": True, "do_not_enforce_on_create": False,
           "required_status_checks": [{"context": c} for c in REQUIRED]}}]}


def test_the_sync_drops_the_checks_below_the_php_floor(monkeypatch):
    sr = load()
    puts = []

    def gh(*args, input_text=None):
        if "PUT" in args:
            puts.append((args, json.loads(input_text)))
        return type("R", (), {"stdout": "[]", "returncode": 0})()

    monkeypatch.setattr(sr, "gh", gh)
    monkeypatch.setattr(sr, "required_checks_of", lambda name: None)
    monkeypatch.setattr(sr, "own_checks_spec", lambda *a: {"jobs": ["checks", "tests"]})
    monkeypatch.setattr(sr, "workflow_texts", lambda full: [])
    monkeypatch.setattr(sr, "rulesets", lambda full: [OWN])
    monkeypatch.setattr(sr, "pipeline_jobs", lambda: set())
    monkeypatch.setattr(sr, "repo_kind", lambda full, default: "wordpress-plugin")
    monkeypatch.setattr(sr, "superseded", lambda *a: [])
    monkeypatch.setattr(sr, "org_rulesets", lambda: [])
    sr.sync_own_checks({"name": "diluxone-slider-wordpress", "defaultBranchRef": {"name": "main"}}, False)
    assert len(puts) == 1, puts
    args, body = puts[0]
    assert "repos/DiluxOne/diluxone-slider-wordpress/rulesets/7" in args
    rule = [r for r in body["rules"] if r["type"] == "required_status_checks"][0]["parameters"]
    assert [c["context"] for c in rule["required_status_checks"]] == [
        "checks / PHP 8.3 syntax", "checks / PHP 8.5 unit tests", "checks / PHPStan", "tests / E2E (Playwright)"]
    assert rule["strict_required_status_checks_policy"] is True
    assert body["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]


def test_nothing_is_written_when_no_check_is_below_the_floor(monkeypatch):
    sr = load()
    puts = []
    monkeypatch.setattr(sr, "gh", lambda *a, input_text=None: puts.append(a) if "PUT" in a else type("R", (), {"stdout": "[]"})())
    monkeypatch.setattr(sr, "required_checks_of", lambda name: None)
    monkeypatch.setattr(sr, "own_checks_spec", lambda *a: {"jobs": ["checks"]})
    monkeypatch.setattr(sr, "workflow_texts", lambda full: [])
    current = json.loads(json.dumps(OWN))
    current["rules"][0]["parameters"]["required_status_checks"] = [{"context": "checks / PHP 8.3 syntax"}]
    monkeypatch.setattr(sr, "rulesets", lambda full: [current])
    monkeypatch.setattr(sr, "pipeline_jobs", lambda: set())
    monkeypatch.setattr(sr, "repo_kind", lambda full, default: "wordpress-plugin")
    monkeypatch.setattr(sr, "superseded", lambda *a: [])
    monkeypatch.setattr(sr, "org_rulesets", lambda: [])
    sr.sync_own_checks({"name": "x", "defaultBranchRef": {"name": "main"}}, False)
    assert puts == []


def test_a_new_own_checks_requires_nothing_below_the_floor(monkeypatch):
    sr = load()
    posts = []

    def gh(*args, input_text=None):
        if "POST" in args:
            posts.append(json.loads(input_text))
        return type("R", (), {"stdout": "[]", "returncode": 0})()

    monkeypatch.setattr(sr, "gh", gh)
    monkeypatch.setattr(sr, "required_checks_of", lambda name: None)
    monkeypatch.setattr(sr, "own_checks_spec", lambda *a: {"jobs": ["checks"]})
    monkeypatch.setattr(sr, "workflow_texts", lambda full: [])
    monkeypatch.setattr(sr, "rulesets", lambda full: [])
    monkeypatch.setattr(sr, "pipeline_jobs", lambda: set())
    monkeypatch.setattr(sr, "repo_kind", lambda full, default: "wordpress-plugin")
    monkeypatch.setattr(sr, "recent_check_names", lambda full: {"checks / PHP 8.2 syntax", "checks / PHP 8.3 syntax", "checks / PHPStan"})
    monkeypatch.setattr(sr, "superseded", lambda *a: [])
    monkeypatch.setattr(sr, "org_rulesets", lambda: [])
    sr.sync_own_checks({"name": "x", "defaultBranchRef": {"name": "main"}}, False)
    assert len(posts) == 1, posts
    got = [c["context"] for c in posts[0]["rules"][0]["parameters"]["required_status_checks"]]
    assert got == ["checks / PHP 8.3 syntax", "checks / PHPStan"], got


def test_another_jobs_php_check_stays(monkeypatch):
    sr = load()
    assert hasattr(sr, "below_php_floor"), "no below_php_floor"
    assert len(__import__("inspect").signature(sr.below_php_floor).parameters) == 3, "below_php_floor takes no jobs"
    assert sr.below_php_floor(["checks / PHP 7.4 syntax", "legacy / PHP 7.4 unit tests"], "8.3", {"checks"}) == ["checks / PHP 7.4 syntax"]


def test_an_old_ruleset_of_only_below_floor_checks_is_superseded():
    sr = load()
    old = {"id": 3, "name": "main", "target": "branch", "enforcement": "active", "bypass_actors": [],
           "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"]}},
           "rules": [{"type": "required_status_checks", "parameters": {"required_status_checks": [
               {"context": "checks / PHP 7.4 syntax"}, {"context": "checks / PHPStan"}]}}]}
    own = {"id": 4, "name": "own checks", "target": "branch", "enforcement": "active",
           "rules": [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "checks / PHPStan"}]}}]}
    org = [{"target": "branch", "enforcement": "active", "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"]},
            "repository_name": {"include": ["~ALL"]}}, "rules": [], "bypass_actors": []}]
    assert "gone" in __import__("inspect").signature(sr.superseded).parameters, "superseded takes no gone"
    assert sr.superseded("r", [old, own], org, set(), {"checks / PHP 7.4 syntax"}) == [(3, "main")]
    assert sr.superseded("r", [old, own], org, set()) == []


def test_1130_a_plugin_that_declares_less_keeps_its_php_checks(monkeypatch):
    """A plugin is checked on the PHP it declares (#1130): Offload 2.x,
    declaring 7.4 in its readme.txt, keeps its 7.4 to 8.2 checks."""
    sr = load()
    assert hasattr(sr, "php_floor_of"), "the sync reads no declared PHP"
    puts, bodies = [], []

    def gh(*args, input_text=None):
        if "PUT" in args:
            puts.append(args)
            bodies.append(json.loads(input_text))
        out = "=== P ===\nRequires PHP: 7.4\n" if any("readme.txt" in a for a in args) else "[]"
        return type("R", (), {"stdout": out, "returncode": 0})()

    monkeypatch.setattr(sr, "gh", gh)
    monkeypatch.setattr(sr, "required_checks_of", lambda name: None)
    monkeypatch.setattr(sr, "own_checks_spec", lambda *a: {"jobs": ["checks", "tests"]})
    monkeypatch.setattr(sr, "workflow_texts", lambda full: [])
    monkeypatch.setattr(sr, "rulesets", lambda full: [OWN])
    monkeypatch.setattr(sr, "pipeline_jobs", lambda: set())
    monkeypatch.setattr(sr, "repo_kind", lambda full, default: "wordpress-plugin")
    monkeypatch.setattr(sr, "superseded", lambda *a: [])
    monkeypatch.setattr(sr, "org_rulesets", lambda: [])
    sr.sync_own_checks({"name": "diluxone-offload-wordpress", "defaultBranchRef": {"name": "main"}}, False)
    # One PUT at most, and it keeps the 7.4 check and brings back 8.0 to 8.2.
    assert len(puts) <= 1, puts
    for call, body in zip(puts, bodies):
        got = {c["context"] for r in body["rules"] if r["type"] == "required_status_checks" for c in r["parameters"]["required_status_checks"]}
        assert "checks / PHP 7.4 syntax" in got and "checks / PHP 8.0 syntax" in got, got


def test_1130_dropped_checks_of_the_declared_php_come_back():
    """Offload declares 7.4: the 7.4 to 8.2 checks the floor dropped are
    required again, next to the 8.3 ones."""
    sr = load()
    assert hasattr(sr, "below_floor_restored"), "nothing restores the declared PHP's checks"
    got = sr.below_floor_restored(["checks / PHP 8.3 syntax", "checks / PHP 8.3 unit tests", "checks / PHP 8.4 syntax", "other / PHP 8.3 syntax"],
                                  "7.4", "8.3", {"checks"})
    assert got == sorted(f"checks / PHP {v} {k}" for v in ("7.4", "8.0", "8.1", "8.2") for k in ("syntax", "unit tests")), got
    assert sr.below_floor_restored(["checks / PHP 8.3 syntax"], "8.3", "8.3") == []
