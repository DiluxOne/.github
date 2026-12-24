"""#1652: the release scenario `sweep-in-step` reads its pull request
whether or not it merged.

#1629 held the scenario's draft open through a high-risk path, but its issue
is accepted by a person, so its pull request is worked in the `human-issue`
lane, which no risk holds (#1344): the draft still merges on its own, often
through the merge queue, before the row is read. The merge must not change
the row's result (C1): the scenario remembers the pull request it saw and
reads it once the issue's closing references no longer list it, and reads
its last head against the commit `push: behind` landed. A sweep that works
passes (C2), also when the queue merged the draft on top of the landed
commit; a sweep that leaves it behind fails, saying so (C3). C4: it stays a
gate, out of the quarantine, and its comments no longer say G7 leaves its
merge to a person. `gh` is a stub: no call reaches GitHub, nothing sleeps."""
import importlib.util
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("release_scenarios_1652", ROOT / "scripts/release-scenarios.py")
scen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scen)

CONF = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text())
REPO = "DiluxOne/test-repo"
COMPARE = re.compile(r"/compare/(?P<base>[^/]+?)\.\.\.(?P<head>[^/]+)$")

LANDED = "a" * 40  # the commit the scenario's `push: behind` landed on main
HEAD = "b" * 40    # the draft's last head
MERGE = "c" * 40   # the draft's merge commit, once it merged


def by_id(sid):
    found = [s for s in CONF["scenarios"] if s.get("id") == sid]
    assert found, f"no scenario {sid} in tests/release/scenarios.yml"
    return found[0]


class Gh:
    """A stub `gh`: the scenario's issue 5, closed by the autopilot's draft
    7 (last head HEAD); its landing issue 13 and its pull request 14 to
    main, merged as LANDED; the central repository's sweep, green.

    `listed`: how many reads of issue 5 still list 7 among its closing
    references (None: every one); `merged_after`: how many reads of 7 see
    it open before it merged (None: never merges), as MERGE (`merge`).
    `behind` maps a comparison (base, head) to the `behind_by` each read
    answers, in turn, the last one kept."""

    def __init__(self, behind, listed=None, merged_after=None, merge=MERGE):
        self.behind, self.listed, self.merged_after, self.merge = {k: list(v) for k, v in behind.items()}, listed, merged_after, merge
        self.calls, self.issues, self.views, self.pulls = [], 0, 0, 0

    def __call__(self, *a, input=None, token=None):
        self.calls.append(a)
        if a[:2] == ("issue", "create"):
            self.issues += 1
            return f"https://github.com/{REPO}/issues/{5 if self.issues == 1 else 13}\n"
        if a[:2] == ("pr", "create"):
            return f"https://github.com/{REPO}/pull/14\n"
        if a[:3] == ("issue", "view", "5"):
            self.views += 1
            listed = self.listed is None or self.views <= self.listed
            return json.dumps({"labels": [{"name": "accepted"}], "comments": [], "state": "OPEN" if listed else "CLOSED",
                               "closedByPullRequestsReferences": [{"number": 7}] if listed else []})
        if a[:3] == ("pr", "view", "14"):
            return json.dumps({"labels": [], "comments": [], "state": "MERGED", "mergedAt": "2026-12-20T10:03:00Z",
                               "body": "Closes #13", "mergeCommit": {"oid": LANDED}})
        if a[:3] == ("pr", "view", "7"):
            self.pulls += 1
            merged = self.merged_after is not None and self.pulls > self.merged_after
            return json.dumps({"number": 7, "body": "- [x] **C1**\n\nCloses #5", "headRefName": "feat/5-a-greeting", "headRefOid": HEAD,
                               "title": "feat: a greeting", "isDraft": not merged, "comments": [],
                               "mergedAt": "2026-12-20T10:20:00Z" if merged else None,
                               "mergeCommit": {"oid": self.merge} if merged else None})
        if a[:2] == ("run", "list") and "--workflow" in a:
            return json.dumps([{"displayTitle": f"Autopilot in step with main · {REPO} 12", "status": "completed", "conclusion": "success",
                                "createdAt": "2026-12-20T10:05:00Z", "url": "https://github.com/DiluxOne/.github/actions/runs/1"}])
        cmp = COMPARE.search(a[1]) if a[:1] == ("api",) else None
        if cmp:
            answers = self.behind.get((cmp["base"], cmp["head"]), [0])
            return f"{answers.pop(0) if len(answers) > 1 else answers[0]}\n"
        if a[:1] == ("api",) and "/contents/" in a[1] and "?ref=" in a[1]:
            raise scen.GhError("gh api: HTTP 404: Not Found", 1, "", "HTTP 404")
        if a[-1:] == (".sha",):
            return "s\n"
        return "[]"


def compared(stub):
    found = [COMPARE.search(a[1]) for a in stub.calls if a[:1] == ("api",)]
    return [f"{m['base']}...{m['head']}" for m in found if m]


def play(stub, minutes=1):
    """The scenario whole from its landing on: its `push: behind`, then its
    `expect`, against what the stub says."""
    s = {**by_id("sweep-in-step"), "steps": [{"push": "behind"}]}
    real = scen.now_iso
    scen.now_iso = lambda: "2026-12-20T10:00:00Z"
    try:
        row = scen._play(s, REPO, "v7-next", CONF.get("bodies") or {}, stub, lambda _s: None, minutes=minutes, run_id="r1")
    finally:
        scen.now_iso = real
    return row


EXPECT = {"pull": {"closes": True, "behind": False}}


def observe(*a, **kw):
    """`observe`, asserting it takes the pull request the scenario saw."""
    import inspect
    assert "known" in inspect.signature(scen.observe).parameters, "observe does not take the pull request the scenario saw (`known`)"
    return scen.observe(*a, **kw)


# C1 ---------------------------------------------------------------------

def test_a_merged_pull_request_the_issue_no_longer_lists_is_still_read():
    # The issue's closing references list no pull request any more once the
    # draft merged: the one the scenario saw is read by its number.
    stub = Gh({(LANDED, HEAD): [0]}, listed=0, merged_after=0)
    seen = observe(REPO, "issue", "5", stub, False, behind=LANDED, known=7)
    assert seen["pull"]["number"] == 7
    assert seen["pull"]["behind"] is False and seen["pull"]["behind_of"] == LANDED
    assert scen.holds(EXPECT, {**seen, "number": "5"}) == []


def test_its_merge_does_not_change_what_the_row_reads():
    # The same last head, open or merged, reads the same.
    opened = observe(REPO, "issue", "5", Gh({(LANDED, HEAD): [0]}), False, behind=LANDED)
    merged = observe(REPO, "issue", "5", Gh({(LANDED, HEAD): [0]}, listed=0, merged_after=0), False, behind=LANDED, known=7)
    assert scen.holds(EXPECT, opened) == scen.holds(EXPECT, merged) == []
    behind_open = observe(REPO, "issue", "5", Gh({(LANDED, HEAD): [1], (LANDED, MERGE): [1]}), False, behind=LANDED)
    assert behind_open["pull"]["behind"] is True


def test_the_draft_merging_before_the_row_is_read_still_passes():
    # First poll: the draft behind the landing, the issue lists it. The
    # sweep brings it in step, then the queue merges it and the issue lists
    # it no more: the row still reads it, and passes.
    stub = Gh({(LANDED, HEAD): [1, 0]}, listed=1, merged_after=1)
    row = play(stub)
    assert row["ok"] is True, row["why"]
    # It read the draft again after the issue listed it no more.
    assert stub.views >= 2 and stub.pulls >= 2


def test_the_draft_merging_while_push_behind_lands_still_passes():
    # The issue lists the draft only for the `until` step's poll; it merges
    # while `push: behind` waits for its landing to merge, so no `expect`
    # poll sees it listed. The draft the `until` step saw is still read.
    stub = Gh({(LANDED, HEAD): [1], (LANDED, MERGE): [0]}, listed=1, merged_after=0)
    s = {**by_id("sweep-in-step"), "steps": [{"until": {"pull": {"closes": True}}}, {"push": "behind"}]}
    real = scen.now_iso
    scen.now_iso = lambda: "2026-12-20T10:00:00Z"
    try:
        row = scen._play(s, REPO, "v7-next", CONF.get("bodies") or {}, stub, lambda _s: None, minutes=1, run_id="r1")
    finally:
        scen.now_iso = real
    assert row["ok"] is True, row["why"]
    assert stub.views >= 2 and f"{LANDED}...{MERGE}" in compared(stub)


def test_a_pull_request_it_never_saw_is_not_taken_from_elsewhere():
    # Without a pull request seen closing its own issue, nothing is read.
    seen = observe(REPO, "issue", "5", Gh({}, listed=0), False, behind=LANDED)
    assert "pull" not in seen


# C2 ---------------------------------------------------------------------

def test_a_sweep_that_brings_the_open_draft_in_step_passes():
    stub = Gh({(LANDED, HEAD): [2, 0]})
    row = play(stub)
    assert row["ok"] is True, row["why"]
    assert compared(stub) and all(c == f"{LANDED}...{HEAD}" for c in compared(stub))


def test_a_draft_the_queue_merged_on_top_of_the_landing_passes():
    # Its last head lacks the landed commit, but its merge commit holds it:
    # it was never left behind, the sweep had nothing to bring in step.
    stub = Gh({(LANDED, HEAD): [1], (LANDED, MERGE): [0]}, listed=0, merged_after=0)
    seen = observe(REPO, "issue", "5", stub, False, behind=LANDED, known=7)
    assert seen["pull"]["behind"] is False
    assert seen["pull"]["in_step_by"] == "merge"
    stub = Gh({(LANDED, HEAD): [1], (LANDED, MERGE): [0]}, listed=1, merged_after=1)
    row = play(stub)
    assert row["ok"] is True, row["why"]
    assert f"{LANDED}...{MERGE}" in compared(stub)


def test_a_head_in_step_says_so():
    seen = observe(REPO, "issue", "5", Gh({(LANDED, HEAD): [0]}), False, behind=LANDED)
    assert seen["pull"]["behind"] is False and seen["pull"]["in_step_by"] == "head"


# C3 ---------------------------------------------------------------------

def test_an_open_draft_still_behind_fails_naming_the_landed_commit():
    row = play(Gh({(LANDED, HEAD): [1]}))
    assert row["ok"] is False
    assert any(f"the pull request is still behind {LANDED}, the commit `push behind` landed on main" in w for w in row["why"]), row["why"]


def test_a_draft_merged_before_the_landing_fails_saying_so():
    # Its merge commit lacks the landed commit too: it merged before
    # `push behind` landed, and nothing can bring it in step any more.
    stub = Gh({(LANDED, HEAD): [1], (LANDED, MERGE): [1]}, listed=1, merged_after=1)
    row = play(stub)
    assert row["ok"] is False
    assert any("merged before `push behind` landed" in w and LANDED in w for w in row["why"]), row["why"]
    assert any("it can no longer hold" in w for w in row["why"]), row["why"]


def test_a_merge_commit_that_is_no_oid_is_not_read_and_fails_closed():
    stub = Gh({(LANDED, HEAD): [1]}, listed=0, merged_after=0, merge="x/../../evil")
    seen = observe(REPO, "issue", "5", stub, False, behind=LANDED, known=7)
    assert seen["pull"]["behind"] is True
    assert compared(stub) == [f"{LANDED}...{HEAD}"]
    assert scen.holds(EXPECT, {**seen, "number": "5"})


# C4 ---------------------------------------------------------------------

def comment_above(text, marker):
    """The comment lines right above `marker` in `text`."""
    lines = text[:text.index(marker)].splitlines()
    out = []
    for line in reversed(lines):
        if not line.strip().startswith("#"):
            break
        out.append(line.strip().lstrip("#").strip())
    return " ".join(reversed(out))


def test_the_repaired_scenario_is_a_gate_out_of_the_quarantine():
    s = by_id("sweep-in-step")
    assert s.get("gate") is True
    assert "sweep-in-step" not in [q.get("id") for q in CONF.get("quarantine") or []]
    assert scen.problems(CONF) == []
    assert not scen.quarantine_problems(CONF["scenarios"], CONF.get("quarantine") or [])


def test_the_coverage_command_passes():
    import subprocess
    got = subprocess.run([sys.executable, str(ROOT / "scripts/release-scenarios.py"), "coverage"], capture_output=True, text=True, cwd=ROOT)
    assert got.returncode == 0, got.stdout + got.stderr


def test_its_comments_no_longer_say_a_person_merges_its_draft():
    said = comment_above((ROOT / "tests/release/scenarios.yml").read_text(), "  - id: sweep-in-step\n")
    surface = comment_above((ROOT / "kinds/engine-test/surface.yml").read_text(), "high-risk:\n")
    for text in (said, surface):
        assert "leaves its merge to a person" not in text, text
        assert "merged" in text, text
    assert "whether or not it merged" in said
    versioning = (ROOT / "docs/versioning.md").read_text()
    assert "sweep-in-step" in versioning and "whether or not it merged" in versioning
