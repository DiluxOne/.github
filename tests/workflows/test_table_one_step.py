"""#2029 C7 and C13: scripts/step_run.py carries out the table's step. A step
that was taken three times for the same facts asks a person, once, with what
was tried. Of two events of one item at once, one step is carried out; and a
decision whose head has moved carries out none. #2030: what no fact says and
still holds a step back, the jobs that call it from the pull request's own
pipeline, and the hourly sweep over a whole repository."""
import copy
import datetime
import functools
import importlib.util
import inspect
import json
import re
import sys
import threading
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_github import FakeGitHub, board_comment, comment, issue, pull, repository, review_comment, seals, sha  # noqa: E402

REPO, BODY, ENGINE = "o/r", "### Problem\n\nx\n", "e" * 40
START = datetime.datetime(2026, 12, 31, 12, tzinfo=datetime.timezone.utc)
KEY = {"step", "head", "engine", "facts", "times", "at", "by", "asked"}


@functools.lru_cache(maxsize=1)
def step_run():
    assert (ROOT / "scripts/step_run.py").exists(), "scripts/step_run.py is not there: nothing carries out the table's step"
    spec = importlib.util.spec_from_file_location("step_run_one", ROOT / "scripts/step_run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "run_item"), "step_run.py has no run_item(): it carries out nothing"
    return mod


@functools.lru_cache(maxsize=1)
def autopilot():
    sys.path.insert(0, str(ROOT / "scripts"))
    import autopilot as found
    return found


class Item:
    """An item of a GitHub that is a world in memory, and what is done to it:
    `acts` holds each update of a branch, with the head it is tied to;
    `asked` each continue, [(issue, what goes on its board)], `done` each
    other carrier of autopilot.py and of the engine's scripts. `busy` and
    `in_use` are the autopilot runs of the issue, and of the repository."""

    def __init__(self, monkeypatch, item, others=(), **more):
        self.mod, self.number, self.acts, self.refuse, self.lock = step_run(), item["number"], [], set(), threading.RLock()
        self.asked, self.done, self.busy, self.in_use, self.now = [], [], [], 0, START
        self.fake = FakeGitHub({REPO: repository(items=[item, *others], **more)})
        monkeypatch.setattr(self.mod.receipts, "gh", lambda *args, data=None: json.loads(self.gh(["api", *args])))
        monkeypatch.setattr(self.mod.receipts, "bot_comments", lambda repo, n: [
            (c["id"], c["body"]) for c in json.loads(self.gh(["api", f"repos/{repo}/issues/{n}/comments"])) if c["user"]["type"] == "Bot"])
        monkeypatch.setattr(self.mod.receipts, "item_labels", lambda repo, n: self.fake.labels(repo, n))
        # Not the checkout's: a tree with no git, as Test first's, has none.
        monkeypatch.setattr(self.mod.facts_mod, "engine_commit", lambda: ENGINE)
        monkeypatch.setattr(self.mod, "script", lambda name, args, env: self.done.append((name, args[0], env["PR"])) or "a body")
        for name in ("DX_AUTOPILOT", "ORG_IN_USE", "GITHUB_RUN_ID", "REPO_AUTONOMY", "ORG_AUTONOMY"):
            monkeypatch.delenv(name, raising=False)
        real, said = autopilot(), lambda name, answer: lambda repo, n, *args, **more: self.done.append((name, n)) or answer
        self.ap = types.SimpleNamespace(
            **{n: getattr(real, n) for n in ("AI_LINE", "inline_text", "org", "split_has_parts", "capacity_applies", "capacity_in_force", "capacity_wait", "infra_retries_of",
                                             "INFRA_RETRIES", "MODEL_WHO", "stop_over", "SETUP_KEYS", "engine_repo", "SECOND_MISSING")},
            gh=lambda *args, **more: self.gh(list(args)), ask_continue=self.ask_continue, runs_busy=lambda repo, n: self.busy, autopilot_runs_in_use=lambda repo: self.in_use,
            pr_json=lambda *args: {"body": "x", "baseRefName": "main"}, board_state=lambda repo, n, kind="issue": (self.fake.board(repo, n), True),
            set_board=lambda repo, n, kind="issue", **keys: self.fake.set_board(repo, n, **keys), rereview_apply=said("review", True), decision_redo=said("decide", ("rerun", "7")),
            seal_recover=said("seal", (True, "sealed")), blockers=lambda repo, n: [], rereview_run=lambda *args: True, too_old_start=said("a new head", ("empty-commit", "x")),
            remove_needs_human=self.free, accepted_waits_stale=lambda repo, n, one: self.fake.set_board(repo, n, waits=None))
        monkeypatch.setattr(self.mod, "autopilot", lambda: self.ap)

    def ask_continue(self, repo, number, **board):
        self.asked.append((number, board))
        # Off first, as it does: the label is as old as the last time it was asked.
        self.fake.set_label(repo, number, self.mod.facts_mod.CONTINUE, on=False)
        self.fake.set_label(repo, number, self.mod.facts_mod.CONTINUE, by="dilux-bot[bot]", when=self.mod.facts_mod.stamp(self.now))

    def free(self, repo, number):
        self.fake.set_label(repo, number, "needs-human", on=False)
        return ""

    def stop(self, number, by="dilux-bot[bot]", when="2026-12-31T09:00:00Z"):
        """`needs-human` on, as the engine's stop, or a person, adds it."""
        self.fake.set_label(REPO, number, "needs-human", by=by, when=when)

    def gh(self, args, input=None):
        with self.lock:
            if any(str(a).endswith("/update-branch") for a in args):
                self.acts.append(args[-1])
                if "update" in self.refuse:
                    raise RuntimeError("gh: Validation Failed (HTTP 422)")
                return "{}"
            if "comment" in self.refuse and any(str(a).startswith("body=<!-- dx-step-ask") for a in args):
                raise RuntimeError("gh: Bad Gateway (HTTP 502)")
            return self.fake.gh(args, input)

    def run(self, after=0, engine=ENGINE, nap=lambda seconds: None, number=None, **more):
        """The command, AFTER so many minutes."""
        self.now = START + datetime.timedelta(minutes=after)
        assert set(more) <= set(inspect.signature(self.mod.run_item).parameters), f"run_item() takes no {sorted(more)}"
        return self.mod.run_item(REPO, number or self.number, self.gh, self.now, engine, nap=nap, **more)

    def sweep(self, after=0):
        """(exit code of the hourly sweep, AFTER so many minutes.)"""
        self.now = START + datetime.timedelta(minutes=after)
        assert hasattr(self.mod, "sweep"), "step_run.py has no sweep(): the hourly sweep carries out nothing"
        return self.mod.sweep(REPO, self.gh, lambda: self.now, ENGINE, nap=lambda seconds: None)

    def facts(self, after=0):
        return self.mod.as_the_key(self.mod.facts_mod.read_item(REPO, self.number, self.gh, START + datetime.timedelta(minutes=after)))

    @property
    def key(self):
        return self.fake.board(REPO, self.number).get("steps") or {}

    def put(self, step="update", times=3, after=0, **more):
        """The key as a run would have written it for the facts as they are."""
        facts = self.facts()
        key = {"step": step, "head": self.mod.head_of(facts), "engine": ENGINE, "facts": self.mod.step_table.digest(facts), "times": times,
               "at": self.mod.facts_mod.stamp(START + datetime.timedelta(minutes=after)), "by": None, "asked": None, **more}
        self.fake.set_board(REPO, self.number, steps=key)
        return key

    @property
    def questions(self):
        return [c["body"] for c in self.fake.item(REPO, self.number)["comments"] if c["body"].startswith("<!-- dx-step-ask")]


def mine(monkeypatch, **more):
    """A pull request of the autopilot's, for an issue a person accepted."""
    return Item(monkeypatch, pull(2, **{"labels": ["autopilot"], "closes": [1], **more}), [issue(1, labels=["accepted"])])


def behind(monkeypatch, **more):
    """A pull request whose step is `update`, tied to its head."""
    return mine(monkeypatch, merge_state="BEHIND", **more)


TIED = f"expected_head_sha={sha(2)}"


# --- C7 -------------------------------------------------------------------------------

def test_c7_a_step_that_was_carried_out_is_remembered_and_not_taken_again(monkeypatch):
    item = behind(monkeypatch, comments=[board_comment({"rounds": 2}, "PullRequest")])
    before = item.fake.item(REPO, 2)["comments"][0]["body"]
    said = item.run()
    assert (said["step"], said["done"]) == ("update", True) and set(said) == {"step", "done", "reason"} and "behind" in said["reason"]
    assert item.acts == [TIED]
    assert set(item.key) == KEY and (item.key["step"], item.key["head"], item.key["engine"], item.key["times"], item.key["asked"]) == ("update", sha(2), ENGINE, 1, None)
    assert item.key["by"] and item.key["at"] == "2026-12-31T12:00:00Z"
    # What else the board holds and shows is as it was.
    assert item.fake.board(REPO, 2)["rounds"] == 2 and len(item.fake.item(REPO, 2)["comments"]) == 1
    shown = functools.partial(item.mod.receipts.STATE_RE.sub, "")
    assert shown(item.fake.item(REPO, 2)["comments"][0]["body"]) == shown(before)
    key = item.key
    said = item.run(after=5)
    assert (said["step"], said["done"]) == ("wait", False) and item.acts == [TIED] and item.key == key


def test_c7_a_step_that_fails_three_times_asks_a_person_once_with_what_was_tried(monkeypatch):
    item = behind(monkeypatch)
    item.refuse.add("update")
    for n in (1, 2, 3):
        said = item.run(after=n)
        assert (said["step"], said["done"]) == ("update", False) and "422" in said["reason"], said
        # Since the first of those times, and no run has it now.
        assert (item.key["times"], item.key["by"], item.key["at"]) == (n, None, "2026-12-31T12:01:00Z")
    assert item.questions == []
    said = item.run(after=4)
    assert (said["step"], said["done"]) == ("ask", True) and len(item.acts) == 3
    assert len(item.questions) == 1 and facts_mod().NEEDS_HUMAN in item.fake.labels(REPO, 2)
    text = item.questions[0]
    assert "`update`: 3 times, since 2026-12-31T12:01:00Z" in text and "`merge_state`" in text and "behind" in text and text.endswith(autopilot().AI_LINE)
    # The label is a fact: while it is on, and once a person takes it off
    # with nothing else changed, nobody is asked again.
    for after in (5, 600, 100000):
        assert item.run(after=after)["step"] == "wait"
    item.fake.set_label(REPO, 2, "needs-human", on=False)
    for after in (100001, 200000):
        said = item.run(after=after)
        assert said["step"] == "wait" and "a person was asked" in said["reason"]
    assert len(item.questions) == 1 and len(item.acts) == 3


def facts_mod():
    return step_run().facts_mod


@pytest.mark.parametrize("by", [None, "another run"])
def test_c7_a_key_that_holds_three_asks_at_once_whoever_wrote_it(monkeypatch, by):
    item = behind(monkeypatch)
    item.put(by=by)
    said = item.run(after=1)
    assert (said["step"], said["done"]) == ("ask", True) and item.acts == [] and len(item.questions) == 1
    assert item.key["asked"] == item.key["facts"] and item.key["step"] == "ask"


@pytest.mark.parametrize("what", ["another head", "other facts", "a new engine"])
def test_c7_what_changed_counts_from_one_again(monkeypatch, what):
    item = behind(monkeypatch)
    item.put()
    engine = ENGINE
    if what == "another head":
        item.fake.item(REPO, 2)["head"] = sha(9)
    elif what == "other facts":
        item.fake.item(REPO, 2)["fork"] = True
    else:
        engine = "f" * 40
    said = item.run(after=1, engine=engine)
    assert (said["step"], said["done"]) == ("update", True), said
    assert (item.key["times"], item.key["at"], item.key["engine"]) == (1, "2026-12-31T12:01:00Z", engine) and item.questions == []
    assert item.acts == [f"expected_head_sha={sha(9)}" if what == "another head" else TIED]


@pytest.mark.parametrize("by", [None, "another run"])
@pytest.mark.parametrize("step", ["update", "ask"])
def test_c7_what_an_older_engine_tried_is_tried_again_and_nobody_is_asked_twice(monkeypatch, step, by):
    item = behind(monkeypatch)
    was = item.put(step=step, by=by, engine="f" * 40)
    if step == "ask":
        item.fake.set_board(REPO, 2, steps={**was, "asked": was["facts"]})
    said = item.run(after=1)
    assert (said["step"], said["done"]) == ("update", True) and item.acts == [TIED], said
    for after in (2, 50000):
        said = item.run(after=after)
        assert said["step"] in (("wait",) if step == "ask" or after == 2 else ("ask",)), said
    assert len(item.questions) == (0 if step == "ask" else 1)


def test_c7_a_question_that_could_not_be_written_was_not_asked(monkeypatch):
    item = behind(monkeypatch)
    was = item.put()
    item.refuse.add("comment")
    said = item.run(after=1)
    assert (said["step"], said["done"]) == ("ask", False) and item.key == was and "needs-human" not in item.fake.labels(REPO, 2)
    item.refuse.clear()
    assert item.run(after=2)["done"] is True and len(item.questions) == 1
    assert item.run(after=3)["step"] == "wait" and len(item.questions) == 1


def test_c7_a_label_that_could_not_be_added_asks_nobody_twice(monkeypatch):
    item = behind(monkeypatch)
    item.put()
    real = item.ap.gh

    def gh(*args, **more):
        if "--add-label" in args:
            raise RuntimeError("HTTP 502")
        return real(*args, **more)
    item.ap.gh = gh
    assert item.run(after=1)["done"] is True
    assert item.run(after=2)["step"] == "wait" and len(item.questions) == 1


def test_c7_the_question_names_every_step_of_the_tables_own(monkeypatch):
    """A review that blocks: a round, then the review again, then a person."""
    item = Item(monkeypatch, pull(2, labels=["autopilot"], closes=[1], comments=[review_comment(sha(2), blocking=True)]),
                [issue(1, labels=["accepted"], body=BODY)], seals=seals(1, BODY))
    steps = [item.run(after=after) for after in (0, 200, 400, 600)]
    assert [(s["step"], s["done"]) for s in steps] == [("round", True), ("review", True), ("ask", True), ("wait", False)], steps
    assert item.asked == [(1, {})] and len(item.questions) == 1
    text = item.questions[0]
    assert text.index("`round` (review)") < text.index("`review`: once, since 2026-12-31T15:20:00Z") and "`review`, since" in text


def test_c7_a_wait_with_nothing_to_try_asks_and_says_so(monkeypatch):
    item = mine(monkeypatch, queued="2026-12-31T12:00:00Z")
    assert item.run()["step"] == "wait"
    assert set(item.key) == KEY and item.key["step"] == "wait" and item.acts == []
    key = item.key
    assert item.run(after=100)["step"] == "wait" and item.key == key, "a wait counts from when it was first written"
    assert item.run(after=200)["step"] == "ask" and "tried nothing" in item.questions[0]


def test_c7_text_of_githubs_is_inert_in_the_question(monkeypatch):
    item = mine(monkeypatch, checks=[{"name": "@boss **x** <!-- y", "status": "COMPLETED", "conclusion": "FAILURE"}])
    item.put("round")
    assert item.run(after=1)["step"] == "ask"
    text = item.questions[0].removeprefix(item.mod.ASKED)
    assert "@boss" not in text and "**x**" not in text and "<!--" not in text


def test_c7_none_writes_nothing(monkeypatch):
    item = Item(monkeypatch, issue(1, closed="2026-12-30T00:00:00Z"))
    before = copy.deepcopy(item.fake.world)
    said = item.run()
    assert (said["step"], said["done"]) == ("none", False) and item.fake.world == before


def test_c7_the_command_prints_its_answer_alone(monkeypatch, capsys):
    item = behind(monkeypatch)
    item.put(by="another run")
    real = item.ap.gh
    item.ap.gh = lambda *args, **more: print("a line of the log") or real(*args, **more)
    monkeypatch.setattr(item.mod.settings, "decision_engine", lambda repo: "table")
    monkeypatch.setattr(item.mod.facts_mod, "run_gh", item.gh)
    monkeypatch.setattr(item.mod, "engine_ref", lambda: ENGINE)
    monkeypatch.setattr(item.mod.time, "sleep", lambda seconds: None)
    assert item.mod.main(["run", REPO, "2"]) == 0
    out = capsys.readouterr()
    said = json.loads(out.out)
    assert set(said) == {"step", "done", "reason"} and (said["step"], said["done"]) == ("ask", True) and "a line of the log" in out.err
    assert item.mod.main(["run", REPO]) == item.mod.main(["run", REPO, "x"]) == 2


# --- C13 ------------------------------------------------------------------------------

@pytest.mark.parametrize("before", [None, "a step that failed", "a wait"])
def test_c13_two_that_read_before_either_claims_carry_out_one_step(monkeypatch, before):
    item = behind(monkeypatch, comments=[board_comment({"rounds": 1}, "PullRequest")])
    if before:
        item.put("wait" if before == "a wait" else "update", times=1, by="another run" if before == "a wait" else None)
    real, both, said = item.mod.next_step, threading.Barrier(2, timeout=30), []

    def decided(*args):
        got = real(*args)
        both.wait()
        return got
    monkeypatch.setattr(item.mod, "next_step", decided)
    runs = [threading.Thread(target=lambda: said.append(item.run(after=1, nap=lambda seconds: time.sleep(0.3)))) for _ in range(2)]
    for run in runs:
        run.start()
    for run in runs:
        run.join(timeout=60)
    assert sorted(s["done"] for s in said) == [False, True], said
    assert item.acts == [TIED] and {s["step"] for s in said} == {"update"}
    assert "another run" in next(s["reason"] for s in said if not s["done"])
    assert item.fake.board(REPO, 2)["rounds"] == 1 and item.key["times"] == (2 if before == "a step that failed" else 1)


def at_the_settling(item, does):
    """What `nap` does: DOES, once, while the first claim settles."""
    left = [does]

    def nap(seconds):
        if left:
            left.pop()()
    return nap


def test_c13_one_that_starts_after_the_claim_carries_out_none(monkeypatch):
    item, other = behind(monkeypatch), []
    said = item.run(nap=at_the_settling(item, lambda: other.append(item.run(after=1))))
    assert said["done"] is True and (other[0]["step"], other[0]["done"]) == ("wait", False) and item.acts == [TIED]


def test_c13_one_whose_decision_is_older_than_a_whole_run_carries_out_none(monkeypatch):
    item, other = behind(monkeypatch), []
    real = item.mod.next_step

    def decided(*args):
        got = real(*args)
        if not other:
            other.append(None)
            other.append(item.run(after=1))
        return got
    monkeypatch.setattr(item.mod, "next_step", decided)
    said = item.run()
    assert other[1]["done"] is True and (said["step"], said["done"]) == ("update", False) and item.acts == [TIED]


def test_c13_a_claim_written_over_while_it_settles_is_lost(monkeypatch):
    item = behind(monkeypatch)
    said = item.run(nap=at_the_settling(item, lambda: item.fake.set_board(REPO, 2, steps={**item.key, "by": "another run"})))
    assert said["done"] is False and "another run" in said["reason"] and item.acts == [] and item.key["by"] == "another run"


def test_c13_it_waits_long_enough_for_another_claim_to_be_read(monkeypatch):
    item, waited = behind(monkeypatch), []
    item.run(nap=waited.append)
    assert waited == [5]


@pytest.mark.parametrize("before", [None, 2])
@pytest.mark.parametrize("what", ["moved", "not read"])
def test_c13_a_head_that_moved_or_was_not_read_carries_out_none(monkeypatch, what, before):
    item = behind(monkeypatch)
    was = item.put(times=before) if before else {}

    def moves():
        if what == "moved":
            item.fake.item(REPO, 2)["head"] = sha(9)
        else:
            item.fake.fail("graphql", "failed")
    said = item.run(after=1, nap=at_the_settling(item, moves))
    assert (said["step"], said["done"]) == ("update", False) and "head" in said["reason"] and item.acts == []
    # It does not count as taken.
    assert item.key == was
    if what == "moved":
        assert item.run(after=2)["done"] is True and item.acts == [f"expected_head_sha={sha(9)}"] and item.key["times"] == 1


def test_c13_nobody_is_asked_of_a_head_that_moved(monkeypatch):
    item = behind(monkeypatch)
    was = item.put()
    said = item.run(after=1, nap=at_the_settling(item, lambda: item.fake.item(REPO, 2).update(head=sha(9))))
    assert (said["step"], said["done"]) == ("ask", False) and item.questions == [] and item.key == was


def test_c13_an_item_that_was_never_read_waits_and_carries_out_none(monkeypatch):
    item = behind(monkeypatch)
    for after, how in ((0, "failed"), (100, "refused"), (179, "failed")):
        item.fake.fail("graphql", how)
        assert item.run(after=after)["step"] == "wait"
        # The reason of a failed read is no head, and starts no wait again.
        assert (item.key["head"], item.key["at"]) == (None, "2026-12-31T12:00:00Z")
    said = item.run(after=200)
    assert said["done"] is False and "head could not be read" in said["reason"] and item.acts == item.questions == []


def edited(item):
    found = item.fake.item(REPO, 2)["comments"][0]
    found["body"] = found["body"].replace('"rounds":1', '"rounds":0')
    return found["body"]


@pytest.mark.parametrize("when", ["before", "while it settles"])
def test_c13_a_board_edited_by_hand_is_left_alone(monkeypatch, when):
    item, body = behind(monkeypatch, comments=[board_comment({"rounds": 1}, "PullRequest")]), []
    if when == "before":
        body.append(edited(item))
        said = item.run()
    else:
        said = item.run(nap=at_the_settling(item, lambda: body.append(edited(item))))
    assert said["done"] is False and item.acts == [] and item.fake.item(REPO, 2)["comments"][0]["body"] == body[0]


def test_c13_a_board_that_cannot_be_written_carries_out_none(monkeypatch):
    item = behind(monkeypatch)

    def refused(*args):
        raise RuntimeError("HTTP 403")
    monkeypatch.setattr(item.mod.receipts, "put_board", refused)
    said = item.run()
    assert said["done"] is False and "403" in said["reason"] and item.acts == []


# --- not now: what no fact says (#2030) ------------------------------------------------------

def accepted(monkeypatch, *others, board=None, **more):
    """An accepted issue, sealed and free, whose step is `start`."""
    comments = [board_comment(board)] if board else []
    return Item(monkeypatch, issue(1, labels=["accepted"], body=BODY, comments=comments, **more), others, seals=seals(1, BODY))


def theirs(monkeypatch, **more):
    """A pull request of that issue, whose step is a round for its conflict."""
    item = accepted(monkeypatch, pull(2, **{"labels": ["autopilot"], "closes": [1], "merge_state": "DIRTY", **more}))
    item.number = 2
    return item


def left_alone(item, said, step, *words):
    """It said STEP is not now, for WORDS; no try is counted, and nobody is asked."""
    assert (said["step"], said["done"]) == (step, False) and said["reason"].startswith("not now: ") and all(w in said["reason"] for w in words), said
    assert item.asked == item.acts == item.done == item.questions == [] and item.key == {}
    return True


@pytest.mark.parametrize("step", ["start", "round", "update", "ask"])
def test_nothing_touches_the_branch_while_a_run_of_its_issue_is_in_progress(monkeypatch, step):
    item = {"start": lambda: accepted(monkeypatch), "round": lambda: theirs(monkeypatch), "update": lambda: theirs(monkeypatch, merge_state="BEHIND"),
            "ask": lambda: theirs(monkeypatch, merge_state="CLEAN", queued="2026-12-31T12:00:00Z")}[step]()
    after = 200 if step == "ask" else 0
    item.busy = ["77"]
    assert left_alone(item, item.run(after), step, "#1", "77")

    def unread(repo, number):
        raise RuntimeError("HTTP 502")
    runs, item.ap.runs_busy = item.ap.runs_busy, unread
    assert left_alone(item, item.run(after), step, "could not be read")
    # The caller's own run is not in its own way.
    item.ap.runs_busy = runs
    monkeypatch.setenv("GITHUB_RUN_ID", "77")
    assert item.run(after)["done"] is True


def test_a_start_waits_for_a_place_and_one_sweep_counts_those_it_started(monkeypatch, capsys):
    cap = autopilot().capacity_in_force()[0]
    item = accepted(monkeypatch, *[issue(n, labels=["accepted"], body=BODY) for n in range(2, 6)])
    for n in range(2, 6):
        item.fake.world[REPO]["seals"].update(seals(n, BODY))
    item.in_use = cap["per-repo"]
    assert left_alone(item, item.run(), "start", "capacity")
    item.in_use = cap["per-repo"] - 1
    assert item.sweep() == 0 and [n for n, _ in item.asked] == [1] and "capacity" in capsys.readouterr().out
    item.in_use = 0
    for raw in ("", str(cap["org"])):
        monkeypatch.setenv("ORG_IN_USE", raw)
        said = item.run(number=2)
        assert said["done"] is False and "capacity" in said["reason"], "the organisation's count, unread or at its cap"
    monkeypatch.setenv("ORG_IN_USE", "0")
    assert item.run(number=2)["done"] is True


@pytest.mark.parametrize("step", ["start", "round"])
def test_no_run_is_asked_for_with_the_autopilot_off(monkeypatch, step):
    item = accepted(monkeypatch) if step == "start" else theirs(monkeypatch)
    monkeypatch.setenv("DX_AUTOPILOT", "Off")
    assert left_alone(item, item.run(), step, "DX_AUTOPILOT")


@pytest.mark.parametrize("board", [{"core_wait": 7}, {"core_started": "2026-12-31T11:00:00Z"}, {"release_wait": ["x"]}, {"repro_waits": 21}])
def test_an_issue_another_pass_has_is_left_to_it(monkeypatch, board):
    """#7 let go of the core: the core's queue starts the next one."""
    item = accepted(monkeypatch, issue(7, closed="2026-12-31T11:00:00Z"), board=board)
    assert left_alone(item, item.run(), "start") and item.fake.board(REPO, 1) == board


SPLIT = [{"split": {"parts": [{"key": "P1", "number": 7, "state": "open"}]}}, {"split": {"parts_elsewhere": True}}]


@pytest.mark.parametrize("says,board", [("core", {"core_wait": 7}), *(("split", one) for one in SPLIT)])
def test_so_is_one_the_table_itself_holds_however_long(monkeypatch, says, board):
    item = accepted(monkeypatch, issue(7), board=board)
    for after in (0, 200, 50000):
        said = item.run(after)
        assert (said["step"], said["done"]) == ("wait", False) and says in said["reason"], said
    assert item.asked == item.done == item.questions == []


@pytest.mark.parametrize("board", SPLIT)
def test_a_split_issue_is_not_started_again_for_its_last_run_either(monkeypatch, board):
    """What the table tries on a failure comes before it asks for the split."""
    item = accepted(monkeypatch, issue(7), board={**board, "infra_rerun": 55})
    assert item.run()["step"] == "wait"
    said = item.run(after=200)
    assert (said["step"], said["done"]) == ("start", False) and "its parts" in said["reason"] and item.asked == []


def test_so_is_a_release(monkeypatch):
    item = accepted(monkeypatch)
    item.fake.set_label(REPO, 1, "lane:release")
    assert left_alone(item, item.run(), "start", "release")

    def unread(repo, number):
        raise RuntimeError("HTTP 502")
    monkeypatch.setattr(item.mod.receipts, "item_labels", unread)
    assert left_alone(item, item.run(), "start", "could not be read")


MARK = "<!-- dx-g1 -->\n<!-- dx-depends: #7 -->\n**Issue complete (G1):** it depends on #7.\n"


def test_a_start_waits_while_a_mark_is_not_its_relation(monkeypatch):
    """Only the bot's last G1 comment says it: a person's text holds nothing."""
    item = accepted(monkeypatch)
    comments = item.fake.item(REPO, 1)["comments"]
    comments.append(item.fake._comment(comment(MARK)))
    assert left_alone(item, item.run(), "start", "#7", "relation")
    comments.append(item.fake._comment(comment("<!-- dx-g1 -->\n**Issue complete (G1):** it depends on #7.\n")))
    comments.append(item.fake._comment(comment(MARK, by="boss")))
    assert item.run()["done"] is True and item.asked == [(1, {})]


@pytest.mark.parametrize("why,says", [("changed", "changed since its acceptance"), ("release", "no published release"), ("unreadable", "could not be read")])
def test_a_start_waits_for_what_the_relations_reader_says(monkeypatch, why, says):
    """The fact `blocked` says neither that the relation is not the sealed
    one, nor that a closed blocker is not out yet."""
    item = accepted(monkeypatch)
    item.ap.blockers = lambda repo, number: [{"ref": "" if why == "changed" else "o/x#7", "why": why, "name": "its dependencies" if why == "changed" else "o/x#7"}]
    assert left_alone(item, item.run(), "start", says)
    item.ap.blockers = lambda repo, number: []
    assert item.run()["done"] is True


def test_a_start_waits_while_its_relation_cannot_be_read(monkeypatch):
    def unread(repo, number):
        raise RuntimeError("HTTP 502")
    item = accepted(monkeypatch)
    item.ap.blockers = unread
    assert left_alone(item, item.run(), "start", "could not be read")


def test_a_blocker_that_asks_who_decides_is_left_to_the_run_that_asks(monkeypatch):
    """Held here, nobody would ever be asked whether it goes on without it."""
    item = accepted(monkeypatch)
    item.ap.blockers = lambda repo, number: [{"ref": "o/r#7", "why": "reverted", "name": "#7", "ask": "o/r#7"}]
    assert item.run()["done"] is True and item.asked == [(1, {})]


def test_an_issue_github_had_not_linked_is_still_its_own(monkeypatch):
    item = theirs(monkeypatch, closes=[], body="Closes #1\n", branch="feat/1-it")
    assert item.run()["done"] is True and item.asked == [(1, {"catchup": True})]


# --- what would be taken for ever (#2030) ------------------------------------------------------

def test_a_second_empty_commit_is_never_pushed(monkeypatch):
    """`run-check` pushed one, the head moved, and the workflow has no run at
    the new one either: no board key says so but `steps`."""
    started = []
    item = theirs(monkeypatch, merge_state="CLEAN", suites=[])
    item.fake.world[REPO]["rules"] = [{"workflows": ["a.yml"]}]
    item.ap.read_head_checks, item.ap.head_check_steps = lambda *args, **more: ([], [], []), lambda *args, **more: []
    item.ap.sweep_required_start = lambda repo, only: started.append(only) or []
    said = item.run()
    assert (said["step"], said["done"]) == ("run-check", True) and started == [2]
    item.fake.item(REPO, 2)["head"] = sha(9)
    monkeypatch.setattr(item.fake, "_commit", lambda obj: {**FakeGitHub._commit(obj), "committedDate": "2026-12-31T12:01:00Z"})
    for after in (30, 50):
        assert item.run(after)["step"] == "wait" and item.key["head"] == sha(2), "the key still says it of the last head"
    said = item.run(after=90)
    assert (said["step"], said["done"]) == ("ask", True) and "empty commit" in said["reason"] and started == [2], said
    assert item.run(after=2000)["step"] == "wait" and len(item.questions) == 1
    # A head that came of anything else has its own.
    item.fake.set_label(REPO, 2, "needs-human", on=False)
    item.fake.item(REPO, 2)["head"] = sha(8)
    assert item.run(after=3000)["done"] is True and started == [2, 2]


def test_a_syncs_branch_gets_one_new_head_for_a_workflow_github_does_not_start(monkeypatch):
    """Run again, then a new head (#1521): at that one it is a person's, not another head an hour."""
    started = []
    item = Item(monkeypatch, pull(2, labels=[], closes=[], body="", branch="chore/1-org-shared-files", suites=[{"path": "a.yml", "conclusion": "STARTUP_FAILURE"}]), rules=[{"workflows": ["a.yml"]}])
    item.ap.sweep_required_start = lambda repo, only: started.append(only) or []
    assert item.facts()["sync"]["state"] == "yes"
    assert [item.run(after)["step"] for after in (0, 30, 90)] == ["run-check", "wait", "update"] and started == [2, 2] and item.acts == []
    item.fake.item(REPO, 2)["head"] = sha(9)
    said = item.run(after=150)
    assert (said["step"], said["done"]) == ("ask", True) and started == [2, 2] and len(item.questions) == 1, said
    assert item.run(after=50000)["step"] == "wait" and len(item.questions) == 1


@pytest.mark.parametrize("kept", [{"infra_rerun": 55, "infra_shutdown": True}, {"infra_retry": {"run": "55", "at": "2026-12-31T12:00:00Z", "why": "x"}}])
def test_a_run_the_infrastructure_failed_starts_again_a_few_times_then_a_person_is_asked(monkeypatch, kept):
    item = accepted(monkeypatch, board={"rounds": 1, **kept})
    assert item.run()["step"] == "wait" and item.asked == []
    for n in (1, 2, 3):
        assert item.run(after=200 * n)["done"] is True and len(item.asked) == n
        left = item.fake.board(REPO, 1)
        assert left.get("infra_retries") == n and not set(kept) & set(left) and left["rounds"] == 1
        # Its run fails the same way again.
        item.fake.set_label(REPO, 1, item.mod.facts_mod.CONTINUE, on=False)
        item.fake.set_board(REPO, 1, **{**kept, next(iter(kept)): 55 + n if "infra_rerun" in kept else {"run": str(55 + n), "at": item.mod.facts_mod.stamp(START + datetime.timedelta(minutes=200 * n))}})
        item.run(after=200 * n + 1)
    said = item.run(after=900)
    assert (said["step"], said["done"]) == ("ask", True) and len(item.asked) == 3 and len(item.questions) == 1, said


@pytest.mark.parametrize("fails", [False, True])
def test_the_step_that_answers_a_limit_takes_it_off_the_board(monkeypatch, fails):
    limit = {"model_limited": {"reset": 1798718400, "job": "review"}, "waits": {"role": autopilot().MODEL_WHO}}  # at 12:00
    item = theirs(monkeypatch, merge_state="CLEAN", comments=[board_comment({"rounds": 1, **limit}, "PullRequest")])
    assert item.run(after=30)["step"] == "wait"

    def refused(*args, **more):
        raise RuntimeError("HTTP 502")
    if fails:
        item.ap.rereview_apply = refused
    said = item.run(after=90)
    assert (said["step"], said["done"]) == ("review", not fails)
    board = item.fake.board(REPO, 2)
    assert {k: board.get(k) for k in limit} == (limit if fails else dict.fromkeys(limit)) and board["rounds"] == 1


# --- called from a job of its own pipeline ------------------------------------------------------

def running(*names, **done):
    return [{"name": n, "status": "IN_PROGRESS", "startedAt": "2026-12-31T11:59:00Z"} for n in names] + [{"name": n.replace("_", " "), "status": "COMPLETED", "conclusion": c} for n, c in done.items()]


OWN = ("review / Claude review", "autopilot-fix / Autopilot (fix) · may it run · #2", "auto-merge / Auto-merge decision", "waiting / What waits on whom")
DECIDED = board_comment({"decision": "merge", "decision_head": sha(2)}, "PullRequest")
MERGES = [("credits.py", "body", "2"), ("merge-method.py", "merge", "2")]


def test_the_pipelines_own_jobs_that_run_are_not_waited_for(monkeypatch):
    item = theirs(monkeypatch, merge_state="CLEAN", comments=[review_comment(sha(2)), DECIDED], checks=running(*OWN, unit="SUCCESS"))
    assert item.run()["step"] == "wait" and item.done == []
    was = item.key
    said = item.run(at="merge-decision")
    assert (said["step"], said["done"]) == ("enqueue", True) and item.done == MERGES and item.key != was
    # Once they ended, the same facts: the sweep does not take it again.
    item.fake.item(REPO, 2)["checks"] = [{**c, "status": "COMPLETED", "conclusion": "SUCCESS"} for c in item.fake.item(REPO, 2)["checks"]]
    assert item.run(after=5)["step"] == "wait" and item.done == MERGES


def test_the_review_that_runs_is_waited_for_while_it_has_no_verdict(monkeypatch):
    item = theirs(monkeypatch, merge_state="CLEAN", comments=[DECIDED], checks=running(*OWN))
    said = item.run(at="merge-decision")
    assert said["done"] is False and "`review`" in said["reason"] and item.done == []


@pytest.mark.parametrize("checks", [running(*OWN, "unit"), running("Auto-merge decision"), running("Claude review"), running("a / Merge verdict")])
def test_any_other_check_that_runs_is(monkeypatch, checks):
    item = theirs(monkeypatch, merge_state="CLEAN", comments=[review_comment(sha(2)), DECIDED], checks=checks)
    said = item.run(at="merge-decision")
    assert (said["step"], said["done"]) == ("wait", False) and "left to the sweep" in said["reason"] and item.done == [] and item.key == {}


def test_a_red_one_always_counts(monkeypatch):
    red = [{"name": "auto-merge / Auto-merge decision", "status": "COMPLETED", "conclusion": "FAILURE"}]
    item = theirs(monkeypatch, merge_state="CLEAN", comments=[review_comment(sha(2)), DECIDED], checks=[*running(OWN[0]), *red])
    said = item.run(at="merge-decision")
    assert (said["step"], said["done"]) == ("decide", False) and item.done == []


def test_every_name_of_the_pipelines_jobs_is_one():
    import yaml
    names = [str(job["name"]) for path in (ROOT / ".github/workflows").glob("*.yml") for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values() if job.get("name")]
    assert hasattr(step_run(), "PIPELINE"), "step_run.py does not say which checks are the pipeline's own"
    asked = re.search(r"\(\?:(.*)\)$", step_run().PIPELINE.pattern).group(1)
    for one in re.split(r"\|(?![^(]*\))", asked):
        plain = "Autopilot (${{ inputs.mode }}) · may it run · #${{ inputs.issue || inputs.pr }}" if "may it run" in one else one
        assert plain in names, one


def test_the_review_ends_own_steps_alone_are_carried_out(monkeypatch):
    """A round is the continue it asks for; the decision run again is the sweep's."""
    item = theirs(monkeypatch, merge_state="CLEAN", comments=[review_comment(sha(2), blocking=True)], checks=running(*OWN, review="SUCCESS"))
    assert item.run(at="review-end")["done"] is True and item.asked == [(1, {})]
    item = theirs(monkeypatch, merge_state="CLEAN", comments=[review_comment(sha(2)), board_comment({"decision": "person", "decision_head": sha(2)}, "PullRequest")])
    said = item.run(at="review-end")
    assert (said["step"], said["done"]) == ("decide", False) and item.done == [] and item.key == {}


# --- the hourly sweep ----------------------------------------------------------------------------

def test_the_sweep_takes_every_item_once_and_a_fault_in_one_stops_no_other(monkeypatch, capsys):
    item = accepted(monkeypatch, pull(2, labels=["autopilot"], closes=[1], merge_state="BEHIND"), pull(3, labels=["autopilot"], closes=[1], merge_state="BEHIND"), issue(4))
    real = item.mod.run_item

    def faulty(repo, number, *args, **more):
        if number == 2:
            raise AssertionError("a bug")
        return real(repo, number, *args, **more)
    monkeypatch.setattr(item.mod, "run_item", faulty)
    assert item.sweep() == 0 and item.acts == [f"expected_head_sha={sha(3)}"]
    lines = capsys.readouterr().out.splitlines()
    assert len([l for l in lines if f"{REPO}#2:" in l and "a bug" in l]) == len([l for l in lines if l.startswith(f"{REPO}#3: update: ")]) == 1
    assert not [l for l in lines if "#1:" in l or "#4:" in l], "what has no step is not read again"


def test_a_repository_whose_items_cannot_be_listed_fails_with_nothing_done(monkeypatch, capsys):
    item = behind(monkeypatch)
    item.fake.fail("graphql", "failed")
    assert item.sweep() == 1 and item.acts == [] and item.key == {} and "::error::" in capsys.readouterr().out


@pytest.mark.parametrize("engine", ["today", "compare"])
def test_the_sweep_carries_out_nothing_where_the_table_does_not_decide(monkeypatch, capsys, engine):
    item = behind(monkeypatch)
    monkeypatch.setattr(item.mod.settings, "decision_engine", lambda repo: engine)
    monkeypatch.setattr(item.mod.facts_mod, "run_gh", lambda *args, **more: pytest.fail("GitHub was called"))
    assert item.mod.main(["sweep", REPO]) == 0 and engine in capsys.readouterr().out
    assert item.mod.main(["sweep"]) == 2


# --- what carries each step ---------------------------------------------------------------

def called(monkeypatch, step, kind="pull request", why=None, facts=None, refused=False, **gives):
    """The calls of autopilot.py, and of the engine's scripts, that carry
    STEP: [(name, positional, named)]. GIVES says what a function answers.
    Each call is one its function takes. REFUSED: NotDone is let through."""
    mod, real, calls = step_run(), autopilot(), []
    answers = {"board_state": ({"b": 1}, True), "pr_json": {"body": "text", "baseRefName": "main"}, "rereview_apply": True, "respec_apply": True, "decision_redo": ("rerun", "7"),
               "queue_answer": (True, "done"), "seal_recover": (True, "sealed"), "sweep_required_start": [], "head_checks_apply": [],
               "read_head_checks": ([], [], []), "head_check_steps": [{"step": "rerun", "id": 3}, {"step": "fix"}], "rereview_run": True, "engine_repo": False,
               "too_old_start": ("empty-commit", "x"), "accepted_waits_stale": None, "refusal_fix_apply": "asked", **gives}

    def recorder(name):
        def one(*args, **more):
            inspect.signature(getattr(real, name)).bind(*args, **more)
            calls.append((name, args, more))
            answer = answers.get(name)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return one
    names = (*answers, "ask_continue", "gh")
    monkeypatch.setattr(mod, "autopilot", lambda: types.SimpleNamespace(**{n: recorder(n) for n in names}, **{n: getattr(real, n) for n in ("AI_LINE", "inline_text", "org", "SECOND_MISSING")}))
    monkeypatch.setattr(mod, "script", lambda name, args, env: calls.append((name, tuple(args), {k: env.get(k) for k in ("GITHUB_REPOSITORY", "PR", "HEAD", "BODY", "BASE_REF")})) or "a body")
    monkeypatch.setattr(mod.facts_mod, "read_head", lambda repo, number, gh: sha(number))
    monkeypatch.setattr(mod, "engine_ref", lambda: ENGINE)
    head = sha(2) if kind == "pull request" else None
    facts = {"names_issue": {"state": "yes", "value": 7}, "merge_state": {"state": "yes", "value": "clean"}, "fork": {"state": "no", "value": None}, "required_started": {"state": "yes", "value": None}, **(facts or {})}
    try:
        mod.CARRIERS[step](mod.Item(REPO, 2, kind, head, facts, {"step": step, "why": why, "reason": "why it is"}, None))
    except mod.NotDone as why_not:
        if refused:
            raise
        raise AssertionError(f"{step} was not carried out: {why_not}") from None
    return calls


CONTINUE = lambda **board: [("ask_continue", (REPO, 7), board)]  # noqa: E731
REVIEWED = {"number": 2, "headRefOid": sha(2), "isCrossRepository": False, "labels": {"nodes": [{"name": "review:full"}]}}
CARRIED = {
    "round for a conflict": (("round", "conflict"), CONTINUE(catchup=True)),
    "round for a review": (("round", "review"), CONTINUE()),
    "round for an answer": (("round", "answer"), CONTINUE()),
    "round for a check": (("round", "checks"), CONTINUE(red_checks=[{"check": "unit"}], red_checks_head=sha(2), red_checks_log=None)),
    "round for a drop": (("round", "drop"), [("queue_answer", (REPO, 2, 7, "dilux-bot[bot]"), {})]),
    "start": (("start", None), CONTINUE()),
    "update": (("update", None), [("gh", ("api", "-X", "PUT", "repos/o/r/pulls/2/update-branch", "-f", TIED), {})]),
    "review": (("review", None), [("rereview_apply", (REPO, 2, sha(2), "text", {"b": 1}), {"force": True}), ("rereview_run", (REPO, REVIEWED, {"rereview": f"{sha(2)}:step"}, ENGINE), {})]),
    "decide": (("decide", None), [("decision_redo", (REPO, 2, sha(2)), {})]),
    "run-check": (("run-check", None), [("head_checks_apply", (REPO, 2, None, sha(2), [{"step": "rerun", "id": 3}, {"step": "fix"}]), {"limit_board": True})]),
    "enqueue": (("enqueue", None), [
        ("credits.py", ("body", REPO, "2"), {"GITHUB_REPOSITORY": REPO, "PR": "2", "HEAD": None, "BODY": None, "BASE_REF": None}),
        ("merge-method.py", ("merge",), {"GITHUB_REPOSITORY": REPO, "PR": "2", "HEAD": sha(2), "BODY": "a body", "BASE_REF": "main"})]),
}
READS = ("board_state", "pr_json", "read_head_checks", "head_check_steps", "engine_repo")


@pytest.mark.parametrize("what", CARRIED)
def test_each_step_of_a_pull_request_has_its_carrier_tied_to_the_head(monkeypatch, what):
    (step, why), want = CARRIED[what]
    for name in ("HEAD", "BODY", "BASE_REF"):
        monkeypatch.delenv(name, raising=False)
    got = called(monkeypatch, step, why=why, facts={"checks_green": {"state": "no", "value": ["unit"]}})
    assert [c for c in got if c[0] not in READS] == want
    assert all(sha(2) in c[1] for c in got if c[0] == "read_head_checks")


def test_each_step_of_an_issue_has_its_carrier(monkeypatch):
    pulls = {"pull_request": {"state": "yes", "value": [{"item": 5, "autopilot": False}, {"item": 6, "autopilot": True}]}, "continue_asked": {"state": "no", "value": None}}
    acts = lambda *args, **more: [c for c in called(monkeypatch, *args, kind="issue", **more) if c[0] not in READS]
    assert acts("start") == [("ask_continue", (REPO, 2), {})]
    assert acts("seal") == [("seal_recover", (REPO, 2), {})]
    assert acts("respec", facts=pulls) == [("respec_apply", (REPO, 6, sha(6), {"b": 1}, 2, []), {})]
    off, said = acts("unaccept")
    assert off == ("gh", ("issue", "edit", "2", "--repo", REPO, "--remove-label", "accepted"), {})
    assert said[1][:4] == ("api", "-X", "POST", "repos/o/r/issues/2/comments") and "why it is" in said[1][-1] and said[1][-1].endswith(autopilot().AI_LINE)


def acts(monkeypatch, *args, **more):
    return [c for c in called(monkeypatch, *args, **more) if c[0] not in READS]


def test_the_engines_own_repository_reviews_on_the_edit_alone(monkeypatch):
    assert [c[0] for c in acts(monkeypatch, "review", engine_repo=True)] == ["rereview_apply"]


def test_a_new_head_comes_another_way_when_it_is_not_behind(monkeypatch):
    """GitHub refuses to merge in a base the branch already has."""
    old, unstarted = {"failure": {"state": "yes", "value": {"why": "old"}}}, {"required_started": {"state": "no", "value": ["a.yml"]}}
    assert acts(monkeypatch, "update", facts=old) == [("too_old_start", (REPO, 2, sha(2), {"b": 1}), {})]
    assert acts(monkeypatch, "update", facts=unstarted) == [("sweep_required_start", (REPO,), {"only": 2})]
    for facts in (old, unstarted):
        assert acts(monkeypatch, "update", facts={**facts, "merge_state": {"state": "no", "value": "behind"}}) == CARRIED["update"][1]


def test_a_round_for_the_verdict_finds_what_it_refuses_on_the_board(monkeypatch):
    refused, facts = {"verdict_refused_why": "evidence missing: x"}, {"review": {"state": "yes", "value": {}}, "verdict": {"state": "no", "value": {"why": "fixable", "kind": "evidence"}}}
    asks = ("refusal_fix_apply", (REPO, 2, sha(2), "evidence missing: x", refused, 7, ["autopilot:continue"]), {})
    assert acts(monkeypatch, "round", why="review", facts=facts, board_state=(refused, True)) == [asks, *CONTINUE()]
    assert acts(monkeypatch, "round", why="review", facts={**facts, "review": {"state": "no", "value": {}}}) == CONTINUE(), "the review's own findings go first"


@pytest.mark.parametrize("held", [False, True])
def test_a_start_for_the_acceptance_it_waited_for_takes_the_ask_off(monkeypatch, held):
    """A continue held for that acceptance is asked again with the same call: not twice."""
    waited = {"issue_accepted": {"state": "yes", "value": {"item": 7, "waited": True}}}
    got = acts(monkeypatch, "start", facts=waited, board_state=({"held": held}, True))
    assert got == [("accepted_waits_stale", (REPO, 2, 7), {}), *([] if held else CONTINUE())]


def test_no_step_of_the_table_is_without_a_carrier():
    mod = step_run()
    assert set(mod.CARRIERS) == set(mod.step_table.STEPS) - {"none", "wait", "ask"}


@pytest.mark.parametrize("started,steps,want", [("no", [], True), ("pending", [], True), ("pending", [{"step": "rerun", "id": 3}], False)])
def test_a_workflow_that_did_not_start_is_started_for_that_pull_request_alone(monkeypatch, started, steps, want):
    got = called(monkeypatch, "run-check", facts={"required_started": {"state": started, "value": ["a.yml"]}}, head_check_steps=steps)
    assert ([c for c in got if c[0] == "sweep_required_start"] == [("sweep_required_start", (REPO,), {"only": 2})]) == want
    assert bool([c for c in got if c[0] == "head_checks_apply"]) == (not want)


@pytest.mark.parametrize("step,gives", [
    ("decide", {"decision_redo": ("refused", "HTTP 403")}), ("decide", {"decision_redo": ("none", "")}), ("seal", {"seal_recover": (False, "it changed")}),
    ("review", {"rereview_apply": False}), ("review", {"board_state": ({}, False)}), ("run-check", {"head_check_steps": []}), ("run-check", {"head_checks_apply": ["unit"]}),
    ("start", {"facts": {"names_issue": {"state": "no", "value": None}}}), ("start", {"facts": {"names_issue": {"state": "unknown", "value": "HTTP 502"}}}), ("respec", {"kind": "issue"}),
    ("review", {"rereview_run": False}), ("update", {"facts": {"failure": {"state": "yes", "value": {"why": "old"}}}, "too_old_start": ("none", "a round holds it")}),
    ("update", {"facts": {"required_started": {"state": "no", "value": ["a.yml"]}}, "sweep_required_start": [2]})])
def test_what_was_not_carried_out_says_so(monkeypatch, step, gives):
    with pytest.raises(step_run().NotDone) as why:
        called(monkeypatch, step, refused=True, **gives)
    assert str(why.value)


def test_the_required_workflows_of_one_pull_request_alone(monkeypatch, capsys):
    ap, read = autopilot(), []
    node = lambda n, **more: {"number": n, "isDraft": False, "headRefOid": sha(n), "baseRefName": "main", **more}
    monkeypatch.setattr(ap, "open_pr_nodes", lambda owner, name: [node(2), node(3), node(4, isDraft=True)])

    def gh(*args, **more):
        read.append(args[1])
        return "[]"
    monkeypatch.setattr(ap, "gh", gh)
    assert ap.sweep_required_start(REPO, only=3) == [] and "#3:" in capsys.readouterr().out and len(read) == 1
    # A draft, or one that is not open, was not started.
    assert (ap.sweep_required_start(REPO, only=4), ap.sweep_required_start(REPO, only=9)) == ([4], [9])
    capsys.readouterr()
    assert ap.sweep_required_start(REPO) == []
    out = capsys.readouterr().out
    assert "#2:" in out and "#3:" in out
