"""#1421 C5: when the engine's change still widens what its issue does not
ask for once the rounds ran out, the autopilot stops with one comment on
the issue (widening_stop_text, `autopilot.py widening-stop`) that names
each widening and asks, in words, whether it is wanted; `needs-human`
goes on the pull request through the stop path, and no text asks for a
merge, an approval or a label."""
import importlib.util
import re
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


ap = load("autopilot_1421_c5", "autopilot.py")
WIDENS = ".github/workflows/waiting-update.yml: job update gets contents: write it did not have"
WHY = f"widening not asked: Widens: {WIDENS}; Controls: policy/autonomy.yml"
ASKS_A_PERSONS_STEP = re.compile(r"\b(merge|merges|merging|approve|approves|approval)\b|\badd (the )?(`?accepted`?|a label|the label)\b|"
                                 r"\blabel\b|\bre-?run\b", re.I)


def stop_text(*a):
    fn = getattr(ap, "widening_stop_text", None)
    assert fn is not None, "autopilot.widening_stop_text is missing"
    return fn(*a)


def test_c5_each_widening_is_named_with_its_question():
    text = stop_text(WHY, 9)
    assert WIDENS in text and "policy/autonomy.yml" in text, text
    assert f"Is {WIDENS} wanted for this issue?" in text, text
    assert "in words" in text and "yes or no" in text, text


def test_c5_no_text_asks_for_a_merge_an_approval_or_a_label():
    text = stop_text(WHY, 9)
    said = re.sub(r"^> Log: .*$", "", text, flags=re.M)
    assert not ASKS_A_PERSONS_STEP.search(said.replace("needs-human", "")), said
    assert ap.STOP in text and ap.AI_LINE in text


def test_c5_it_writes_the_issue_and_needs_human(monkeypatch):
    fn = getattr(ap, "widening_stop_apply", None)
    assert fn is not None
    calls = []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    assert fn("DiluxOne/.github", 9, 8, WHY) is True
    assert any(c[:2] == ("issue", "comment") and "8" in c for c in calls), calls
    assert any(c[:2] == ("pr", "edit") and "needs-human" in c for c in calls), calls
    assert fn("DiluxOne/.github", 9, 8, "evidence missing: x") is False


def test_c5_auto_merge_stops_with_it_before_a_person(tmp_path):
    calls = decide_step(tmp_path / "stopped", WHY, exits={"widening-stop": 0})
    subs = [c[:2] for c in calls]
    assert subs == [["autopilot.py", "decide"], ["autopilot.py", "refusal-fix"], ["autopilot.py", "widening-stop"]], subs
    assert calls[-1][2] == f"WHY={WHY}" and calls[-1][3] == "GH_TOKEN=round-token"
    # A round left: the round, no stop.
    calls = decide_step(tmp_path / "round", WHY, exits={"refusal-fix": 0})
    assert [c[:2] for c in calls][-1] == ["autopilot.py", "refusal-fix"], calls
