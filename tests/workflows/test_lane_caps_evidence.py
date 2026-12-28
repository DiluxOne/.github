"""#1496: in a product, a lane's `merge` caps that are not met hand the
decision to the evidence path of #1397 (a second review by another model at
the head, not blocking, and the tests green) instead of a person's merge.
DiluxOne/.github keeps its refusal."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1496", "autonomy.py")
ap = load("autopilot_1496", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-users-wordpress"
THERE = autonomy.merge(ORG, {}, PRODUCT)
LANE = "dependabot-red"
HEAD = "b" * 40

SPEC = """### Problem

The update of left-pad to 2.0.0 leaves the unit tests red.

### Scope

- The call to left-pad.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a padded name, when it is shown, then it is padded as before.

### Criticality

Normal

### Spec: approach

Call left-pad's new signature.

### Spec: files

- src/name.js

### Spec: tests

- C1 → tests/unit/name.test.js
"""
CRIT = "tests/unit/name.test.js"
CHECK = "Unit tests"
DECL = {"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}
SECOND = {"sha": HEAD, "blocking": False, "proves": {}}


def decide(risk="high", complexity="medium", second=SECOND, policy=THERE, checks=None, lane=LANE):
    files = sorted(["src/name.js", "package.json", CRIT])
    return ap.decide(policy, SPEC, risk, complexity, "false", "true", files, files, "", ap.BOT, lane,
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                     head_checks={CHECK: "success"} if checks is None else checks,
                     required_checks=[CHECK], decl=DECL, pr_type="build", head_sha=HEAD,
                     review_reasons=False, second_review=second)


def test_c1_the_lane_caps_are_below_high():
    assert THERE["lanes"][LANE]["merge"]["max-risk"] == "medium"
    assert autonomy.is_product(THERE)


def test_c1_risk_above_the_cap_merges_on_its_evidence():
    ok, why = decide()
    assert ok, why
    assert "a person" not in why and "above the lane" not in why, why
    assert "evidence for Risk" in why and "second review" in why, why


def test_c1_complexity_above_the_cap_merges_on_its_evidence():
    ok, why = decide(risk="medium", complexity="high")
    assert ok, why
    assert "evidence for Complexity" in why, why


def test_c1_the_engine_keeps_its_refusal():
    engine = autonomy.merge(ORG, {}, "DiluxOne/.github")
    assert not autonomy.is_product(engine)
    ok, why = decide(policy=engine)
    assert not ok and why == "risk high is above the lane's medium", why


def test_c1_the_second_review_is_paid_for_above_the_lane_caps():
    files = ["src/name.js", "package.json", CRIT]
    no = {"answer": "no", "file": "", "line": 0, "why": ""}
    reasons = {k: dict(no) for k in ("security", "access", "rules", "no-way-back")}
    high = {"sha": HEAD, "risk": "high", "complexity": "medium", "reasons": reasons}
    assert ap.second_review_asked(THERE, files, [f"lane:{LANE}"], [], high, SPEC)
    assert not ap.second_review_asked(THERE, files, [f"lane:{LANE}"], [], dict(high, risk="medium"), SPEC)
    # The default lane (human-issue) allows high: nothing to pay for.
    assert not ap.second_review_asked(THERE, files, [], [], high, SPEC)
    # A record with no rating: nothing is asked of the caps.
    assert not ap.second_review_asked(THERE, files, [f"lane:{LANE}"], [], {"sha": HEAD, "reasons": reasons}, SPEC)


def test_c1_a_cap_of_none_keeps_its_refusal():
    # A lane closed to merging (`max-risk: none`, as `release`) is not a cap
    # that evidence meets: it is refused as before, in a product too.
    import copy
    closed = copy.deepcopy(THERE)
    closed["lanes"][LANE]["merge"]["max-risk"] = "none"
    ok, why = decide(risk="low", complexity="low", policy=closed)
    assert not ok and why == "risk low is above the lane's none", why
    closed["lanes"][LANE]["merge"] = {"max-risk": "medium", "max-complexity": "none"}
    ok, why = decide(risk="low", complexity="low", policy=closed)
    assert not ok and why == "complexity low is above the lane's none", why
    # A lane with no `merge` caps at all never merges either.
    closed["lanes"][LANE]["merge"] = {}
    ok, why = decide(risk="low", complexity="low", policy=closed)
    assert not ok and why == "risk low is above the lane's none", why
    assert ap.caps_over({"max-risk": "none", "max-complexity": "high"}, "low", "low") == [
        ("Risk", "risk low is above the lane's none", False)]


def test_c1_a_cap_of_none_pays_for_no_second_review():
    import copy
    closed = copy.deepcopy(THERE)
    closed["lanes"][LANE]["merge"] = {"max-risk": "none", "max-complexity": "none"}
    no = {"answer": "no", "file": "", "line": 0, "why": ""}
    record = {"sha": HEAD, "risk": "low", "complexity": "low",
              "reasons": {k: dict(no) for k in ("security", "access", "rules", "no-way-back")}}
    assert not ap.second_review_asked(closed, ["src/name.js", "package.json", CRIT], [f"lane:{LANE}"], [], record, SPEC)


def test_c2_no_second_review_is_evidence_missing_not_above_the_cap():
    ok, why = decide(second=None)
    assert not ok and why.startswith(ap.EVIDENCE_MISSING), why
    assert "second review" in why and "(Risk)" in why, why
    assert "above the lane" not in why and "a person" not in why, why
    # fixable_refusal sends it back to the autopilot as a round.
    assert ap.fixable_refusal(why), why


def test_c2_a_second_review_that_blocks_or_of_another_head_is_missing():
    ok, why = decide(second=dict(SECOND, blocking=True, summary="a hole"))
    assert not ok and why.startswith(ap.EVIDENCE_MISSING) and "blocks" in why, why
    ok, why = decide(second=dict(SECOND, sha="c" * 40))
    assert not ok and why.startswith(ap.EVIDENCE_MISSING), why


def test_c2_a_red_test_at_the_head_is_not_above_the_cap():
    ok, why = decide(checks={CHECK: "failure"})
    assert not ok and "above the lane" not in why, why


def test_c3_within_the_caps_merges_on_its_own_with_no_second_review():
    for risk, complexity in (("medium", "medium"), ("low", "low")):
        ok, why = decide(risk=risk, complexity=complexity, second=None)
        assert ok, why
        assert "evidence for" not in why and "second review" not in why and "a person" not in why, why
        assert why.startswith(f"merges by policy: lane {LANE}, risk {risk}, complexity {complexity}"), why


def test_c3_within_the_caps_no_second_review_is_paid_for():
    no = {"answer": "no", "file": "", "line": 0, "why": ""}
    record = {"sha": HEAD, "risk": "medium", "complexity": "medium",
              "reasons": {k: dict(no) for k in ("security", "access", "rules", "no-way-back")}}
    assert not ap.second_review_asked(THERE, ["src/name.js", "package.json", CRIT], [f"lane:{LANE}"], [], record, SPEC)


def test_c3_the_engine_within_its_caps_merges_as_today():
    engine = autonomy.merge(ORG, {}, "DiluxOne/.github")
    ok, why = decide(risk="medium", second=None, policy=engine)
    assert ok, why


def test_c1_constitution_merge_caps_keep_their_refusal_in_a_product():
    # A `bugfix-reproduced` fix on a protected path is held to the lane's
    # `constitution-merge` caps, not its `merge` caps: above them, it is
    # refused as on main, in a product too, and asks for no evidence.
    repro = load("repro_1496", "repro-lane.py")
    sha = "c" * 64
    prd = repro.prd(12, "https://github.com/DiluxOne/x/actions/runs/42", sha, "d" * 40)["body"]
    test = "tests/Unit/Repro/Issue12Test.php"
    body = prd + f"\n### Spec: approach\n\nClamp the value.\n\n### Spec: files\n\n- src/Sum.php\n\n### Spec: tests\n\n- C1 → {test}\n"
    caps = THERE["lanes"][ap.REPRO]["constitution-merge"]
    assert caps == {"max-risk": "high", "max-complexity": "medium"}
    files = sorted(["src/Sum.php", test, ".github/workflows/x.yml"])

    def run(risk, complexity):
        return ap.decide(THERE, body, risk, complexity, "false", "true", files, files, "", ap.BOT, ap.REPRO, sha,
                         sensitive=[], widening=[], review_reasons=False, second_review=SECOND, head_sha=HEAD)

    ok, why = run("high", "high")
    assert not ok and why == "complexity high is above the lane's medium", why
    assert not why.startswith(ap.EVIDENCE_MISSING), why
