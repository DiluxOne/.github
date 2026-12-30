"""#1763 C2: when a reproduced bug's fix needs `accepted` and nobody who
decides accepted its report, it is asked once, on the report, never on the
lane's own issue; and the answer there counts for the fix: the verdict that
asked is decided again, with no other step.

The commands run with GitHub replaced by fixtures."""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1763_ask", "autopilot.py")
REPO, HEAD = "DiluxOne/.github", "c" * 40
REPORT, LANE, PR = 1759, 1760, 1761
ASKED = ("accept asked: Controls: policy/autonomy.yml: only an issue a person accepted carries it; "
         "add `accepted` to its issue if it is wanted")


def lane_issue(author="dilux-bot"):
    p = ap.repro.prd(REPORT, f"https://github.com/{REPO}/actions/runs/42", "a" * 64, "b" * 40)
    return {"number": LANE, "title": p["title"], "body": p["body"], "state": "OPEN", "author": {"login": author},
            "labels": {"nodes": []}, "timelineItems": {"nodes": []}}


def report_issue(accepted=False, state="OPEN"):
    event = {"__typename": "LabeledEvent", "createdAt": "2026-12-26T18:15:00Z", "label": {"name": "accepted"},
             "actor": {"__typename": "User", "login": "maint"}}
    return {"number": REPORT, "state": state, "title": "Two reviews", "author": {"login": "someone"}, "body": "### Problem\n\nx\n", "lastEditedAt": None,
            "labels": {"nodes": [{"name": "accepted"}] if accepted else []}, "timelineItems": {"nodes": [event] if accepted else []}}


class World:
    """The issues and their comments; what the commands write is kept."""

    def __init__(self, monkeypatch, lane=None, report=None, comments=None):
        self.issues = {LANE: lane or lane_issue(), REPORT: report or report_issue()}
        self.comments = {LANE: [], REPORT: [], **(comments or {})}
        monkeypatch.setattr(ap, "gh", self.gh)
        monkeypatch.setattr(ap.autonomy, "read_issue", lambda repo, n: self.issues[int(n)])
        monkeypatch.setattr(ap.autonomy, "may_accept_live", lambda repo, who, n="": who == "maint")
        monkeypatch.setattr(ap, "issue_comments", lambda repo, n: self.comments[int(n)])
        monkeypatch.setattr(ap, "pr_json", lambda repo, pr, fields: {"author": {"login": ap.BOT}, "labels": [{"name": "autopilot"}],
                                                                     "closingIssuesReferences": [{"number": LANE}]})
        for k, v in {"GITHUB_REPOSITORY": REPO, "PR": str(PR), "WHY": ASKED}.items():
            monkeypatch.setenv(k, v)

    def gh(self, *args, input_text=None):
        if args[:2] == ("api", "graphql"):
            n = next((int(m.group(1)) for a in args if (m := re.fullmatch(r"number=(\d+)", a))), 0)
            return json.dumps({"data": {"repository": {"issue": self.issues.get(n)}}})
        if args[:2] == ("issue", "view"):
            return json.dumps(self.issues[int(args[2])])
        if args[:2] == ("issue", "comment"):
            self.comments[int(args[2])].append({"user": {"login": ap.BOT}, "body": args[args.index("--body") + 1]})
        return ""

    def asks(self, n):
        return [c["body"] for c in self.comments[n] if c["body"].startswith(ap.ACCEPT_ASK_MARK)]


def test_c2_accepted_is_asked_once_and_on_the_report(monkeypatch):
    w = World(monkeypatch)
    assert ap.main(["accept-ask"]) == 0
    assert ap.main(["accept-ask"]) == 0
    assert (len(w.asks(REPORT)), len(w.asks(LANE))) == (1, 0), w.comments
    said = w.asks(REPORT)[0]
    assert f"`accepted` to https://github.com/{REPO}/issues/{REPORT}" in said, said
    assert f"#{PR}" in said and f"#{LANE}" in said and "policy/autonomy.yml" in said, said
    # The one answer counts for both, and it says so.
    assert "counts for this report and for its fix" in said, said


def test_c2_an_ask_already_on_the_lanes_issue_is_not_repeated_on_the_report(monkeypatch):
    w = World(monkeypatch, comments={LANE: [{"user": {"login": ap.BOT}, "body": ap.ACCEPT_ASK_MARK + "\nasked"}]})
    w_before = len(w.comments[REPORT])
    assert ap.main(["accept-ask"]) == 0
    assert len(w.comments[REPORT]) == w_before == 0
    # A person's comment with the mark is no ask of the bot's.
    w = World(monkeypatch, comments={LANE: [{"user": {"login": "someone"}, "body": ap.ACCEPT_ASK_MARK}]})
    assert ap.main(["accept-ask"]) == 0
    assert len(w.asks(REPORT)) == 1, "nothing asked for `accepted` on the report"


def test_c2_an_accepted_report_is_asked_nothing(monkeypatch):
    w = World(monkeypatch, report=report_issue(accepted=True))
    assert ap.main(["accept-ask"]) == 0
    assert (w.asks(REPORT), w.asks(LANE)) == ([], []), "a report already accepted is asked again"


def test_c2_the_ask_stays_on_the_issue_when_no_open_report_is_its_own(monkeypatch):
    # An issue a person wrote with the lane's title and text, or a report
    # closed since: the one the pull request closes, as before.
    for kw in ({"lane": lane_issue(author="mallory")}, {"report": report_issue(state="CLOSED")}):
        w = World(monkeypatch, **kw)
        assert ap.main(["accept-ask"]) == 0
        assert (len(w.asks(LANE)), len(w.asks(REPORT))) == (1, 0), kw


GATE = 6345823


def test_c2_the_answer_on_the_report_decides_the_fix_again(monkeypatch):
    fix = {"number": PR, "state": "OPEN", "headRefOid": HEAD}
    forged = {"number": 9, "state": "OPEN", "headRefOid": "d" * 40}
    node = lambda issue, pr: {**issue, "closedByPullRequestsReferences": {"nodes": [pr]}}
    verdict = {"id": 1, "name": "Merge verdict", "conclusion": "failure", "completed_at": "2026-12-26T18:37:00Z", "app": {"id": GATE},
               "output": {"summary": ASKED}}

    def gh(*args, input_text=None):
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"issue": {"closedByPullRequestsReferences": {"nodes": []}},
                                                       "issues": {"nodes": [node(lane_issue(), fix), node(lane_issue(author="mallory"), forged)]}}}})
        return json.dumps([{"check_runs": [verdict]}])

    redone = []
    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "decision_redo", lambda repo, pr, head, *a, **k: redone.append((pr, head, k.get("board", True))) or ("rerun", "1"))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("NUMBER", str(REPORT))
    assert ap.main(["verdict-again"]) == 0
    assert redone == [(PR, HEAD, False)], "accepting the report does not decide its fix again"
    # Another issue's `accepted` decides nothing of it.
    redone.clear()
    monkeypatch.setenv("NUMBER", "1700")
    assert ap.main(["verdict-again"]) == 0
    assert redone == []
