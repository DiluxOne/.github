"""#1544 C3: a product's autopilot pull request that loosens a control its
accepted issue does not mention does not merge, and the loosening goes
back to the autopilot by name: G7 refuses "widening not asked: <name>", a
fix round of the kind `widening` whose note names it; once its rounds are
spent, the issue asks in words whether it is wanted, never a merge."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
from engine_steps import decide_step  # noqa: E402


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1544_c3", "autonomy.py")
ap = load("autopilot_1544_c3", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-fm"
THERE = autonomy.merge(ORG, {}, PRODUCT)
HEAD = "3" * 40
ASKED = ".github/review-policy.yml"
LOOSENED = ".github/autonomy.yml"
TEST = "tests/e2e/player.spec.ts"
CHECK = "E2E tests"
DECL = {"tests": [{"paths": ["tests/e2e/**"], "check": CHECK}]}
FILES = sorted([ASKED, LOOSENED, TEST])
WIDENS = f"{LOOSENED}: lanes.human-issue.merge.max-risk goes from medium to high"
SPEC = (ROOT / "tests/workflows/test_product_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]


def asks():
    return autonomy.engine_asks(THERE, FILES, [WIDENS])


def record(answers):
    return {"sha": HEAD, "blocking": False, "proves": {"access": False, "no-way-back": False}, "tests": {}, "widens": [],
            "asked": {a: answers.get(a, "no") for a in asks()}, "summary": "read it"}


def decide(rec):
    return ap.decide(THERE, SPEC, "medium", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[WIDENS],
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"}, required_checks=[CHECK, ap.TEST_FIRST_CHECK],
                     decl=DECL, pr_type="feat", head_sha=HEAD, review_reasons=[], second_review=rec)


def test_c3_the_loosening_is_asked_by_name():
    assert sorted(asks()) == sorted([f"Controls: {ASKED}", f"Controls: {LOOSENED}", f"Widens: {WIDENS}"]), asks()


def test_c3_a_loosening_the_issue_does_not_ask_does_not_merge_and_is_named():
    for said in ("no", "unsure"):
        ok, why = decide(record({f"Controls: {ASKED}": "yes", f"Controls: {LOOSENED}": said, f"Widens: {WIDENS}": said}))
        assert not ok, why
        assert why.startswith(ap.WIDENING_NOT_ASKED) and LOOSENED in why and WIDENS in why, why
        assert ASKED not in why.replace(LOOSENED, ""), why
        assert "a person" not in why, why


def test_c3_asked_by_the_issue_it_merges():
    ok, why = decide(record({a: "yes" for a in asks()}))
    assert ok, why


def test_c3_it_goes_back_to_the_autopilot_by_name(monkeypatch):
    ok, why = decide(record({f"Controls: {ASKED}": "yes"}))
    assert not ok and ap.fixable_refusal(why) == "widening", why
    wrote = {}
    monkeypatch.setattr(ap, "gh", lambda *a, **k: None)
    monkeypatch.setattr(ap, "set_board", lambda repo, pr, kind, **kw: wrote.update(kw))
    assert ap.refusal_fix_apply(PRODUCT, 9, HEAD, why, {"rounds": 0}, 8, ["accepted"], cap=3) == "asked"
    assert wrote["refusal_fix_kind"] == "widening" and WIDENS in wrote["refusal_fix_why"], wrote
    note = ap.refusal_note({"kind": "widening", "why": wrote["refusal_fix_why"]})
    assert WIDENS in note and "a person" not in note, note


def test_c3_its_rounds_spent_the_issue_asks_in_words_never_a_merge(tmp_path):
    ok, why = decide(record({f"Controls: {ASKED}": "yes"}))
    text = ap.widening_stop_text(why, 9)
    assert LOOSENED in text and "Answer yes or no here" in text, text
    assert "a person merges" not in text and "merge it" not in text and "approve" not in text, text
    calls = decide_step(tmp_path / "spent", why, exits={"refusal-fix": 1, "widening-stop": 0}, env={"GITHUB_REPOSITORY": PRODUCT})
    assert ["autopilot.py", "widening-stop"] in [c[:2] for c in calls], calls
    assert not any(c[:2] == ["merge-method.py", "person"] for c in calls), calls
