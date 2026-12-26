"""#1421 C9: the engine's change of an issue accepted by policy (a lane not
in autonomy.PERSON_LANES) that widens a limit, or touches what defines the
controls, asks for `accepted` on its issue, never for a merge: G7 refuses
"accept asked: …", and auto-merge.yml calls `autopilot.py accept-ask`
instead of a person's merge. Once a person adds `accepted`, the decision
reads the issue as `human-issue` (decision_lane) and the second review
decides it, as for any issue a person accepted."""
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


autonomy = load("autonomy_1421_c9", "autonomy.py")
ap = load("autopilot_1421_c9", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "9" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = (ROOT / "tests/workflows/test_engine_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
LIMIT = "policy/autonomy.yml: lanes.platform.merge.max-risk raised from medium to high"
FILES = sorted(["policy/autonomy.yml", TEST])


def decide(lane, widening=(LIMIT,), files=FILES):
    return ap.decide(HERE, SPEC, "medium", "medium", "false", "true", list(files), list(files), "", ap.BOT, lane,
                     issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=list(widening),
                     head_sha=HEAD, review_reasons=[], second_review=None)


def test_c9_a_policy_lane_that_widens_a_limit_asks_for_accepted():
    ok, why = decide("platform")
    assert not ok, why
    assert why.startswith("accept asked: "), why
    assert "`accepted`" in why and LIMIT in why, why
    assert "merge" not in why.replace(LIMIT, ""), why


def test_c9_a_policy_lane_touching_a_control_asks_for_accepted_too():
    ok, why = decide("platform", widening=())
    assert not ok and why.startswith("accept asked: ") and "policy/autonomy.yml" in why, why


def test_c9_once_a_person_accepts_it_it_is_a_persons_issue():
    fn = getattr(ap, "decision_lane", None)
    assert fn is not None, "autopilot.decision_lane is missing"
    by_person = {"labels": {"nodes": [{"name": "accepted"}, {"name": "lane:platform"}]},
                 "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                              "actor": {"__typename": "User", "login": "maint"}}]}}
    by_bot = {"labels": {"nodes": [{"name": "accepted"}]},
              "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                           "actor": {"__typename": "Bot", "login": "dilux-bot"}}]}}
    assert fn(HERE, "platform", by_person) == "human-issue"
    assert fn(HERE, "platform", by_bot) == "platform"
    assert fn(HERE, "human-issue", by_person) == "human-issue"
    # Only in the engine: a product keeps its lane.
    assert fn(autonomy.merge(ORG, {}, "DiluxOne/diluxone-fm"), "platform", by_person) == "platform"


def test_c9_the_decision_asks_for_accepted_never_for_a_merge(tmp_path):
    why = f"accept asked: Widens: {LIMIT}: only an issue a person accepted carries it; add `accepted` to its issue if it is wanted"
    calls = decide_step(tmp_path / "asked", why, exits={"accept-ask": 0})
    assert [c[:2] for c in calls][-1] == ["autopilot.py", "accept-ask"], calls
    assert not any(c[:2] == ["merge-method.py", "person"] for c in calls), calls


def test_c9_the_ask_is_on_the_issue_with_its_link(monkeypatch):
    fn = getattr(ap, "accept_ask_text", None)
    assert fn is not None, "autopilot.accept_ask_text is missing"
    text = fn(f"accept asked: Widens: {LIMIT}", "DiluxOne/.github", 7, 9)
    assert "https://github.com/DiluxOne/.github/issues/7" in text and "`accepted`" in text and LIMIT in text, text
    assert "merge" not in text.replace(LIMIT, "").lower(), text
