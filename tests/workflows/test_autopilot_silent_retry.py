"""#1345: a round that ends without a result (a silent end) is not sent to a
person at once. Within the caps (`runs`, and `autopilot-rounds` for a fix
round), and while the pull request's board says fewer than two silent ends
in a row (`silent_streak`), the end starts another round with the failed
run's log as its input (verdict `retry`): a dilux-bot comment with the RETRY
mark, which the next run's prep writes to `.dx-io/retry.md`, and
`autopilot:continue` on the issue. The third silent end in a row, or one once
the caps are spent, goes to a person as today, with what each round tried."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import numbered, outputs, step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"
HEAD = "a" * 40
RUN_URL = "https://github.com/o/r/actions/runs/55"
CHECK = "Running tests\nFAILED tests/test_push.py::test_push - AssertionError: the bare remote is not a repository\nmake: *** [Makefile:3: pre-pr] Error 1\n"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_silent_retry", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return autopilot()


def need(mod, *names):
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


class End:
    """`end` on issue #7's pull request #8 (a draft unless READY), with
    RUNS of the cap's 5 on its board and BOARD's other keys, no job failed,
    no ready and no stop: a run that would be silent."""

    def __init__(self, tmp_path, monkeypatch, runs=1, board=None, mode="continue", ready=False, comments=(), rnd="1", check=CHECK, events=None):
        fx = tmp_path / "fx"
        fx.mkdir()
        out = tmp_path / ".dx-out"
        out.mkdir()
        if check is not None:
            (out / "check.log").write_text(check, encoding="utf-8")
        env = {"RECEIPTS_FIXTURE": str(fx), "GITHUB_REPOSITORY": REPO, "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": BOT, "NUMBER": "7", "PR": "8",
               "MODE": mode, "RUNS": str(runs), "RUN_URL": RUN_URL, "RUNNER_TEMP": str(tmp_path), "GITHUB_RUN_ID": "55", "GITHUB_RUN_ATTEMPT": "1",
               "WORK_RESULT": "success", "AGENT_OUTCOME": "success", "CHECK_LOG": str(out / "check.log"), "GITHUB_OUTPUT": str(tmp_path / "out.txt"),
               "ROUND": rnd}
        if mode == "fix":
            env["HEAD_BEFORE"] = HEAD
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        for k in ("DX_IO", "REPO_AUTONOMY", "PREPR", "WHY", "HELD", "CORE", "REFUSED", "WORK_LOG", "BRANCH", "FAILED", "STARTED",
                  "WORK_OUTCOME", "PREPR_PASSED", "SPEC_RESULT", "SPEC_AGENT", "VERIFY_RESULT", "VERIFY_VERDICT", "PREPR_TAIL", "CONFLICTED",
                  "WORKFLOWS", "PUSH_REFUSED") + (() if mode == "fix" else ("HEAD_BEFORE",)):
            monkeypatch.delenv(k, raising=False)
        if events is not None:
            (out / "work.json").write_text(json.dumps(events), encoding="utf-8")
            monkeypatch.setenv("WORK_LOG", str(out / "work.json"))
        self.ap = ap = autopilot()
        ap.set_board(REPO, 8, "pr", runs=[{"n": i, "free": False} for i in range(1, runs + 1)], **(board or {}))
        self.calls = calls = []
        self.comments = list(comments)

        def fake_gh(*args, input_text=None):
            a = [str(x) for x in args]
            calls.append(a)
            if a[:2] == ["pr", "view"] and "comments" in a:
                return json.dumps({"comments": self.comments})
            if a[:2] == ["issue", "view"]:
                return json.dumps({"body": "", "labels": [{"name": "accepted"}], "comments": []})
            if a[:2] == ["pr", "view"]:
                return json.dumps({"body": "- [ ] **C1** x\n", "isDraft": not ready, "headRefOid": HEAD})
            if a[:1] == ["api"] and a[1].endswith("/jobs"):
                return json.dumps({"jobs": []})
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
        self.rc = ap.main(["end"])
        self.verdict = outputs((tmp_path / "out.txt").read_text(encoding="utf-8")).get("verdict")
        self.board = ap.board_state(REPO, 8, "pr")[0]

    def bodies(self):
        return [a[a.index("--body") + 1] for a in self.calls if a[:2] == ["pr", "comment"]]

    def labelled(self, label):
        return [a for a in self.calls if "--add-label" in a and a[a.index("--add-label") + 1] == label]


# C1: a silent end starts another round with that run's log.

def test_end_verdict_retries_a_silent_end_within_the_caps(ap):
    need(ap, "end_verdict")
    # A draft with a criterion left, which ended with nothing: silent before.
    args = ("continue", "8", True, False, 0, 1, False, 1, 5)
    assert ap.end_verdict(*args, silent_streak=0) == "retry"
    assert ap.end_verdict(*args, silent_streak=1) == "retry"
    # A streak not read retries nothing, as before.
    assert ap.end_verdict(*args) == "silent"
    # A ready pull request's fix round that pushed nothing, with rounds left.
    assert ap.end_verdict("fix", "8", False, False, 1, 1, False, 1, 5, silent_streak=0, rounds_left=True) == "retry"
    # The other verdicts stay what they are.
    assert ap.end_verdict("continue", "8", True, True, 0, 1, False, 1, 5) == "stopped"
    assert ap.end_verdict("continue", "8", True, False, 0, 1, False, 1, 5, asked=True) == "asked"
    assert ap.end_verdict("continue", "8", True, False, 0, 1, False, 1, 5, conflict_left=True) == "stopped"
    assert ap.end_verdict("continue", "8", True, False, 0, 1, True, 1, 5) == "continue"
    # No pull request to work in: nothing counts its runs, as before.
    assert ap.end_verdict("start", "", True, False, 0, 0, False, 0, 5, silent_streak=0) == "silent"


def test_a_silent_end_starts_another_round_with_its_log(tmp_path, monkeypatch):
    e = End(tmp_path, monkeypatch, runs=1)
    assert e.verdict == "retry" and e.rc == 0
    assert not e.labelled("needs-human"), e.calls
    assert ["issue", "edit", "7", "--repo", REPO, "--add-label", "autopilot:continue"] in e.calls
    bodies = e.bodies()
    assert len(bodies) == 1, bodies
    body = bodies[0]
    assert body.startswith(e.ap.RETRY) and RUN_URL in body
    # What the round ended with and the log it gives the next round.
    assert "FAILED tests/test_push.py::test_push" in body and "Nothing was marked ready" not in body
    assert e.board.get("silent_streak") == 1 and e.board.get("silent_retry") == HEAD


def test_a_ready_pull_requests_silent_fix_round_retries_once_more(tmp_path, monkeypatch):
    e = End(tmp_path, monkeypatch, runs=2, mode="fix", ready=True, rnd="1")
    assert e.verdict == "retry"
    assert not e.labelled("needs-human")
    assert e.board.get("silent_retry") == HEAD


def test_any_other_verdict_resets_the_streak(tmp_path, monkeypatch):
    # The agent asked: not silent, so the streak starts again.
    e = End(tmp_path, monkeypatch, runs=1, board={"silent_streak": 1, "silent_retry": HEAD},
            comments=[{"author": {"login": BOT}, "createdAt": "2099-01-01T00:00:00Z", "body": "<!-- dx-autopilot-ask -->\nWhich one?"}])
    assert e.verdict == "asked"
    assert not e.board.get("silent_streak") and not e.board.get("silent_retry")


def test_a_pending_workflow_patch_continues_it_instead(ap):
    # The `workflows` job continues the autopilot (#1304): no second continue.
    assert ap.workflows_verdict("retry", True) == "workflows"
    assert ap.workflows_verdict("retry", False) == "retry"


def test_the_retry_is_no_end_that_waits_on_a_person(ap):
    need(ap, "RETRY")
    assert ap.RETRY in ap.RUN_ENDS and all(ap.RETRY != m for m, _ in ap.PERSON_ENDS)
    retried = [{"author": {"login": BOT}, "createdAt": "2026-12-19T00:00:00Z", "body": ap.RETRY + "\nagain"}]
    assert ap.run_end(retried) == ""


def test_next_step_answers_a_counted_fix_round_on_a_ready_pull_request(ap):
    state = lambda **pr: {"issue": {"state": "OPEN", "labels": []}, "lane": "x", "round": pr.pop("rnd", 1), "rounds": 3,  # noqa: E731
                          "pr": dict({"number": 8, "author_is_bot": True, "draft": False, "merge": "clean", "head": HEAD, "labels": ["autopilot"]}, **pr)}
    step_ = ap.next_step(state(silent_retry=HEAD))
    assert (step_["action"], step_["as"]) == ("fix", "fix") and "silent end" in step_["why"]
    assert ap.next_step(state(silent_retry=HEAD, rnd=4))["for"] == "claim"
    # Of an older head: not this one's.
    assert ap.next_step(state(silent_retry="b" * 40))["action"] != "fix"


def test_the_next_round_reads_the_log_first(ap, tmp_path):
    need(ap, "retry_note", "RETRY_NOTE")
    body = ap.retry_comment("It ran out of turns.", RUN_URL, "FAILED x", "the tail\nof the log")
    comments = [{"author": {"login": BOT}, "createdAt": "2026-12-19T01:00:00Z", "body": body}]
    note = ap.retry_note(comments)
    assert "It ran out of turns." in note and "the tail\nof the log" in note and RUN_URL in note
    # Someone else's look-alike is never read.
    assert ap.retry_note([dict(comments[0], author={"login": "mallory"})]) == ""
    # A later end of the autopilot's makes it old.
    later = {"author": {"login": BOT}, "createdAt": "2026-12-19T02:00:00Z", "body": ap.STOP + "\nstopped"}
    assert ap.retry_note(comments + [later]) == ""
    work = ap.prompt_work(REPO, 7, 8, "b", "prd", [], True, retry=True)
    assert f".dx-io/{ap.RETRY_NOTE}" in work
    fix = ap.prompt_fix(REPO, 8, 1, 3, retry=True)
    assert f".dx-io/{ap.RETRY_NOTE}" in fix and "ended without a result" in fix


def test_the_workflow_writes_the_note_for_every_continue():
    task = step("autopilot.yml", "task", job="prep")["run"]
    note, fix = task.index("autopilot.py retry-note"), task.index('if [ "$MODE" = fix ]; then')
    # Before the fix round's prompt and the work's: both read it.
    assert note < fix


# C2: the third silent end in a row goes to a person, with what each round tried.

def retried(ap, n, why, url, at):
    return {"author": {"login": BOT}, "createdAt": at, "body": ap.retry_comment(why, url, f"::error::line {n}", f"log {n}", n)}


def test_two_silent_ends_after_the_first_go_to_a_person_with_what_each_tried(tmp_path, monkeypatch):
    ap = autopilot()
    comments = [retried(ap, 1, "It ran out of turns with 1 of 1 criteria left.", "https://github.com/o/r/actions/runs/53", "2026-12-19T01:00:00Z"),
                retried(ap, 2, "The work job failed before the run could end on its own.", "https://github.com/o/r/actions/runs/54", "2026-12-19T02:00:00Z")]
    e = End(tmp_path, monkeypatch, runs=3, board={"silent_streak": 2, "silent_retry": HEAD}, comments=comments)
    assert e.verdict == "silent" and e.rc == 1
    assert e.labelled("needs-human")
    assert not [a for a in e.calls if a[:2] == ["issue", "edit"] and "autopilot:continue" in a]
    bodies = e.bodies()
    assert len(bodies) == 1 and bodies[0].startswith(e.ap.SILENT), bodies
    body = bodies[0]
    assert "What each round tried" in body
    # One numbered row per round, in order: its run, its reason, its line.
    rows = [r for r in numbered(body) if r.startswith("[run](")]
    assert len(rows) == 3, rows
    for row, wants in zip(rows, (("runs/53", "It ran out of turns with 1 of 1 criteria left.", "line 1"),
                                 ("runs/54", "The work job failed before the run could end on its own.", "line 2"))):
        for want in wants:
            assert want in row, (want, row)
    # And this one, the last.
    assert RUN_URL in rows[2]
    # A person has it: the streak starts again after their answer.
    assert not e.board.get("silent_streak") and not e.board.get("silent_retry")


def test_only_the_retries_of_the_streak_are_listed(ap):
    need(ap, "retries_tried")
    older = retried(ap, 1, "Old.", "https://github.com/o/r/actions/runs/1", "2026-12-01T00:00:00Z")
    stop = {"author": {"login": BOT}, "createdAt": "2026-12-02T00:00:00Z", "body": ap.STOP + "\nstopped"}
    new = [retried(ap, 1, "New one.", "https://github.com/o/r/actions/runs/2", "2026-12-03T00:00:00Z"),
           retried(ap, 2, "New two.", "https://github.com/o/r/actions/runs/3", "2026-12-04T00:00:00Z")]
    fake = dict(new[1], author={"login": "mallory"}, createdAt="2026-12-05T00:00:00Z")
    tried = ap.retries_tried([older, stop, *new, fake], 2)
    assert [t["why"] for t in tried] == ["New one.", "New two."]
    assert [t["run"] for t in tried] == ["https://github.com/o/r/actions/runs/2", "https://github.com/o/r/actions/runs/3"]


# C7: the caps spent, a person is asked, as today.

def to_a_person(e):
    assert e.verdict == "silent" and e.rc == 1
    assert e.labelled("needs-human")
    assert not [a for a in e.calls if a[:2] == ["issue", "edit"] and "autopilot:continue" in a]
    bodies = e.bodies()
    assert len(bodies) == 1 and bodies[0].startswith(e.ap.SILENT) and not bodies[0].startswith(e.ap.RETRY)
    assert not e.board.get("silent_retry")


def test_the_runs_cap_spent_goes_to_a_person(tmp_path, monkeypatch):
    to_a_person(End(tmp_path, monkeypatch, runs=5))


def test_the_rounds_spent_go_to_a_person(tmp_path, monkeypatch):
    rounds = autopilot().board_rounds_cap()
    to_a_person(End(tmp_path, monkeypatch, runs=2, mode="fix", ready=True, rnd=str(rounds)))


def test_the_runs_budget_spent_goes_to_a_person(tmp_path, monkeypatch):
    e = End(tmp_path, monkeypatch, runs=1, events=[{"type": "result", "subtype": "error_max_budget_usd"}])
    to_a_person(e)
    assert "budget" in e.bodies()[0]


def test_a_board_edited_by_hand_goes_to_a_person(ap):
    # Edited by hand, the most restrictive count: no retry.
    assert ap.end_verdict("continue", "8", True, False, 0, 1, False, 5, 5, silent_streak=ap.SILENT_RETRIES) == "silent"


def test_a_finding_of_g7_once_the_rounds_are_spent_is_a_persons(ap, monkeypatch):
    monkeypatch.setattr(ap, "gh", lambda *a, **k: pytest.fail("no continue once the rounds are spent"))
    monkeypatch.setattr(ap, "set_board", lambda *a, **k: pytest.fail("nothing written once the rounds are spent"))
    assert ap.refusal_fix_apply(REPO, 8, HEAD, "the review does not find C1 met (G6)", {"rounds": 3}, 7, [], cap=3) == ""


def test_every_prompt_says_what_a_stop_is_for(ap):
    need(ap, "STOP_ONLY")
    assert "only a person can take" in ap.STOP_ONLY and "run it again" in ap.STOP_ONLY
    prompts = [ap.prompt_work(REPO, 7, 8, "b", "prd", [], True), ap.prompt_fix(REPO, 8, 1, 3), ap.prompt_fix(REPO, 8, 1, 3, checks=True),
               ap.prompt_fix(REPO, 8, 1, 3, queue=True), ap.prompt_fix(REPO, 8, 1, 3, answered="do it"), ap.prompt_fix(REPO, 8, 1, 3, retry=True),
               ap.prompt_fix(REPO, 8, 1, 3, refusal={"kind": "criteria", "why": "the review does not find C1 met (G6)"})]
    for p in prompts:
        assert p.count(ap.STOP_ONLY) == 1, p[:80]
