"""#1891: `set_tested` writes an agent's own "How I tested it" heading under the
marker, so the description carries the heading twice, and no later
`describe_body` round can remove the second section."""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot", ROOT / "scripts" / "autopilot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def draft(ap):
    return (
        "## What changes\n\nSomething.\n\nCloses #5\n\n"
        f"{ap.credits.HEAD}\n\n{ap.credits.START}\n{ap.credits.END}\n\n"
        f"## 🧪 How I tested it\n\n{ap.TESTED}\n_Filled in later._\n\n{ap.AI_LINE}\n"
    )


def headings(body):
    return re.findall(r"^## [^\n]*How I tested it[^\n]*$", body, re.M)


def test_a_heading_in_the_tested_text_is_not_written_a_second_time():
    ap = autopilot()
    body = ap.set_tested(draft(ap), "## How I tested it\n\nRan the suite.")
    assert len(headings(body)) == 1
    assert "Ran the suite." in body.split(ap.TESTED, 1)[1]


def test_describe_body_leaves_one_tested_section_with_the_new_text_only():
    ap = autopilot()
    body = ap.set_tested(draft(ap), "## How I tested it\n\nOld copy of the notes.")
    for text in ("first rewrite", "second rewrite"):
        body, why = ap.describe_body(body, f"## How I tested it\n\n{text}")
        assert why == ""
    assert len(headings(body)) == 1
    assert "Old copy of the notes." not in body
    assert "second rewrite" in body
    assert "first rewrite" not in body
    assert "Closes #5" in body and ap.AI_LINE in body
