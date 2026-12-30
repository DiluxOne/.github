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


def gate(tmp_path, queue=True, mode="fix", swept=False, checks=False, **keys):
    """The step `may` for the next round of #9, KEYS on its board: a drop of
    the merge queue on a failed check, or (QUEUE false) a blocking review or,
    with CHECKS, a check that failed at its head."""
    write(tmp_path, **keys)
    engine = helper("autopilot.py", {"lane": ("human-issue", 0), "checks-failed": ("", 0 if checks else 1), "superseded": ("no newer run", 1),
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


QUEUE_EXPR = "(github.event_name == 'pull_request' && github.event.action == 'dequeued') || steps.what.outputs.queue == 'true'"


def count(tmp_path, queue=True, mode="fix", swept=False, **keys):
    """The count step for the next round of #9, KEYS on its board: started by
    the drop itself (`dequeued`), by the sweep's continue (SWEPT), or, with
    QUEUE false, by a review that blocks. Returns the board after it."""
    write(tmp_path, **keys)
    ctx = {"github.event_name": "pull_request" if queue and not swept else "issues",
           "github.event.action": "dequeued" if queue and not swept else "labeled", "steps.what.outputs.queue": "true" if queue and swept else ""}
    exprs = {QUEUE_EXPR: str(bool(steps.evaluate(QUEUE_EXPR, ctx))).lower(), "inputs.mode": mode, "steps.what.outputs.issue": "7",
             "steps.what.outputs.pr": "9", "steps.what.outputs.round": str(keys.get("rounds", 0) + 1),
             "steps.what.outputs.runs": str(len(keys.get("runs", [])) + 1)}
    ran = steps.run(steps.step("autopilot.yml", "Count the round or the run", job="prep"), tmp_path / "count", exprs=exprs,
                    env={**BOT, "RECEIPTS_FIXTURE": str(tmp_path / "fx")})
    assert ran.code == 0, ran.stdout + ran.stderr
    return board(tmp_path)


def test_c2_the_round_that_answers_a_drop_leaves_the_fix_rounds_as_they_were(tmp_path):
    after = count(tmp_path, rounds=3, runs=ran_of(1))
    assert after["rounds"] == 3, after
    assert after["queue_rounds"] == 1 and after["round_running"]


def test_c2_a_second_drop_adds_to_the_first(tmp_path):
    after = count(tmp_path, rounds=3, queue_rounds=1, runs=ran_of(1))
    assert (after["rounds"], after["queue_rounds"]) == (3, 2), after


def test_c2_the_third_drop_takes_a_fix_round_while_one_is_left(tmp_path):
    assert gate(tmp_path, rounds=3, queue_rounds=2, runs=ran_of(1)).output["go"] == "true"
    after = count(tmp_path, rounds=3, queue_rounds=2, runs=ran_of(1))
    assert (after["rounds"], after["queue_rounds"]) == (4, 2), after


def test_c2_a_round_for_a_review_counts_as_a_fix_round(tmp_path):
    after = count(tmp_path, queue=False, rounds=3, runs=ran_of(1))
    assert after["rounds"] == 4 and "queue_rounds" not in after, after


def test_c3_with_both_spent_no_round_starts_and_the_stop_says_so(tmp_path):
    ran = gate(tmp_path, rounds=rounds(), queue_rounds=2, runs=ran_of(1))
    assert ran.output["go"] == "false" and needs_human(ran)
    [said] = comments(ran)
    assert said.startswith("<!-- dx-autopilot-cap -->\nThe autopilot spent its 5 rounds"), said
    assert "its 2 rounds for the merge queue's drops" in said and "its checks still fail" in said, said
    assert "/autopilot more" in said
    assert ["stop-record", "rounds"] in ran.of("autopilot.py")


def test_c3_a_stop_for_a_review_or_with_one_left_says_nothing_of_the_drops(tmp_path):
    [said] = comments(gate(tmp_path / "review", queue=False, rounds=rounds(), queue_rounds=2, runs=ran_of(1)))
    assert "merge queue" not in said and "the review still blocks" in said, said
    # Its runs are what is spent: a round for a drop was left.
    [said] = comments(gate(tmp_path / "runs", rounds=rounds(), queue_rounds=1, runs=ran_of(5)))
    assert "merge queue" not in said, said


def waits(state, *labels):
    receipts = autopilot._receipts()
    text = receipts.BOARD + receipts.state_block(state)
    pr = {"__typename": "PullRequest", "number": 9, "url": "https://github.com/o/r/pull/9", "author": {"login": "dilux-bot"},
          "labels": {"nodes": [{"name": n} for n in ("autopilot", *labels)]}, "repository": {"nameWithOwner": "o/r"},
          "comments": {"totalCount": 1, "nodes": [{"author": {"login": "dilux-bot"}, "body": text}]},
          "commits": {"nodes": [{"commit": {"oid": "a" * 40, "statusCheckRollup": {"state": "SUCCESS", "contexts": {"nodes": []}}}}]}}
    return waiting.waits_of(pr, ["boss"])["what"]


def test_c3_the_board_says_the_rounds_for_the_drops_are_spent_too():
    said = "its 2 rounds for the merge queue's drops are spent as well"
    spent = {"rounds": rounds(), "stop_kind": "rounds"}
    assert said in waits({**spent, "queue_rounds": 2}, "needs-human")
    assert "merge queue" not in waits({**spent, "queue_rounds": 1}, "needs-human")
    # A stop for something else, whatever its rounds.
    assert "merge queue" not in waits({**spent, "stop_kind": "agent", "queue_rounds": 2}, "needs-human")


@pytest.mark.parametrize("failed", ["its review", "a check at its head"])
def test_c4_a_round_left_for_the_drops_is_none_for_anything_else(tmp_path, failed):
    """Beside test_autopilot_rounds.py's test_no_sixth_round, kept as it was:
    the same stop, with the board's two rounds for the drops not used."""
    ran = gate(tmp_path, queue=False, checks=failed != "its review", rounds=rounds(), queue_rounds=0, runs=ran_of(1))
    assert ran.output["go"] == "false" and needs_human(ran)
    [said] = comments(ran)
    assert ("its checks still fail" if failed != "its review" else "the review still blocks") in said, said
    assert ["queue-round"] not in ran.of("autopilot.py")


# The sweep's continue (`queue_fix`, #1706) and the drop's own run.
BOTH = [("fix", False), ("continue", True)]


@pytest.mark.parametrize("before, after", [((3, 0), (3, 1)), ((3, 2), (4, 2)), ((5, 1), (5, 2))])
def test_c5_the_sweeps_round_counts_as_the_drops_own(tmp_path, before, after):
    got = []
    for mode, swept in BOTH:
        st = count(tmp_path / mode, mode=mode, swept=swept, rounds=before[0], queue_rounds=before[1], runs=ran_of(1))
        got.append((st["rounds"], st["queue_rounds"]))
    assert got == [after, after]


@pytest.mark.parametrize("queue_rounds, go", [(1, "true"), (2, "false")])
def test_c5_the_sweeps_round_passes_the_same_gate(tmp_path, queue_rounds, go):
    for mode, swept in BOTH:
        ran = gate(tmp_path / mode, mode=mode, swept=swept, rounds=rounds(), queue_rounds=queue_rounds, runs=ran_of(1))
        assert ran.output["go"] == go and needs_human(ran) is (go == "false"), (mode, ran.stdout + ran.stderr)


def test_c5_a_continue_that_answers_no_drop_counts_a_run_alone(tmp_path):
    st = count(tmp_path, queue=False, mode="continue", rounds=3, runs=ran_of(1))
    assert st["rounds"] == 3 and "queue_rounds" not in st and len(st["runs"]) == 2, st


@pytest.mark.parametrize("mode, swept", BOTH)
def test_c6_the_round_that_answers_a_drop_counts_against_the_runs(tmp_path, mode, swept):
    st = count(tmp_path, mode=mode, swept=swept, rounds=5, runs=ran_of(2))
    assert autopilot.run_numbers(st) == (4, 3), st


def test_c6_past_the_cap_of_runs_no_round_starts_for_the_drop(tmp_path):
    cap = autopilot.autonomy.policy_in_force()["autopilot-runs"]
    ran = gate(tmp_path, rounds=rounds(), runs=ran_of(cap))
    assert ran.output["go"] == "false" and needs_human(ran)
    # `/autopilot more` raises that cap (#856), and the round starts.
    more = gate(tmp_path / "more", rounds=rounds(), runs=ran_of(cap), extensions=[{"by": "boss", "at": "2026-12-12T17:33:15Z", "comment": "u"}])
    assert more.output["go"] == "true"


def test_c6_a_round_for_a_review_counts_no_run_as_before(tmp_path):
    assert len(count(tmp_path, queue=False, rounds=3, runs=ran_of(1))["runs"]) == 1


def test_c6_a_drops_round_the_model_refused_is_not_counted(tmp_path, monkeypatch):
    """The model's usage limit refused its agent (#1330): it never ran."""
    after = count(tmp_path, rounds=3, queue_rounds=1, runs=ran_of(1))
    wrote = {}
    monkeypatch.setattr(autopilot, "board_state", lambda *_: (after, True))
    monkeypatch.setattr(autopilot, "set_board", lambda *_, **keys: wrote.update(keys))
    monkeypatch.setenv("RUNS", "2")
    monkeypatch.setenv("ROUND", "4")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    autopilot.model_limited_end("o/r", 7, 9, "fix", 4102444800)
    assert wrote.get("queue_rounds") == 1 and "rounds" not in wrote, wrote
    assert [r["free"] for r in wrote["runs"]] == [False, True], wrote
