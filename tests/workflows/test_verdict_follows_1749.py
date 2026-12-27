"""#1749: what follows the verdict of this repository's pull requests.

When `Merge verdict` refuses with "accept asked: …", the issue is told once
(C1), and a person's `accepted` decides it again at that head (C2), never a
bot's (C3). When the verdict passes at a head the engine's own rule had
stopped, `needs-human` comes off and the merge is decided again (C4), and
any other `needs-human` stays (C5). Whatever writes runs outside the job
that holds dilux-gate's key (C6).

The workflows are read with yaml.safe_load; the script's commands run with
GitHub replaced by fixtures, never against GitHub."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
REPO = "DiluxOne/.github"
HEAD = "a" * 40
ASKED = "accept asked: Widens: policy/autonomy.yml: lanes.platform.merge.max-risk raised: only an issue a person accepted carries it; add `accepted` to its issue if it is wanted"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1749", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load()
REAL_DECISION_REDO = ap.decision_redo


def workflow(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def steps_text(job):
    return yaml.safe_dump(job.get("steps") or [])


class Fake:
    """GitHub as the commands see it: gh's calls recorded, answered by
    ANSWER(args) or ""."""

    def __init__(self, answer=None):
        self.calls = []
        self.answer = answer or (lambda args: "")

    def __call__(self, *args, input_text=None):
        self.calls.append(list(args))
        return self.answer(list(args))


def follow(monkeypatch, conclusion, summary, comments, pr_info=None):
    fake = Fake()
    monkeypatch.setattr(ap, "gh", fake)
    info = pr_info or {"author": {"login": ap.BOT}, "labels": [{"name": "autopilot"}],
                       "closingIssuesReferences": [{"number": 7}]}
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: info)
    monkeypatch.setattr(ap, "issue_comments", lambda repo, n: comments)
    unstops = []
    monkeypatch.setattr(ap, "verdict_unstop", lambda repo, pr, head: unstops.append((repo, pr, head)) or False, raising=False)
    for k, v in {"GITHUB_REPOSITORY": REPO, "PR": "9", "HEAD": HEAD, "CONCLUSION": conclusion, "SUMMARY": summary}.items():
        monkeypatch.setenv(k, v)
    code = ap.main(["verdict-follow"])
    return code, fake.calls, unstops


def comments_of(calls):
    return [c for c in calls if c[:2] == ["issue", "comment"]]


# C1 ------------------------------------------------------------------------

def test_c1_an_accept_asked_verdict_tells_its_issue_once(monkeypatch):
    code, calls, unstops = follow(monkeypatch, "failure", ASKED, [])
    written = comments_of(calls)
    assert code == 0 and len(written) == 1, calls
    body = written[0][written[0].index("--body") + 1]
    assert written[0][2] == "7" and body.startswith(ap.ACCEPT_ASK_MARK), written
    assert f"https://github.com/{REPO}/issues/7" in body and "`accepted`" in body and "max-risk" in body, body
    assert body == ap.accept_ask_text(ASKED, REPO, 7, "9"), "the text accept-ask writes"
    assert unstops == [], "a failed verdict takes no label off"


def test_c1_a_second_run_at_the_same_head_writes_none(monkeypatch):
    done = [{"user": {"login": ap.BOT}, "body": ap.accept_ask_text(ASKED, REPO, 7, "9")}]
    code, calls, _ = follow(monkeypatch, "failure", ASKED, done)
    assert code == 0 and comments_of(calls) == [], calls


def test_c1_a_persons_comment_with_the_mark_does_not_count(monkeypatch):
    theirs = [{"user": {"login": "someone"}, "body": ap.ACCEPT_ASK_MARK}]
    _, calls, _ = follow(monkeypatch, "failure", ASKED, theirs)
    assert len(comments_of(calls)) == 1, calls


def test_c1_only_an_accept_asked_failure_and_only_the_bots_autopilot_pull_request(monkeypatch):
    _, calls, _ = follow(monkeypatch, "failure", "Gates failed: Tests", [])
    assert comments_of(calls) == [], calls
    theirs = {"author": {"login": "someone"}, "labels": [{"name": "autopilot"}], "closingIssuesReferences": [{"number": 7}]}
    _, calls, _ = follow(monkeypatch, "failure", ASKED, [], theirs)
    assert comments_of(calls) == [], calls


def test_c1_accept_ask_and_verdict_follow_share_one_function(monkeypatch):
    assert callable(getattr(ap, "accept_ask_apply", None)), "autopilot.accept_ask_apply is missing"
    fake = Fake()
    monkeypatch.setattr(ap, "gh", fake)
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"author": {"login": ap.BOT}, "labels": [{"name": "autopilot"}],
                                                                  "closingIssuesReferences": [{"number": 7}]})
    monkeypatch.setattr(ap, "issue_comments", lambda repo, n: [])
    for k, v in {"GITHUB_REPOSITORY": REPO, "PR": "9", "WHY": ASKED}.items():
        monkeypatch.setenv(k, v)
    assert ap.main(["accept-ask"]) == 0
    assert len(comments_of(fake.calls)) == 1, fake.calls


def test_c1_the_follow_job_runs_after_the_verdict_with_the_text_through_env():
    jobs = workflow("merge-verdict.yml")["jobs"]
    verdict = jobs["verdict"]
    for out in ("pr", "issue", "head", "conclusion", "summary"):
        assert out in (verdict.get("outputs") or {}), f"the verdict job has no output {out}"
    follow_job = jobs.get("follow")
    assert follow_job, "merge-verdict.yml has no job `follow`"
    assert follow_job.get("needs") in ("verdict", ["verdict"]), follow_job.get("needs")
    steps = [s for s in follow_job.get("steps") or [] if "verdict-follow" in str(s.get("run") or "")]
    assert len(steps) == 1, "follow runs autopilot.py verdict-follow"
    assert "${{" not in steps[0]["run"], "the verdict's text reaches the script only through env"
    env = steps[0].get("env") or {}
    assert "needs.verdict.outputs.summary" in str(env.get("SUMMARY")), env
    assert "needs.verdict.outputs.conclusion" in str(env.get("CONCLUSION")), env


# C2 ------------------------------------------------------------------------

GATE = 6345823


def check(conclusion, summary, app=GATE, at="2026-12-26T05:00:00Z", cid=1, name="Merge verdict"):
    return {"id": cid, "name": name, "status": "completed", "conclusion": conclusion, "completed_at": at,
            "app": {"id": app}, "output": {"summary": summary}}


def test_c2_the_latest_verdict_of_dilux_gate_that_asks_for_accepted_is_picked():
    pick = getattr(ap, "accept_asked_verdict", None)
    assert callable(pick), "autopilot.accept_asked_verdict is missing"
    asked = check("failure", ASKED, at="2026-12-26T05:00:00Z", cid=2)
    assert pick([asked], GATE) == asked
    # Another App's check of the same name never counts.
    assert pick([check("failure", ASKED, app=15368)], GATE) is None
    # The latest decides: a later pass, or a later other refusal, is not asked.
    assert pick([asked, check("success", "ok", at="2026-12-26T06:00:00Z", cid=3)], GATE) is None
    assert pick([asked, check("failure", "Gates failed", at="2026-12-26T06:00:00Z", cid=3)], GATE) is None
    assert pick([check("failure", "Gates failed", at="2026-12-26T04:00:00Z"), asked], GATE) == asked
    assert pick([check("failure", ASKED, name="Other")], GATE) is None
    assert pick([], GATE) is None


def again(monkeypatch, prs, checks_at):
    def answer(args):
        if args[:2] == ["api", "graphql"]:
            return json.dumps({"data": {"repository": {"issue": {"closedByPullRequestsReferences": {"nodes": prs}}}}})
        path = next((a for a in args if "/check-runs" in a), "")
        if path:
            head = re.search(r"/commits/([^/]+)", path).group(1)
            return json.dumps([{"check_runs": checks_at.get(head, [])}])
        return ""
    fake = Fake(answer)
    monkeypatch.setattr(ap, "gh", fake)
    redone = []
    monkeypatch.setattr(ap, "decision_redo", lambda repo, pr, head, *a, **k: redone.append((pr, head, k.get("board", True))) or ("rerun", "1"), raising=False)
    for k, v in {"GITHUB_REPOSITORY": REPO, "NUMBER": "7"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("PR", raising=False)
    code = ap.main(["verdict-again"])
    return code, redone, fake.calls


def test_c2_a_persons_accepted_decides_the_verdict_again_at_that_head(monkeypatch):
    other = "b" * 40
    prs = [{"number": 9, "state": "OPEN", "headRefOid": HEAD}, {"number": 10, "state": "OPEN", "headRefOid": other},
           {"number": 11, "state": "CLOSED", "headRefOid": "c" * 40}]
    code, redone, calls = again(monkeypatch, prs, {HEAD: [check("failure", ASKED)], other: [check("failure", "Gates failed")],
                                                   "c" * 40: [check("failure", ASKED)]})
    # The run's token cannot write the board: verdict-again leaves it.
    assert code == 0 and redone == [(9, HEAD, False)], (redone, calls)
    # Nothing pushed, no run of the verdict started by hand: only the decision.
    assert not any("rerun" in " ".join(c) or "dispatches" in " ".join(c) or c[:1] == ["push"] for c in calls), calls


def test_c2_nothing_is_decided_again_without_an_accept_asked_verdict(monkeypatch):
    code, redone, _ = again(monkeypatch, [{"number": 9, "state": "OPEN", "headRefOid": HEAD}], {HEAD: [check("success", "ok")]})
    assert code == 0 and redone == []


def test_c2_decision_redo_reruns_the_heads_decision_and_marks_the_board(monkeypatch):
    assert callable(getattr(ap, "decision_redo", None)), "autopilot.decision_redo is missing"
    calls, boards = [], []

    def answer(args):
        calls.append(args)
        if "actions/runs?head_sha=" in args[1]:
            return json.dumps({"workflow_runs": [{"id": 5, "status": "completed"}]})
        if args[1].endswith("/runs/5/jobs?filter=latest&per_page=100"):
            return json.dumps({"jobs": [{"id": 77, "name": "auto-merge / " + ap.DECISION_JOB}]})
        return "{}"
    monkeypatch.setattr(ap, "gh", lambda *a, input_text=None: answer(list(a)))
    monkeypatch.setattr(ap, "all_pages", lambda read, path, key=None: json.loads(read("api", path))[key])
    monkeypatch.setattr(ap, "mirrored_job", lambda repo, head, run_id, job_id, read=None: (run_id, job_id))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **keys: boards.append((n, item, keys)))
    status, _ = ap.decision_redo(REPO, 9, HEAD)
    assert status == "rerun", calls
    assert ["api", "-X", "POST", f"repos/{REPO}/actions/jobs/77/rerun"] in calls, calls
    assert boards == [(9, "pr", {"decision_rerun_head": HEAD})], boards
    boards.clear()
    assert ap.decision_redo(REPO, 9, HEAD, board=False)[0] == "rerun" and boards == [], boards


def test_c2_the_issues_workflow_asks_it_on_accepted():
    jobs = workflow("issues.yml")["jobs"]
    job = jobs.get("verdict-again")
    assert job, "issues.yml has no job `verdict-again`"
    cond = str(job.get("if") or "")
    assert "github.event_name == 'issues'" in cond and "github.event.action == 'labeled'" in cond, cond
    assert "github.event.label.name == 'accepted'" in cond, cond
    perms = job.get("permissions") or {}
    assert perms.get("actions") == "write" and perms.get("checks") == "read", perms
    assert all(v in ("read", "none") for k, v in perms.items() if k != "actions"), perms
    run = [s for s in job.get("steps") or [] if "verdict-again" in str(s.get("run") or "")]
    assert len(run) == 1 and "${{" not in run[0]["run"], run
    assert "github.event.issue.number" in str((run[0].get("env") or {}).get("NUMBER")), run
    checkout = [s for s in job.get("steps") or [] if str(s.get("uses") or "").startswith("actions/checkout")]
    assert checkout and (checkout[0].get("with") or {}).get("persist-credentials") is False, checkout
    assert not job.get("environment") and "secrets." not in yaml.safe_dump(job), job


# C3 ------------------------------------------------------------------------

def accepted_by(actor_type):
    return {"labels": {"nodes": [{"name": "accepted"}, {"name": "lane:platform"}]},
            "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                         "actor": {"__typename": actor_type, "login": "someone" if actor_type == "User" else ap.BOT}}]}}


def test_c3_a_bots_accepted_starts_nothing():
    job = workflow("issues.yml")["jobs"].get("verdict-again")
    assert job, "issues.yml has no job `verdict-again`"
    cond = str(job.get("if") or "")
    assert "github.event.sender.type != 'Bot'" in cond, cond


def test_c3_a_bots_accepted_leaves_the_verdict_refusing():
    import autonomy
    policy = autonomy.merge(autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, autonomy.CENTRAL)
    assert ap.decision_lane(policy, "platform", accepted_by("Bot")) == "platform", "a bot's accepted keeps the policy's lane"
    assert ap.decision_lane(policy, "platform", accepted_by("User")) == ap.LANE, "a person's carries it"
    assert not ap.person_accepted(accepted_by("Bot")) and ap.person_accepted(accepted_by("User"))


# C4 ------------------------------------------------------------------------

# The engine's widening stop of HEAD, as widening_stop_apply records it.
G7_BOARD = {"stop_kind": "g7", "stop_head": HEAD, "stop_ref": "r1", "stop_refusal": "widening"}


def unstop(monkeypatch, labels, board, intact=True, by_bot=True):
    done = {"removed": [], "boards": [], "redone": []}
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"labels": [{"name": n} for n in labels]})
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(board), intact))
    monkeypatch.setattr(ap, "stopped_by_bot", lambda repo, n: by_bot)
    monkeypatch.setattr(ap, "remove_needs_human", lambda repo, n, run=None: done["removed"].append(n) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **keys: done["boards"].append((n, item, keys)))
    monkeypatch.setattr(ap, "decision_redo", lambda repo, pr, head, *a, **k: done["redone"].append((pr, head)) or ("rerun", "1"), raising=False)
    monkeypatch.setattr(ap, "gh", Fake())
    fn = getattr(ap, "verdict_unstop", None)
    assert callable(fn), "autopilot.verdict_unstop is missing"
    return fn(REPO, 9, HEAD), done


def test_c4_the_engines_own_stop_of_that_head_comes_off_and_the_merge_is_decided_again(monkeypatch):
    ok, done = unstop(monkeypatch, ["autopilot", "needs-human"], G7_BOARD)
    assert ok is True, done
    assert done["removed"] == [9], done
    assert done["boards"] == [(9, "pr", {ap.STOP_LIFTED: HEAD}), (9, "pr", ap.stop_over())], done
    assert done["redone"] == [(9, HEAD)], done


def test_c4_engine_unstop_ok_decides_it():
    fn = getattr(ap, "engine_unstop_ok", None)
    assert callable(fn), "autopilot.engine_unstop_ok is missing"
    assert fn(["needs-human"], G7_BOARD, True, HEAD, True) is True


def test_c4_a_passed_verdict_calls_verdict_unstop(monkeypatch):
    code, calls, unstops = follow(monkeypatch, "success", "Every required check passed", [])
    assert code == 0 and unstops == [(REPO, "9", HEAD)], unstops
    assert comments_of(calls) == [], calls


def test_c4_the_follow_token_can_take_the_label_off_and_rerun_the_decision():
    job = workflow("merge-verdict.yml")["jobs"].get("follow") or {}
    token = [s for s in job.get("steps") or [] if str(s.get("uses") or "").startswith("actions/create-github-app-token")]
    assert len(token) == 1, "follow creates its own dilux-bot token"
    w = token[0].get("with") or {}
    assert "DILUX_BOT_PRIVATE_KEY" in str(w.get("private-key")), w
    for perm in ("issues", "pull-requests", "actions"):
        assert w.get(f"permission-{perm}") == "write", w


# C5 ------------------------------------------------------------------------

OTHERS = {
    "a person's own": (["needs-human"], G7_BOARD, True, False),
    "a question": (["needs-human"], {"stop_kind": "agent", "stop_head": HEAD}, True, True),
    "an issue labelled security": (["needs-human", "security"], G7_BOARD, True, True),
    "spent rounds": (["needs-human"], {"stop_kind": "rounds", "stop_head": HEAD}, True, True),
    "a stop of another kind": (["needs-human"], {"stop_kind": "g6", "stop_head": HEAD}, True, True),
    "a stop at another head": (["needs-human"], {"stop_kind": "g7", "stop_head": "b" * 40}, True, True),
    "a board edited by hand": (["needs-human"], G7_BOARD, False, True),
    "a cause with a pass of its own": (["needs-human"], {**G7_BOARD, "rate_limited": True}, True, True),
    "no needs-human": (["autopilot"], G7_BOARD, True, True),
    # A g7 stop is also G7's own rules, which `Merge verdict` does not read.
    "G7 refusing it for evidence at the head": (["needs-human"], {**G7_BOARD, "stop_refusal": "evidence", "refusal_fix_head": HEAD, "refusal_fix_kind": "evidence"}, True, True),
    "G7 refusing it as untested at the head": (["needs-human"], {**G7_BOARD, "stop_refusal": "untested", "refusal_fix_head": HEAD, "refusal_fix_kind": "untested"}, True, True),
    "G7 refusing it for evidence, its rounds spent at an older head": (
        ["needs-human"], {**G7_BOARD, "stop_refusal": "evidence", "refusal_fix_head": "c" * 40, "refusal_fix_kind": "evidence"}, True, True),
    "a widening stop of this head already lifted once": (["needs-human"], {**G7_BOARD, "stop_lifted_head": HEAD}, True, True),
    # What the stop at this head records decides it, never refusal_fix_kind.
    "a g7 stop that records no kind for this head": (
        ["needs-human"], {**G7_BOARD, "stop_refusal": None, "refusal_fix_head": "c" * 40, "refusal_fix_kind": "widening"}, True, True),
    "a g7 stop of evidence at the head, an older head's widening on the board": (
        ["needs-human"], {**G7_BOARD, "stop_refusal": "evidence", "refusal_fix_head": "c" * 40, "refusal_fix_kind": "widening"}, True, True),
}


def test_c4_a_widening_refused_at_the_head_still_comes_off():
    board = {**G7_BOARD, "refusal_fix_head": HEAD, "refusal_fix_kind": "widening"}
    assert ap.engine_unstop_ok(["needs-human"], board, True, HEAD, True) is True


OLD = "c" * 40


def stopped_at(monkeypatch, board, stop):
    """BOARD after STOP (a callable given the repository) recorded the stop
    at HEAD, GitHub replaced by fixtures: the board it leaves."""
    board = dict(board)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(board), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **keys: board.update(keys))
    monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"headRefOid": HEAD})
    monkeypatch.setattr(ap, "gh", Fake())
    stop(REPO)
    return board


def test_c5_an_older_heads_widening_then_g7s_own_refusal_at_the_new_head_stays(monkeypatch):
    # The last round fixed a widening at OLD; the new HEAD is refused for
    # evidence (or untested) with the rounds spent, so refusal_fix_kind is
    # still OLD's widening. The verdict passes: the label stays, nothing runs.
    spent = {"rounds": 3, "refusal_fix_head": OLD, "refusal_fix_kind": "widening", "refusal_fix_why": "widening not asked: x",
             "refusal_fix_rounds": 2}
    stops = {
        "evidence": lambda repo: ap.evidence_stop_apply(repo, 9, 7, ap.EVIDENCE_MISSING + " a test"),
        "untested, recorded with its kind": lambda repo: ap.record_stop(repo, 9, "g7", HEAD, refusal="untested"),
        "untested, recorded with no kind": lambda repo: ap.record_stop(repo, 9, "g7", HEAD),
        "untested, the agent's stop": lambda repo: ap.record_stop(repo, 9, "agent", HEAD),
    }
    for name, stop in stops.items():
        board = stopped_at(monkeypatch, spent, stop)
        assert board.get("stop_head") == HEAD and board.get("refusal_fix_kind") == "widening", (name, board)
        assert board.get("stop_refusal") != "widening", (name, board)
        assert ap.engine_unstop_ok(["needs-human"], board, True, HEAD, True) is False, name
        for _ in range(2):
            ok, done = unstop(monkeypatch, ["autopilot", "needs-human"], board)
            assert ok is False and done == {"removed": [], "boards": [], "redone": []}, (name, done)


def test_c4_the_widening_stop_records_its_own_kind_and_head(monkeypatch):
    why = ap.WIDENING_NOT_ASKED + " Widens: x"
    board = stopped_at(monkeypatch, {"refusal_fix_head": OLD, "refusal_fix_kind": "evidence"},
                       lambda repo: ap.widening_stop_apply(repo, 9, 7, why))
    assert board.get("stop_kind") == "g7" and board.get("stop_head") == HEAD and board.get("stop_refusal") == "widening", board
    assert ap.engine_unstop_ok(["needs-human"], board, True, HEAD, True) is True


def test_c5_a_g7_stop_takes_only_the_refusal_of_its_own_head(monkeypatch):
    at_head = stopped_at(monkeypatch, {"refusal_fix_head": HEAD, "refusal_fix_kind": "untested"},
                         lambda repo: ap.record_stop(repo, 9, "g7", HEAD))
    assert at_head.get("stop_refusal") == "untested", at_head
    older = stopped_at(monkeypatch, {"refusal_fix_head": OLD, "refusal_fix_kind": "widening"},
                       lambda repo: ap.record_stop(repo, 9, "g7", HEAD))
    assert older.get("stop_refusal") is None, older


def test_c5_the_sweep_keeps_a_stops_refusal_only_at_its_head():
    pr = {"head": HEAD, "labels": ["needs-human"], "by_bot": True, "merge": "CLEAN"}
    same = ap.engine_stop_step(pr, {**G7_BOARD}, {"accepted": True}, "r2", 5, "g7")[2]
    assert same.get("stop_refusal") == "widening", same
    moved = ap.engine_stop_step(dict(pr, head="b" * 40), {**G7_BOARD}, {"accepted": True}, "r2", 5, "g7")[2]
    assert moved.get("stop_refusal") is None, moved


def test_c5_a_g7_stop_of_g7s_own_rules_is_left_on_every_pass(monkeypatch):
    # The loop guard: a pass after the decision stopped it again writes nothing.
    board = {**G7_BOARD, "stop_refusal": "evidence", "refusal_fix_head": HEAD, "refusal_fix_kind": "evidence"}
    for _ in range(2):
        ok, done = unstop(monkeypatch, ["autopilot", "needs-human"], board)
        assert ok is False and done == {"removed": [], "boards": [], "redone": []}, done


def test_c4_a_decision_that_cannot_run_again_puts_the_stop_back(monkeypatch):
    for outcome in (("none", ""), ("refused", "run 1: too old"), ap.DecisionUnread("runs unread")):
        def redo(repo, pr, head, *a, outcome=outcome, **k):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        done = {"removed": [], "boards": []}
        fake = Fake()
        monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"labels": [{"name": "needs-human"}]})
        monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(G7_BOARD), True))
        monkeypatch.setattr(ap, "stopped_by_bot", lambda repo, n: True)
        monkeypatch.setattr(ap, "remove_needs_human", lambda repo, n, run=None: done["removed"].append(n) or "")
        monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **keys: done["boards"].append(keys))
        monkeypatch.setattr(ap, "decision_redo", redo)
        monkeypatch.setattr(ap, "gh", fake)
        try:
            ap.verdict_unstop(REPO, 9, HEAD)
        except RuntimeError as err:
            assert "its stop is back" in str(err), err
        else:
            raise AssertionError(f"{outcome}: verdict_unstop did not say the decision did not run again")
        back = {**{k: G7_BOARD.get(k) for k in ap.STOP_RECORD}, ap.STOP_LIFTED: None}
        assert done["boards"] == [{ap.STOP_LIFTED: HEAD}, ap.stop_over(), back], (outcome, done)
        assert ["pr", "edit", "9", "--repo", REPO, "--add-label", "needs-human"] in fake.calls, (outcome, fake.calls)


class Board:
    """A pull request's board and labels, GitHub replaced by fixtures: what
    set_board writes is what board_state reads next; FAIL_AT, the 1-based
    set_board calls that raise."""

    def __init__(self, monkeypatch, board, fail_at=()):
        self.board, self.labels, self.writes, self.redone, self.fail_at = dict(board), ["autopilot", "needs-human"], [], [], set(fail_at)
        self.fake = Fake()
        monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"labels": [{"name": n} for n in self.labels], "headRefOid": HEAD})
        monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(self.board), True))
        monkeypatch.setattr(ap, "stopped_by_bot", lambda repo, n: True)
        monkeypatch.setattr(ap, "remove_needs_human", lambda repo, n, run=None: self.labels.remove("needs-human") or "")
        monkeypatch.setattr(ap, "set_board", self.set_board)
        monkeypatch.setattr(ap, "decision_redo", lambda repo, pr, head, *a, **k: self.redone.append(head) or ("rerun", "1"))
        monkeypatch.setattr(ap, "gh", self.gh)

    def set_board(self, repo, n, item="issue", body=None, **keys):
        self.writes.append(keys)
        if len(self.writes) in self.fail_at:
            raise RuntimeError("board unwritable")
        self.board.update(keys)

    def gh(self, *args, input_text=None):
        if args[:2] == ("pr", "edit") and "--add-label" in args and "needs-human" not in self.labels:
            self.labels.append("needs-human")
        return self.fake(*args, input_text=input_text)

    def stop_again(self, head=HEAD):
        """The decision run again refused HEAD for a widening: the stop."""
        self.labels.append("needs-human")
        self.board.update(ap.stop_pairs("g7", "r1", head, wait=True, refusal="widening"))


def test_c4_a_heads_stop_is_lifted_at_most_once(monkeypatch):
    # Pass, the decision stops the same head again for a widening (its own
    # second review disagreeing with the verdict's), pass: the second pass
    # writes nothing and runs nothing, and the label stays.
    b = Board(monkeypatch, G7_BOARD)
    assert ap.verdict_unstop(REPO, 9, HEAD) is True
    assert b.board.get(ap.STOP_LIFTED) == HEAD and "needs-human" not in b.labels and b.redone == [HEAD], b.board
    b.stop_again()
    assert b.board.get(ap.STOP_LIFTED) == HEAD, "the stop recorded again keeps the mark"
    writes, calls = len(b.writes), len(b.fake.calls)
    for _ in range(2):
        assert ap.verdict_unstop(REPO, 9, HEAD) is False
    assert len(b.writes) == writes and len(b.fake.calls) == calls and b.redone == [HEAD], (b.writes, b.fake.calls)
    assert "needs-human" in b.labels


def test_c4_a_new_head_lifts_once_again(monkeypatch):
    b = Board(monkeypatch, {**G7_BOARD, "stop_head": OLD, ap.STOP_LIFTED: OLD})
    b.board.update(ap.stop_pairs("g7", "r1", HEAD, wait=True, refusal="widening"))
    assert ap.verdict_unstop(REPO, 9, HEAD) is True
    assert b.board.get(ap.STOP_LIFTED) == HEAD and b.redone == [HEAD], b.board


def test_c4_a_board_write_that_fails_after_the_label_came_off_puts_it_back(monkeypatch):
    # The mark is written (1), the label comes off, stop_over fails (2): the
    # label goes back and the mark with the stop (3), so `follow` can retry.
    b = Board(monkeypatch, G7_BOARD, fail_at={2})
    try:
        ap.verdict_unstop(REPO, 9, HEAD)
    except RuntimeError as err:
        assert "its label is back" in str(err), err
    else:
        raise AssertionError("verdict_unstop did not say the board could not be written")
    assert "needs-human" in b.labels and b.redone == [], b.labels
    assert b.board.get(ap.STOP_LIFTED) is None and b.board.get("stop_refusal") == "widening", b.board
    assert ap.verdict_unstop(REPO, 9, HEAD) is True, "a re-run of follow still tries"


def test_c4_a_decision_that_cannot_run_again_takes_the_mark_back(monkeypatch):
    b = Board(monkeypatch, G7_BOARD)
    monkeypatch.setattr(ap, "decision_redo", lambda repo, pr, head, *a, **k: ("none", ""))
    try:
        ap.verdict_unstop(REPO, 9, HEAD)
    except RuntimeError:
        pass
    assert "needs-human" in b.labels and b.board.get(ap.STOP_LIFTED) is None and b.board.get("stop_head") == HEAD, b.board


def test_c5_engine_unstop_ok_leaves_any_other_needs_human():
    fn = getattr(ap, "engine_unstop_ok", None)
    assert callable(fn), "autopilot.engine_unstop_ok is missing"
    for cause, (labels, board, intact, by_bot) in OTHERS.items():
        assert fn(labels, board, intact, HEAD, by_bot) is False, cause


def test_c5_the_label_stays_and_nothing_is_merged(monkeypatch):
    for cause, (labels, board, intact, by_bot) in OTHERS.items():
        ok, done = unstop(monkeypatch, labels, board, intact, by_bot)
        assert ok is False, cause
        assert done == {"removed": [], "boards": [], "redone": []}, (cause, done)


# C6 ------------------------------------------------------------------------

WRITES = ("issues", "pull-requests")


def every_job():
    for path in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, job in (data.get("jobs") or {}).items():
            yield path.name, name, job or {}


def writes(job):
    """What of WRITES the job's token, or a token it creates, can write."""
    perms = job.get("permissions")
    found = set()
    if perms in ("write-all",) or perms is None and "uses" not in job:
        found.add("unknown permissions")
    if isinstance(perms, dict):
        found |= {k for k in WRITES if perms.get(k) == "write"}
    for step in job.get("steps") or []:
        if str(step.get("uses") or "").startswith("actions/create-github-app-token"):
            w = step.get("with") or {}
            found |= {k for k in WRITES if w.get(f"permission-{k}") == "write"}
            if not any(str(k).startswith("permission-") for k in w):
                found.add("an App token with every permission of its installation")
    return found


def test_c6_no_job_that_holds_dilux_gates_key_can_write_issues_or_pull_requests():
    holders = [(f, n, j) for f, n, j in every_job() if "DX_GATE_PRIVATE_KEY" in yaml.safe_dump(j)]
    assert holders, "a job holds dilux-gate's key"
    for f, n, j in holders:
        assert "uses" not in j and j.get("secrets") != "inherit", f"{f}:{n} passes the key's environment on"
        assert writes(j) == set(), f"{f}:{n} holds dilux-gate's key and can write {sorted(writes(j))}"


def test_c6_the_follow_job_holds_the_writing_token_and_not_the_key():
    jobs = workflow("merge-verdict.yml")["jobs"]
    follow_job = jobs.get("follow") or {}
    assert follow_job, "merge-verdict.yml has no job `follow`"
    text = yaml.safe_dump(follow_job)
    assert "DX_GATE" not in text and not follow_job.get("environment"), "follow never holds dilux-gate's key"
    assert writes(follow_job) == set(WRITES), writes(follow_job)
    assert (follow_job.get("permissions") or {}) == {"contents": "read"}, follow_job.get("permissions")
    again = workflow("issues.yml")["jobs"].get("verdict-again") or {}
    assert again and "secrets." not in yaml.safe_dump(again) and writes(again) == set(), again


def test_c4_a_refused_rerun_leaves_no_rerun_mark_on_the_restored_board(monkeypatch):
    # GitHub refuses the re-run of the head's decision: the board goes back
    # as it was, with no `decision_rerun_head` left by the refused re-run.
    b = Board(monkeypatch, G7_BOARD)
    monkeypatch.setattr(ap, "decision_redo", REAL_DECISION_REDO)
    monkeypatch.setattr(ap, "all_pages", lambda *a, **k: [])
    monkeypatch.setattr(ap, "decision_job", lambda runs, jobs: (1, 2))
    monkeypatch.setattr(ap, "mirrored_job", lambda repo, head, run, job: (run, job))

    def refuse(*args, input_text=None):
        if args[:3] == ("api", "-X", "POST"):
            raise RuntimeError("run too old")
        return b.gh(*args, input_text=input_text)

    monkeypatch.setattr(ap, "gh", refuse)
    try:
        ap.verdict_unstop(REPO, 9, HEAD)
    except RuntimeError as err:
        assert "its stop is back" in str(err), err
    else:
        raise AssertionError("verdict_unstop did not say the decision did not run again")
    assert "needs-human" in b.labels and b.board.get("decision_rerun_head") is None, b.board
    assert all("decision_rerun_head" not in w for w in b.writes), b.writes
