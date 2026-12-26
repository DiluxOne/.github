"""#1742: G7 compares a widening with the second review's answers after
the same normalisation on both sides (quotes of any kind and backticks as
one character, runs of spaces as one, case ignored), and nothing else.
`second_record` writes each entry of `widens` through `one_line`, which
turns a backtick into a single quote, and keeps each `ask` as the model
wrote it: a widening whose text holds a backtick was refused whatever
its answer."""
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


ap = load("autopilot_1742", "autopilot.py")
HEAD = "7" * 40
LINE = "draft and parts jobs and the sweep: a read-only token for `.families` (the family list) in these jobs"
QUOTED = LINE.replace("`", "'")
ASK = f"Widens: {LINE}"
CONTROL = "Controls: .github/workflows/autopilot.yml"


def raw(asked, widens=(LINE,)):
    """The second review's raw structured answer, as the model gives it."""
    return {"blocking": False, "summary": "read it", "proves": {"access": False, "no-way-back": False},
            "tests": {"access": [], "no-way-back": []}, "widens": list(widens),
            "asked": [{"ask": a, "answer": v} for a, v in asked]}


def record(asked, widens=(LINE,)):
    return ap.second_record(raw(asked, widens), HEAD)


def test_c1_the_same_line_with_backticks_in_both_lists_answered_yes_is_not_refused():
    rec = record([(CONTROL, "yes"), (ASK, "yes")])
    # second_record writes `widens` with single quotes and keeps the ask's backticks.
    assert rec["widens"] == [QUOTED], rec
    assert rec["asked"].get(ASK) == "yes", rec
    assert ap.engine_refusal([CONTROL, ASK], rec, HEAD) == ""
    # One with single quotes, the other with backticks, written by hand.
    by_hand = {"sha": HEAD, "blocking": False, "widens": [QUOTED], "asked": {CONTROL: "yes", ASK: "yes"}}
    assert ap.engine_refusal([CONTROL], by_hand, HEAD) == ""
    swapped = {"sha": HEAD, "blocking": False, "widens": [LINE], "asked": {CONTROL: "yes", f"Widens: {QUOTED}": "yes"}}
    assert ap.engine_refusal([CONTROL], swapped, HEAD) == ""
    # Double and typographic quotes, a run of spaces and case are the same too.
    other = {"sha": HEAD, "blocking": False, "widens": [LINE.replace("`", '"')],
             "asked": {CONTROL: "yes", "WIDENS:  " + LINE.replace("`", "’").upper(): "yes"}}
    assert ap.engine_refusal([CONTROL], other, HEAD) == ""


def test_c2_the_same_line_answered_no_or_unsure_is_refused_by_name():
    for answer in ("no", "unsure"):
        rec = record([(CONTROL, "yes"), (ASK, answer)])
        said = ap.engine_refusal([CONTROL, ASK], rec, HEAD)
        assert said.startswith(ap.WIDENING_NOT_ASKED), said
        assert ".families" in said and CONTROL not in said, said
        # The same widening written two ways is named once.
        assert said.count(".families") == 1, said


def test_c3_a_widening_that_differs_from_every_answer_in_a_word_is_refused():
    other = LINE.replace("read-only", "write")
    rec = record([(CONTROL, "yes"), (f"Widens: {other}", "yes")])
    said = ap.engine_refusal([CONTROL, ASK], rec, HEAD)
    assert said.startswith(ap.WIDENING_NOT_ASKED) and ".families" in said, said
    # Punctuation other than quotes is not folded either.
    rec = record([(CONTROL, "yes"), (ASK.replace(":", ";"), "yes")])
    assert ap.engine_refusal([CONTROL, ASK], rec, HEAD).startswith(ap.WIDENING_NOT_ASKED)


def test_c4_two_answers_that_become_the_same_line_and_disagree_leave_it_refused():
    for second in ("no", "unsure"):
        for pair in ([(ASK, "yes"), (f"Widens: {QUOTED}", second)], [(f"Widens: {QUOTED}", second), (ASK, "yes")]):
            rec = record([(CONTROL, "yes")] + pair)
            assert len(rec["asked"]) == 3, rec
            said = ap.engine_refusal([CONTROL, ASK], rec, HEAD)
            assert said.startswith(ap.WIDENING_NOT_ASKED) and ".families" in said, said
    by_hand = {"sha": HEAD, "blocking": False, "widens": [],
               "asked": {CONTROL: "yes", ASK: "yes", ASK.upper().replace("`", '"'): "no"}}
    assert ap.engine_refusal([CONTROL, ASK], by_hand, HEAD).startswith(ap.WIDENING_NOT_ASKED)
