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
    src = (ROOT / "scripts" / "autopilot.py").read_text(encoding="utf-8")
    body = src.split("def sweep_decision_rerun(", 1)[1].split("\ndef ", 1)[0]
    assert "stale_verdicts(" in body and "rereview_apply(" in body and "verdict_rerun_policy" in body
