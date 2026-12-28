"""#1544 C4: a product's pull request that loosens the rule that decides
its own merge (its `.github/autonomy.yml`) is decided by the default
branch's rule. G7 runs from central (auto-merge.yml's scripts are
DiluxOne/.github's, at the caller's ref) and reads the product's policy
at the base SHA, never the head's; the loosening itself is an ask of the
second review, and the merge holds only within the base's caps."""
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
from steps import step  # noqa: E402


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1544_c4", "autonomy.py")
ap = load("autopilot_1544_c4", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-fm"
STRICT = {"lanes": {"human-issue": {"merge": {"max-risk": "low", "max-complexity": "low"}}}}
LOOSE = {"lanes": {"human-issue": {"merge": {"max-risk": "high", "max-complexity": "high"}}}}
BASE_POLICY = autonomy.merge(ORG, STRICT, PRODUCT)
HEAD = "4" * 40
CONTROL = ".github/autonomy.yml"
TEST = "tests/e2e/player.spec.ts"
CHECK = "E2E tests"
DECL = {"tests": [{"paths": ["tests/e2e/**"], "check": CHECK}]}
FILES = sorted([CONTROL, TEST])
# The reasons G7 asked evidence for, in its decision.
EVIDENCE_RISK = re.compile(r"its evidence for [^(]*\bRisk\b")
SPEC = (ROOT / "tests/workflows/test_product_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]


def widening(tmp_path):
    """no-widening.py's lines for the head that loosens the base's policy."""
    git = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / ".github").mkdir()
    (tmp_path / CONTROL).write_text(yaml.safe_dump(STRICT))
    git("add", "-A")
    git("commit", "-q", "--no-gpg-sign", "-m", "base")
    (tmp_path / CONTROL).write_text(yaml.safe_dump(LOOSE))
    git("commit", "-q", "--no-gpg-sign", "-am", "head")
    env = {k: v for k, v in os.environ.items() if k not in ("REPO_AUTONOMY", "ORG_AUTONOMY")}
    env["GITHUB_REPOSITORY"] = PRODUCT
    run = subprocess.run([sys.executable, str(ROOT / "scripts/no-widening.py"), "check", git("rev-parse", "HEAD~1"), git("rev-parse", "HEAD"),
                          "human-issue"], cwd=tmp_path, capture_output=True, text=True, env=env)
    return [l for l in run.stdout.splitlines() if l.strip()]


def decide(risk, lines, answer="yes"):
    asks = autonomy.engine_asks(BASE_POLICY, FILES, lines)
    rec = {"sha": HEAD, "blocking": False, "proves": {}, "tests": {}, "widens": [], "asked": {a: answer for a in asks}, "summary": "ok"}
    return ap.decide(BASE_POLICY, SPEC, risk, "low", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=lines,
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl=DECL, pr_type="feat", head_sha=HEAD, review_reasons=[], second_review=rec)


def test_c4_the_loosening_is_an_ask(tmp_path):
    lines = widening(tmp_path)
    assert lines and all(l.startswith(f"{CONTROL}: ") for l in lines), lines
    asks = autonomy.engine_asks(BASE_POLICY, FILES, lines)
    assert f"Controls: {CONTROL}" in asks and any(a.startswith(f"Widens: {CONTROL}: ") for a in asks), asks
    ok, why = decide("low", lines, answer="no")
    assert not ok and why.startswith(ap.WIDENING_NOT_ASKED) and CONTROL in why, why


def test_c4_the_base_caps_decide_never_the_heads(tmp_path):
    lines = widening(tmp_path)
    # The head's file would let `medium` merge; the base's does not.
    # #1496: above the base's cap is an evidence ask for Risk (the head's
    # caps would ask none), met here by the second review at the head.
    base_caps = BASE_POLICY["lanes"]["human-issue"]["merge"]
    head_caps = autonomy.merge(ORG, LOOSE, PRODUCT)["lanes"]["human-issue"]["merge"]
    assert [r for r, _, _ in ap.caps_over(base_caps, "medium", "low")] == ["Risk"]
    assert ap.caps_over(head_caps, "medium", "low") == []
    ok, why = decide("medium", lines)
    assert ok and EVIDENCE_RISK.search(why), why
    ok, why = decide("low", lines)
    assert ok and not EVIDENCE_RISK.search(why), why


def test_c4_the_control_never_lifts_the_base_caps():
    # constitution_merge's caps for a product's control are never wider
    # than the base's own `merge` for the lane.
    may, caps = autonomy.constitution_merge(BASE_POLICY, "human-issue", [CONTROL], [], second=True)
    assert may and caps == {"max-risk": "low", "max-complexity": "low"}, caps


def test_c4_g7_reads_the_policy_at_the_base_with_centrals_scripts():
    s = step("auto-merge.yml", "autopilot", job="decide")
    run = s["run"]
    assert 'contents/.github/autonomy.yml?ref=$BASE"' in run, "the policy is not read at the base"
    assert 'REPO_AUTONOMY="$RUNNER_TEMP/repo-autonomy.yml"' in run
    assert '"$RUNNER_TEMP/central/scripts/autopilot.py" decide' in run or "central/scripts/autopilot.py\" decide" in run, \
        "G7 does not run central's scripts"
    assert ".github/autonomy.yml?ref=$HEAD" not in run
