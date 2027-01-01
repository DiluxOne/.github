"""#2030 C3: in a repository at `decision-engine: table`, an `accepted` whose
adder could not be read stays on. The guard that could not read them takes
nothing off, nothing starts, and nothing of the issue merges; the hourly sweep
reads the adder again, and goes on from what it reads. In any other
repository the two guards do what they did."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_github import board_comment, issue, pull, review_comment, seals, sha  # noqa: E402
from test_table_one_step import BODY, REPO, Item  # noqa: E402

NEW = "2026-12-31T12:00:00Z"  # when the label was added: as the tests' clock begins


# --- the two guards, as their jobs run them ------------------------------------------

def guard(tmp_path, name, engine, rc, said="?", **env):
    """(what it wrote to GITHUB_OUTPUT, its calls): deciders.py ends with RC,
    settings.py says ENGINE, and step_run.py gives the table's step."""
    (tmp_path / "bin").mkdir(parents=True)
    calls, out = tmp_path / "calls", tmp_path / "out"
    calls.touch(), out.touch()
    for stub, body in (("gh", 'case "$*" in *"/labels"*) echo accepted ;; esac'),
                       ("python3", f'case "$*" in\n  *deciders.py*) echo "{said}"; exit {rc} ;;\n  *settings.py*) echo {engine} ;;\n'
                                   f'  *step_run.py*) echo \'{{"step": "wait", "done": false, "reason": "x"}}\' ;;\nesac')):
        (tmp_path / "bin" / stub).write_text(f'#!/usr/bin/env bash\necho "{stub} $*" >> "{calls}"\n{body}\n', encoding="utf-8")
        (tmp_path / "bin" / stub).chmod(0o755)
    ran = subprocess.run(["bash", str(ROOT / "scripts" / name)], capture_output=True, text=True, env={
        "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "GITHUB_OUTPUT": str(out), "GITHUB_REPOSITORY": REPO, "NUMBER": "1", "LABEL": "accepted", "SENDER": "eve", **env})
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return out.read_text(encoding="utf-8").split(), calls.read_text(encoding="utf-8").splitlines()


def off(calls):
    return [c for c in calls if "--remove-label" in c or "issue comment" in c]


@pytest.mark.parametrize("rc", [1, 2])
@pytest.mark.parametrize("after", ["", "true"])
def test_c3_a_refusal_of_the_acceptances_guard_is_the_tables_step(tmp_path, rc, after):
    out, calls = guard(tmp_path, "accept-guard.sh", "table", rc, AFTER=after)
    assert out == ["refused=true"], "nothing is checked nor sealed"
    assert off(calls) == [], "the label came off"
    assert [c for c in calls if "step_run.py" in c] == [f"python3 .dx-central/scripts/step_run.py run {REPO} 1 --at guard"]


def test_c3_a_decider_still_passes_and_a_limit_is_still_read_again(tmp_path):
    out, calls = guard(tmp_path / "a", "accept-guard.sh", "table", 0)
    assert out == ["passed=true"] and not [c for c in calls if "step_run.py" in c]
    out, calls = guard(tmp_path / "b", "accept-guard.sh", "table", 3, "rate_limited=1700000000")
    assert out == ["reset=1700000000"] and off(calls) == []
    out, calls = guard(tmp_path / "c", "accept-guard.sh", "table", 3, "rate_limited=1700000000", AFTER="true")
    assert out == ["refused=true"] and off(calls) == []


@pytest.mark.parametrize("how", [{"rc": 2}, {"rc": 3, "said": "limited"}, {"rc": 3, "said": "rate_limited=1700000000", "AFTER": "true"}, {"rc": 0, "UNVERIFIED": "true"}])
def test_c3_the_steering_guard_keeps_it_and_starts_nothing(tmp_path, how):
    out, calls = guard(tmp_path, "steer-guard.sh", "table", **how)
    assert out == ["ok=false"] and off(calls) == []


@pytest.mark.parametrize("label", ["autopilot:continue", "expedite"])
def test_c3_any_other_label_it_could_not_verify_comes_off_as_before(tmp_path, label):
    out, calls = guard(tmp_path, "steer-guard.sh", "table", 0, LABEL=label, UNVERIFIED="true")
    assert out == ["ok=false"] and len(off(calls)) == 2


@pytest.mark.parametrize("engine", ["today", "compare"])
def test_c3_elsewhere_both_take_it_off_as_before(tmp_path, engine):
    out, calls = guard(tmp_path / "a", "accept-guard.sh", engine, 2)
    assert out == ["refused=true"] and len(off(calls)) == 2 and not [c for c in calls if "step_run.py" in c]
    out, calls = guard(tmp_path / "b", "steer-guard.sh", engine, 0, UNVERIFIED="true")
    assert out == ["ok=false"] and len(off(calls)) == 2


@pytest.mark.parametrize("name", ["accept-guard.sh", "steer-guard.sh"])
def test_c3_their_self_tests_pass(name):
    ran = subprocess.run(["bash", str(ROOT / "scripts" / name), "--test"], capture_output=True, text=True)
    assert ran.returncode == 0, ran.stdout + ran.stderr


# --- what the guard's step does ----------------------------------------------------------

def world(monkeypatch, *pulls, by="boss", labels=("accepted",), sealed=True, body=BODY, unread=True, **more):
    one = issue(1, labels=list(labels), body=body, events=[{"on": True, "label": "accepted", "by": by, "at": NEW}])
    item = Item(monkeypatch, one, pulls, seals=seals(1, BODY) if sealed else {}, **more)
    if unread:
        item.fake.fail("collaborators", "refused")
    return item


def test_c3_the_guard_keeps_the_label_when_the_adder_could_not_be_read(monkeypatch):
    item = world(monkeypatch, sealed=False)
    said = item.run(at="guard")
    assert (said["step"], said["done"]) == ("wait", False) and "accepted_by_decider" in said["reason"]
    assert item.fake.labels(REPO, 1) == ["accepted"] and item.fake.item(REPO, 1)["comments"] == [], "the sweep has it: nothing is written"


def test_c3_the_guard_takes_it_off_when_they_do_not_decide(monkeypatch):
    item = world(monkeypatch, by="eve", sealed=False, unread=False)
    said = item.run(at="guard")
    assert (said["step"], said["done"]) == ("unaccept", True) and item.fake.labels(REPO, 1) == []
    assert "does not decide here" in item.fake.item(REPO, 1)["comments"][-1]["body"]


def test_c3_an_acceptance_again_keeps_it_until_its_own_job_could_seal(monkeypatch):
    """The last seal is of another text, and who accepted this one decides."""
    item = world(monkeypatch, body="### Problem\n\nanother\n", unread=False)
    for more in ({"at": "guard"}, {}):
        said = item.run(**more)
        assert (said["step"], said["done"]) == ("unaccept", False) and "not now" in said["reason"], said
    assert item.fake.labels(REPO, 1) == ["accepted"] and item.key == {}
    assert item.run(after=125)["done"] is True and item.fake.labels(REPO, 1) == []


@pytest.mark.parametrize("step", ["start", "seal"])
def test_c3_the_guards_token_carries_no_other_step(monkeypatch, step):
    item = world(monkeypatch, sealed=step == "start", unread=False)
    said = item.run(after=125, at="guard")
    assert (said["step"], said["done"]) == (step, False) and "left to the sweep" in said["reason"]
    assert item.asked == item.done == [] and item.key == {}, "it is not claimed, nor counted as a try"


# --- nothing starts, nothing merges, and a later sweep reads it again ---------------------

def test_c3_nothing_starts_until_it_is_read_then_the_sweep_seals_and_starts(monkeypatch, capsys):
    item = world(monkeypatch, sealed=False)
    for after in (0, 60, 600):
        assert item.sweep(after) == 0
        assert item.asked == item.done == [] and item.fake.labels(REPO, 1) == ["accepted"]
    assert f"{REPO}#1: wait: `accepted_by_decider` could not be told" in capsys.readouterr().out
    assert not [c for c in item.fake.item(REPO, 1)["comments"] if "asks a person" in c["body"]], "nobody is asked while it is not read"
    item.fake.fail("collaborators", None)
    assert item.sweep(660) == 0 and item.done == [("seal", 1)] and item.asked == []
    item.fake.world[REPO]["seals"].update(seals(1, BODY))
    assert item.sweep(720) == 0 and item.asked == [(1, {})]


def test_c3_a_later_sweep_takes_it_off_when_they_do_not_decide(monkeypatch):
    item = world(monkeypatch, by="eve", sealed=False)
    assert item.sweep() == 0 and item.fake.labels(REPO, 1) == ["accepted"]
    item.fake.fail("collaborators", None)
    assert item.sweep(60) == 0 and item.fake.labels(REPO, 1) == [] and item.asked == item.done == []


GREEN = {"labels": ["autopilot"], "closes": [1], "comments": [review_comment(sha(2)), board_comment({"decision": "merge", "decision_head": sha(2)}, "PullRequest")]}
MERGED = [("credits.py", "body", "2"), ("merge-method.py", "merge", "2")]


def test_c3_nothing_of_it_merges_until_it_is_read(monkeypatch):
    item = world(monkeypatch, pull(2, **GREEN))
    for call in (lambda: item.run(number=2), lambda: item.run(number=2, at="merge-decision"), lambda: item.run(number=2, at="review-end")):
        said = call()
        assert (said["step"], said["done"]) == ("wait", False) and "`issue_accepted` could not be told" in said["reason"], said
    assert item.sweep(60) == 0 and item.done == [] and item.fake.board(REPO, 2)["steps"]["step"] == "wait", "no try is counted"
    item.fake.fail("collaborators", None)
    assert item.sweep(120) == 0 and item.done == MERGED


@pytest.mark.parametrize("labels,by", [((), "boss"), (("accepted",), "eve")])
def test_c3_nor_of_one_nobody_who_decides_accepted(monkeypatch, labels, by):
    item = world(monkeypatch, pull(2, **GREEN), labels=labels, by=by, unread=False)
    for after in (0, 50000):
        said = item.run(after=after, number=2)
        assert (said["step"], said["done"]) == ("wait", False) and "not accepted" in said["reason"] and item.done == []


@pytest.mark.parametrize("more", [{"comments": [review_comment(sha(2), blocking=True)]}, {"queued": "2026-12-31T12:00:00Z", "comments": []}, {"merge_state": "BEHIND"}])
def test_c3_no_round_no_question_and_no_new_head_of_it_either(monkeypatch, more):
    item = world(monkeypatch, pull(2, **{**GREEN, **more}))
    for after in (0, 200, 50000):
        said = item.run(after=after, number=2)
        assert (said["step"], said["done"]) == ("wait", False) and "issue_accepted" in said["reason"]
    assert item.asked == item.acts == item.done == []
    assert not [c for c in item.fake.item(REPO, 2)["comments"] if "asks a person" in c["body"]] and "needs-human" not in item.fake.labels(REPO, 2)


@pytest.mark.parametrize("unread,says", [(True, "could not be read"), (False, "not accepted")])
def test_c3_nor_what_the_table_tries_before_it_asks_for_the_acceptance(monkeypatch, unread, says):
    """A round that stood still comes first in the table: its start waits all the same."""
    stood = board_comment({"round_running": {"at": "2026-12-31T08:00:00Z", "url": "u"}}, "PullRequest")
    item = world(monkeypatch, pull(2, **{**GREEN, "comments": [stood]}), by="boss" if unread else "eve", unread=unread)
    said = item.run(number=2)
    assert (said["step"], said["done"]) == ("start", False) and "not now" in said["reason"] and "issue #1" in said["reason"] and says in said["reason"], said
    assert item.asked == [] and item.fake.board(REPO, 2).get("steps") is None, "no try is counted"


def test_c3_one_that_is_for_no_issue_never_merges_and_a_person_hears_of_it(monkeypatch):
    item = world(monkeypatch, pull(2, **{**GREEN, "closes": []}), unread=False)
    for after in (0, 60, 120):
        said = item.run(after=after, number=2)
        assert (said["step"], said["done"]) == ("wait", False) and "no issue it is for" in said["reason"]
    assert item.run(after=180, number=2)["step"] == "ask" and item.done == []


def test_c3_the_guard_says_the_step_as_json(monkeypatch, capsys):
    item = world(monkeypatch, sealed=False)
    monkeypatch.setattr(item.mod.settings, "decision_engine", lambda repo: "table")
    monkeypatch.setattr(item.mod.facts_mod, "run_gh", item.gh)
    monkeypatch.setattr(item.mod, "engine_ref", lambda: "e")
    assert item.mod.main(["run", REPO, "1", "--at", "guard"]) == 0
    assert json.loads(capsys.readouterr().out)["step"] == "wait"
    assert item.mod.main(["run", REPO, "1", "--at", "anywhere"]) == item.mod.main(["run", REPO, "1", "--at"]) == 2
