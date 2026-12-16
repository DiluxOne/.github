"""#1229: in DiluxOne/.github, a pull request of an issue a person accepted
(lanes human-issue and delegated) merges on its own in a protected path when
the review is green, the change widens nothing (scripts/no-widening.py) and
it touches no `person-only` path; a person merges the rest. auto-merge.yml
runs no-widening for those lanes and tells it the lane."""
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1229", "autonomy.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
CENTRAL = autonomy.CENTRAL
HERE = autonomy.merge(ORG, {}, CENTRAL)


def test_c1_engine_code_merges_when_green_and_widening_nothing():
    for lane in ("human-issue", "delegated"):
        may, caps = autonomy.constitution_merge(HERE, lane, ["scripts/waiting.py", "kinds/wordpress-plugin/pack.yml"], [])
        assert may, caps
        assert caps == {"max-risk": "high", "max-complexity": "high"}


def test_c2_person_only_path_is_a_persons():
    for path in ("policy/autonomy.yml", "rules/test-first.md", "review-profiles/general.md", ".github/workflows/claude-review.yml",
                 ".github/review-policy.yml", "kinds/wordpress-plugin/rules.yml", "scripts/no-widening.py", "AGENTS.md"):
        may, why = autonomy.constitution_merge(HERE, "human-issue", ["scripts/x.py", path], [])
        assert not may and path in why, (path, why)


def test_c3_widening_or_not_knowing_is_a_persons():
    assert not autonomy.constitution_merge(HERE, "human-issue", ["scripts/x.py"], ["w.yml: job j gets contents it did not have"])[0]
    assert not autonomy.constitution_merge(HERE, "human-issue", ["scripts/x.py"], ["unknown"])[0]


def test_c4_critical_or_security_is_a_persons():
    # G7 refuses both before the golden rule (autopilot.py decide); the
    # policy keeps `security` among the labels a person always merges.
    assert "security" in HERE["person-merges"]
    import subprocess
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "--test"], capture_output=True, text=True).stdout
    c4 = [l for l in out.splitlines() if "#1229 C4" in l]
    assert c4 and all(l.startswith("ok") for l in c4), c4


# The scripts that enforce a control a workflow applies: a loosening of one
# widens nothing no-widening.py can see, so each is a person's to merge.
CONTROL_SCRIPTS = ["autonomy.py", "no-widening.py", "policy.py", "test-first.py", "release-gate.py", "security-gate.py",
                   "issue-gate.sh", "issue-schema.py", "conventions.sh", "deciders.py", "accept-guard.sh", "steer-guard.sh",
                   "receipts.py", "engine-post.py", "api-commit.py", "impact.py", "repro-run.sh", "repro-sandbox.sh",
                   "repro-trigger.sh", "security-patch.py", "agent-keys.py", "agent-manifests.py",
                   "autopilot.py", "revert.py", "release-issue.py", "release-lane.py", "release-scenarios.py",
                   "policy-receipts.py", "carry-lock.py", "app-token.sh", "fork-pr.py", "claim.py", "credits.py"]


def test_the_scripts_that_enforce_a_control_are_person_only():
    import fnmatch
    missing = [f for f in CONTROL_SCRIPTS
               if (ROOT / "scripts" / f).exists() and not any(fnmatch.fnmatch(f"scripts/{f}", p) for p in HERE["person-only"])]
    assert missing == []


def test_c5_schema_and_repository_limits():
    assert autonomy.problems(ORG) == []
    for path in ("policy/**", "rules/**", "review-profiles/**"):
        assert path in ORG["person-only"]
    broken = {**ORG, "person-only": ["scripts/x.py"]}
    assert "person-only: policy/** is always there" in autonomy.problems(broken)
    other = {**ORG, "lanes": {**ORG["lanes"], "platform": {**ORG["lanes"]["platform"], "constitution-merge": {"max-risk": "low", "max-complexity": "low"}}}}
    assert any(p.startswith("lanes.platform.constitution-merge") for p in autonomy.problems(other))
    assert autonomy.merge(ORG, {"person-only": []}, CENTRAL)["person-only"] == ORG["person-only"]


def test_nothing_changes_in_any_other_repository():
    there = autonomy.merge(ORG, {}, "DiluxOne/some-plugin")
    assert not autonomy.constitution_merge(there, "human-issue", [".github/autonomy.yml"], [])[0]
    assert not autonomy.constitution_merge(autonomy.merge(ORG, {}), "human-issue", ["scripts/x.py"], [])[0]


def test_auto_merge_runs_no_widening_for_a_persons_lane():
    jobs = yaml.safe_load((ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8"))["jobs"]
    runs = "\n".join(s.get("run", "") for job in jobs.values() for s in job.get("steps", []))
    assert '[ "$LANE" = human-issue ] || [ "$LANE" = delegated ]' in runs
    assert 'no-widening.py" check "$BASE" "$HEAD" "$LANE"' in runs
