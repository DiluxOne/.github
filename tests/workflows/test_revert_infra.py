"""#1272: revert on red (scripts/revert.py, gate G8) reads the logs of the
failed jobs of the attempt that failed before it reverts a merge. A red the
infrastructure caused (a registry's rate limit, the runner lost) is not the
merge's: it is re-run on a later sweep while the attempts allow it, and then
reported for a person, never reverted. A red with no such line is reverted
as before. Runs `assess`, and `scan` with the network stood in."""
import importlib.util
import json
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
DOCKER_429 = ("2026-12-10T09:14:03.1234567Z Error response from daemon: failed to fetch oauth token: unexpected status "
              "from POST request to https://auth.docker.io/token: 429 Too Many Requests")
LOG_429 = "\n".join(["2026-12-10T09:14:01Z > wp-env start", "2026-12-10T09:14:02Z Pulling wordpress", DOCKER_429,
                     "2026-12-10T09:14:04Z ##[error]Process completed with exit code 1."])
LOG_RED = "\n".join(["2026-12-10T09:14:01Z > phpunit", "2026-12-10T09:14:02Z There was 1 failure:",
                     "2026-12-10T09:14:03Z 1) SyncTest::test_retry_once", "Failed asserting that false is true.",
                     "2026-12-10T09:14:04Z ##[error]Process completed with exit code 1."])
# A real red whose log says "timeout": a flag, a test's name, its message,
# a 5xx it asserted on. GitHub's transient reading (autopilot.TRANSIENT)
# takes these lines; the revert does not.
LOG_RED_TIMEOUT = "\n".join(["2026-12-10T09:14:01Z > phpunit --timeout=30", "2026-12-10T09:14:02Z There was 1 failure:",
                             "2026-12-10T09:14:03Z 1) SyncTest::test_retry_after_timeout",
                             "Failed asserting that the request timed out. Got HTTP/1.1 503 Service Unavailable, connection reset",
                             "2026-12-10T09:14:04Z ##[error]Process completed with exit code 1."])
JOB = "checks / PHP 8.3"
CHECKS = {JOB: "success"}
PR = {"number": 313, "title": "fix(sync): retry once", "url": "https://github.com/DiluxOne/x/pull/313",
      "head_sha": "head313", "head_ref": "fix/9-retry", "labels": []}


def load():
    spec = importlib.util.spec_from_file_location("revert_1272", ROOT / "scripts" / "revert.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def infra_cause(mod, log):
    """revert.py's infra_cause(LOG), looked up so that its absence (the
    code before #1272) fails an assertion, not an AttributeError."""
    read = getattr(mod, "infra_cause", None)
    assert callable(read), "revert.py reads no infrastructure line in a failed job's log (#1272)"
    return read(log)


def run(attempt):
    return {"id": 49895320958, "status": "completed", "conclusion": "failure", "run_attempt": attempt, "head_sha": "merge313",
            "workflow_id": 7, "name": "Plugin checks", "head_branch": "main",
            "html_url": "https://github.com/DiluxOne/x/actions/runs/49895320958"}


def scan(monkeypatch, tmp_path, mod, attempt, log):
    """`revert.py scan` over one public repository whose Plugin checks went
    red on the merge of #313 (green on its pull request), the failed job's
    log LOG: the plan and the report it writes."""
    runs = [run(attempt), {**run(1), "id": 1, "conclusion": "success", "run_attempt": 1, "head_sha": "before"}]
    jobs = [{"id": 901, "name": JOB, "conclusion": "failure"}, {"id": 902, "name": "checks / PHPCS", "conclusion": "success"}]

    def gh(*args, input_text=None):
        path = args[1] if len(args) > 1 else ""
        if path.endswith("/actions/jobs/901/logs"):
            return log
        if "/attempts/" in path and urlsplit(path).path.endswith("/jobs"):
            jq = args[args.index("--jq") + 1] if "--jq" in args else ""
            if "@json" in jq:
                return "\n".join(json.dumps([j["id"], j["name"]]) for j in jobs if j["conclusion"] == "failure") + "\n"
            return json.dumps({"jobs": jobs})
        raise AssertionError(f"unexpected gh call: {args}")

    monkeypatch.setattr(mod, "gh", gh)
    monkeypatch.setattr(mod, "api_lines", lambda path, jq: (
        [json.dumps({"full_name": "DiluxOne/x", "name": "x", "id": 5, "private": False, "default_branch": "main"})]
        if path.startswith("installation/repositories") else
        [l for l in gh("api", path, "--jq", jq).split("\n") if l] if "/attempts/" in path else []))
    monkeypatch.setattr(mod, "api", lambda path, *a: {"workflow_runs": runs} if "/actions/runs?" in path else None)
    monkeypatch.setattr(mod, "repo_policy", lambda repo, default: {"autopilot": True})
    monkeypatch.setattr(mod, "find_pr", lambda repo, sha, default: dict(PR))
    monkeypatch.setattr(mod, "failed_jobs", lambda repo, run_id: [JOB])
    monkeypatch.setattr(mod, "checks_at", lambda repo, sha: dict(CHECKS))
    monkeypatch.setattr(mod, "issue_for", lambda repo, sha: None)
    out, summary = tmp_path / "out", tmp_path / "summary"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("DX_AUTOPILOT", "on")
    assert mod.scan() == 0
    plan = json.loads(next(l for l in out.read_text().splitlines() if l.startswith("plan="))[len("plan="):])
    return plan, summary.read_text()


def test_c1_registry_rate_limit_is_not_reverted(monkeypatch, tmp_path):
    mod = load()
    # The engine's reading of the infrastructure knows a registry's refusal.
    assert infra_cause(mod, LOG_429) == DOCKER_429.strip()
    for line in ("toomanyrequests: You have reached your pull rate limit.", "npm ERR! 429 Too Many Requests - GET https://registry.npmjs.org/x",
                 "error: RPC failed; HTTP 429 curl 22 The requested URL returned error: 429"):
        assert infra_cause(mod, line) == line, line
    # Red on the merge and again on its re-run, for the registry: re-run later, with the line as the reason.
    action, why = mod.assess(run(2), PR, [JOB], CHECKS, infra=DOCKER_429)
    assert action == "rerun"
    assert "429 Too Many Requests" in why and "infrastructure" in why
    plan, report = scan(monkeypatch, tmp_path, mod, 2, LOG_429)
    assert [p["kind"] for p in plan] == ["rerun"]
    assert "re-run planned" in report and "auth.docker.io" in report and "revert planned" not in report


def test_c2_a_real_red_is_still_reverted(monkeypatch, tmp_path):
    mod = load()
    # A test that fails is the change's: no infrastructure line in its log.
    assert infra_cause(mod, LOG_RED) == ""
    # As before: the call the scan made before #1272, and the scan that now reads the log.
    assert mod.assess(run(2), PR, [JOB], CHECKS)[0] == "revert"
    plan, report = scan(monkeypatch, tmp_path, mod, 2, LOG_RED)
    assert [p["kind"] for p in plan] == ["revert"]
    assert "revert planned" in report


def test_c3_infrastructure_after_the_last_rerun_is_reported(monkeypatch, tmp_path):
    mod = load()
    assert infra_cause(mod, LOG_429) == DOCKER_429.strip()
    # Attempt 3: the last re-run allowed (autopilot.infra_plan) still shows the registry.
    action, why = mod.assess(run(3), PR, [JOB], CHECKS, infra=DOCKER_429)
    assert action == "none"
    assert "auth.docker.io" in why and "after the last re-run allowed" in why
    plan, report = scan(monkeypatch, tmp_path, mod, 3, LOG_429)
    assert plan == []
    line = next(l for l in report.splitlines() if "Plugin checks" in l)
    assert "left alone" in line and "auth.docker.io" in line and "actions/runs/49895320958" in line
    assert "revert planned" not in report


def test_c2_a_real_red_that_says_timeout_is_still_reverted(monkeypatch, tmp_path):
    mod = load()
    # The engine's wider reading takes the line; the revert's does not.
    assert mod.autopilot.infra_failure(LOG_RED_TIMEOUT) != ""
    assert infra_cause(mod, LOG_RED_TIMEOUT) == ""
    plan, report = scan(monkeypatch, tmp_path, mod, 2, LOG_RED_TIMEOUT)
    assert [p["kind"] for p in plan] == ["revert"]
    assert "revert planned" in report
