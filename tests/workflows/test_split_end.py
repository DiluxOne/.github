"""#1357 C6: given every part merged, when the last one merges, each
criterion of the parent is validated on `main` and the test of the whole
flow runs, and the parent closes as completed only if all pass; otherwise
one more part opens with the ones that are not. Given a part closed
without merging, the parent does not close until its criteria have
another part or a written reason.

scripts/split.py's end with stand-ins for GitHub, its decider's commands,
and the workflows' wiring."""
import importlib.util
import json
import os
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

import yaml
from steps import ROOT, step

spec = importlib.util.spec_from_file_location("split_c6", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

BODY = split.sample_prd(11)
IDS = list(split.criteria(BODY))
REC = split.record(split.sample_proposal(11), {"P1": 21, "P2": 22}, "o/r")
A, B = "o/r#21", "o/r#22"


def io(states, fails=(), flow=True):
    done = {"closed": 0, "created": [], "validated": []}

    def validate(row, c):
        done["validated"].append((row["key"], c))
        if c == "flow":
            return flow
        return c not in fails

    def create(title, body):
        done["created"].append(body)
        return 30 + len(done["created"])
    fake = {"read": lambda repo, n: states[f"{repo}#{n}"], "busy": lambda repo, n: False, "cost": lambda repo, n: 0,
            "start": lambda key: True, "validate": validate, "close": lambda: done.__setitem__("closed", done["closed"] + 1),
            "create": create, "link": lambda n: None}
    return fake, done


def test_every_criterion_and_the_flow_pass_and_the_parent_closes():
    fake, done = io({A: "merged", B: "merged"})
    rec, waits, _ = split.sweep_pass(REC, BODY, fake)
    assert done["closed"] == 1 and not done["created"] and waits is None
    # Each criterion validated on the part that carries it, and the whole
    # flow on the carrier, the last to merge.
    got = dict((c, k) for k, c in done["validated"] if c != "flow")
    assert sorted(got, key=lambda c: int(c[1:])) == IDS
    assert got["C1"] == A and got["C11"] == B
    assert (B, "flow") in done["validated"]


def test_nothing_is_validated_before_every_part_merged():
    fake, done = io({A: "merged", B: "open"})
    split.sweep_pass(REC, BODY, fake)
    assert done["closed"] == 0 and done["validated"] == []


def test_a_criterion_not_met_opens_one_more_part_and_the_parent_stays_open():
    fake, done = io({A: "merged", B: "merged"}, fails=("C3",))
    rec, _, _ = split.sweep_pass(REC, BODY, fake)
    assert done["closed"] == 0 and len(done["created"]) == 1
    assert "- C3: Given step 3" in done["created"][0] and "C4:" not in done["created"][0]
    assert split.schema.check(done["created"][0])["ok"]
    assert rec["extra_parts"] == 1 and rec["parts"][-1]["criteria"] == ["C3"] and rec["carrier"] == rec["parts"][-1]["key"]


def test_the_whole_flow_failing_opens_one_more_part_too():
    fake, done = io({A: "merged", B: "merged"}, flow=False)
    rec, _, _ = split.sweep_pass(REC, BODY, fake)
    assert done["closed"] == 0 and len(done["created"]) == 1


def test_after_two_extra_parts_a_person_is_asked():
    spent = json.loads(json.dumps(REC))
    spent["extra_parts"] = 2
    fake, done = io({A: "merged", B: "merged"}, fails=("C3",))
    rec, waits, _ = split.sweep_pass(spent, BODY, fake)
    assert done["closed"] == 0 and not done["created"]
    assert waits and "C3" in waits["what"] and rec["end_asked"] == ["C3"]
    # Asked once: the next pass asks nothing more.
    assert split.sweep_pass(rec, BODY, fake)[1] is None


def test_a_dropped_part_holds_the_parent_until_its_criteria_have_an_owner():
    fake, done = io({A: "dropped", B: "merged"})
    rec, waits, _ = split.sweep_pass(REC, BODY, fake)
    assert done["closed"] == 0
    assert waits and "/split move" in waits["what"] and "C1" in waits["what"]
    assert split.unowned(rec, IDS) == REC["parts"][0]["criteria"]
    # A decider drops all but one with a written reason: still held.
    for c in REC["parts"][0]["criteria"][1:]:
        rec, what, _ = split.command(rec, f"/split drop {c}: the export of one row is no longer wanted")
        assert what == "drop"
    split.sweep_pass(rec, BODY, fake)
    assert done["closed"] == 0
    # The last one goes to one more part (`/split new`): the parent waits
    # for it, then closes once it merged and every criterion holds.
    rec, what, _ = split.command(rec, "/split new")
    assert what == "new"
    rec["parts"].append({"part": "P3", "key": "o/r#40", "repo": "o/r", "number": 40, "criteria": ["C1"], "depends_on": [], "state": "open", "cost": 0})
    fake, done = io({A: "dropped", B: "merged", "o/r#40": "merged"})
    split.sweep_pass(rec, BODY, fake)
    assert done["closed"] == 1
    assert all(c != "C2" for _, c in done["validated"])  # dropped with a reason: not asked of main


def test_a_move_names_an_open_part():
    rec = json.loads(json.dumps(REC))
    rec["parts"][0]["state"] = "dropped"
    left = split.unowned(rec, IDS)
    got, what, why = split.command(rec, f"/split move {' '.join(left)} to #22", lambda n: BODY)
    assert what == "move" and split.unowned(got, IDS) == []
    rec["parts"][1]["state"] = "merged"
    assert split.command(rec, f"/split move {left[0]} to #22", lambda n: BODY)[1] == ""  # merged: no longer open


def test_a_move_goes_only_to_a_part_whose_prd_carries_it_and_end_proves_it_there():
    # Review of #1607: a criterion moved to a part whose PRD lacks it would
    # never be built nor proved there; the move is refused, and the parent
    # still holds. Once the part's PRD carries it, the end validates it on
    # that part.
    rec = json.loads(json.dumps(REC))
    rec["parts"][0]["state"] = "dropped"
    left = split.unowned(rec, IDS)
    p2_body = split.sample_prd(11)  # carries C1..C11
    lacking = "\n".join(x for x in p2_body.split("\n") if not any(x.startswith(f"- {c}:") for c in left))
    got, what, why = split.command(rec, f"/split move {' '.join(left)} to #22", lambda n: lacking)
    assert what == "" and "does not carry" in why and split.unowned(got, IDS) == left
    fake, done = io({A: "dropped", B: "merged"})
    split.sweep_pass(got, BODY, fake)
    assert done["closed"] == 0
    got, what, _ = split.command(rec, f"/split move {' '.join(left)} to #22", lambda n: p2_body)
    assert what == "move"
    fake, done = io({A: "dropped", B: "merged"})
    split.sweep_pass(got, BODY, fake)
    assert {(B, c) for c in left} <= set(done["validated"]) and done["closed"] == 1


def test_the_commands_and_the_end_are_wired():
    claim = yaml.safe_load((ROOT / ".github/workflows/issue-claim.yml").read_text(encoding="utf-8"))["jobs"]
    assert "startsWith(github.event.comment.body, '/split ')" in claim["split"]["if"]
    run = step("issue-claim.yml", "The split's command", job="split")["run"]
    assert "deciders.py may continue" in run and "split.py command" in run
    assert "!startsWith(github.event.comment.body, '/split ')" in claim["claim"]["if"]
    assert "split.py end" in step("autopilot-sweep.yml", "Start a missed one")["run"]


def test_a_repository_s_lowered_budget_stops_a_start_in_the_sweep(tmp_path, monkeypatch):
    # The sweep's `split.py end` reads the row's repository's own limits
    # (review of #1607): a lowered `budget-usd` stops a start there.
    lowered = tmp_path / "autonomy.yml"
    lowered.write_text("split:\n  budget-usd: 10\n", encoding="utf-8")
    started = []
    fake, _ = io({A: "open", B: "open"})
    fake["cost"] = lambda repo, n: 0
    fake["start"] = lambda key: started.append(key) or True
    spent = json.loads(json.dumps(REC))
    spent["parent_cost"] = 20
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("REPO_AUTONOMY", str(tmp_path / "none.yml"))
    split.sweep_pass(spent, BODY, fake, split.load_limits(), with_end=False)
    assert started == [A]  # the organisation's 150: P1 starts
    started.clear()
    monkeypatch.setenv("REPO_AUTONOMY", str(lowered))
    assert split.load_limits()["budget-usd"] == 10
    _, waits, _ = split.sweep_pass(spent, BODY, fake, split.load_limits(), with_end=False)
    assert started == [] and waits and "$10.00" in waits["what"]


def test_the_order_is_refused_without_the_repository_s_limits(tmp_path):
    # Without the repository's file, `next` and `end` order nothing rather
    # than apply the organisation's limits in its place.
    for given in ("", str(tmp_path / "missing.yml")):
        env = {**os.environ, "GITHUB_REPOSITORY": "o/r", "NUMBER": "7", "REPO_AUTONOMY": given, "PATH": str(tmp_path)}
        for cmd in ("next", "end"):
            ran = subprocess.run([sys.executable, str(ROOT / "scripts" / "split.py"), cmd], env=env, capture_output=True, text=True)
            assert ran.returncode == 1 and "REPO_AUTONOMY" in ran.stderr


def test_the_sweep_gives_the_end_the_row_s_repository_limits():
    sweep = step("autopilot-sweep.yml", "Start a missed one")["run"]
    line = next(x for x in sweep.split("\n") if "split.py end" in x and "python3" in x)
    assert 'REPO_AUTONOMY="$conf/autonomy.yml"' in line
    before = sweep[:sweep.index(line)]
    assert before.rindex('repo_conf "$repo"') > before.rindex("jq -e '.split | type")


class PagedReader:
    """depends.py's reader as _validate uses it, with RUNS check runs at the
    merge commit `m` (100 a page) and HEAD_RUNS at the head `h`."""

    def __init__(self, runs, head_runs=(), cut=False):
        self.runs, self.head_runs, self.cut, self.asked = list(runs), list(head_runs), cut, []

    def closing(self, repo, n):
        return [{"number": 7, "merged": True, "sha": "m"}]

    def api(self, path, repo=None, *a):
        self.asked.append(path)
        if path.endswith("/pulls/7"):
            return {"body": "- [x] **C1** Given …\n  Test: tests/test_one.py\n", "head": {"sha": "h"}}
        if "/check-runs" in path:
            runs = self.runs if "/commits/m/" in path else self.head_runs
            page = int(parse_qs(urlsplit(path).query)["page"][0])
            batch = runs[(page - 1) * 100:page * 100]
            return {"total_count": len(runs) + (1 if self.cut else 0), "check_runs": batch}
        return {"default_branch": "main"}


OK = {"status": "completed", "conclusion": "success"}
ROW = {"repo": "o/r", "number": 21}


def test_a_failing_check_past_the_first_100_is_seen():
    # Review of #1607: the merge commit's checks are read page by page.
    rd = PagedReader([OK] * 150 + [{"status": "completed", "conclusion": "failure"}])
    assert split._validate(rd, "")(ROW, "C1") is False
    assert any(p.endswith("page=2") for p in rd.asked)
    assert split._validate(PagedReader([OK] * 230), "")(ROW, "C1") is True


def test_a_check_read_cut_short_decides_nothing():
    assert split._validate(PagedReader([OK] * 30, cut=True), "")(ROW, "C1") is None


class NamedReader(PagedReader):
    """A PagedReader whose checklist's `Test:` line is LINE, with ON_MAIN the
    files on main (GitHub answers 404 for any other) and UNREADABLE a path
    whose read fails with another error."""

    def __init__(self, line, on_main=(), unreadable=None):
        super().__init__([OK])
        self.line, self.on_main, self.unreadable = line, set(on_main), unreadable

    def api(self, path, repo=None, *a):
        if path.endswith("/pulls/7"):
            return {"body": f"- [x] **C1** Given …\n  Test:{self.line}\n- [ ] **C2** Given …\n", "head": {"sha": "h"}}
        if path.startswith("repos/o/r/contents/"):
            name = urlsplit(path).path.removeprefix("repos/o/r/contents/")
            if name == self.unreadable:
                raise RuntimeError(f"gh api {path}: HTTP 502 Bad Gateway")
            if name not in self.on_main:
                raise RuntimeError(f"gh api {path}: HTTP 404 Not Found")
        return super().api(path, repo, *a)


def on_main(line, *a, **k):
    return split._validate(NamedReader(line, *a, **k), "")(ROW, "C1")


def test_every_test_file_a_criterion_names_must_be_on_main():
    # #2018: two files on one `Test:` line, with a note after them.
    line = " tests/a.py, tests/b.py (the first, the second)"
    assert on_main(line, ("tests/a.py", "tests/b.py")) is True
    assert on_main(line, ("tests/a.py",)) is False
    assert on_main(line, ("tests/b.py",)) is False


def test_a_note_with_a_comma_is_not_taken_for_a_test_file():
    assert on_main(" tests/a.py (one, two.py)", ("tests/a.py",)) is True
    assert on_main(" tests/a.py the first case, and the second", ("tests/a.py",)) is True


def test_a_second_test_file_that_cannot_be_read_decides_nothing():
    assert on_main(" tests/a.py, tests/b.py", ("tests/a.py",), unreadable="tests/b.py") is None


def test_a_criterion_that_names_no_test_is_not_met():
    # The line after it is never read as its test.
    assert on_main("", ("-", "tests/a.py")) is False


def test_the_paths_a_test_line_names():
    for line, paths in (("tests/a.py", ["tests/a.py"]),
                        ("tests/a.py,tests/b.spec.ts", ["tests/a.py", "tests/b.spec.ts"]),
                        ("tests/a.py (one), tests/b.py (two, three)", ["tests/a.py", "tests/b.py"]),
                        ("tests/a.py (one (two, x.py), y.py), tests/b.py", ["tests/a.py", "tests/b.py"]),
                        ("tests/a.py (never closed, x.py", ["tests/a.py"]),
                        ("tests/a.py, tests/b.py, tests/a.py", ["tests/a.py", "tests/b.py"]),
                        ("app/(shop)/a.test.ts", ["app/(shop)/a.test.ts"]),
                        ("tests/a.py, e.g. the 2.0 case", ["tests/a.py"]),
                        ("tests/run", ["tests/run"]),
                        ("  \r", [])):
        assert split.named_tests(line) == paths, line


def test_no_check_at_the_merge_commit_reads_the_pull_request_s_head():
    assert split._validate(PagedReader([], [OK]), "")(ROW, "C1") is True
    assert split._validate(PagedReader([], [{"status": "completed", "conclusion": "failure"}]), "")(ROW, "C1") is False


def test_no_check_anywhere_is_said_on_the_board_once_and_the_parent_stays_open():
    assert split._validate(PagedReader([], []), "")(ROW, "C1") == split.UNCHECKED
    fake, done = io({A: "merged", B: "merged"})
    fake["validate"] = lambda row, c: split.UNCHECKED if c == "C3" else True
    rec, waits, _ = split.sweep_pass(REC, BODY, fake)
    assert done["closed"] == 0 and not done["created"]
    assert waits and "C3" in waits["what"] and "no check ran" in waits["what"]
    assert split.sweep_pass(rec, BODY, fake)[1] is None  # asked once


class RoundsReader(PagedReader):
    """PagedReader with the workflow runs GitHub lists at each commit, 100 a
    page: LISTED are (check suite id, event) pairs."""

    def __init__(self, runs, listed, head_runs=(), listed_cut=False, unreadable=False):
        super().__init__(runs, head_runs)
        self.listed, self.listed_cut, self.unreadable = list(listed), listed_cut, unreadable

    def api(self, path, repo=None, *a):
        if "/actions/runs?" not in path:
            return super().api(path, repo, *a)
        self.asked.append(path)
        if self.unreadable:
            raise RuntimeError("HTTP 502")
        page = int(parse_qs(urlsplit(path).query)["page"][0])
        batch = [{"check_suite_id": s, "event": e} for s, e in self.listed[(page - 1) * 100:page * 100]]
        return {"total_count": len(self.listed) + (1 if self.listed_cut else 0), "workflow_runs": batch}


def ran(suite, conclusion="success"):
    """A check run of SUITE; still in progress when CONCLUSION is None."""
    return {"status": "completed" if conclusion else "in_progress", "conclusion": conclusion, "check_suite": {"id": suite}}


def met(*a, **k):
    return split._validate(RoundsReader(*a, **k), "")(ROW, "C1")


def test_a_check_of_the_code_still_counts_beside_an_issue_s_round():
    # #1959: only the issue's round is left out.
    listed = [(1, "push"), (2, "issues")]
    assert met([ran(1, "failure"), ran(2)], listed) is False
    assert met([ran(1, None), ran(2)], listed) is None
    assert met([ran(1), ran(2, "failure")], listed) is True


def test_a_check_nothing_says_an_issue_started_counts():
    # No suite, or a suite no workflow run is listed for (another app's).
    listed = [(1, "push"), (2, "issues")]
    assert met([ran(1), {"status": "completed", "conclusion": "failure"}], listed) is False
    assert met([ran(1), ran(9, "failure")], listed) is False
    # #1972: once listed, its event says it, and `dynamic` is not one that counts.
    assert met([ran(1), ran(3, "failure")], listed + [(3, "dynamic")]) is True


def test_a_check_of_the_code_still_counts_beside_a_dispatch_s():
    # #1973: only the runs of other events are left out; a check of the
    # push, or one whose workflow run is not known (suite 3), is judged as it was.
    listed = [(1, "push"), (2, "workflow_dispatch")]
    for suite in (1, 3):
        for conclusion, want in (("success", True), ("failure", False), ("cancelled", False), (None, None)):
            assert met([ran(suite, conclusion), ran(2, "cancelled")], listed) is want, (suite, conclusion)
    # A check with no suite is never taken for a run listed with none.
    assert met([{"status": "completed", "conclusion": "failure"}], [(None, "schedule")]) is False


def test_only_checks_that_bring_no_code_reads_the_pull_request_s_head():
    # #1973: a dispatch's success at the merge commit proves nothing.
    listed = [(2, "workflow_dispatch"), (4, "pull_request")]
    for conclusion in ("cancelled", "success"):
        assert met([ran(2, conclusion)], listed, head_runs=[ran(4)]) is True
        assert met([ran(2, conclusion)], listed, head_runs=[ran(4, "failure")]) is False
        assert met([ran(2, conclusion)], listed) == split.UNCHECKED
        # #1972: the same rule at the head, where a dispatch's run proves
        # nothing either.
        assert met([ran(2)], listed, head_runs=[ran(2, conclusion)]) == split.UNCHECKED


# #1972: what counts is listed, never what does not. The events the criteria
# name, and some that no list of split.py names.
NAMED = ("workflow_dispatch", "schedule", "workflow_run", "issues", "issue_comment")
UNNAMED = ("release", "repository_dispatch", "dynamic")


def test_a_run_of_any_other_event_that_ended_badly_does_not_count():
    # C1: beside the push's green checks at the merge commit, and beside the
    # pull request's at the head.
    for event in NAMED + UNNAMED:
        listed = [(1, "push"), (2, event), (4, "pull_request")]
        for conclusion in ("cancelled", "failure", "timed_out"):
            assert met([ran(1), ran(2, conclusion)], listed) is True, (event, conclusion)
            assert met([], listed, head_runs=[ran(4), ran(2, conclusion)]) is True, (event, conclusion)


def test_a_run_of_any_other_event_in_progress_is_not_waited_for():
    # C2: at the merge commit and at the head; the code's own is, as before.
    for event in NAMED + UNNAMED:
        listed = [(1, "push"), (2, event), (4, "pull_request")]
        assert met([ran(1), ran(2, None)], listed) is True, event
        assert met([ran(1, None), ran(2)], listed) is None, event
        assert met([], listed, head_runs=[ran(4), ran(2, None)]) is True, event
        assert met([], listed, head_runs=[ran(4, None), ran(2)]) is None, event


def test_an_issue_s_round_that_failed_does_not_count():
    # C3: as #1960 made it, whichever of the two events started it, and
    # with both beside the push at once.
    for event in ("issues", "issue_comment"):
        assert met([ran(1), ran(2, "failure")], [(1, "push"), (2, event)]) is True, event
        assert met([ran(2, "failure")], [(2, event)]) == split.UNCHECKED, event
    listed = [(1, "push"), (2, "issues"), (3, "issue_comment")]
    assert met([ran(1), ran(2, "failure"), ran(3, "failure")], listed) is True


def test_a_failed_check_of_each_event_that_counts_is_not_met():
    # C4: at both commits, beside a run that does not count and passed.
    for event in ("push", "merge_group", "pull_request", "pull_request_target"):
        listed = [(1, event), (2, "release")]
        for conclusion, want in (("success", True), ("failure", False), ("cancelled", False), (None, None)):
            assert met([ran(1, conclusion), ran(2)], listed) is want, (event, conclusion)
            assert met([], listed, head_runs=[ran(1, conclusion), ran(2)]) is want, (event, conclusion)


def test_a_failed_check_no_listed_event_speaks_for_counts():
    # C5: a check with no suite, one of another app's suite (no workflow run
    # has it), and one of a run listed with no event, at both commits; a run
    # listed with no suite takes none of them away.
    listed = [(1, "push"), (2, "release"), (5, None), (None, "release")]
    bare = {"status": "completed", "conclusion": "failure"}
    for failed in (bare, dict(bare, check_suite=None), dict(ran(9, "failure"), app={"slug": "another-app"}), ran(5, "failure")):
        assert met([ran(1), ran(2), failed], listed) is False, failed
        assert met([], listed, head_runs=[ran(1), ran(2), failed]) is False, failed


def test_a_merge_commit_with_only_other_events_reads_the_head_s_checks():
    # C6: whatever those runs ended as, the head's checks decide, and a head
    # with none that counts leaves the criterion unchecked, never met.
    for event in NAMED + UNNAMED:
        listed = [(2, event), (4, "pull_request")]
        for conclusion in ("success", "failure", None):
            only = [ran(2, conclusion)]
            assert met(only, listed, head_runs=[ran(4)]) is True, (event, conclusion)
            assert met(only, listed, head_runs=[ran(4, "failure")]) is False, (event, conclusion)
            assert met(only, listed) == split.UNCHECKED, (event, conclusion)
            assert met(only, listed, head_runs=only) == split.UNCHECKED, (event, conclusion)


def test_an_issue_comment_s_round_is_left_out_too():
    listed = [(1, "push"), (2, "issue_comment")]
    assert met([ran(1), ran(2, None)], listed) is True
    assert met([ran(1), ran(2, "cancelled")], listed) is True


def test_a_merge_commit_with_only_an_issue_s_round_reads_the_head_s_checks():
    listed = [(2, "issues"), (4, "pull_request")]
    assert met([ran(2)], listed, head_runs=[ran(4)]) is True
    assert met([ran(2)], listed, head_runs=[ran(4, "failure")]) is False
    # An issue's round is no check of the code at the head either.
    assert met([ran(2)], listed, head_runs=[ran(2)]) == split.UNCHECKED


def test_the_workflow_runs_are_read_past_the_first_page():
    rd = RoundsReader([ran(1), ran(2, "failure")], [(1, "push")] * 130 + [(2, "issues")])
    assert split._validate(rd, "")(ROW, "C1") is True
    assert "repos/o/r/actions/runs?head_sha=m&per_page=100&page=2" in rd.asked


def test_workflow_runs_cut_short_or_unreadable_decide_nothing():
    listed = [(1, "push"), (2, "issues")]
    assert met([ran(1), ran(2)], listed, listed_cut=True) is None
    assert met([ran(1), ran(2)], listed, unreadable=True) is None


def test_the_workflow_runs_are_not_read_when_the_commit_has_no_check():
    rd = RoundsReader([], [], unreadable=True)
    assert split._validate(rd, "")(ROW, "C1") == split.UNCHECKED
    assert not any("/actions/runs" in p for p in rd.asked)


class RulesReader(RoundsReader):
    """RoundsReader with what `main` (or DEFAULT) requires: RULES of its
    rulesets, 100 a page, and classic protection's CONTEXTS. A path that has
    UNREADABLE_AT in it cannot be read."""

    def __init__(self, runs, rules=(), contexts=(), head_runs=(), unreadable_at=None, default="main"):
        super().__init__(runs, [(1, "push"), (2, "push"), (4, "pull_request")], head_runs)
        self.rules, self.contexts, self.unreadable_at, self.default = list(rules), list(contexts), unreadable_at, default

    def api(self, path, repo=None, *a):
        if self.unreadable_at and self.unreadable_at in path:
            self.asked.append(path)
            raise RuntimeError("HTTP 502")
        if "/rules/branches/" in path:
            self.asked.append(path)
            page = int(parse_qs(urlsplit(path).query)["page"][0])
            return self.rules[(page - 1) * 100:page * 100]
        if "/branches/" in path:
            self.asked.append(path)
            return {"name": self.default, "protection": {"required_status_checks": {"contexts": self.contexts}}}
        got = super().api(path, repo, *a)
        return {"default_branch": self.default} if got == {"default_branch": "main"} else got


def rule(context, app=None):
    """A ruleset's rule that requires CONTEXT, of APP when given."""
    check = {"context": context} if app is None else {"context": context, "integration_id": app}
    return {"type": "required_status_checks", "parameters": {"required_status_checks": [check]}}


def named(name, conclusion="success", suite=1, app=15368):
    return dict(ran(suite, conclusion), name=name, app={"id": app})


def holds(*a, **k):
    return split._validate(RulesReader(*a, **k), "")(ROW, "C1")


ENDS = (("success", True), ("failure", False), ("cancelled", False), (None, None))


def test_a_required_check_still_counts_beside_a_green_optional_one():
    # #2005: only what is not required is left out, at both commits.
    for conclusion, want in ENDS:
        runs = [named("verify", conclusion), named("mutations", suite=2)]
        assert holds(runs, [rule("verify")]) is want, conclusion
        assert holds([], [rule("verify")], head_runs=runs) is want, conclusion


def test_an_optional_check_decides_nothing_whatever_it_ended_as():
    for conclusion, _ in ENDS:
        runs = [named("verify"), named("mutations", conclusion, suite=2)]
        assert holds(runs, [rule("verify")]) is True, conclusion
        assert holds([], [rule("verify")], head_runs=runs) is True, conclusion


def test_a_required_check_counts_only_from_the_app_its_rule_names():
    other = named("verify", "failure", suite=2, app=99)
    assert holds([named("verify"), other], [rule("verify", 15368)]) is True
    assert holds([named("verify", "failure"), named("verify", suite=2, app=99)], [rule("verify", 15368)]) is False
    assert holds([named("verify", app=99)], [rule("verify", 15368)]) == split.UNCHECKED
    # A rule that names no App takes the check from any.
    assert holds([named("verify"), other], [rule("verify")]) is False


def test_with_nothing_required_every_check_counts():
    for conclusion, want in ENDS:
        runs = [named("verify"), named("mutations", conclusion, suite=2)]
        assert holds(runs) is want, conclusion
        assert holds(runs, [{"type": "deletion"}]) is want, conclusion


def test_no_required_check_at_the_merge_commit_reads_the_head_s():
    for conclusion, _ in ENDS:
        only = [named("mutations", conclusion)]
        assert holds(only, [rule("verify")], head_runs=[named("verify", suite=4)]) is True, conclusion
        assert holds(only, [rule("verify")], head_runs=[named("verify", "failure", suite=4)]) is False, conclusion
        assert holds(only, [rule("verify")], head_runs=only) == split.UNCHECKED, conclusion


def test_classic_protection_s_checks_are_required_too():
    for conclusion, want in ENDS:
        assert holds([named("verify", conclusion), named("mutations", "cancelled", suite=2)], contexts=["verify"]) is want, conclusion
    # Beside a ruleset's, both are.
    both = {"rules": [rule("verify")], "contexts": ["lint"]}
    assert holds([named("verify"), named("lint", "failure", suite=2)], **both) is False
    assert holds([named("verify", "failure"), named("lint", suite=2)], **both) is False


def test_the_rules_are_read_past_the_first_page_and_once_per_repository():
    rd = RulesReader([named("verify", "failure"), named("lint", suite=2)], [rule("lint")] * 100 + [rule("verify")], default="rel/1")
    validate = split._validate(rd, "")
    assert validate(ROW, "C1") is False and validate(ROW, "C1") is False
    assert [p for p in rd.asked if "/branches/" in p] == [
        "repos/o/r/rules/branches/rel%2F1?per_page=100&page=1", "repos/o/r/rules/branches/rel%2F1?per_page=100&page=2",
        "repos/o/r/branches/rel%2F1"]


def test_required_checks_that_cannot_be_read_decide_nothing_and_are_asked_again():
    for path in ("/rules/branches/", "o/r/branches/"):
        rd = RulesReader([named("verify"), named("mutations", "cancelled", suite=2)], [rule("verify")], unreadable_at=path)
        validate = split._validate(rd, "")
        assert validate(ROW, "C1") is None, path
        rd.unreadable_at = None
        assert validate(ROW, "C1") is True, path


def test_an_extra_part_opened_half_way_is_finished_never_opened_twice():
    # Review of #1607: the board write after the create fails; the next
    # pass finds the recorded part, opens no second one, and the cap holds.
    boards = []
    fake, done = io({A: "merged", B: "merged"}, fails=("C3",))
    fake["board"] = lambda s: boards.append(json.loads(json.dumps(s)))
    with_board_fail = dict(fake)
    calls = {"n": 0}

    def board_then_fail(s):
        calls["n"] += 1
        boards.append(json.loads(json.dumps(s)))
        if calls["n"] == 2:  # after the create
            raise RuntimeError("the board could not be written")
    with_board_fail["board"] = board_then_fail
    linked = []
    with_board_fail["link"] = lambda n: linked.append(n)
    try:
        split.sweep_pass(REC, BODY, with_board_fail)
        raise AssertionError("the pass should have failed")
    except RuntimeError:
        pass
    # What the board kept: the first write, the intent, counted.
    kept = boards[0]
    assert kept["extra_parts"] == 1 and "pending_extra" in kept and len(done["created"]) == 1
    # The board lost its number, and it was linked under the parent all the
    # same: the next pass finds it by title.
    assert "number" not in kept["pending_extra"] and linked == [31]
    title = kept["pending_extra"]["title"]
    fake["existing"] = lambda: {title: 31}
    linked = []
    fake["link"] = lambda n: linked.append(n)
    rec, _, said = split.sweep_pass(kept, BODY, fake)
    assert len(done["created"]) == 1 and linked == []
    assert rec["extra_parts"] == 1 and "pending_extra" not in rec
    assert rec["parts"][-1]["key"] == "o/r#31" and rec["parts"][-1]["criteria"] == ["C3"] and rec["carrier"] == "o/r#31"


def test_an_extra_part_created_but_not_linked_is_linked_not_created_again():
    fake, done = io({A: "merged", B: "merged"}, fails=("C3",))
    rec = json.loads(json.dumps(REC))
    rec["extra_parts"] = 1
    rec["pending_extra"] = {"title": "What is missing on main (extra part 1)", "criteria": ["C3"], "carrier": True, "body": "b", "number": 33}
    linked = []
    fake["link"] = lambda n: linked.append(n)
    rec, _, _ = split.sweep_pass(rec, BODY, fake)
    assert done["created"] == [] and linked == [33] and rec["parts"][-1]["number"] == 33 and rec["extra_parts"] == 1


def test_no_command_gives_away_the_criteria_of_a_part_half_way_open():
    # Review of #1607: `/split new` over a recorded part lost its number and
    # opened a second one with the same criteria.
    rec = json.loads(json.dumps(REC))
    rec["parts"][0]["state"] = "dropped"
    left = split.unowned(rec, IDS)
    rec["pending_extra"] = {"title": "The criteria left of #20 (part 3)", "criteria": left, "body": "b", "number": 33}
    for text in ("/split new", f"/split drop {left[0]}: no longer wanted", f"/split move {left[0]} to #22"):
        got, what, why = split.command(rec, text, lambda n: BODY)
        assert what == "" and "being opened" in why and got == rec
    assert split.command(rec, "/split more")[1] == "more"  # the cost cap is another matter
