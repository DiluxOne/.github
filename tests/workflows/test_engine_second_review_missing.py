"""#1421 C2: the engine's pull request of a person's issue that touches a
`person-only` path, with no second review at its head, does not merge;
the second review is asked for (claude-review.yml runs it in
DiluxOne/.github too, and auto-merge.yml asks the review of that head
again), and nobody is asked to merge it."""
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1421_c2", "autonomy.py")
ap = load("autopilot_1421_c2", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "2" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = (ROOT / "tests/workflows/test_engine_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
FILES = sorted(["policy/autonomy.yml", "scripts/waiting.py", TEST])
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def decide(second_review):
    return ap.decide(HERE, SPEC, "high", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                     head_sha=HEAD, review_reasons=autonomy.review_reasons(FIRST), second_review=second_review)


def test_c2_no_second_review_at_the_head_does_not_merge_and_asks_nobody():
    for rec in (None, False, {"sha": "9" * 40, "blocking": False, "asked": {"Controls: policy/autonomy.yml": "yes"}}):
        ok, why = decide(rec)
        assert not ok, why
        assert why.startswith("second review missing: "), why
        assert "a person" not in why and "merge it" not in why, why


def test_c2_the_second_review_is_asked_for_in_the_engine():
    fn = ap.second_review_asked
    assert fn(HERE, FILES, [], [], FIRST, SPEC, widening=[]) is True


def test_c2_the_review_runs_the_second_review_in_diluxone_github():
    wf = (ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8")
    step = wf.split("- name: Second review asked", 1)[1].split("- name:", 1)[0]
    assert '"$GITHUB_REPOSITORY" != DiluxOne/.github' not in step, "the second review still skips DiluxOne/.github"
    assert "no-widening.py" in step, "the engine's asks need what the change widens"


def test_c2_the_decision_asks_the_review_again_never_a_person():
    wf = (ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8")
    m = re.search(r'"second review missing: "\*\)(.*?);;', wf, re.S)
    assert m, "auto-merge.yml does not handle a missing second review"
    assert "rereview" in m.group(1) and "person " not in m.group(1), m.group(1)
