"""#1421 C12: a change whose widening the engine cannot tell (no-widening.py
could not read it: "unknown", "could not tell …", or no answer at all) is
treated as one that widens: it asks the second review, even with no
`person-only` path, and merges only when that review answers that the
issue asks for it, as for any named widening."""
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


autonomy = load("autonomy_1421_c12", "autonomy.py")
ap = load("autopilot_1421_c12", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "c" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = (ROOT / "tests/workflows/test_engine_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
FILES = sorted([".github/workflows/waiting-update.yml", TEST])
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
ALL_NO = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}
UNKNOWNS = (None, ["unknown"], ["could not tell: git show failed"])


def asks(widening, files=FILES):
    fn = getattr(autonomy, "engine_asks", None)
    assert fn is not None, "autonomy.engine_asks is missing"
    return fn(HERE, files, widening)


def decide(widening, rec):
    return ap.decide(HERE, SPEC, "high", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=widening,
                     head_sha=HEAD, review_reasons=autonomy.review_reasons(ALL_NO), second_review=rec)


def test_c12_not_knowing_is_a_widening():
    for widening in UNKNOWNS:
        got = [a for a in asks(widening) if a.startswith("Widens: ")]
        assert got == ["Widens: " + autonomy.ENGINE_UNKNOWN], (widening, got)
    assert [a for a in asks([]) if a.startswith("Widens: ")] == []


def test_c12_it_asks_the_second_review_with_no_control():
    for widening in UNKNOWNS:
        assert ap.second_review_asked(HERE, ["scripts/waiting.py"], [], [], ALL_NO, SPEC, widening=widening) is True


def test_c12_it_does_not_merge_unless_the_issue_asks_for_it():
    for widening in UNKNOWNS:
        lines = asks(widening)
        unknown = "Widens: " + autonomy.ENGINE_UNKNOWN
        ok, why = decide(widening, None)
        assert not ok and why.startswith("second review missing: "), why
        rec = {"sha": HEAD, "blocking": False, "widens": [], "asked": {a: "yes" for a in lines if a != unknown}}
        ok, why = decide(widening, rec)
        assert not ok and why.startswith("widening not asked: ") and "could not be told" in why, why
        assert "a person merges it" not in why
        ok, why = decide(widening, dict(rec, asked={a: "yes" for a in lines}))
        assert ok, why
