"""#1521 C2, C3: the org-sync lane reads whether the commit its issue names
is merged into DiluxOne/.github's main through GitHub's compare. A read
that fails is tried again (three times at most), so one failed read does
not refuse the lane; and a compare that no try could read says so,
distinct from a commit that is not merged."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load():
    spec = importlib.util.spec_from_file_location("autonomy_1521", ROOT / "scripts" / "autonomy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


au = load()
SHA = "d" * 40
FP = "e" * 64


def compare(monkeypatch, answers):
    """gh_bytes stubbed: each compare read gives the next of ANSWERS (None,
    a failed read); the pauses between tries are not waited."""
    left, calls, slept = list(answers), [], []

    def gh_bytes(*args):
        calls.append(args)
        assert "/compare/" in args[1], args
        return left.pop(0) if left else None

    monkeypatch.setattr(au, "gh_bytes", gh_bytes)
    monkeypatch.setattr(au.time, "sleep", lambda s: slept.append(s))
    return calls, slept


def verdict(monkeypatch, answers):
    """sync_accepts on an org-sync issue that passes every step before the
    commit's: the verdict, with the compare reads made."""
    calls, _ = compare(monkeypatch, answers)
    lane = au.load(str(ROOT / "policy" / "autonomy.yml"))["lanes"]["org-sync"]
    author = au.lane_app(lane.get("origin"))
    issue = {"author": {"login": author}, "lastEditedAt": None, "issueType": {"name": lane.get("type") or "Task"},
             "body": f"<!-- dx-lane: org-sync sync: files org: {SHA} files: {FP} -->",
             "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:org-sync"}, "actor": {"login": author}}]}}
    got = au.sync_accepts("org-sync", lane, issue, "DiluxOne/x", {"issue_only": True, "org": lambda sha: au.read_org(sha)})
    return got, calls


def test_c2_a_failed_read_then_ahead_is_merged(monkeypatch):
    calls, slept = compare(monkeypatch, [None, "ahead\n"])
    assert au.read_org(SHA)["merged"] is True
    assert len(calls) == 2 and len(slept) == 1


def test_c2_the_lane_passes_the_commit_step(monkeypatch):
    (ok, why), calls = verdict(monkeypatch, [None, "ahead\n"])
    assert ok is True, why
    assert len(calls) == 2


def test_c2_identical_is_merged_and_behind_is_not(monkeypatch):
    compare(monkeypatch, ["identical\n"])
    assert au.read_org(SHA)["merged"] is True
    for status in ("behind\n", "diverged\n"):
        compare(monkeypatch, [status])
        assert au.read_org(SHA)["merged"] is False


def test_c3_every_read_failing_is_unread_not_unmerged(monkeypatch):
    calls, slept = compare(monkeypatch, [None, "", None, "ahead\n"])
    assert au.read_org(SHA)["merged"] is None
    assert len(calls) == 3, "three tries at most"


def test_c3_the_reason_says_it_could_not_be_read(monkeypatch):
    (ok, unread), _ = verdict(monkeypatch, [None, None, None])
    assert ok is False
    assert "could not be read" in unread
    (ok2, behind), _ = verdict(monkeypatch, ["behind\n"])
    assert ok2 is False
    assert "not merged" in behind and "could not be read" not in behind
    assert "not merged" not in unread
    assert unread != behind
