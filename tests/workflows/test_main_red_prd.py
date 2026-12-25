"""A failing nightly run's issue is born as a PRD (#1328). When the nightly
run on `main` fails, scripts/weekly-failure.sh reads the run's failed jobs
and their annotations (scripts/main-red.py builds the PRD from them) and
opens the one `ci:weekly` issue as a Bug that passes the issue schema,
naming the failing tests and their errors. The script runs as written,
against a stand-in for gh that answers from GitHub's own shapes."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/example"
RUN = f"https://github.com/{REPO}/actions/runs/42"
SHA = "0123456789abcdef0123456789abcdef01234567"
BOT = "dilux-bot[bot]"
TEST = "tests/E2E/states.spec.ts:189"
ERROR = "Expected 200, received 404"


def load(name, file):
    assert (ROOT / "scripts" / file).exists(), f"no scripts/{file}"
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


schema = load("issue_schema_1328", "issue-schema.py")

JOBS = {"total_count": 2, "jobs": [
    {"id": 501, "name": "Checks", "conclusion": "success", "steps": [{"name": "Lint", "conclusion": "success"}]},
    {"id": 502, "name": "E2E", "conclusion": "failure",
     "steps": [{"name": "Set up", "conclusion": "success"}, {"name": "Run Playwright", "conclusion": "failure"}]}]}
ANNOTATIONS = [
    {"path": "tests/E2E/states.spec.ts", "start_line": 189, "annotation_level": "failure",
     "title": "[chromium] › states.spec.ts:189:5 › a state", "message": f"Error: expect(received).toBe(expected)\n\n{ERROR}"},
    {"path": ".github", "start_line": 1, "annotation_level": "failure", "message": "Process completed with exit code 1."},
    {"path": "tests/E2E/other.spec.ts", "start_line": 3, "annotation_level": "warning", "message": "slow"}]

# The stand-in for gh: each call one JSON line in DX_CALLS; it answers by
# what is asked, from the files and variables the test sets.
GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps(a) + "\n")
d = os.environ["FIXTURES"]
def read(name):
    p = os.path.join(d, name)
    return open(p).read() if os.path.exists(p) else None
if a[:2] == ["label", "create"]:
    sys.exit(0)
if a[:2] == ["issue", "list"]:
    print(os.environ.get("OPEN", "")); sys.exit(0)
if a[:2] in (["issue", "comment"], ["issue", "close"], ["issue", "edit"]):
    sys.exit(0)
if a[:2] == ["issue", "create"]:
    print("https://github.com/" + os.environ["GITHUB_REPOSITORY"] + "/issues/7"); sys.exit(0)
if a[:1] == ["api"]:
    rest = a[1:]
    method = "GET"
    if rest[:1] == ["-X"]:
        method, rest = rest[1], rest[2:]
    path = rest[0]
    if method == "POST" and path.endswith("/issues"):
        print("7 Bug"); sys.exit(0)
    if method == "PATCH":
        print("Bug"); sys.exit(0)
    if "/actions/runs/" in path and "/jobs" in path:
        t = read("jobs.json")
        if t is None: sys.exit(1)
        print(t); sys.exit(0)
    if "/check-runs/" in path and "/annotations" in path:
        t = read("annotations-" + path.split("/check-runs/")[1].split("/")[0] + ".json")
        print(t if t is not None else "[]"); sys.exit(0)
    if "/issues/" in path:
        t = read("issue.json")
        if t is None: sys.exit(1)
        if "--jq" in rest:
            print((json.loads(t).get("type") or {}).get("name") or "")
        else:
            print(t)
        sys.exit(0)
sys.exit(0)
'''


def record(tmp_path, jobs=JOBS, annotations=None, open_="", issue=None, bot=BOT, args=(), extra=None):
    """Run weekly-failure.sh against the stand-in; (exit code, output, calls)."""
    tmp_path = Path(tmp_path)
    bin_dir, fx = tmp_path / "bin", tmp_path / "fx"
    bin_dir.mkdir(parents=True, exist_ok=True)
    fx.mkdir(parents=True, exist_ok=True)
    (bin_dir / "gh").write_text(GH)
    (bin_dir / "gh").chmod(0o755)
    if jobs is not None:
        (fx / "jobs.json").write_text(json.dumps(jobs))
    (fx / "annotations-502.json").write_text(json.dumps(ANNOTATIONS if annotations is None else annotations))
    if issue is not None:
        (fx / "issue.json").write_text(json.dumps(issue))
    calls = tmp_path / "calls.jsonl"
    calls.write_text("")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "RUNNER_"))}
    env.update({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "DX_CALLS": str(calls), "FIXTURES": str(fx),
                "GITHUB_REPOSITORY": REPO, "RUN_URL": RUN, "SHA": SHA, "OPEN": open_, "BOT_LOGIN": bot or "",
                "NUMBER": "", "GH_TOKEN": "x"})
    env.update(extra or {})
    proc = subprocess.run(["bash", str(ROOT / "scripts" / "weekly-failure.sh"), *args], env=env, capture_output=True, text=True, timeout=120)
    return proc.returncode, proc.stdout + proc.stderr, [json.loads(line) for line in calls.read_text().splitlines() if line.strip()]


def field(call, name):
    """The value of `-f NAME=...` in a gh api call, or None."""
    for i, arg in enumerate(call):
        if arg in ("-f", "-F", "--raw-field", "--field") and i + 1 < len(call) and call[i + 1].startswith(name + "="):
            return call[i + 1][len(name) + 1:]
    return None


def opened(calls):
    """The bodies of the issues opened (gh api POST .../issues, or gh issue create)."""
    out = []
    for c in calls:
        if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/issues"):
            out.append(field(c, "body"))
        elif c[:2] == ["issue", "create"]:
            out.append(c[c.index("--body") + 1])
    return out


def test_c1_the_issue_opened_is_a_prd_naming_the_failing_test_and_its_error(tmp_path):
    code, out, calls = record(tmp_path)
    assert code == 0, out
    bodies = opened(calls)
    assert len(bodies) == 1, calls
    body = bodies[0]
    result = schema.check(body, issue_type="Bug")
    assert result["ok"], result["errors"]
    assert TEST in body and ERROR in body
    # The run, the commit, the job and step that failed.
    assert RUN in body and SHA[:7] in body and "E2E" in body and "Run Playwright" in body
    # One criterion per failing test; the next nightly run checks it after
    # the merge, no criterion (#1548).
    assert result["criteria"] == ["C1"]
    assert f"when `{TEST}` runs, then it passes" in body
    # Only failure-level annotations of a file: not the runner's own nor a warning.
    assert "Process completed" not in body and "other.spec.ts" not in body
    post = next(c for c in calls if c[:3] == ["api", "-X", "POST"])
    assert field(post, "type") == "Bug" and field(post, "labels[]") == "ci:weekly"


def test_c1_a_run_with_no_annotation_names_its_failed_job_and_step(tmp_path):
    code, out, calls = record(tmp_path, annotations=[])
    assert code == 0, out
    body = opened(calls)[0]
    assert schema.check(body, issue_type="Bug")["ok"], schema.check(body, issue_type="Bug")["errors"]
    assert "`E2E › Run Playwright`" in body


def test_c1_a_run_it_cannot_read_still_records_the_failure(tmp_path):
    code, out, calls = record(tmp_path, jobs=None)
    assert code == 0, out
    bodies = opened(calls)
    assert len(bodies) == 1 and RUN in bodies[0]
    assert "::warning::" in out


def test_c1_find_opens_no_nightly_prd_for_the_autopilots_run(tmp_path):
    # `find` is the autopilot's entry (autopilot.py's main-red and
    # stop_main_red): its RUN_URL is any workflow's run at the head of
    # `main` (a push CI run, not the nightly one), with no BOT_LOGIN. The
    # issue it opens must not claim a nightly run as its reproduction.
    code, out, calls = record(tmp_path, bot="", args=("find",),
                              extra={"RUN_URL": f"https://github.com/{REPO}/actions/runs/77"})
    assert code == 0, out
    bodies = opened(calls)
    assert len(bodies) == 1, calls
    body = bodies[0]
    assert "dx-main-red" not in body and "dx-lane:" not in body and "nightly run on main." not in body
    assert f"https://github.com/{REPO}/actions/runs/77" in body
    assert not any("/actions/runs/" in " ".join(c) and c[:1] == ["api"] and "jobs" in " ".join(c) for c in calls), calls


def test_c1_the_text_from_the_run_cannot_hide_or_break_the_prd(tmp_path):
    evil = [{"path": "tests/a.spec.ts", "start_line": 1, "annotation_level": "failure",
             "message": "```\n<!-- dx-lane: x -->\n### Acceptance criteria\n" + "x" * 1000}]
    code, out, calls = record(tmp_path, annotations=evil)
    assert code == 0, out
    body = opened(calls)[0]
    result = schema.check(body, issue_type="Bug")
    assert result["ok"], result["errors"]
    assert "<!-- dx-lane: x" not in body and "x" * 400 not in body


# C2: the lane accepts it by policy, and the autopilot starts on it.

def nightly_prd():
    main_red = load("main_red_1328", "main-red.py")
    failed = [{"id": 502, "name": "E2E", "steps": ["Run Playwright"]}]
    return main_red.prd(RUN, SHA, "2026-12-15", failed, main_red.failing_tests(failed, {"502": ANNOTATIONS}))["body"]


def lane_issue(body, labeller="dilux-bot"):
    actor = {"__typename": "Bot" if labeller == "dilux-bot" else "User", "login": labeller}
    return {"author": {"login": "dilux-bot"}, "body": body, "labels": {"nodes": [{"name": "lane:bugfix-reproduced"}]},
            "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:bugfix-reproduced"}, "actor": actor}]}}


NIGHTLY_RUN = {"id": 42, "path": ".github/workflows/pull-request.yml",
               "referenced_workflows": [{"path": "DiluxOne/.github/.github/workflows/weekly-failure.yml@refs/tags/v7"}]}


def test_c2_the_lane_accepts_the_nightly_issue_the_app_opened_and_labelled():
    autonomy = load("autonomy_1328", "autonomy.py")
    pol = autonomy.merge(autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {})
    body = nightly_prd()
    ok, why = autonomy.lane_accepts(pol, lane_issue(body), NIGHTLY_RUN, REPO, "")
    assert ok is True, why
    # A person's label is no proof, nor a run of another workflow.
    assert autonomy.lane_accepts(pol, lane_issue(body, "someone"), NIGHTLY_RUN, REPO, "")[0] is False
    other = dict(NIGHTLY_RUN, referenced_workflows=[{"path": "DiluxOne/.github/.github/workflows/claude-review.yml@refs/tags/v7"}])
    assert autonomy.lane_accepts(pol, lane_issue(body), other, REPO, "")[0] is False


def test_c2_the_run_is_its_reproduction_and_the_autopilot_may_start():
    repro = load("repro_lane_1328", "repro-lane.py")
    autopilot = load("autopilot_1328", "autopilot.py")
    body = nightly_prd()
    assert getattr(repro, "nightly_evidence", lambda b: None)(body) == {"run": RUN}
    policy = {"autopilot": True, "lanes": {repro.LANE: {"enabled": True}}}
    assert autopilot.may_start(policy, body, "on", repro.LANE)[0] is True
    # Its fix finishes with no reproduction test to run, and a person merges it.
    assert autopilot.repro_needed(body, [f"lane:{repro.LANE}"], "match") == ("", "")
    ok, why = autopilot.decide({"autopilot": True, "lanes": {repro.LANE: {"enabled": True, "merge": {"max-risk": "medium", "max-complexity": "medium"}}}},
                               body, "low", "low", "false", "true", ["src/a.php"], ["src/a.php"], "on", lane_name=repro.LANE)
    assert ok is False and "person merges" in why


def repro_jobs():
    import yaml
    jobs = yaml.safe_load((ROOT / ".github/workflows/issue-repro.yml").read_text(encoding="utf-8"))["jobs"]
    assert "run-bug" in jobs and "run-autopilot" in jobs, sorted(jobs)
    return jobs


def event(action="opened", author=BOT, sender=BOT, body=None):
    return {"github.event_name": "issues", "inputs.trigger": "label", "github.event.action": action,
            "github.event.issue.user.login": author, "vars.DX_BOT_LOGIN": BOT, "github.event.sender.login": sender,
            "github.event.issue.body": nightly_prd() if body is None else body}


def test_c2_issue_repro_takes_the_bots_nightly_issue_and_starts_the_autopilot():
    from steps import evaluate
    jobs = repro_jobs()
    assert "run-bug" in jobs and "run-autopilot" in jobs, sorted(jobs)
    cond = jobs["run-bug"]["if"]
    assert evaluate(cond, event()) is True
    # Not one a person opened, nor one with no run as its reproduction.
    assert evaluate(cond, event(author="someone")) is False
    assert evaluate(cond, event(body=nightly_prd().replace("Reproduced by: ", "Seen in: "))) is False
    # The reproduction is never tried on it.
    write = {**event(), "github.event.label.name": "", "github.event.sender.type": "Bot"}
    assert evaluate(jobs["write"]["if"], write) is False
    start = jobs["run-autopilot"]
    assert start["needs"] == "run-bug" and start["with"]["mode"] == "start"
    assert start["uses"] == "DiluxOne/.github/.github/workflows/autopilot.yml@v7"


STAND_IN = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *sys.argv[1:], os.environ.get("EVIDENCE_JSON", "")]) + "\\n")
{body}
"""


def test_c2_the_lanes_decision_names_the_nightly_run(tmp_path):
    from steps import run, step
    s = step("issue-repro.yml", "Accept it by policy", "run-bug")
    files = {".dx-central/scripts/repro-lane.py": STAND_IN.format(name="repro-lane.py", body=(
                 "if sys.argv[1] == 'nightly': print(json.dumps({'run': %r}))\nelse: sys.exit(1)" % RUN)),
             ".dx-central/scripts/autonomy.py": STAND_IN.format(name="autonomy.py", body="print('accepted by policy: lane bugfix-reproduced')"),
             ".dx-central/scripts/receipts.py": STAND_IN.format(name="receipts.py", body="print('board' if sys.argv[1] == 'board' else '{}')")}
    ran = run(s, tmp_path, stubs={"gh": "echo ''", "git": "echo 0123456789ab"}, files=files, central=False,
              env={"NUMBER": "7", "RUN_URL": "https://github.com/o/r/actions/runs/100", "BT": "`", "ACTION": "opened"})
    assert ran.code == 0, ran.stdout + ran.stderr
    decision = next(c for c in ran.calls if c[:2] == ["receipts.py", "lane-decision"])
    evidence = json.loads(decision[-1])
    assert evidence["kind"] == "nightly" and evidence["reproduced_by"] == RUN, evidence
    assert ran.output.get("issue") == "7"


# C3: an open issue that does not pass the schema becomes the PRD.

OLD_RUN = f"https://github.com/{REPO}/actions/runs/40"
OLD_BODY = (f"The nightly run on `main` failed on 2026-12-15 at `abcdef1`: {OLD_RUN}\n\n"
            "Nothing merged caused this: the run tests the code of `main` as it was already tested.")


def old_issue(author):
    return {"number": 12, "user": {"login": author}, "body": OLD_BODY, "type": {"name": "Bug"}}


def patched_bodies(calls, number="12"):
    return [field(c, "body") for c in calls if c[:3] == ["api", "-X", "PATCH"] and c[3].endswith(f"/issues/{number}") and field(c, "body") is not None]


def comments(calls, number="12"):
    return [c[c.index("--body") + 1] for c in calls if c[:3] == ["issue", "comment", number]]


def test_c3_the_bots_old_issue_is_rewritten_as_the_prd(tmp_path):
    code, out, calls = record(tmp_path, open_="12", issue=old_issue(BOT))
    assert code == 0, out
    bodies = patched_bodies(calls)
    assert len(bodies) == 1, calls
    result = schema.check(bodies[0], issue_type="Bug")
    assert result["ok"], result["errors"]
    assert TEST in bodies[0] and ERROR in bodies[0]
    assert opened(calls) == [] and not [c for c in calls if c[:2] == ["issue", "close"]]
    # The run the old body recorded is kept, in a comment written first.
    said = comments(calls)
    assert said and OLD_RUN in said[0] and RUN in said[0]
    first_comment = next(i for i, c in enumerate(calls) if c[:3] == ["issue", "comment", "12"])
    patch = next(i for i, c in enumerate(calls) if c[:3] == ["api", "-X", "PATCH"])
    assert first_comment < patch


def test_c3_an_old_issue_no_lane_can_take_is_closed_for_a_prd(tmp_path):
    code, out, calls = record(tmp_path, open_="12", issue=old_issue("github-actions[bot]"))
    assert code == 0, out
    bodies = opened(calls)
    assert len(bodies) == 1 and schema.check(bodies[0], issue_type="Bug")["ok"], calls
    assert patched_bodies(calls) == []
    close = [c for c in calls if c[:3] == ["issue", "close", "12"]]
    assert close and "not planned" in close[0], calls
    assert any("#7" in c for c in comments(calls)), calls


def test_c3_without_the_bots_key_the_old_issue_gets_the_run_only(tmp_path):
    code, out, calls = record(tmp_path, open_="12", issue=old_issue("github-actions[bot]"), bot="")
    assert code == 0, out
    assert patched_bodies(calls) == [] and opened(calls) == [] and not [c for c in calls if c[:2] == ["issue", "close"]]
    assert any(RUN in c for c in comments(calls))


def test_c3_the_bots_rewrite_starts_the_lane():
    from steps import evaluate
    cond = repro_jobs()["run-bug"]["if"]
    assert evaluate(cond, event(action="edited")) is True
    # Nobody else's edit, and no edit of another bot issue, starts it.
    assert evaluate(cond, event(action="edited", sender="someone")) is False
    assert evaluate(cond, event(action="edited", body="<!-- dx-release-lane -->\n" + "Reproduced by: https://github.com/o/r/actions/runs/1 scenario `a`.")) is False


def test_c3_an_edit_after_the_lane_accepted_it_does_nothing(tmp_path):
    from steps import run, step
    s = step("issue-repro.yml", "Accept it by policy", "run-bug")
    files = {".dx-central/scripts/repro-lane.py": STAND_IN.format(name="repro-lane.py", body="print(json.dumps({'run': 'u'}))"),
             ".dx-central/scripts/autonomy.py": STAND_IN.format(name="autonomy.py", body="print('accepted')"),
             ".dx-central/scripts/receipts.py": STAND_IN.format(name="receipts.py", body="print('{}')")}
    ran = run(s, tmp_path, stubs={"gh": "echo ''", "git": "echo 0123456789ab"}, files=files, central=False,
              env={"NUMBER": "7", "RUN_URL": "u", "BT": "`", "ACTION": "edited"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert not [c for c in ran.calls if c[:1] == ["autonomy.py"]] and "issue" not in ran.output, ran.calls


# C4: a later failure on an issue that is a PRD is a comment, never an edit.

NEW_TEST = "tests/E2E/new.spec.ts:7"


def prd_issue():
    return {"number": 12, "user": {"login": BOT}, "body": nightly_prd(), "type": {"name": "Bug"}}


def test_c4_a_later_failure_on_the_prd_is_a_comment_only(tmp_path):
    fixture = tmp_path / "receipts"
    code, out, calls = record(tmp_path, open_="12", issue=prd_issue(), extra={"RECEIPTS_FIXTURE": str(fixture)})
    assert code == 0, out
    assert patched_bodies(calls) == [] and opened(calls) == [] and not [c for c in calls if c[:2] == ["issue", "close"]]
    said = comments(calls)
    assert len(said) == 1 and RUN in said[0]
    # The same tests failing again add nothing to the board.
    assert not (fixture / "comments" / "12" / "board.md").exists()


def test_c4_a_test_the_prd_does_not_name_goes_in_the_comment_and_on_the_board(tmp_path):
    fixture = tmp_path / "receipts"
    more = ANNOTATIONS + [{"path": "tests/E2E/new.spec.ts", "start_line": 7, "annotation_level": "failure", "message": "Timeout"}]
    code, out, calls = record(tmp_path, annotations=more, open_="12", issue=prd_issue(), extra={"RECEIPTS_FIXTURE": str(fixture)})
    assert code == 0, out
    assert patched_bodies(calls) == []
    said = comments(calls)
    assert len(said) == 1 and NEW_TEST in said[0] and f"`{TEST}`" not in said[0], said
    board = (fixture / "comments" / "12" / "board.md").read_text(encoding="utf-8")
    assert "Also failing" in board and NEW_TEST in board, board


def test_c4_the_board_names_the_tests_also_failing():
    receipts = load("receipts_1328", "receipts.py")
    state = {"nightly": {"also": [NEW_TEST], "run": RUN}}
    text = receipts.board_text(12, True, None, None, state=state)
    row = [line for line in text.splitlines() if line.startswith("| Also failing |")]
    assert row and NEW_TEST in row[0] and RUN in row[0], text
    assert not [line for line in receipts.board_text(12, True, None, None, state={}).splitlines() if "Also failing" in line]


# C5: the lane widens nothing beyond the reproduced bug's.

def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_c5_no_widening_reports_only_the_lanes_origin(tmp_path):
    import yaml
    head_text = (ROOT / "policy" / "autonomy.yml").read_text(encoding="utf-8")
    head = yaml.safe_load(head_text)
    lanes = head["lanes"]
    nightly = [n for n, lane in lanes.items() if "weekly-failure.yml" in ((lane.get("origin") or {}).get("workflows") or [])]
    assert nightly, "no lane accepts the nightly run's issue"
    # The policy as it was: the nightly run's workflow in no lane.
    base = yaml.safe_load(head_text)
    for name in nightly:
        wfs = base["lanes"][name]["origin"]["workflows"]
        wfs.remove("weekly-failure.yml")
    repo = tmp_path / "repo"
    (repo / "policy").mkdir(parents=True)
    git(repo, "init", "-q")
    (repo / "policy" / "autonomy.yml").write_text(yaml.safe_dump(base, sort_keys=False), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "base")
    b = git(repo, "rev-parse", "HEAD")
    (repo / "policy" / "autonomy.yml").write_text(yaml.safe_dump(head, sort_keys=False), encoding="utf-8")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "head")
    h = git(repo, "rev-parse", "HEAD")
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "no-widening.py"), "check", b, h], cwd=repo, capture_output=True, text=True)
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    # A: the reproduced bug's own lane, its origin alone; B: one new lane.
    assert lines in (["policy/autonomy.yml: lanes.bugfix-reproduced.origin changed"], [f"policy/autonomy.yml: lanes.{nightly[0]} added"]), proc.stdout + proc.stderr
    ref = lanes["bugfix-reproduced"]
    rank = {"none": 0, "low": 1, "medium": 2, "high": 3}
    for name in nightly:
        lane = lanes[name]
        assert set(lane.get("repositories") or []) <= set(ref.get("repositories") or []), name
        for part in ("merge", "ceiling", "constitution-merge"):
            for key in ("max-risk", "max-complexity"):
                got = (lane.get(part) or {}).get(key, "none")
                assert rank[got] <= rank[(ref.get(part) or {}).get(key, "none")], (name, part, key)
