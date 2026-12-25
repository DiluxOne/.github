"""#1421 C3: when the second review of the engine's change blocks, G7 does
not merge it, and a fix round starts with what the review found (its
summary), sent back to the autopilot as `evidence` (refusal-fix)."""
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


autonomy = load("autonomy_1421_c3", "autonomy.py")
ap = load("autopilot_1421_c3", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "3" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = (ROOT / "tests/workflows/test_engine_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
FILES = sorted(["policy/autonomy.yml", "scripts/waiting.py", TEST])
FOUND = "the new key is never read by scripts/waiting.py, so the board says nothing"


def blocking_record():
    answer = {"blocking": True, "summary": FOUND, "widens": [], "asked": {"Controls: policy/autonomy.yml": "yes"}}
    return ap.second_record(answer, HEAD)


def decide(rec):
    return ap.decide(HERE, SPEC, "high", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                     head_sha=HEAD, review_reasons=[], second_review=rec)


def test_c3_a_blocking_second_review_does_not_merge():
    ok, why = decide(blocking_record())
    assert not ok, why
    assert "second review blocks" in why and FOUND in why, why
    assert "a person merges it" not in why, why


def test_c3_it_is_a_fix_round_with_what_the_review_found(monkeypatch):
    ok, why = decide(blocking_record())
    assert ap.fixable_refusal(why) == "evidence", why
    wrote, labels = {}, []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: labels.append(a))
    monkeypatch.setattr(ap, "set_board", lambda repo, pr, kind, **kw: wrote.update(kw))
    asked = ap.refusal_fix_apply("DiluxOne/.github", 9, HEAD, why, {"rounds": 0}, 8, ["accepted"], cap=3)
    assert asked == "asked"
    assert wrote["refusal_fix_kind"] == "evidence" and FOUND in wrote["refusal_fix_why"], wrote
    assert any("autopilot:continue" in a for a in labels), labels


def test_c3_a_malformed_answer_does_not_merge():
    # #1624: a malformed answer is no record (the job fails and a re-run
    # asks again), so G7 finds no second review at the head.
    for answer in (None, {}, {"blocking": "no"}):
        rec = ap.second_record(answer, HEAD)
        assert rec is None, answer
        ok, why = decide(rec)
        assert not ok and "second review missing" in why, (answer, why)
