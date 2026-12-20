"""#1391 C10: a product's pull request whose rounds ran out while G7 still
refuses it for missing evidence stops with one comment on its issue that
names each missing piece of evidence and asks a question that can be
answered in words (evidence_stop_text, `autopilot.py evidence-stop`);
`needs-human` goes on the pull request through the stop path. No text of
the bot asks a person to review or merge it."""
import importlib.util
import re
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


ap = load("autopilot_1391_c10", "autopilot.py")
WHY = ("evidence missing: a second review, by another model, has not judged it at the head (Access (includes/screen.php)); "
       "Access (includes/screen.php): no test that an unauthorised user is refused (named on a `- Access → <test>` line of the "
       "Spec's tests, or by the second review); No way back (includes/cleanup.php:9): its test that the change, run on data, keeps "
       "what it must or can be restored: `checks / Unit tests` concluded failure at the head")
ASKS_REVIEW_OR_MERGE = re.compile(r"\b(merge|merges|merging|approve|review)\b[^.]*\b(it|this|the pull request|by hand)\b|\bmerges? it\b|a person merges", re.I)


def test_c10_it_names_each_missing_piece():
    text = ap.evidence_stop_text(WHY, 7)
    assert "a second review" in text and "no test that an unauthorised user is refused" in text and "keeps what it must or can be restored" in text
    assert text.count("\n- ") >= 3, text


def test_c10_it_asks_a_question_answered_in_words():
    text = ap.evidence_stop_text(WHY, 7)
    assert "?" in text and "in words" in text, text
    assert "Which behaviour shows an unauthorised user is refused" in text, text


def test_c10_no_text_asks_for_a_review_or_a_merge():
    for why in (WHY, "evidence missing: `test-first / Test first` concluded failure at the head: each criterion's test must fail at the base"):
        text = ap.evidence_stop_text(why, 7)
        assert not ASKS_REVIEW_OR_MERGE.search(text.replace("second review", "")), text
        assert ap.STOP in text and ap.AI_LINE in text


def test_c10_auto_merge_stops_with_it_when_the_rounds_ran_out():
    am = yaml.safe_load((ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8"))
    run = next(s for s in am["jobs"]["decide"]["steps"] if s.get("id") == "autopilot")["run"]
    stop = run.index('autopilot.py" evidence-stop')
    assert run.index('autopilot.py" refusal-fix') < stop < run.index('person "$why"\n'), "evidence-stop is not tried before a person"


def test_c10_evidence_stop_writes_the_issue_and_needs_human(monkeypatch):
    calls = []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    assert ap.evidence_stop_apply("o/r", 8, 3, WHY) is True
    assert any(c[:2] == ("issue", "comment") and "3" in c for c in calls), calls
    assert any(c[:2] == ("pr", "edit") and "needs-human" in c for c in calls), calls
    assert ap.evidence_stop_apply("o/r", 8, 3, "the issue is marked Critical: a person merges it") is False
