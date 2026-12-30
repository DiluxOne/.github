"""#1736: a finished pull request the merge queue dropped only because `main`
moved waited for a person once its fix rounds were spent. A round that answers
a drop now counts apart (`queue_rounds` on the pull request's board), at most
`autopilot-queue-rounds` of them. The step `may` and the count step run as
written, the board in the receipts' fixture, gh stood in; the engine's
subcommands these criteria are about run for real."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402
from test_autopilot_rounds import helper, needs_human, rounds  # noqa: E402

sys.path.insert(0, str(steps.ROOT / "scripts"))
import autopilot  # noqa: E402
import waiting  # noqa: E402

BOT = {"DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]", "DX_AUTOPILOT": ""}


def write(tmp_path, **keys):
    """KEYS on the board of pull request #9."""
    (tmp_path / "fx").mkdir(parents=True, exist_ok=True)
    env = {**BOT, "RECEIPTS_FIXTURE": str(tmp_path / "fx"), "KEYS": json.dumps(keys)}
    script = ('import json, os, subprocess, sys\n'
              'args = [f"{k}={json.dumps(v)}" for k, v in json.loads(os.environ["KEYS"]).items()]\n'
              'sys.exit(subprocess.run([sys.executable, ".dx-central/scripts/receipts.py", "state", "set", *args]).returncode)\n')
    ran = steps.run({"run": f"ITEM=pr NUMBER=9 python3 - <<'PY'\n{script}PY\n"}, tmp_path / "set", env=env)
    assert ran.code == 0, ran.stdout + ran.stderr


def board(tmp_path):
    text = (tmp_path / "fx" / "comments" / "9" / "board.md").read_text(encoding="utf-8")
    return json.loads(re.search(r"<!-- dx-state v1 (.*?) -->", text, re.S).group(1))


def ran_of(n):
    return [{"n": i, "free": False} for i in range(1, n + 1)]


def gate(tmp_path, queue=True, mode="fix", swept=False, **keys):
    """The step `may` for the next round of #9, KEYS on its board: a drop of
    the merge queue on a failed check, or (QUEUE false) a blocking review."""
    write(tmp_path, **keys)
    engine = helper("autopilot.py", {"lane": ("human-issue", 0), "checks-failed": ("", 1), "superseded": ("no newer run", 1),
                                     "main-red": ("not on main", 1), "queue-step": ('{"action": "queue", "as": "fix"}', 0),
                                     "queue-failed": ("Plugin tests (u)", 0)}, real=("queue-round", "rounds-spent"))
    files = {
        # Its real subcommand runs only in an engine that has it.
        ".dx-central/scripts/autopilot.py": engine + ("\ndef queue_round():\n    pass\n" if hasattr(autopilot, "queue_round") else ""),
        ".dx-central/scripts/receipts.py": helper("receipts.py", {"verify-prd": ("match", 0)}),
        ".dx-central/scripts/autonomy.py": helper("autonomy.py", {"policy": (json.dumps({"autopilot-rounds": rounds()}), 0)}),
    }
    ran = steps.run(steps.step("autopilot.yml", "may", job="prep"), tmp_path / "may", central=False, files=files,
                    stubs={"gh": 'case "$*" in "pr view"*"--json labels"*) echo false ;; esac\n'},
                    env={**BOT, "MODE": mode, "AS": "fix", "ISSUE": "7", "PR": "9", "ROUND": str(keys.get("rounds", 0) + 1),
                         "QUEUE": "true" if queue else "false", "SWEPT_QUEUE": "true" if swept else "", "RUN_HEAD": "",
                         "RECEIPTS_FIXTURE": str(tmp_path / "fx")})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def comments(ran):
    return [c[-1] for c in ran.of("gh") if c[:3] == ["pr", "comment", "9"]]


def test_c1_a_drop_past_the_fix_rounds_starts_its_round_and_asks_nobody(tmp_path):
    ran = gate(tmp_path, rounds=rounds(), runs=ran_of(1))
    assert ran.output["go"] == "true", ran.stdout + ran.stderr
    assert not needs_human(ran) and not comments(ran)
    # It reads that failure: the failed check of its last merge group.
    assert ["queue-failed"] in ran.of("autopilot.py")


def test_c1_its_agent_reads_the_drops_log_and_no_round_6_of_5():
    said = autopilot.prompt_fix("o/r", 9, rounds() + 1, rounds(), queue=True)
    assert ".dx-io/queue.md" in said
    assert f"round {rounds() + 1} of {rounds()}" not in said, said[:400]
    assert f"round 2 of {rounds()}" in autopilot.prompt_fix("o/r", 9, 2, rounds(), queue=True)


def test_c1_next_step_answers_the_queues_round_while_one_is_left():
    def step(queue_rounds, **pr):
        return autopilot.next_step({"issue": {}, "lane": "x", "round": 6, "rounds": 5, "runs": 1, "cap": 5, "queue_cap": 2,
                                    "pr": {"author_is_bot": True, "draft": False, "head": "h", "queue_rounds": queue_rounds, **pr}})
    dropped = {"dequeued": True, "queue_failed": True}
    assert step(1, **dropped)["action"] == "queue"
    assert step(2, **dropped)["action"] == "wait"
    # A check at its own head, or its review, has the fix rounds alone.
    assert step(0, checks_failed=True)["action"] == "wait"


def test_c1_the_policy_gives_two_rounds_beside_the_fix_rounds():
    policy = autopilot.autonomy.load(str(steps.ROOT / "policy" / "autonomy.yml"))
    assert policy.get("autopilot-queue-rounds") == 2
    assert autopilot.autonomy.problems(policy) == []
    assert autopilot.autonomy.problems({**policy, "autopilot-queue-rounds": 0}) == []
    for wrong in (-1, True, "2"):
        assert autopilot.autonomy.problems({**policy, "autopilot-queue-rounds": wrong}), wrong
