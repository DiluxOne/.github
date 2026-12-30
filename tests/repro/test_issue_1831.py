"""#1831: when `accepted` is added to an issue whose open pull request was
refused by the auto-merge decision for the lack of it (the issue carries the
bot's `dx-accept-asked` mark) while `Merge verdict` passed at that head, the
decision runs again at that head, with no push, as it does when the verdict
was the one that asked."""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
REPO = "DiluxOne/.github"
HEAD = "f" * 40
GATE = 6345823
PASSED = "it touches no control and widens nothing: G7 decides it, as today"
ASKED = ("accept asked: Widens: kinds/wordpress-plugin/network-setup.sh: a protected path that is code or words"
         ": only an issue a person accepted carries it; add `accepted` to its issue if it is wanted")


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1831", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load()


def accepted_added(monkeypatch, verdict_summary, issue_comments):
    """`verdict-again` for issue 7 whose open pull request 9 has a passed
    verdict at HEAD; GitHub replaced by fixtures. The pull requests whose
    decision ran again."""
    pr = {"number": 9, "state": "OPEN", "headRefOid": HEAD}
    check = {"id": 1, "name": "Merge verdict", "status": "completed", "conclusion": "success" if verdict_summary == PASSED else "failure",
             "completed_at": "2026-12-28T04:30:00Z", "app": {"id": GATE}, "output": {"summary": verdict_summary}}

    def gh(*args, input_text=None):
        args = list(args)
        if args[:2] == ["api", "graphql"]:
            return json.dumps({"data": {"repository": {"issue": {"closedByPullRequestsReferences": {"nodes": [pr]},
                                                                  "comments": {"nodes": issue_comments}}}}})
        path = next((a for a in args if "/check-runs" in a), "")
        if path:
            assert re.search(r"/commits/([^/]+)", path).group(1) == HEAD
            return json.dumps([{"check_runs": [check]}])
        return ""

    redone = []
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "issue_comments", lambda repo, n: issue_comments)
    monkeypatch.setattr(ap, "gate_app_id", lambda: GATE)
    monkeypatch.setattr(ap, "decision_redo", lambda repo, n, head, *a, **k: redone.append((n, head)) or ("rerun", "1"))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("NUMBER", "7")
    monkeypatch.delenv("PR", raising=False)
    code = ap.main(["verdict-again"])
    return code, redone


def test_the_decision_that_asked_for_accepted_runs_again_when_it_is_added_though_the_verdict_passed(monkeypatch):
    asked = [{"user": {"login": ap.BOT}, "body": ap.accept_ask_text(ASKED, REPO, 7, "9")}]
    code, redone = accepted_added(monkeypatch, PASSED, asked)
    assert code == 0 and redone == [(9, HEAD)], redone


def test_nothing_runs_again_when_neither_the_verdict_nor_the_decision_asked(monkeypatch):
    code, redone = accepted_added(monkeypatch, PASSED, [])
    assert code == 0 and redone == [], redone
