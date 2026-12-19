"""#1330: the model's own usage limit is a wait, never a failed review or
round. A model call refused with "You've hit your weekly limit · resets 7am
(UTC)" is recognised by that answer (`model_limit`): the review's verdict
step writes `model_limited` on the pull request's board and fails with no
`risk:high`, the fix round that failure starts ends in `may` with no round,
no `needs-human` and no comment, a round or run so refused ends uncounted
(`end`), the board waits on the model's limit (`next_step`), and the hourly
sweep runs the refused job again once, after the reset
(`model_limit_step`). Any other failure goes as before. The workflow's steps
run as written (tests/workflows/steps.py), the board stood in by
RECEIPTS_FIXTURE and gh by a stub."""
import datetime
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import evaluate, outputs, run, step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REFUSAL = "You've hit your weekly limit · resets 7am (UTC)"
SHA = "a" * 40
BOT = "dilux-bot[bot]"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1330", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, *names):
    """The change's names are there: at the base, an assertion that says
    which is missing, never an AttributeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


def next_seven_utc(now=None):
    now = time.time() if now is None else now
    day = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
    at = day.replace(hour=7, minute=0, second=0, microsecond=0)
    if at.timestamp() <= now:
        at += datetime.timedelta(days=1)
    return int(at.timestamp())


def execution_file(path, text=REFUSAL, is_error=True, subtype="success"):
    """An execution file as claude-code-action writes it: the session's
    events, its `result` last."""
    path.write_text(json.dumps([
        {"type": "system", "subtype": "init", "session_id": "s"},
        {"type": "result", "subtype": subtype, "is_error": is_error, "duration_ms": 412, "num_turns": 1,
         "result": text, "total_cost_usd": 0, "session_id": "s"},
    ]), encoding="utf-8")
    return path


@pytest.fixture()
def fx(tmp_path, monkeypatch):
    board = tmp_path / "fx"
    board.mkdir()
    for k, v in (("RECEIPTS_FIXTURE", str(board)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"), ("DX_BOT_LOGIN", BOT)):
        monkeypatch.setenv(k, v)
    return board


def verdict_step(tmp_path, fx, log):
    """claude-review.yml's verdict step, as a full review that ran and
    ended with no answer, on pull request #9 at SHA."""
    s = step("claude-review.yml", "verdict")
    (tmp_path / "temp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "temp" / "previous.json").write_text("{}", encoding="utf-8")
    gh = 'case "$*" in *"/comments --paginate"*) echo "[]" ;; *"--json labels"*) echo "" ;; esac'
    exprs = {"steps.scope.outputs.mode": "full", "github.event.pull_request.number": "9", "github.event.pull_request.head.sha": SHA,
             "steps.claude.outputs.execution_file": str(log), "steps.bot.outputs.app-slug": "dilux-bot", "steps.scope.outputs.count": "1",
             "inputs.max-auto-reviews": "5", "steps.policy.outputs.floor": "low", "steps.scope.outputs.model": "claude-opus-5-5"}
    return run(s, tmp_path, stubs={"gh": gh}, exprs=exprs,
               env={"RECEIPTS_FIXTURE": str(fx), "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot", "GITHUB_SERVER_URL": "https://github.com"})


HELPER = """import json, os, subprocess, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *sys.argv[1:]]) + "\\n")
{body}
"""
# The `may` step's helpers stood in, but for the model's wait and the
# board's reason, which run as written. The marker below is what the step
# greps for before it writes a reason on the board.
AUTOPILOT = ("# def no_round_waits\n"
             "cmd = sys.argv[1]\n"
             "REAL = " + repr(str(ROOT / "scripts" / "autopilot.py")) + "\n"
             "if cmd in ('model-wait', 'no-round'): sys.exit(subprocess.run([sys.executable, REAL, *sys.argv[1:]]).returncode)\n"
             "elif cmd == 'lane': print('human-issue')\n"
             "elif cmd == 'main-red': sys.exit(1)\n"
             "elif cmd == 'superseded': sys.exit(1)\n"
             "elif cmd == 'checks-failed': sys.exit(0)\n"
             "elif cmd == 'checks-stop': sys.exit(1)\n"
             "elif cmd == 'rounds-spent': print('The rounds are spent.')\n")


def may_step(tmp_path, fx, round_=2):
    s = next(x for x in yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())["jobs"]["prep"]["steps"] if x.get("id") == "may")
    text = (ROOT / ".github/workflows/autopilot.yml").read_text()
    assert "^def no_round_waits" in text
    queue_expr = s["env"]["QUEUE"].strip()[3:-2].strip()
    files = {".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=AUTOPILOT).replace(
                 "# def no_round_waits", "def no_round_waits(): pass\ndef model_limit(): pass"),
             ".dx-central/scripts/autonomy.py": HELPER.format(name="autonomy.py", body="print(json.dumps({'autopilot-rounds': 3}))"),
             ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body="print('match' if sys.argv[1] == 'verify-prd' else '')")}
    return run(s, tmp_path, central=False, files=files, stubs={"gh": 'case "$*" in *"--json labels"*) echo false ;; esac'},
               exprs={queue_expr: str(evaluate(queue_expr, {"github.event_name": "pull_request", "github.event.action": "synchronize"})).lower(),
                      "inputs.mode": "fix", "steps.what.outputs.mode": "fix", "steps.what.outputs.issue": "7", "steps.what.outputs.pr": "9",
                      "steps.what.outputs.round": str(round_), "github.event.pull_request.head.sha": SHA},
               env={"RECEIPTS_FIXTURE": str(fx), "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot"})


def test_c1_a_review_refused_for_the_limit_waits_with_no_round_and_no_needs_human(tmp_path, fx):
    ap = load()
    need(ap, "model_limit", "BOT_WAITS")
    reset = next_seven_utc()
    ran = verdict_step(tmp_path / "review", fx, execution_file(tmp_path / "review-log.json"))
    assert ran.code == 1, "nothing merges on a review that never ran"
    assert "no structured verdict" not in ran.stdout + ran.stderr, ran.stdout
    assert not [c for c in ran.calls if any("risk:high" in str(a) or "complexity:high" in str(a) for a in c)], ran.calls
    board, intact = ap.board_state("o/r", 9, "pr")
    assert intact
    limited = board.get("model_limited")
    assert isinstance(limited, dict), board
    assert (limited.get("reset"), limited.get("job"), str(limited.get("run")), limited.get("head")) == (reset, "review", "100", SHA)
    comments = [c for c in ran.calls if c[:3] == ["gh", "pr", "comment"]]
    assert len(comments) == 1, ran.calls
    body = comments[0][comments[0].index("--body") + 1]
    when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(reset))
    assert "waits for the model's usage limit until " + when in body and "@" not in body.replace(BOT, ""), body

    # The fix round that failed review starts: no round, nothing for a person.
    for n, round_ in enumerate((2, 9)):
        gate = may_step(tmp_path / f"may{n}", fx, round_)
        assert gate.code == 0, gate.stdout + gate.stderr
        assert gate.output.get("go") == "false"
        assert ["autopilot.py", "model-wait"] in gate.calls, gate.calls
        assert ["autopilot.py", "rounds-spent"] not in gate.calls
        assert not [c for c in gate.calls if c[0] == "gh" and ("needs-human" in c or "comment" in c)], gate.calls
    board, _ = ap.board_state("o/r", 9, "pr")
    assert "model" in json.dumps(board.get("waits") or {}), board

    # The board says it waits for the model's limit, until when, mentioning nobody.
    got = ap.next_step({"issue": {"state": "OPEN", "labels": ["accepted"]}, "lane": "human-issue",
                        "pr": {"number": 9, "author_is_bot": True, "draft": False, "labels": ["autopilot"], "head": SHA,
                               "model_limited": limited}})
    assert (got["action"], got["for"]) == ("wait", "model"), got
    assert when in got["why"] and "@" not in got["why"] + str(got.get("who")), got
    assert "model" in ap.BOT_WAITS
