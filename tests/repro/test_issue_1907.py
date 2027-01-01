"""#1907: a fix round asked for a refusal of the merge decision at the head
(`refusal_fix_kind` description) must name that refusal's reason as its task,
also when the round carries deciders' answers (C3). Today the prompt that
carries answers is built without the refusal, so the round reads only an
answer an earlier round may have carried out and pushes nothing."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

REASON = "the description does not match the code: it claims a retry that the diff never adds"
ANSWERS = ('<answers>\n<document author="boss" at="2026-12-29T12:16:00Z">\n'
           "/autopilot more: add a test for the retry\n</document>\n</answers>")


def load():
    spec = importlib.util.spec_from_file_location("autopilot", ROOT / "scripts" / "autopilot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_round_with_a_pending_answer_and_a_refusal_at_the_head_carries_both_the_answer_and_the_refusals_reason():
    autopilot = load()
    refusal = {"kind": "description", "why": REASON}
    prompt = autopilot.prompt_fix("o/r", 571, 2, 5, refusal=refusal, answered=ANSWERS)
    assert "add a test for the retry" in prompt
    assert REASON in prompt
