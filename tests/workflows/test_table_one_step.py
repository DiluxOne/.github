"""#2029 C7 and C13: scripts/step_run.py carries out the table's step. A step
that was taken three times for the same facts asks a person, once, with what
was tried. Of two events of one item at once, one step is carried out; and a
decision whose head has moved carries out none."""
import copy
import datetime
import functools
import importlib.util
import inspect
import json
import sys
import threading
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_github import FakeGitHub, board_comment, issue, pull, repository, review_comment, seals, sha  # noqa: E402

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
    `acts` holds each update of a branch, with the head it is tied to."""

    def __init__(self, monkeypatch, item, others=(), **more):
        self.mod, self.number, self.acts, self.refuse, self.lock = step_run(), item["number"], [], set(), threading.RLock()
        self.fake = FakeGitHub({REPO: repository(items=[item, *others], **more)})
        monkeypatch.setattr(self.mod.receipts, "gh", lambda *args, data=None: json.loads(self.gh(["api", *args])))
        monkeypatch.setattr(self.mod.receipts, "bot_comments", lambda repo, n: [
            (c["id"], c["body"]) for c in json.loads(self.gh(["api", f"repos/{repo}/issues/{n}/comments"])) if c["user"]["type"] == "Bot"])
        real = autopilot()
        self.ap = types.SimpleNamespace(**{n: getattr(real, n) for n in ("AI_LINE", "inline_text", "org")}, gh=lambda *args, **more: self.gh(list(args)))
        monkeypatch.setattr(self.mod, "autopilot", lambda: self.ap)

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

    def run(self, after=0, engine=ENGINE, nap=lambda seconds: None):
        """The command, AFTER so many minutes."""
        return self.mod.run_item(REPO, self.number, self.gh, START + datetime.timedelta(minutes=after), engine, nap=nap)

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


def test_c5_a_step_an_older_engine_carried_out_is_taken_once_more_by_a_newer_one(monkeypatch):
    """#2059: what a release mends is tried again under it, and only once."""
    item, newer = behind(monkeypatch), "f" * 40
    assert item.run()["done"] is True
    assert item.run(after=5)["step"] == "wait" and item.acts == [TIED]
    said = item.run(after=6, engine=newer)
    assert (said["step"], said["done"]) == ("update", True) and item.acts == [TIED] * 2, said
    assert (item.key["times"], item.key["engine"]) == (1, newer)
    assert item.run(after=7, engine=newer)["step"] == "wait" and item.acts == [TIED] * 2 and item.questions == []


def test_a_round_is_asked_on_the_issue_github_did_not_link(monkeypatch):
    """#2059: the table takes the issue the body and the branch both name, and
    so does what carries its step out."""
    item, asked = mine(monkeypatch, closes=[], body="Closes #1\n", branch="feat/1-it", merge_state="DIRTY"), []
    item.ap.ask_continue = lambda repo, number, **board: asked.append((number, board))
    said = item.run()
    assert (said["step"], said["done"]) == ("round", True) and asked == [(1, {"catchup": True})], said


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
    item = mine(monkeypatch, comments=[review_comment(sha(2), blocking=True)])
    asked = []
    item.ap.ask_continue = lambda repo, number, **board: asked.append((number, board))
    item.ap.pr_json = lambda *args: {"body": "x"}
    item.ap.board_state = lambda repo, number, kind: (item.fake.board(repo, number), True)
    item.ap.rereview_apply = lambda *args, **more: True
    steps = [item.run(after=after) for after in (0, 200, 400, 600)]
    assert [(s["step"], s["done"]) for s in steps] == [("round", True), ("review", True), ("ask", True), ("wait", False)], steps
    assert asked == [(1, {})] and len(item.questions) == 1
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


# --- what carries each step ---------------------------------------------------------------

def called(monkeypatch, step, kind="pull request", why=None, facts=None, **gives):
    """The calls of autopilot.py, and of the engine's scripts, that carry
    STEP: [(name, positional, named)]. GIVES says what a function answers.
    Each call is one its function takes."""
    mod, real, calls = step_run(), autopilot(), []
    answers = {"board_state": ({"b": 1}, True), "pr_json": {"body": "text", "baseRefName": "main"}, "rereview_apply": True, "respec_apply": True, "decision_redo": ("rerun", "7"),
               "queue_answer": (True, "done"), "seal_recover": (True, "sealed"), "sweep_required_start": [], "head_checks_apply": [],
               "read_head_checks": ([], [], []), "head_check_steps": [{"step": "rerun", "id": 3}, {"step": "fix"}], **gives}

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
    monkeypatch.setattr(mod, "autopilot", lambda: types.SimpleNamespace(**{n: recorder(n) for n in names}, **{n: getattr(real, n) for n in ("AI_LINE", "inline_text", "org")}))
    monkeypatch.setattr(mod, "script", lambda name, args, env: calls.append((name, tuple(args), {k: env.get(k) for k in ("GITHUB_REPOSITORY", "PR", "HEAD", "BODY", "BASE_REF")})) or "a body")
    monkeypatch.setattr(mod.facts_mod, "read_head", lambda repo, number, gh: sha(number))
    head = sha(2) if kind == "pull request" else None
    facts = {"names_issue": {"state": "yes", "value": 7}, "required_started": {"state": "yes", "value": None}, **(facts or {})}
    mod.CARRIERS[step](mod.Item(REPO, 2, kind, head, facts, {"step": step, "why": why, "reason": "why it is"}, None))
    return calls


CONTINUE = lambda **board: [("ask_continue", (REPO, 7), board)]  # noqa: E731
CARRIED = {
    "round for a conflict": (("round", "conflict"), CONTINUE(catchup=True)),
    "round for a review": (("round", "review"), CONTINUE()),
    "round for a check": (("round", "checks"), CONTINUE(red_checks=[{"check": "unit"}], red_checks_head=sha(2), red_checks_log=None)),
    "round for a drop": (("round", "drop"), [("queue_answer", (REPO, 2, 7, "dilux-bot[bot]"), {})]),
    "start": (("start", None), CONTINUE()),
    "update": (("update", None), [("gh", ("api", "-X", "PUT", "repos/o/r/pulls/2/update-branch", "-f", TIED), {})]),
    "review": (("review", None), [("rereview_apply", (REPO, 2, sha(2), "text", {"b": 1}), {"force": True})]),
    "decide": (("decide", None), [("decision_redo", (REPO, 2, sha(2)), {})]),
    "run-check": (("run-check", None), [("head_checks_apply", (REPO, 2, None, sha(2), [{"step": "rerun", "id": 3}]), {})]),
    "enqueue": (("enqueue", None), [
        ("credits.py", ("body", REPO, "2"), {"GITHUB_REPOSITORY": REPO, "PR": "2", "HEAD": None, "BODY": None, "BASE_REF": None}),
        ("merge-method.py", ("merge",), {"GITHUB_REPOSITORY": REPO, "PR": "2", "HEAD": sha(2), "BODY": "a body", "BASE_REF": "main"})]),
}
READS = ("board_state", "pr_json", "read_head_checks", "head_check_steps")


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
    ("start", {"facts": {"names_issue": {"state": "no", "value": None}}}), ("start", {"facts": {"names_issue": {"state": "unknown", "value": "HTTP 502"}}}), ("start", {"facts": {"names_issue": {"state": "yes", "value": "o/other#3"}}}), ("respec", {"kind": "issue"})])
def test_what_was_not_carried_out_says_so(monkeypatch, step, gives):
    with pytest.raises(step_run().NotDone) as why:
        called(monkeypatch, step, **gives)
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
