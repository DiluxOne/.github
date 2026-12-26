"""#1421 C7: the engine's change that widens nothing and touches no
`person-only` path pays for no second review: second_review_asked (and
`autopilot.py second-asked`, which claude-review.yml reads) says false in
DiluxOne/.github, and G7 merges it with no second review at all. One that
does touch a control, or widens, asks for it."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1421_c7", "autonomy.py")
ap = load("autopilot_1421_c7", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)
HEAD = "7" * 40
TEST = "tests/workflows/test_waiting_board.py"
SPEC = (ROOT / "tests/workflows/test_engine_controls_merge.py").read_text(encoding="utf-8").split('SPEC = """', 1)[1].split('"""', 1)[0]
FILES = sorted(["docs/waiting.md", TEST])
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
ALL_NO = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def asked(files, widening):
    try:
        return ap.second_review_asked(HERE, files, [], [], ALL_NO, SPEC, widening=widening)
    except TypeError as err:
        raise AssertionError(f"second_review_asked does not read the widening: {err}")


def test_c7_nothing_widened_and_no_control_asks_no_second_review():
    assert asked(FILES, []) is False
    assert getattr(autonomy, "engine_asks", lambda *a: ["?"])(HERE, FILES, []) == []


def test_c7_a_control_or_a_widening_asks_one():
    assert asked(FILES + ["policy/autonomy.yml"], []) is True
    assert asked(FILES, [".github/workflows/x.yml: job a gets contents: write"]) is True


def test_c7_g7_merges_it_with_no_second_review():
    ok, why = ap.decide(HERE, SPEC, "medium", "medium", "false", "true", FILES, FILES, "", ap.BOT, "human-issue",
                        issue_type="Task", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                        head_sha=HEAD, review_reasons=autonomy.review_reasons(ALL_NO), second_review=None)
    assert ok, why
    assert "second review" not in why, why


def test_c7_the_cli_says_false_in_the_engine(tmp_path):
    record = tmp_path / "record.json"
    record.write_text(json.dumps(ALL_NO), encoding="utf-8")
    files = tmp_path / "files"
    files.write_text("\n".join(FILES) + "\n", encoding="utf-8")
    body = tmp_path / "body.md"
    body.write_text(SPEC, encoding="utf-8")
    empty = tmp_path / "empty"
    empty.write_text("", encoding="utf-8")
    widening = tmp_path / "widening"
    widening.write_text("", encoding="utf-8")
    env = {"PATH": "/usr/bin:/bin", "GITHUB_REPOSITORY": autonomy.CENTRAL, "CRITERIA_VERDICT": str(record), "FILES": str(files),
           "BODY": str(body), "PR_LABELS": str(empty), "ISSUE_LABELS": str(empty), "SENSITIVE": str(empty), "WIDENING": str(widening)}
    cmd = [sys.executable, str(ROOT / "scripts" / "autopilot.py"), "second-asked"]
    run = subprocess.run(cmd, capture_output=True, text=True, env=env)
    assert run.returncode == 0 and run.stdout.strip() == "false", (run.stdout, run.stderr[-500:])
    widening.write_text("unknown\n", encoding="utf-8")
    run = subprocess.run(cmd, capture_output=True, text=True, env=env)
    assert run.returncode == 0 and run.stdout.strip() == "true", (run.stdout, run.stderr[-500:])
