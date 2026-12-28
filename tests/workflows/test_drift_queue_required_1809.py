"""#1809: the daily check of repositories out of step (`sync-repos.py
check`, its `drift()`) reads the rules that apply to a repository's default
branch (`repos/{full}/rules/branches/{branch}`, the organisation's rulesets
included, with read access alone) and says:

C1: a public repository listed in repos.yml with no exception and no merge
queue on its default branch has none, with the command that turns it on.
C2: each check its repos.yml entry's `required-checks` names that the
branch does not require, by name; nothing for an entry with none.
C3: with the token it has today, which gets HTTP 403 on the organisation's
rulesets, it still tells whether each one is there: it never reads them."""
import importlib.util
import inspect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("sync_repos_1809", ROOT / "scripts" / "sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, name):
    """MOD's NAME, asserted there: a function this change adds fails the
    test on an assertion where it is missing, not on an AttributeError."""
    assert hasattr(mod, name), f"{mod.__name__} has no `{name}`"
    return getattr(mod, name)


class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


QUEUE_RULE = {"type": "merge_queue", "ruleset_source_type": "Repository", "ruleset_source": "o/r", "ruleset_id": 1, "parameters": {}}


def checks_rule(*contexts, source="Organization"):
    return {"type": "required_status_checks", "ruleset_source_type": source, "ruleset_source": "o", "ruleset_id": 2,
            "parameters": {"required_status_checks": [{"context": c} for c in contexts], "strict_required_status_checks_policy": False}}


def fake_gh(rules, calls, rules_fail=False):
    """GitHub as the drift token sees it: the branch's rules readable, the
    organisation's rulesets HTTP 403."""
    def gh(*args, check=True, input_text=None):
        joined = " ".join(args)
        calls.append(joined)
        if "orgs/o/rulesets" in joined:
            out = Out("", 1, "HTTP 403: Resource not accessible by integration")
        elif "rules/branches/" in joined:
            out = Out("", 1, "HTTP 502: Bad Gateway") if rules_fail else Out(json.dumps([rules]))
        elif joined.startswith("api orgs/o"):
            out = Out("", 1, "HTTP 403")
        else:
            out = Out("", 1, "HTTP 404")
        if check and out.returncode:
            raise RuntimeError(f"gh {joined}: {out.stderr}")
        return out
    return gh


def run(monkeypatch, rules, conf, visibility="PUBLIC", rules_fail=False, listed=True):
    sync = load()
    calls = []
    monkeypatch.setattr(sync, "ORG", "o")
    monkeypatch.setattr(sync, "gh", fake_gh(rules, calls, rules_fail))
    monkeypatch.setattr(sync, "listed", lambda name: (conf.get("repos") or {}).get(name, {}) if listed else None)
    repo = {"name": "r", "visibility": visibility, "defaultBranchRef": {"name": "main"}}
    return sync, need(sync, "branch_drift")(repo, conf, "main"), calls


def test_c1_a_public_listed_repository_with_no_queue_is_reported_with_the_command(monkeypatch):
    sync, found, calls = run(monkeypatch, [checks_rule("a")], {"repos": {"r": {}}})
    queue = [l for l in found if "merge queue" in l]
    assert len(queue) == 1, found
    assert "has no merge queue" in queue[0]
    assert "python3 scripts/sync-repos.py merge-queue --repo r" in queue[0]
    # Read from the rules that apply to the default branch.
    assert any("repos/o/r/rules/branches/main" in c for c in calls), calls


def test_c1_a_repository_with_its_queue_is_not_reported(monkeypatch):
    _, found, _ = run(monkeypatch, [QUEUE_RULE, checks_rule("a")], {"repos": {"r": {}}})
    assert not any("merge queue" in l for l in found), found


def test_c1_an_exception_off_or_an_unlisted_repository_is_not_reported(monkeypatch):
    _, found, _ = run(monkeypatch, [], {"repos": {"r": {"merge-queue": "off"}}})
    assert not any("merge queue" in l for l in found), found
    _, found, _ = run(monkeypatch, [], {"repos": {}}, listed=False)
    assert found == []


def test_c1_the_pure_reader_finds_the_queue_rule():
    sync = load()
    has_queue = need(sync, "has_queue")
    assert has_queue([QUEUE_RULE]) is True
    assert has_queue([checks_rule("a")]) is False
    assert has_queue([]) is False


def test_c1_drift_calls_it():
    sync = load()
    assert "branch_drift(" in inspect.getsource(sync.drift)


def test_c2_a_check_its_entry_names_that_the_branch_does_not_require_is_reported_by_name(monkeypatch):
    conf = {"repos": {"r": {"required-checks": ["suite (a)", "checks / b", "checks / c"]}}}
    _, found, _ = run(monkeypatch, [QUEUE_RULE, checks_rule("suite (a)"), checks_rule("checks / c", source="Repository")], conf)
    assert len(found) == 1, found
    assert "`checks / b`" in found[0] and "does not require" in found[0]
    assert "suite (a)" not in found[0] and "checks / c" not in found[0]


def test_c2_every_check_required_is_in_step(monkeypatch):
    conf = {"repos": {"r": {"required-checks": ["a", "b"]}}}
    _, found, _ = run(monkeypatch, [QUEUE_RULE, checks_rule("a", "b", "other")], conf)
    assert found == []


def test_c2_an_entry_with_no_required_checks_is_not_checked_for_them(monkeypatch):
    _, found, _ = run(monkeypatch, [QUEUE_RULE], {"repos": {"r": {}}})
    assert found == []


def test_c2_a_private_repository_with_no_queue_wanted_is_still_checked_for_its_checks(monkeypatch):
    conf = {"repos": {"r": {"merge-queue": "off", "required-checks": ["a"]}}}
    _, found, _ = run(monkeypatch, [], conf, visibility="PRIVATE")
    assert len(found) == 1 and "`a`" in found[0], found


def test_c2_the_pure_reader_gathers_every_required_context():
    sync = load()
    required_from_rules = need(sync, "required_from_rules")
    assert required_from_rules([checks_rule("a", "b"), QUEUE_RULE, checks_rule("c")]) == {"a", "b", "c"}
    assert required_from_rules([]) == set()


def whole_drift(monkeypatch, rules, conf, rules_fail=False):
    """drift() of a public repository repos.yml lists, as the daily check
    runs it, with its own rulesets readable and the organisation's HTTP
    403 (the token it has today)."""
    sync = load()
    calls = []
    base = fake_gh(rules, calls, rules_fail)

    def gh(*args, check=True, input_text=None):
        joined = " ".join(args)
        if args[:2] == ("label", "list"):
            calls.append(joined)
            return Out("[]")
        if joined == "api repos/o/r":
            calls.append(joined)
            return Out("{}")
        if joined.startswith("api --paginate --slurp repos/o/r/rulesets"):
            calls.append(joined)
            return Out("[[]]")
        return base(*args, check=check, input_text=input_text)
    monkeypatch.setattr(sync, "ORG", "o")
    monkeypatch.setattr(sync, "ORG_RULESETS", None)
    monkeypatch.setattr(sync, "gh", gh)
    monkeypatch.setattr(sync, "listed", lambda name: conf["repos"].get(name))
    repo = {"name": "r", "visibility": "PUBLIC", "defaultBranchRef": {"name": "main"}}
    return sync.drift(repo, conf, [], "", current=7), calls


def test_c3_with_the_organisations_rulesets_403_it_still_tells_the_queue_and_the_checks(monkeypatch):
    conf = {"repos": {"r": {"pre-pr": False, "required-checks": ["a", "b"]}}}
    found, calls = whole_drift(monkeypatch, [checks_rule("a")], conf)
    # The organisation's rulesets were tried, and failed, as today.
    assert any("orgs/o/rulesets" in c for c in calls), calls
    assert any("its rulesets could not be checked" in l for l in found), found
    # Still: no queue, and `b` not required, `a` required.
    assert any("has no merge queue" in l and "merge-queue --repo r" in l for l in found), found
    lacking = [l for l in found if "does not require" in l and "required-checks" in l]
    assert len(lacking) == 1 and "`b`" in lacking[0] and "`a`" not in lacking[0], found


def test_c3_in_step_with_the_organisations_rulesets_403_says_nothing_missing(monkeypatch):
    conf = {"repos": {"r": {"pre-pr": False, "required-checks": ["a", "b"]}}}
    found, _ = whole_drift(monkeypatch, [QUEUE_RULE, checks_rule("a", "b")], conf)
    assert not any("has no merge queue" in l for l in found), found
    assert not any("required-checks" in l and "does not require" in l for l in found), found


def test_c3_the_branch_rules_read_never_touches_the_organisations_rulesets(monkeypatch):
    conf = {"repos": {"r": {"required-checks": ["a"]}}}
    _, found, calls = run(monkeypatch, [QUEUE_RULE, checks_rule("a")], conf)
    assert found == []
    assert not any("orgs/o/rulesets" in c for c in calls), calls


def test_c3_a_branch_whose_rules_cannot_be_read_is_said_never_taken_for_missing(monkeypatch):
    conf = {"repos": {"r": {"required-checks": ["a"]}}}
    _, found, _ = run(monkeypatch, [], conf, rules_fail=True)
    assert len(found) == 1, found
    assert "could not be read" in found[0]
    assert "merge queue" in found[0] and "required checks" in found[0]
    assert "has no merge queue" not in found[0] and "does not require" not in found[0]
