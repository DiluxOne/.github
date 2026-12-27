"""#1440: the sweep reads every page of a head's checks and of the open
pull requests, and says a read it could not finish instead of judging on
part of it. `all_pages`, `read_head_checks` with `head_check_steps`,
`open_prs`, `sweep_decision_rerun` with a fake `gh`, and the sweep's
"Bring each one in step" in autopilot-sweep.yml."""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[2]


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_every_page", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # The engine's readers of every page (#1440), which each test drives.
    missing = [n for n in ("all_pages", "open_prs", "rollup_rest", "OPEN_PRS_CAP") if not hasattr(mod, n)]
    assert not missing, f"the engine has no reader of every page: {', '.join(missing)}"
    return mod


CANCELLED = (221, 225, 229)


def check_run(i, total):
    concl = "cancelled" if i in CANCELLED else "success"
    return {"id": i, "name": f"check {i}", "status": "completed", "conclusion": concl, "app": {"slug": "github-actions"},
            "details_url": f"https://github.com/o/r/actions/runs/{5000 + i}/job/{i}", "html_url": f"u{i}",
            "started_at": "2026-12-20T10:00:00Z", "completed_at": "2026-12-20T10:05:00Z"}


def head_read(total=230, served=None, seen=None):
    """A fake `gh` for read_head_checks: TOTAL check runs at the head,
    SERVED of them read (all, by default), 100 a page, every page with
    GitHub's `total_count`."""
    served = total if served is None else served

    def read(*args):
        if seen is not None:
            seen.append(args)
        path = args[1]
        if "rules/branches" in path:
            return "[]"
        if path.endswith("branches/main"):
            return "{}"
        if "check-runs" in path:
            assert "--paginate" in args, "every page of the head's check runs is read"
            ids = list(range(1, served + 1))
            pages = [ids[i:i + 100] for i in range(0, len(ids), 100)]
            return json.dumps([{"total_count": total, "check_runs": [check_run(i, total) for i in page]} for page in pages])
        if "actions/runs?" in path:
            return json.dumps([{"total_count": 0, "workflow_runs": []}])
        if path.endswith("/logs"):
            return "Run tests\n##[error]The operation was canceled."
        raise AssertionError(args)

    return read


def test_c1_230_checks_over_three_pages_rerun_each_cancelled_one():
    ap = autopilot()
    # The shared reader follows every page and flattens them.
    pages = json.dumps([{"total_count": 230, "check_runs": [{"id": i} for i in range(a, b)]}
                        for a, b in ((1, 101), (101, 201), (201, 231))])
    assert len(ap.all_pages(lambda *a: pages, "repos/o/r/commits/abc/check-runs?filter=all&per_page=100", "check_runs")) == 230
    seen = []
    required, runs, busy = ap.read_head_checks("o/r", "abc", "main", read=head_read(seen=seen))
    assert len(runs) == 230 and busy == [] and required == []
    steps = ap.head_check_steps(required, runs, busy)
    assert sorted((s["step"], s["id"]) for s in steps) == [("rerun", i) for i in CANCELLED]


def pr_node(n):
    return {"number": n, "isDraft": False, "headRefOid": f"h{n}",
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "PENDING", "contexts": {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [{"__typename": "CheckRun", "name": "unit", "status": "IN_PROGRESS", "conclusion": None}]}}}}]}}


def graphql_pages(nodes, size=100):
    pages = [nodes[i:i + size] for i in range(0, len(nodes), size)]
    return [{"data": {"repository": {"pullRequests": {
        "pageInfo": {"hasNextPage": i < len(pages) - 1, "endCursor": f"c{i}"}, "nodes": page}}}} for i, page in enumerate(pages)]


def test_c2_the_decision_sweep_reads_150_open_pull_requests_over_two_pages(monkeypatch, capsys):
    ap = autopilot()
    pages = graphql_pages([pr_node(n) for n in range(1, 151)])
    calls = []

    def gh(*args, input_text=None):
        calls.append(args)
        if args[:2] == ("api", "graphql"):
            # GitHub gives one page a call: every page only when it is followed.
            return json.dumps(pages if "--paginate" in args else pages[0])
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    assert "$endCursor" in ap.OPEN_PRS and "after: $endCursor" in ap.OPEN_PRS
    assert ap.sweep_decision_rerun("o/r", "f" * 40) == []
    said = [line for line in capsys.readouterr().out.splitlines() if ": nothing: checks not green" in line]
    assert len(said) == 150, f"read {len(said)} of the 150 open pull requests"
    assert "#150: nothing: checks not green: unit (in_progress)" in said


def test_c2_open_prs_asks_for_the_cap_and_says_when_it_reaches_it(capsys):
    ap = autopilot()
    asked = []

    def read(*args):
        asked.append(args)
        return json.dumps([{"number": n} for n in range(1, (150 if len(asked) == 1 else ap.OPEN_PRS_CAP) + 1)])

    assert len(ap.open_prs(read, "o/r", "--label", "autopilot", fields="number")) == 150
    limit = asked[0][asked[0].index("--limit") + 1]
    assert limit == str(ap.OPEN_PRS_CAP) == "1000"
    assert "::warning::" not in capsys.readouterr().out
    assert len(ap.open_prs(read, "o/r", "--label", "autopilot")) == 1000
    assert "reached its cap of 1000" in capsys.readouterr().out
    # Every list of open pull requests in the engine goes through it: none
    # cut at 100 or 200, none at gh's default of 30.
    for script in ("autopilot.py", "claim.py"):
        text = (ROOT / "scripts" / script).read_text(encoding="utf-8")
        for line in text.splitlines():
            if '"pr", "list"' in line and '"--state", "all"' not in line and "def open_prs" not in line:
                assert script == "autopilot.py" and "read(\"pr\", \"list\", \"--repo\", repo, \"--state\", \"open\", *filters" in line \
                    or "OPEN_PRS_CAP" in line or '"1000"' in line, f"{script}: {line.strip()}"


# gh for the step: `search prs` gives FOUND pull requests, up to its
# `--limit`; every other call fails, so the loop over them ends at once.
SEARCH = """if [ "$1 $2" = "search prs" ]; then
  limit=30; prev=""; for a in "$@"; do [ "$prev" = --limit ] && limit=$a; prev=$a; done
  n=$(( FOUND < limit ? FOUND : limit ))
  for i in $(seq 1 "$n"); do echo "o/r $i"; done
  exit 0
fi
exit 1"""


def test_c2_the_sweep_brings_in_step_up_to_1000_and_warns_at_the_cap(tmp_path):
    from steps import run, step
    s = step("autopilot-sweep.yml", "Bring each one in step")
    for found, listed, warned in ((150, 150, False), (1200, 1000, True)):
        ran = run(s, tmp_path / str(found), env={"OWNER": "o", "REPO": "", "FOUND": str(found)}, stubs={"gh": SEARCH})
        search = [c for c in ran.of("gh") if c[:2] == ["search", "prs"]]
        assert search and search[0][search[0].index("--limit") + 1] == "1000"
        assert len((ran.temp / "prs.txt").read_text().splitlines()) == listed
        assert ("::warning::the open autopilot pull requests: the search gave its 1000 at most" in ran.stdout) is warned


def test_c3_1000_of_1230_check_runs_is_unreadable_said_and_reruns_nothing(capsys):
    ap = autopilot()
    notes = []
    required, runs, busy = ap.read_head_checks("o/r", "abc", "main", read=head_read(total=1230, served=1000), notes=notes)
    assert runs is None
    line = capsys.readouterr().out
    assert "the head's check runs: read 1000 of 1230" in line
    steps = ap.head_check_steps(required, runs, busy, notes)
    assert [s["step"] for s in steps] == ["unreadable"] and "1000 of 1230" in steps[0]["why"]
    posted = []
    assert ap.head_checks_apply("o/r", 7, 3, "abc", steps, call=lambda *a: posted.append(a) or "", board=lambda *a, **k: None) == []
    assert posted == []


def red_rollup_node(n, cursor="k1"):
    node = pr_node(n)
    node["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = {"state": "SUCCESS", "contexts": {
        "pageInfo": {"hasNextPage": True, "endCursor": cursor},
        "nodes": [{"__typename": "CheckRun", "name": "unit", "status": "COMPLETED", "conclusion": "SUCCESS"}]}}
    return node


def decision_sweep(monkeypatch, rest):
    """sweep_decision_rerun on one open pull request (#5) whose head has more
    checks than the first page: REST answers the read of the next page (a
    function of the cursor), or raises. What it read and wrote."""
    ap = autopilot()
    calls, boards = [], []

    def gh(*args, input_text=None):
        calls.append(args)
        if args[:2] == ("api", "graphql"):
            query = next(a for a in args if a.startswith("query="))
            if "pullRequest(number:" in query:
                cursor = next((a.removeprefix("after=") for a in args if a.startswith("after=")), None)
                return json.dumps(rest(cursor))
            return json.dumps(graphql_pages([red_rollup_node(5)]))
        if "/check-runs" in args[1]:
            # #1745: the apps of its red checks (none of code scanning).
            return json.dumps([{"total_count": 0, "check_runs": []}])
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: (boards.append(n) or {}, True))
    monkeypatch.setattr(ap, "decision_rerun", lambda node, st, ref: ("", "nothing waits on a decision"))
    monkeypatch.setattr(ap, "stale_verdicts", lambda *a: [])
    failed = ap.sweep_decision_rerun("o/r", "f" * 40)
    return calls, boards, failed


def test_c3_a_next_page_of_checks_that_cannot_be_read_decides_nothing(monkeypatch, capsys):
    def rest(cursor):
        raise RuntimeError("HTTP 502")

    ap_calls, boards, failed = decision_sweep(monkeypatch, rest)
    out = capsys.readouterr().out
    assert boards == [] and not any(c[:3] == ("api", "-X", "POST") for c in ap_calls)
    assert "#5: nothing: checks not green: more checks than were read" in out
    # The next page was asked for, with its cursor as a variable.
    assert any("after=k1" in c for c in ap_calls)


def test_c3_the_next_pages_of_checks_are_followed_then_judged(monkeypatch, capsys):
    pages = {"k1": ("k2", True, "SUCCESS"), "k2": (None, False, "FAILURE")}

    def rest(cursor):
        nxt, more, concl = pages[cursor]
        return {"data": {"repository": {"pullRequest": {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {
            "pageInfo": {"hasNextPage": more, "endCursor": nxt},
            "nodes": [{"__typename": "CheckRun", "name": f"c-{cursor}", "status": "COMPLETED", "conclusion": concl}]}}}}]}}}}}

    calls, boards, failed = decision_sweep(monkeypatch, rest)
    out = capsys.readouterr().out
    # Both pages read: the red check on the last one keeps the decision back.
    assert "#5: nothing: checks not green: c-k2 (failure)" in out and boards == []
    pages["k2"] = (None, False, "SUCCESS")
    calls, boards, failed = decision_sweep(monkeypatch, rest)
    assert boards == [5] and failed == []


def test_c2_the_required_start_sweep_reads_150_open_pull_requests_and_every_run(monkeypatch, capsys):
    # #1500's sweep, merged from main, reads the open pull requests and the
    # runs at each head: every page of both, as the decision sweep does.
    ap = autopilot()
    pages = graphql_pages([pr_node(n) for n in range(1, 151)])
    required = ".github/workflows/org-pull-request.yml"
    rules = [{"type": "workflows", "parameters": {"workflows": [{"path": required, "repository_id": 1, "ref": "refs/heads/main"}]}}]
    # 101 runs at a head: the required workflow's own run is on the second page.
    runs = [{"id": i, "path": f".github/workflows/w{i}.yml", "status": "completed", "conclusion": "success", "run_attempt": 1}
            for i in range(1, 101)] + [{"id": 101, "path": required, "status": "completed", "conclusion": "success", "run_attempt": 1}]

    def gh(*args, input_text=None):
        if args[:2] == ("api", "graphql"):
            return json.dumps(pages if "--paginate" in args else pages[0])
        if "/rules/branches/" in args[1]:
            return json.dumps(rules)
        if "head_sha=" in args[1]:
            chunks = [{"total_count": len(runs), "workflow_runs": runs[i:i + 100]} for i in range(0, len(runs), 100)]
            return json.dumps(chunks if "--paginate" in args else chunks[0])
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item: ({}, True))
    monkeypatch.setattr(ap, "set_board", lambda *a, **k: None)
    monkeypatch.setattr(ap, "review_push", lambda *a, **k: (_ for _ in ()).throw(AssertionError("pushed")))
    assert ap.sweep_required_start("o/r", "2026-12-22T10:00:00Z") == []
    said = [line for line in capsys.readouterr().out.splitlines() if ": nothing: every required workflow started" in line]
    assert len(said) == 150, f"read {len(said)} of the 150 open pull requests, or a head's runs on one page"
