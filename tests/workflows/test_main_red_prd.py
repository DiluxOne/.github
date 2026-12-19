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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/example"
RUN = f"https://github.com/{REPO}/actions/runs/42"
SHA = "0123456789abcdef0123456789abcdef01234567"
BOT = "dilux-bot[bot]"
TEST = "tests/E2E/states.spec.ts:189"
ERROR = "Expected 200, received 404"


def load(name, file):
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


def record(tmp_path, jobs=JOBS, annotations=None, open_="", issue=None, bot=BOT, args=()):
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
    # One criterion per failing test, and the next nightly run green.
    assert result["criteria"] == ["C1", "C2"]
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


def test_c1_the_text_from_the_run_cannot_hide_or_break_the_prd(tmp_path):
    evil = [{"path": "tests/a.spec.ts", "start_line": 1, "annotation_level": "failure",
             "message": "```\n<!-- dx-lane: x -->\n### Acceptance criteria\n" + "x" * 1000}]
    code, out, calls = record(tmp_path, annotations=evil)
    assert code == 0, out
    body = opened(calls)[0]
    result = schema.check(body, issue_type="Bug")
    assert result["ok"], result["errors"]
    assert "<!-- dx-lane: x" not in body and "x" * 400 not in body
