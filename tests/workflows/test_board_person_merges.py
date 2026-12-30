"""#1282 C2: a pull request whose merge decision said `A human merges this
one: <why>` shows on its board that it waits on the maintainer's merge, not
on "checks running" while GitHub still expects a check
(DiluxOne/dilux-agentic-workflow#119 to #122). `merge-method.py person`
prints the line and writes `person_merges` / `person_merges_head` on the
pull request's board; `merge` clears them when auto-merge turns on;
waiting.py's `blocker` reads them at the current head only; every path of
auto-merge.yml that leaves the merge to a person calls it."""
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AUTO_MERGE = (ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8")
HEAD = "a" * 40
WHY = "risk is high (above the lane's medium)"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def env(monkeypatch, **more):
    for k, v in dict({"GITHUB_REPOSITORY": "o/r", "PR": "8", "HEAD": HEAD}, **more).items():
        monkeypatch.setenv(k, v)


def test_person_mode_writes_the_reason_at_the_head(monkeypatch, capsys):
    mm = load("merge_method_person", "scripts/merge-method.py")
    # #1377: its board read, with no round under way on it.
    monkeypatch.setattr(mm, "read_board", lambda repo, pr: ({}, True), raising=False)
    written = []
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (written.append((repo, str(pr), pairs)), (True, ""))[1])
    env(monkeypatch, WHY=WHY)
    assert mm.main(["person"]) == 0
    assert f"A human merges this one: {WHY}." in capsys.readouterr().out
    # #1391 C7: and the digest of the policy it was decided under;
    # #1477: and how the decision ended, under which engine.
    assert written == [("o/r", "8", (f"person_merges={json.dumps(WHY)}", f"person_merges_head={json.dumps(HEAD)}", "description_mismatch_head=",
                                     f"person_merges_policy={json.dumps(mm.policy_digest())}", 'decision="person"',
                                     f"decision_ref={json.dumps(mm.engine_ref())}",
                                     # #1855: and at which head.
                                     f"decision_head={json.dumps(HEAD)}",
                                     # #1533: a decision clears a rate limit an earlier run met.
                                     "rate_limited=", "rate_limited_head=", "rate_limited_job=", "rate_limited_rerun="))], written


def test_a_board_that_cannot_be_written_only_warns(monkeypatch, capsys):
    mm = load("merge_method_person_warn", "scripts/merge-method.py")
    # #1377: its board read, with no round under way on it.
    monkeypatch.setattr(mm, "read_board", lambda repo, pr: ({}, True), raising=False)
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (False, "HTTP 502"))
    env(monkeypatch, WHY=WHY)
    assert mm.main(["person"]) == 0
    out = capsys.readouterr().out
    assert "::warning::" in out and f"A human merges this one: {WHY}." in out


def test_turning_auto_merge_on_clears_it(monkeypatch):
    mm = load("merge_method_person_clear", "scripts/merge-method.py")
    # #1377: its board read, with no round under way on it.
    monkeypatch.setattr(mm, "read_board", lambda repo, pr: ({}, True), raising=False)
    written = []
    monkeypatch.setattr(mm, "board", lambda repo, pr, *pairs: (written.append(pairs), (True, ""))[1])
    monkeypatch.setattr(mm, "method", lambda repo, base: ("squash", "ok"))
    monkeypatch.setattr(mm, "gh", lambda *a: (0, "", ""))
    monkeypatch.setattr(mm.subprocess, "run", lambda argv, **kw: type("R", (), {
        "returncode": 0, "stdout": json.dumps(WHY) if argv[-1] == "person_merges" else "null", "stderr": ""})())
    env(monkeypatch, BODY="b", BASE_REF="main")
    assert mm.merge() == 0
    assert len(written) == 1, written
    assert "person_merges=" in written[0] and "person_merges_head=" in written[0] and "merge_failed=" in written[0], written


def pend(head=HEAD):
    return {"number": 8, "isDraft": False, "author": {"login": "someone"}, "labels": {"nodes": []},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": "PENDING"}}}]}}


def test_the_board_waits_on_the_maintainers_merge_at_its_head(monkeypatch):
    w = load("waiting_person_merges", "scripts/waiting.py")
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: ({"person_merges": WHY, "person_merges_head": HEAD}, True))
    assert w.blocker(pend()) == (f"a person's merge: {WHY}", w.MAINTAINER)
    # A later head is decided again by its own pipeline: its checks'.
    assert w.blocker(pend("d" * 40)) == ("checks running", w.CHECKS)
    # The merge's failure at the head comes first.
    monkeypatch.setattr(w, "board_of", lambda item, read_all=None: (
        {"person_merges": WHY, "person_merges_head": HEAD, "merge_failed": "the merge failed: x", "merge_failed_head": HEAD}, True))
    assert w.blocker(pend()) == ("the merge failed: x", w.MAINTAINER)


def test_every_person_path_of_auto_merge_writes_the_board():
    # No bare echo is left: each path calls merge-method.py person.
    bare = [l.strip() for l in AUTO_MERGE.splitlines()
            if re.search(r'echo "A human merges this one: ', l) and "::error::" not in l and "merge-method.py" not in l]
    assert bare == [], bare
    assert AUTO_MERGE.count("merge-method.py\" person") + AUTO_MERGE.count("merge-method.py person") >= 6
    # The reason reaches it through the environment, never ${{ }} in run:.
    assert not re.search(r"WHY=\"?\$\{\{", AUTO_MERGE)


def test_the_board_keys_are_named():
    receipts = (ROOT / "scripts/receipts.py").read_text(encoding="utf-8")
    for key in ("person_merges", "person_merges_head"):
        assert key in receipts, key
