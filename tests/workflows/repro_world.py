"""#1763: a reproduced report, its lane's issue and the pull requests of
its fix, as scripts/autopilot.py reads and writes them, with GitHub and the
report's board replaced by a small world. Not a test file: pytest collects
only `test_*.py`."""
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


ap = load("autopilot_1763_world", "autopilot.py")
receipts = load("receipts_1763_world", "receipts.py")
REPO, HEAD = "DiluxOne/.github", "c" * 40
REPORT, LANE, PR = 1759, 1760, 1761
REPRO_TEST = f"tests/repro/test_issue_{REPORT}.py"
BODY = ("### Problem\n\nThe second review runs twice.\n\n### Scope\n\n- Once per head.\n\n### Out of scope\n\n- The first review.\n\n"
        "### Acceptance criteria\n\nC1: Given a head, when it is reviewed, then its record is whole.\nC2: Given two heads, when read, then two records.\n"
        "C3: Given one head, when it is reviewed again, then no second one runs.\n\n### Criticality\n\nNormal\n")
# Once the report has its Spec, the reproduction test is C3's.
SPEC = (f"\n### Spec: approach\n\nx\n\n### Spec: files\n\nscripts/x.py\n\n### Spec: tests\n\n- C1 → tests/workflows/test_whole.py\n"
        f"- C2 → tests/workflows/test_two.py\n- C3 → {REPRO_TEST} (existing behaviour)\n")
BOT = {"login": "dilux-bot"}


def pull(number, state="OPEN"):
    return {"number": number, "url": f"https://github.com/{REPO}/pull/{number}", "state": state, "headRefOid": HEAD, "author": BOT,
            "labels": {"nodes": [{"name": "autopilot"}]}}


class World:
    """The report, the lane's issue and its pull requests, the files of each
    commit and the report's board; what the commands write is kept."""

    def __init__(self, monkeypatch, prs=(), body=BODY, lane_state="OPEN", own=(), files=None, board=None, who="maint", labels=("accepted",)):
        spec = {"run": "python3 -m pytest {test}", "junit": "build/j.xml", "test": REPRO_TEST}
        p = ap.repro.prd(REPORT, f"https://github.com/{REPO}/actions/runs/42", "a" * 64, "b" * 40, "python", spec, "Python test")
        self.lane = {"number": LANE, "url": f"https://github.com/{REPO}/issues/{LANE}", "title": p["title"], "body": p["body"], "state": lane_state,
                     "author": BOT, "labels": {"nodes": [{"name": "lane:bugfix-reproduced"}]}, "closedByPullRequestsReferences": {"nodes": list(prs)}}
        self.report = {"number": REPORT, "state": "OPEN", "title": "Two reviews", "author": {"login": "someone"}, "body": body, "lastEditedAt": None,
                       "labels": {"nodes": [{"name": n} for n in labels]}, "closedByPullRequestsReferences": {"nodes": list(own)},
                       "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "createdAt": "2026-12-26T18:15:00Z", "label": {"name": "accepted"},
                                                    "actor": {"__typename": "User", "login": who}}]}}
        self.files = files or {HEAD: [REPRO_TEST], "HEAD": []}
        self.board, self.comments, self.calls = dict(board or {}), [], []
        self.holder, self.busy = "", []
        monkeypatch.setattr(ap, "gh", self.gh)
        monkeypatch.setattr(ap.autonomy, "may_accept_live", lambda repo, login, n="": login == "maint")
        monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (dict(self.board), True))
        monkeypatch.setattr(ap, "set_board", self.set_board)
        monkeypatch.setattr(ap, "read_holder", lambda repo, n: ({}, [], ""))
        monkeypatch.setattr(ap, "held_by", lambda *a: self.holder)
        monkeypatch.setattr(ap, "runs_busy", lambda repo, n, *a, **k: self.busy)
        for k, v in {"GITHUB_REPOSITORY": REPO, "NUMBER": str(REPORT)}.items():
            monkeypatch.setenv(k, v)
        for k in ("PR", "BODY", "REPORT"):
            monkeypatch.delenv(k, raising=False)

    def set_board(self, repo, number, item="issue", body=None, **keys):
        assert int(number) == REPORT, "only the report's board is written"
        print("the board, on stdout")
        for k, v in keys.items():
            self.board.pop(k, None) if v is None else self.board.update({k: v})

    def gh(self, *args, input_text=None):
        self.calls.append(list(args))
        joined = " ".join(args)
        if args[:2] == ("api", "graphql"):
            return json.dumps({"data": {"repository": {"issue": self.report, "issues": {"nodes": [self.lane]}}}})
        if "/git/trees/" in joined:
            ref = re.search(r"/git/trees/([^?]+)", joined).group(1)
            return json.dumps({"truncated": False, "tree": [{"type": "blob", "path": p} for p in self.files[ref]]})
        if re.search(rf"/pulls/{PR}\b", joined):
            return HEAD + "\n" if "--jq" in args else json.dumps({"head": {"sha": HEAD}})
        if "/issues?labels=lane:bugfix-reproduced" in joined:
            return json.dumps([{**{k: self.lane[k] for k in ("number", "title", "body")}, "user": {"login": "dilux-bot[bot]"}}])
        if "/issues?state=open&labels=accepted" in joined:
            return json.dumps([[{"number": n} for n in (7, REPORT) if self.report["state"] == "OPEN" and any(l["name"] == "accepted" for l in self.report["labels"]["nodes"])]])
        if "/comments" in joined:
            return json.dumps([self.comments])
        if args[:2] == ("issue", "comment"):
            self.comments.append({"user": {"login": ap.BOT}, "body": args[args.index("--body") + 1]})
        if args[:2] == ("issue", "edit") and "--add-label" in args:
            self.report["labels"]["nodes"].append({"name": args[args.index("--add-label") + 1]})
        if joined.startswith(f"api repos/{REPO}/issues/{REPORT}"):
            return self.report["body"] if "--jq" in args else json.dumps(self.report)
        return ""

    def starts(self):
        return [c for c in self.calls if c[:2] == ["issue", "edit"] and "autopilot:continue" in c and "--add-label" in c]
