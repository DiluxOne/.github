"""A pull request the merge queue keeps dropping on the same check (#1179):
each drop is kept on its board; once a check of the drop dropped it more
than 3 times, next_step answers `queue-bug`, no fix round runs, one Bug for
the check opens in its repository (or its open one gets a comment), and the
pull request's board waits on that bug, with no `needs-human` and no
mention. Drops on different checks keep today's fix round. The "may" step
runs as written, its helper scripts and gh stood in; the commands run with
gh and the board stood in."""
import importlib.util
import json
from pathlib import Path

import pytest
import yaml
from steps import evaluate, run

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
BOT = "dilux-bot[bot]"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def ap(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", BOT)
    monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
    return load("autopilot_1179", "autopilot.py")


def need(mod, *names):
    """The change's functions are there: at the base, an assertion that
    says which is missing, never an AttributeError."""
    missing = [n for n in names if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"


AP = ("queue_bug_of", "queue_drop_checks", "with_queue_drop", "queue_bug_mark", "queue_bug_text")


def drop(i, checks):
    return {"group": f"gh-readonly-queue/main/pr-9-{i:03x}", "at": f"2026-12-1{i}T10:00:00Z", "checks": checks,
            "runs": [f"https://github.com/o/r/actions/runs/{100 + i}"]}


def state(drops, round_=1):
    pr = {"number": 9, "author_is_bot": True, "draft": False, "labels": ["autopilot"], "merge": "clean", "head": "h",
          "body": "", "dequeued": True, "queue_failed": True, "queue_drops": drops}
    return {"issue": {"state": "OPEN", "labels": ["accepted"]}, "prs": [], "lane": "human-issue", "may_start": [True, ""],
            "seal": "match", "spec": True, "pr": pr, "runs": 1, "cap": 5, "round": round_, "rounds": 3}


# C1: three drops re-queued, then a fourth on the same check.
def test_c1_the_fourth_drop_on_one_check_answers_queue_bug(ap):
    need(ap, *AP)
    drops = [drop(i, ["tests / E2E (single)"]) for i in range(4)]
    step = ap.next_step(state(drops))
    assert step["action"] == "queue-bug"
    assert step.get("check") == "tests / E2E (single)"
    assert step.get("runs") == [f"https://github.com/o/r/actions/runs/{100 + i}" for i in range(4)]
    # Before the rounds: never a wait on a person first.
    assert ap.next_step(state(drops, round_=9))["action"] == "queue-bug"
    # Below the cap, as today.
    assert ap.next_step(state(drops[:3]))["action"] == "queue"


# C3: two checks, two drops each, then one more on one of them.
def test_c3_drops_on_two_checks_keep_the_fix_round(ap):
    need(ap, *AP)
    drops = [drop(0, ["a"]), drop(1, ["b"]), drop(2, ["a"]), drop(3, ["b"]), drop(4, ["a"])]
    assert ap.next_step(state(drops))["action"] == "queue"
    assert ap.queue_drop_checks(drops) == {"a": 3, "b": 2} and ap.queue_bug_of(drops) is None
    # A check that reached the cap before, absent from this drop, opens nothing.
    old = [drop(i, ["a"]) for i in range(4)] + [drop(5, ["b"])]
    assert ap.next_step(state(old))["action"] == "queue"


def test_a_re_run_of_the_same_group_never_counts_twice(ap):
    need(ap, *AP)
    drops = [drop(i, ["a"]) for i in range(3)]
    again = ap.with_queue_drop(drops, drop(2, ["a"]))
    assert len(again) == 3 and ap.queue_bug_of(again) is None


# The step: helper scripts stood in, as in test_queue_drop_fix.py.
HELPER = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *sys.argv[1:]]) + "\\n")
{body}
"""
AUTOPILOT = ("cmd = sys.argv[1]\n"
             "if cmd == 'lane': print('human-issue')\n"
             "elif cmd == 'queue-step': print(os.environ['STEP']); sys.exit(int(os.environ.get('STEP_RC', '0')))\n"
             "elif cmd == 'queue-bug':\n"
             "    with open(os.environ['DX_CALLS'], 'a') as f: f.write(json.dumps(['queue-bug-env', os.environ.get('CHECK'), os.environ.get('RUNS')]) + '\\n')\n"
             "    print('filed'); sys.exit(int(os.environ.get('BUG_RC', '0')))\n"
             "elif cmd == 'queue-failed': print('Plugin tests (u)'); sys.exit(0)\n"
             "elif cmd == 'superseded': sys.exit(1)\n"
             "elif cmd == 'rounds-spent': print('The rounds are spent.')\n")


def gate(tmp_path, step, round_=2, step_rc=0, bug_rc=0):
    s = next(x for x in yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())["jobs"]["prep"]["steps"] if x.get("id") == "may")
    queue_expr = s["env"]["QUEUE"].strip()[3:-2].strip()
    files = {".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=AUTOPILOT),
             ".dx-central/scripts/autonomy.py": HELPER.format(name="autonomy.py", body="print(json.dumps({'autopilot-rounds': 3}))"),
             ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body="print('match' if sys.argv[1] == 'verify-prd' else '')")}
    ran = run(s, tmp_path, central=False, files=files, stubs={"gh": 'case "$*" in *"--json labels"*) echo false ;; esac'},
              exprs={queue_expr: str(evaluate(queue_expr, {"github.event_name": "pull_request", "github.event.action": "dequeued", "steps.what.outputs.queue": ""})).lower(),
                     "inputs.mode": "fix", "steps.what.outputs.mode": "fix", "steps.what.outputs.issue": "7", "steps.what.outputs.pr": "9",
                     "steps.what.outputs.round": str(round_)},
              env={"STEP": json.dumps(step), "STEP_RC": str(step_rc), "BUG_RC": str(bug_rc)})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def flow_labels(calls):
    return [c for c in calls if c[0] == "gh" and ("needs-human" in c or any("autopilot:" in str(a) for a in c))]


QUEUE_BUG = {"action": "queue-bug", "as": "fix", "check": "tests / E2E (single)", "runs": ["https://github.com/o/r/actions/runs/1"], "why": "x"}


def test_c1_the_step_files_the_bug_and_runs_no_round(tmp_path):
    # Past the rounds too: the bug comes first, never `needs-human`.
    for n, round_ in enumerate((2, 9)):
        ran = gate(tmp_path / str(n), QUEUE_BUG, round_=round_)
        assert ran.output["go"] == "false"
        assert ["queue-bug-env", "tests / E2E (single)", '["https://github.com/o/r/actions/runs/1"]'] in ran.calls
        assert not flow_labels(ran.calls), ran.calls
        assert not [c for c in ran.calls if c[:3] in (["gh", "pr", "edit"], ["gh", "pr", "comment"], ["gh", "issue", "comment"])], ran.calls
        assert ["autopilot.py", "queue-failed"] not in ran.calls


def test_c3_the_step_runs_the_fix_round_below_the_cap(tmp_path):
    ran = gate(tmp_path, {"action": "queue", "as": "fix", "why": "x"})
    assert ran.output["go"] == "true"
    # The drop is kept on the board first, below the cap too.
    assert ["autopilot.py", "queue-step"] in ran.calls
    assert ran.calls.index(["autopilot.py", "queue-step"]) < ran.calls.index(["autopilot.py", "queue-failed"])
    assert ["autopilot.py", "queue-failed"] in ran.calls and not [c for c in ran.calls if c[0] == "queue-bug-env"]


@pytest.mark.parametrize("step_rc,bug_rc", [(2, 0), (0, 2)])
def test_a_drop_or_a_bug_that_cannot_be_written_goes_on_as_before(tmp_path, step_rc, bug_rc):
    ran = gate(tmp_path, QUEUE_BUG if step_rc == 0 else {"action": "unread", "why": "x"}, step_rc=step_rc, bug_rc=bug_rc)
    assert ran.output["go"] == "true" and "::warning::" in ran.stdout
    assert ["autopilot.py", "queue-failed"] in ran.calls


# The commands, gh and the board stood in.
class Done:
    returncode = 0
    stdout = ""
    stderr = ""


def stand_in(ap, monkeypatch, open_issues, created="https://github.com/o/r/issues/50"):
    calls, board = [], {}

    def fake_gh(*args, **kw):
        calls.append(args)
        if args[:1] == ("api",) and "issues?state=open" in args[1]:
            return json.dumps([open_issues])
        if args[:3] == ("api", "-X", "POST"):
            return "{}"
        if args[:2] == ("api", f"repos/{REPO}/issues"):
            return created + "\n"
        if args[:2] == ("pr", "view"):
            return json.dumps({"headRefOid": "h9"})
        raise AssertionError(args)

    real_run = ap.subprocess.run

    def fake_run(argv, **kw):
        # Only the board's writer is stood in: yq and the rest run.
        if not (len(argv) > 1 and str(argv[1]).endswith("receipts.py")):
            return real_run(argv, **kw)
        calls.append(("receipts", argv[-1], json.loads((kw.get("env") or {}).get("WAITS_JSON") or "null")))
        return Done()

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: board.update(k))
    monkeypatch.setattr(ap.subprocess, "run", fake_run)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    monkeypatch.setenv("CHECK", "tests / E2E (single)")
    monkeypatch.setenv("RUNS", json.dumps([f"https://github.com/o/r/actions/runs/{100 + i}" for i in range(4)]))
    return calls, board


def test_c1_queue_bug_opens_one_bug_and_the_board_waits_on_it(ap, monkeypatch):
    need(ap, *AP)
    calls, board = stand_in(ap, monkeypatch, [{"number": 3, "user": {"login": BOT}, "body": "another bug"}])
    assert ap.main(["queue-bug"]) == 0
    made = [c for c in calls if c[:2] == ("api", f"repos/{REPO}/issues")]
    # Of Type Bug, and waiting for a maintainer's acceptance from the start.
    assert len(made) == 1 and "type=Bug" in made[0] and "labels[]=awaiting-acceptance" in made[0]
    body = next(a for a in made[0] if a.startswith("body="))[5:]
    assert body.startswith("### What happened?\n\n" + ap.queue_bug_mark("tests / E2E (single)"))
    assert "tests / E2E (single)" in body and all(f"https://github.com/o/r/actions/runs/{100 + i}" in body for i in range(4))
    # The issue's sections pass the engine's own check of an issue.
    load("engine_post_1179", "engine-post.py").refuse("issue", body)
    assert any("creator=dilux-bot%5Bbot%5D" in c[1] for c in calls if c[:1] == ("api",))
    waits = [c[2] for c in calls if c[0] == "receipts"]
    assert len(waits) == 1 and waits[0]["url"] == "https://github.com/o/r/issues/50" and "who" not in waits[0]
    assert board == {"queue_bug": "https://github.com/o/r/issues/50", "queue_bug_head": "h9"}
    assert not [c for c in calls if c[:3] == ("api", "-X", "POST")]


def test_c2_an_open_bug_with_the_mark_gets_a_comment_and_no_new_issue(ap, monkeypatch):
    need(ap, *AP)
    mark = ap.queue_bug_mark("tests / E2E (single)")
    calls, board = stand_in(ap, monkeypatch, [{"number": 3, "user": {"login": BOT}, "body": f"{mark}\n### What happened?", "html_url": "https://github.com/o/r/issues/3"},
                                              {"number": 2, "user": {"login": "mallory"}, "body": mark, "html_url": "https://github.com/o/r/issues/2"}])
    assert ap.main(["queue-bug"]) == 0
    assert not [c for c in calls if c[:2] == ("api", f"repos/{REPO}/issues")]
    comments = [c for c in calls if c[:3] == ("api", "-X", "POST")]
    assert len(comments) == 1 and comments[0][3] == f"repos/{REPO}/issues/3/comments"
    assert "o/r#9" in comments[0][-1] and "https://github.com/o/r/actions/runs/103" in comments[0][-1]
    assert board == {"queue_bug": "https://github.com/o/r/issues/3", "queue_bug_head": "h9"}
    assert [c[2]["url"] for c in calls if c[0] == "receipts"] == ["https://github.com/o/r/issues/3"]


def test_a_person_cannot_plant_the_mark(ap, monkeypatch):
    need(ap, *AP)
    mark = ap.queue_bug_mark("tests / E2E (single)")
    calls, _ = stand_in(ap, monkeypatch, [{"number": 2, "user": {"login": "mallory"}, "body": mark}])
    assert ap.main(["queue-bug"]) == 0
    assert len([c for c in calls if c[:2] == ("api", f"repos/{REPO}/issues")]) == 1


def test_queue_step_keeps_the_drop_and_answers_next_step(ap, monkeypatch):
    need(ap, *AP)
    runs = [{"id": 7, "name": "Plugin checks", "html_url": "https://github.com/o/r/actions/runs/7", "conclusion": "failure",
             "head_branch": "gh-readonly-queue/main/pr-9-abc", "created_at": "2026-12-14T10:00:00Z"}]
    jobs = [{"name": "tests / E2E (single)", "conclusion": "failure"}, {"name": "checks / Lint", "conclusion": "success"}]
    board = {"queue_drops": [drop(i, ["tests / E2E (single)"]) for i in range(3)]}
    written = {}

    def fake_gh(*args, **kw):
        if "actions/runs?event=merge_group" in args[1]:
            return json.dumps({"workflow_runs": runs})
        if "actions/runs/7/jobs" in args[1]:
            return json.dumps([{"jobs": jobs}])
        raise AssertionError(args)

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (board, True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: written.update(k))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    assert ap.main(["queue-step"]) == 0
    assert [d["group"] for d in written.get("queue_drops", [])][-1:] == ["gh-readonly-queue/main/pr-9-abc"]
    assert written["queue_drops"][-1]["checks"] == ["tests / E2E (single)"]
    assert len(written["queue_drops"]) == 4
    # A board edited by hand is never written: the round goes on as before.
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (board, False))
    assert ap.main(["queue-step"]) == 2


def test_queue_step_prints_only_the_answer(ap, monkeypatch, capsys):
    need(ap, *AP)
    runs = [{"id": 7, "name": "Plugin checks", "html_url": "https://github.com/o/r/actions/runs/7", "conclusion": "failure",
             "head_branch": "gh-readonly-queue/main/pr-9-abc", "created_at": "2026-12-14T10:00:00Z"}]
    monkeypatch.setattr(ap, "gh", lambda *a, **k: json.dumps({"workflow_runs": runs}) if "merge_group" in a[1] else json.dumps([{"jobs": [{"name": "x", "conclusion": "failure"}]}]))
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": ({"queue_drops": [drop(i, ["x"]) for i in range(3)]}, True))
    monkeypatch.setattr(ap, "set_board", lambda *a, **k: print("the board's own line"))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    assert ap.main(["queue-step"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["action"] == "queue-bug" and out["check"] == "x"


def test_the_view_keeps_the_wait_on_the_bug(monkeypatch):
    waiting = load("waiting_1179", "waiting.py")
    need(waiting, "bug_open", "QUEUE_BUG")
    pr = {"__typename": "PullRequest", "number": 9, "url": "https://github.com/o/r/pull/9", "state": "OPEN", "isDraft": False,
          "author": {"login": BOT}, "labels": {"nodes": [{"name": "autopilot"}]}, "closingIssuesReferences": {"nodes": []},
          "commits": {"nodes": [{"commit": {"oid": "h", "statusCheckRollup": {"state": "SUCCESS"}}}]}}
    monkeypatch.setattr(waiting, "BOT_LOGINS", (BOT,))
    opened = {"https://github.com/o/r/issues/50": True}
    monkeypatch.setattr(waiting, "bug_open", lambda url: opened[url])
    bug = {"queue_bug": "https://github.com/o/r/issues/50", "queue_bug_head": "h"}
    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: (bug, True))
    waits = waiting.waits_of(pr, ["boss"])
    assert waits["url"] == "https://github.com/o/r/issues/50" and "who" not in waits
    # A new head waits on its own checks again, never on the bug.
    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: (dict(bug, queue_bug_head="old"), True))
    assert waiting.waits_of(pr, ["boss"])["who"] == ["boss"]
    # A closed bug: whoever re-queues it, never the closed bug.
    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: (bug, True))
    opened["https://github.com/o/r/issues/50"] = False
    assert waiting.waits_of(pr, ["boss"])["who"] == ["boss"]
    monkeypatch.setattr(waiting, "board_of", lambda item, read_all=None: ({}, True))
    assert waiting.waits_of(pr, ["boss"])["who"] == ["boss"]


def test_a_closed_bug_counts_the_drops_anew(ap, monkeypatch):
    need(ap, *AP)
    runs = [{"id": 7, "name": "Plugin checks", "html_url": "https://github.com/o/r/actions/runs/7", "conclusion": "failure",
             "head_branch": "gh-readonly-queue/main/pr-9-abc", "created_at": "2026-12-14T10:00:00Z"}]
    board = {"queue_drops": [drop(i, ["x"]) for i in range(4)], "queue_bug": "https://github.com/o/r/issues/50", "queue_bug_head": "h"}
    written = {}

    def fake_gh(*args, **kw):
        if "merge_group" in args[1]:
            return json.dumps({"workflow_runs": runs})
        if args[1] == "repos/o/r/issues/50":
            return json.dumps({"state": state})
        return json.dumps([{"jobs": [{"name": "x", "conclusion": "failure"}]}])

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setattr(ap, "board_state", lambda repo, n, item="issue": (board, True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, item="issue", body=None, **k: written.update(k))
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("PR", "9")
    state = "open"
    assert ap.main(["queue-step"]) == 0 and len(written["queue_drops"]) == 5 and "queue_bug" not in written
    state = "closed"
    assert ap.main(["queue-step"]) == 0
    assert len(written["queue_drops"]) == 1 and written["queue_bug"] is None


def test_bug_open_reads_the_issue_state(monkeypatch):
    waiting = load("waiting_1179b", "waiting.py")
    need(waiting, "bug_open")
    asked = []

    def fake_gh(*args):
        asked.append(args)
        if args[1] == "repos/o/r/issues/3":
            raise RuntimeError("HTTP 502")
        return {"repos/o/r/issues/1": "open\n", "repos/o/r/issues/2": "closed\n"}[args[1]]

    monkeypatch.setattr(waiting, "gh", fake_gh)
    got = [waiting.bug_open(f"https://github.com/o/r/issues/{n}") for n in (1, 2, 3)] + [waiting.bug_open("https://evil.example/o/r/issues/1")]
    assert got == [True, False, False, False]
    assert asked[0] == ("api", "repos/o/r/issues/1", "--jq", ".state")
    # Read once per run.
    waiting.bug_open("https://github.com/o/r/issues/1")
    assert len(asked) == 3
