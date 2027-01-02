"""#2092: a first review's `yes` for `access` on a workflow file asks for a test
that an unauthorised user is refused, which a workflow's secret cannot show; the
same change with `unsure` asks only for the second review. The expected: the
same evidence judges both the same, nothing missing for Access."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEAD = "243c99b"
WORKFLOW = ".github/workflows/plugin-checks.yml"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def missing(answer):
    autonomy = load("autonomy")
    autopilot = load("autopilot")
    reasons = {key: {"answer": "no"} for key in ("security", "rules", "no-way-back")}
    reasons["access"] = {"answer": answer, "file": WORKFLOW, "line": 1089, "why": "a secret is passed by name to a job"}
    record = {"reasons": reasons}
    asks = autonomy.asks_of([], autonomy.review_reasons(record))
    widening = f"Widens: {WORKFLOW}: job checks gets the secret X"
    second = {"sha": HEAD, "blocking": False, "summary": "the issue asks for each widening",
              "tests": {"access": [], "no-way-back": []}, "proves": {}, "asked": {widening: "yes"}}
    return autopilot.evidence_missing(asks, "", set(), set(), {}, [], None, "fix", HEAD, second)


def test_a_workflows_access_yes_with_a_second_review_that_asks_for_it_misses_nothing():
    assert missing("unsure") == []
    assert missing("yes") == []
