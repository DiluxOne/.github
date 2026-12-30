"""#1938: a release scenario that opens a pull request and expects it to merge
(`low-risk-merges`) is tried again in the same run of the lane. When the first
try's pull request merges after that try's time ran out, main already holds
its scenarios/<id>/pull.md: a retry that writes the same text opens a pull
request with no diff, which waits for a person and never merges, so the
scenario fails whatever the engine does. Nothing runs: `gh`, the clock and
`sleep` are a stand-in for GitHub."""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location("release_scenarios_1938", ROOT / "scripts" / "release-scenarios.py")
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)

RUN = "52721004885-1"
SID = "low-risk-merges"
FILE = f"scenarios/{SID}/pull.md"
CONF = rs.load_yaml(ROOT / "tests" / "release" / "scenarios.yml")


class GitHub:
    """A stand-in for the test repository: main's files, its branches and its
    pull requests, on a clock only `sleep` moves. A pull request with a diff
    waits in the merge queue and merges once its minutes (MERGES: the first
    one's, then every other's) have passed; one with no diff never merges."""

    MERGES = (11, 2)

    def __init__(self):
        self.now, self.last = 0.0, 100
        self.main, self.branches, self.pulls = {}, {}, {}

    def sleep(self, seconds):
        self.now += seconds
        for pull in self.pulls.values():
            if pull["state"] == "OPEN" and pull["diff"] and self.now >= pull["merges"]:
                pull["state"] = "MERGED"
                self.main.update(pull["diff"])

    def number(self):
        self.last += 1
        return self.last

    def graphql(self, argv, given):
        if rs.queue_read(argv):
            fields = dict(a.split("=", 1) for a in argv if "=" in a)
            pull = self.pulls[int(fields["number"])]
            return json.dumps({"data": {"repository": {"pullRequest": {
                "state": pull["state"], "isInMergeQueue": pull["state"] == "OPEN" and bool(pull["diff"])}}}})
        for _, branch, _, files in rs.commits([(argv, given)]):
            self.branches[branch].update(files)
        return "{}"

    def __call__(self, *argv, input=None, **_):
        if argv[:2] == ("api", "graphql"):
            return self.graphql(argv, input)
        if argv[0] == "api":
            made = re.search(r"-f ref=refs/heads/(\S+)", " ".join(argv))
            if made:
                self.branches[made.group(1)] = {}
            return "s\n" if argv[-1] == ".sha" else "[]"
        if argv[:2] == ("issue", "create"):
            return f"https://github.com/o/t/issues/{self.number()}\n"
        if argv[:2] == ("pr", "create"):
            wrote, n = self.branches[argv[argv.index("--head") + 1]], self.number()
            minutes = self.MERGES[1 if self.pulls else 0]
            self.pulls[n] = {"state": "OPEN", "merges": self.now + minutes * 60, "body": input,
                             "diff": {p: t for p, t in wrote.items() if self.main.get(p) != t}}
            return f"https://github.com/o/t/pull/{n}\n"
        if argv[:2] == ("pr", "view"):
            pull = self.pulls[int(argv[2])]
            return json.dumps({"state": pull["state"], "body": pull["body"], "mergedAt": "2026-12-30T10:00:00Z" if pull["state"] == "MERGED" else None})
        if argv[:2] == ("pr", "close"):
            pull = self.pulls[int(argv[2])]
            pull["state"] = "CLOSED" if pull["state"] == "OPEN" else pull["state"]
            return ""
        return "{}" if argv[:2] == ("issue", "view") else "[]"


def test_c1_low_risk_merges_passes_when_an_earlier_try_merged_late():
    github = GitHub()
    (row,) = rs.play_group(CONF, SID, "o/t", "v7-next", github, github.sleep, 50, run_id=RUN, clock=lambda: github.now)
    pulls = list(github.pulls.values())
    assert pulls[0]["state"] == "MERGED" and row["attempts"] > 1, "the first try's pull request merges after its time ran out"
    assert all(FILE in p["diff"] for p in pulls), "a retry's pull request has no diff: main already holds its text"
    assert row["ok"], row
    assert row["attempts"] == 2 and row["flaky"]
    assert all(RUN in p["diff"][FILE] for p in pulls)
