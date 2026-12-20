"""#1392 C5: a fix round on a pull request with a review's finding and a
check red at its head reads the check first, with its output, and the
review's findings after it; any stop of that round names every check red at
the head. Pure `prompt_fix` (`red_checks`), `red_checks_line` in
`stop_body` (and so `checks_stop` and every stop), `red_checks_of_board`;
autopilot.yml asks next-step for a fix round when the sweep wrote them."""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RED = [{"check": "unit", "url": "https://github.com/o/r/actions/runs/9/job/1", "conclusion": "failure", "limit": None, "minutes": 4},
       {"check": "e2e", "url": "https://github.com/o/r/actions/runs/9/job/2", "conclusion": "timed_out", "limit": 30, "minutes": 30}]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_red_first", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c5_the_prompt_gives_the_red_check_before_the_review():
    ap = autopilot()
    prompt = ap.prompt_fix("o/r", "8", 2, 5, red_checks=RED)
    assert "`unit`" in prompt and "review.md" in prompt
    assert prompt.find("`unit`") < prompt.find("review.md") and prompt.find("`e2e`") < prompt.find("review.md")
    assert f"{ap.IO_DIR}/{ap.RED_CHECKS_LOG}" in prompt and "its limit 30 min" in prompt
    # The checks' own round puts them first too; with none, unchanged.
    checks = ap.prompt_fix("o/r", "8", 2, 5, checks=True, red_checks=RED)
    assert checks.find("`unit`") < checks.find(ap.CHECKS_LOG)
    assert ap.prompt_fix("o/r", "8", 2, 5) == ap.prompt_fix("o/r", "8", 2, 5, red_checks=[])


def test_c5_a_stop_of_that_round_names_every_red_check(monkeypatch):
    ap = autopilot()
    monkeypatch.setenv(ap.RED_CHECKS_ENV, json.dumps(RED))
    stop = ap.stop_comment("The review's finding goes round in circles.")
    assert "Red at its head: `unit` (failure" in stop and "`e2e` (timed out, its limit 30 min, it ran 30 min" in stop
    assert RED[0]["url"] in stop
    monkeypatch.setenv(ap.RED_CHECKS_ENV, "[]")
    assert "Red at its head" not in ap.stop_comment("x")


def test_c5_the_board_is_read_at_the_head_only():
    ap = autopilot()
    board = {"red_checks": RED, "red_checks_head": "abc"}
    assert ap.red_checks_of_board(board, "abc") == RED
    assert ap.red_checks_of_board(board, "def") == [] and ap.red_checks_of_board({}, "abc") == []


def test_c5_the_continue_is_a_fix_round_from_the_red_checks():
    run = step("autopilot.yml", "what")["run"]
    assert re.search(r"red_checks_head.*checks_failed=true", run, re.S)
