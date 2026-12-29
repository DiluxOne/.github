"""#1877: the second review's answer and its record hold one answer for every
line it is asked, however many (more than 40 `Controls:` and `Widens:` lines
must not leave lines without an answer, which engine_refusal reads as not
asked)."""
import importlib.util
import json
import shlex
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HEAD = "a" * 40
LINES = 60


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_issue_1877", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def asks():
    return [f"Controls: scripts/file-{i}.py" for i in range(LINES)]


def answer(lines, said="yes"):
    return {"blocking": False, "proves": {}, "tests": {}, "widens": [], "summary": "ok",
            "asked": [{"ask": line, "answer": said} for line in lines]}


def test_the_record_holds_an_answer_for_every_line_it_was_asked():
    ap = autopilot()
    record = ap.second_record(answer(asks()), HEAD)
    assert len(record["asked"]) == LINES
    assert ap.engine_refusal(asks(), record, HEAD) == ""


def test_a_line_answered_no_among_many_is_refused_by_name():
    ap = autopilot()
    lines = asks()
    given = answer(lines)
    given["asked"][-1]["answer"] = "no"
    record = ap.second_record(given, HEAD)
    refusal = ap.engine_refusal(lines, record, HEAD)
    assert refusal.startswith(ap.WIDENING_NOT_ASKED)
    assert lines[-1] in refusal
    assert lines[0] not in refusal


def test_neither_schema_of_the_second_reviews_answer_limits_asked_below_the_lines_it_can_be_asked():
    workflow = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))
    schemas = []
    for job in workflow["jobs"].values():
        for step in job.get("steps") or []:
            args = str((step.get("with") or {}).get("claude_args") or "")
            if "--json-schema" not in args:
                continue
            words = shlex.split(args)
            schema = json.loads(words[words.index("--json-schema") + 1])
            if "asked" in schema.get("properties", {}):
                schemas.append(schema)
    assert len(schemas) == 2
    for schema in schemas:
        limit = schema["properties"]["asked"].get("maxItems")
        assert limit is None or limit >= LINES
