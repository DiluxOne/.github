"""#1391 C7: an open pull request whose stored verdict ("a person merges
it", `person_merges` on its board) came from an older policy is decided
again with no person's step once a release changes that policy: the board
keeps the digest of the policy and of decide's rules it was decided under
(`person_merges_policy`, autopilot.verdict_digest), and the hourly sweep
picks the stale ones (autopilot.stale_verdicts): when the review's record
at the head lacks the `reasons`, a full review is asked first (rereview),
else the decision job runs again. Once per digest."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1391_c7", "autopilot.py")
mm = load("merge_method_1391_c7", "merge-method.py")
# #1377: its board read first, with no round under way on it.
mm.read_board = lambda repo, pr: ({}, True)
H = "a" * 40
REASONS = {k: {"answer": "no", "file": "", "line": 0, "why": ""} for k in ("security", "access", "rules", "no-way-back")}


def test_c7_the_digest_follows_the_policy_and_decides_rules():
    text = (ROOT / "policy" / "autonomy.yml").read_text(encoding="utf-8")
    d = ap.verdict_digest(text)
    assert d == ap.verdict_digest(text) and len(d) >= 12
    assert d != ap.verdict_digest(text + "\n# changed\n")
    assert d != ap.verdict_digest(text, version=ap.DECIDE_VERSION + "x")
    assert ap.verdict_digest() == d


def test_c7_person_writes_the_digest_on_the_board(monkeypatch):
    said = []
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (said.append(pairs), (True, ""))[1])
    assert mm.person("o/r", 8, H, "Access: x: a person merges it") == 0
    assert any(p.startswith("person_merges_policy=") and ap.verdict_digest() in p for p in said[0]), said


def test_c7_stale_verdicts_are_picked():
    old = "0" * 16
    now = ap.verdict_digest()
    boards = [
        {"number": 1, "head": H, "board": {"person_merges": "risk high is above the lane's medium", "person_merges_head": H, "person_merges_policy": old}},
        {"number": 2, "head": H, "board": {"person_merges": "risk high is above the lane's medium", "person_merges_head": H}},
        {"number": 3, "head": H, "board": {"person_merges": "x", "person_merges_head": H, "person_merges_policy": now}},
        {"number": 4, "head": H, "board": {"person_merges": "x", "person_merges_head": "b" * 40, "person_merges_policy": old}},
        {"number": 5, "head": H, "board": {"person_merges": "", "person_merges_head": H, "person_merges_policy": old}},
        {"number": 6, "head": H, "board": {"person_merges": "x", "person_merges_head": H, "person_merges_policy": old, "verdict_rerun_policy": now}},
    ]
    records = {1: {"sha": H, "reasons": REASONS}, 2: {"sha": H, "risk": "high"}}
    got = ap.stale_verdicts(boards, records, now)
    assert got == [{"number": 1, "head": H, "action": "redecide"}, {"number": 2, "head": H, "action": "rereview"}], got


def test_c7_no_record_asks_for_the_review_again():
    now = ap.verdict_digest()
    got = ap.stale_verdicts([{"number": 9, "head": H, "board": {"person_merges": "x", "person_merges_head": H}}], {}, now)
    assert got == [{"number": 9, "head": H, "action": "rereview"}]


def test_c7_the_record_is_read_at_the_head():
    mark = ap.REVIEW_MARK
    comments = [{"user": {"login": ap.BOT}, "body": f"{mark}\nold\n<!-- dx-review-record {json.dumps({'sha': 'c' * 40})} -->"},
                {"user": {"login": ap.BOT}, "body": f"{mark}\nnew\n<!-- dx-review-record {json.dumps({'sha': H, 'reasons': REASONS})} -->"},
                {"user": {"login": "someone"}, "body": f"{mark}\n<!-- dx-review-record {json.dumps({'sha': H})} -->"}]
    assert ap.record_at(comments, H) == {"sha": H, "reasons": REASONS}
    assert ap.record_at(comments, "d" * 40) is None


def test_c7_the_sweep_redecides_them():
    wf = (ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8")
    assert "stale verdict" in wf.lower()


OLD = "0" * 16


def sweep(monkeypatch, reasons, fail=(), jobs=True):
    """sweep_decision_rerun on one open pull request (#5) whose verdict came
    from policy OLD, with GitHub's writes failing for FAIL ("rereview",
    "rerun"): what it wrote on the board and what it returns."""
    board = {"person_merges": "Access: x: a person merges it", "person_merges_head": H, "person_merges_policy": OLD}
    writes, calls = [], []
    node = {"number": 5, "isDraft": False, "headRefOid": H, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]}}
    record = {"sha": H, **({"reasons": REASONS} if reasons else {})}
    comments = [{"user": {"login": ap.BOT}, "body": f"{ap.REVIEW_MARK}\n<!-- dx-review-record {json.dumps(record)} -->"}]

    def gh(*args, input_text=None):
        calls.append(args)
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [node]}}}})
        if "comments" in args[1]:
            return json.dumps(comments)
        if "head_sha=" in args[1]:
            return json.dumps({"workflow_runs": [{"id": 77, "status": "completed"}]})
        if args[1].endswith("/jobs?filter=latest&per_page=100"):
            return json.dumps({"jobs": [{"id": 88, "name": "x / " + ap.DECISION_JOB}] if jobs else []})
        if args[:3] == ("api", "-X", "POST"):
            if "rerun" in fail:
                raise RuntimeError("HTTP 403: too old")
            return ""
        raise AssertionError(args)

    def rereview(repo, n, head, body, b, force=False):
        calls.append(("rereview", n))
        if "rereview" in fail:
            raise RuntimeError("HTTP 502")
        return True

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: (dict(board), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item, **keys: (writes.append(keys), board.update({k: v for k, v in keys.items()})))
    monkeypatch.setattr(ap, "rereview_apply", rereview)
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: {"body": "x"})
    monkeypatch.setattr(ap, "checks_done_green", lambda rollup, but_decision=False: True)
    monkeypatch.setattr(ap, "decision_rerun", lambda node, st, ref: ("", "nothing waits on a decision"))
    failed = ap.sweep_decision_rerun("o/r", "f" * 40)
    return board, writes, calls, failed


def marked(board):
    return board.get("verdict_rerun_policy") == ap.verdict_digest()


def test_c7_the_sweep_asks_a_review_then_marks(monkeypatch):
    board, writes, calls, failed = sweep(monkeypatch, reasons=False)
    assert ("rereview", 5) in calls and marked(board) and failed == []
    assert ap.stale_verdicts([{"number": 5, "head": H, "board": board}], {}, ap.verdict_digest()) == []


def test_c7_a_failed_review_ask_is_tried_again(monkeypatch):
    board, writes, calls, failed = sweep(monkeypatch, reasons=False, fail=("rereview",))
    assert not marked(board) and failed == [5]
    assert ap.stale_verdicts([{"number": 5, "head": H, "board": board}], {}, ap.verdict_digest()) != []


def test_c7_the_sweep_reruns_the_decision_then_marks(monkeypatch):
    board, writes, calls, failed = sweep(monkeypatch, reasons=True)
    assert any(c[:3] == ("api", "-X", "POST") for c in calls) and marked(board) and failed == []


def test_c7_no_completed_run_is_left_to_the_next_sweep(monkeypatch):
    board, writes, calls, failed = sweep(monkeypatch, reasons=True, jobs=False)
    assert not marked(board) and writes == []
    assert ap.stale_verdicts([{"number": 5, "head": H, "board": board}], {}, ap.verdict_digest()) != []


def test_c7_a_refused_rerun_asks_a_review_instead(monkeypatch):
    board, writes, calls, failed = sweep(monkeypatch, reasons=True, fail=("rerun",))
    assert ("rereview", 5) in calls and marked(board) and failed == []


def test_c7_a_refused_rerun_and_review_are_tried_again(monkeypatch):
    board, writes, calls, failed = sweep(monkeypatch, reasons=True, fail=("rerun", "rereview"))
    assert not marked(board) and failed == [5]


def test_c7_a_half_done_review_ask_is_asked_again(monkeypatch):
    """The real rereview_apply writes the board's `rereview` key first; when
    the label write after it fails, the next sweep must still ask for the
    review (label and body), not read the key as done and mark it."""
    board = {"person_merges": "Access: x: a person merges it", "person_merges_head": H, "person_merges_policy": OLD}
    node = {"number": 5, "isDraft": False, "headRefOid": H, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]}}
    comments = [{"user": {"login": ap.BOT}, "body": f"{ap.REVIEW_MARK}\n<!-- dx-review-record {json.dumps({'sha': H})} -->"}]
    state = {"fail_label": True}
    asked, bodies = [], []

    def gh(*args, input_text=None):
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"pullRequests": {"nodes": [node]}}}})
        if args[0] == "api" and "comments" in args[1]:
            return json.dumps(comments)
        if args[:2] == ("label", "create"):
            if state["fail_label"]:
                raise RuntimeError("HTTP 502")
            return ""
        if args[:2] == ("pr", "edit"):
            asked.append(args)
            return ""
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: (dict(board), True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item, **keys: board.update(keys))
    monkeypatch.setattr(ap, "set_body", lambda repo, n, body: bodies.append(body))
    monkeypatch.setattr(ap, "pr_json", lambda repo, n, fields: {"body": "x"})
    monkeypatch.setattr(ap, "checks_done_green", lambda rollup, but_decision=False: True)
    monkeypatch.setattr(ap, "decision_rerun", lambda node, st, ref: ("", "nothing waits on a decision"))

    failed = ap.sweep_decision_rerun("o/r", "f" * 40)
    assert board.get("rereview") and not marked(board) and failed == [5] and not asked and not bodies

    state["fail_label"] = False
    failed = ap.sweep_decision_rerun("o/r", "f" * 40)
    assert asked and any("review:full" in a for a in asked) and bodies and marked(board) and failed == []
