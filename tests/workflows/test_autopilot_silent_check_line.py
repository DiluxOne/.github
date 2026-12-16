"""#1259 C2: an agent run that ends without marking the pull request ready
and without a stop comment, with no failed job, gets the engine's stop
comment quoting the last failing check of the run: the first failing line
of the agent's last `make pre-pr` (`CHECK_LOG`, kept from `check`'s output
with its mark beside it), never the engine's own line when there is one."""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import outputs, run, step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LOG = re.compile(r"^> Log: `(.+)`$", re.M)
CHECK = "Running tests\nFAILED tests/test_push.py::test_push - AssertionError: the bare remote is not a repository\nmake: *** [Makefile:3: pre-pr] Error 1\n"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_silent_check_line", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def end(tmp_path, monkeypatch, check=CHECK, mark=None):
    """`end` on issue #7's draft #8, every run of its cap spent, no job
    failed, no ready and no stop: the silent verdict. Its comment's body."""
    fx = tmp_path / "fx"
    fx.mkdir()
    out = tmp_path / ".dx-out"
    out.mkdir()
    if check is not None:
        (out / "check.log").write_text(check, encoding="utf-8")
    if mark is not False:
        (out / "pre-pr.json").write_text(json.dumps(mark or {"head": "a" * 40, "rc": 2}), encoding="utf-8")
    for k, v in (("RECEIPTS_FIXTURE", str(fx)), ("GITHUB_REPOSITORY", "o/r"), ("DX_BOT_APP", "dilux-bot"),
                 ("DX_BOT_LOGIN", "dilux-bot[bot]"), ("NUMBER", "7"), ("PR", "8"), ("MODE", "continue"), ("RUNS", "5"),
                 ("RUN_URL", "https://github.com/o/r/actions/runs/55"), ("RUNNER_TEMP", str(tmp_path)), ("GITHUB_RUN_ID", "55"),
                 ("GITHUB_RUN_ATTEMPT", "1"), ("WORK_RESULT", "success"), ("AGENT_OUTCOME", "success"),
                 ("CHECK_LOG", str(out / "check.log")), ("GITHUB_OUTPUT", str(tmp_path / "out.txt"))):
        monkeypatch.setenv(k, v)
    for k in ("DX_IO", "REPO_AUTONOMY", "PREPR", "WHY", "HELD", "CORE", "REFUSED", "WORK_LOG", "BRANCH", "HEAD_BEFORE", "FAILED",
              "STARTED", "WORK_OUTCOME", "PREPR_PASSED", "SPEC_RESULT", "SPEC_AGENT", "VERIFY_RESULT", "VERIFY_VERDICT", "PREPR_TAIL"):
        monkeypatch.delenv(k, raising=False)
    ap = autopilot()
    ap.set_board("o/r", 8, "pr", runs=[{"n": i, "free": False} for i in range(1, 6)])
    calls = []

    def fake_gh(*args, input_text=None):
        a = [str(x) for x in args]
        calls.append(a)
        if a[:2] == ["pr", "view"] and "comments" in a:
            return json.dumps({"comments": []})
        if a[:2] == ["issue", "view"]:
            return json.dumps({"body": "", "labels": [{"name": "accepted"}], "comments": []})
        if a[:2] == ["pr", "view"]:
            return json.dumps({"body": "- [ ] **C1** x\n", "isDraft": True, "headRefOid": "a" * 40})
        if a[:1] == ["api"] and a[1].endswith("/jobs"):
            return json.dumps({"jobs": []})
        return ""

    monkeypatch.setattr(ap, "gh", fake_gh)
    monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
    ap.main(["end"])
    assert outputs((tmp_path / "out.txt").read_text(encoding="utf-8")).get("verdict") == "silent"
    bodies = [a[a.index("--body") + 1] for a in calls if a[:2] == ["pr", "comment"]]
    assert len(bodies) == 1, calls
    assert ["pr", "edit", "8", "--repo", "o/r", "--add-label", "needs-human"] in calls
    found = LOG.findall(bodies[0])
    assert len(found) == 1, bodies[0]
    return bodies[0], found[0]


def test_the_silent_stop_quotes_the_last_failing_check(tmp_path, monkeypatch):
    body, line = end(tmp_path, monkeypatch)
    assert line == "FAILED tests/test_push.py::test_push - AssertionError: the bare remote is not a repository"
    assert "last failing check" in body


def test_a_check_that_passed_quotes_as_before(tmp_path, monkeypatch):
    body, line = end(tmp_path, monkeypatch, check="ok\nError handling: 3 passed\n", mark={"head": "a" * 40, "rc": 0})
    assert line.startswith("::error::") and "last failing check" not in body


def test_no_check_quotes_as_before(tmp_path, monkeypatch):
    body, line = end(tmp_path, monkeypatch, check=None, mark=False)
    assert line.startswith("::error::") and "last failing check" not in body



# The lines of the work's `left` step that keep the agent's check for the
# end: from its copy of the check's log to its copy of the mark.
KEEP = re.compile(r"^[ \t]*if cp \.dx-io/check\.log .*?^[ \t]*cp \.dx-io/pre-pr\.json [^\n]*$", re.M | re.S)


def keep(tmp_path, files):
    """Run the `left` step's lines that keep the check, on FILES."""
    found = KEEP.findall(step("autopilot.yml", "left", job="work")["run"])
    assert len(found) == 1, found
    return run({"run": found[0]}, tmp_path, files={".dx-out/.keep": "", **files})


def test_the_workflow_keeps_the_check_scrubbed(tmp_path):
    token = "ghp_" + "A" * 36
    ran = keep(tmp_path, {".dx-io/check.log": CHECK + f"token {token}\n", ".dx-io/pre-pr.json": '{"rc": 2}'})
    assert ran.code == 0, ran.stderr
    kept = (tmp_path / "work/.dx-out/check.log").read_text(encoding="utf-8")
    assert token not in kept and "[redacted]" in kept and kept.startswith(CHECK)
    assert (tmp_path / "work/.dx-out/pre-pr.json").read_text(encoding="utf-8") == '{"rc": 2}'


def test_the_workflow_goes_on_without_a_check(tmp_path):
    ran = keep(tmp_path, {})
    assert ran.code == 0, ran.stderr
    assert not (tmp_path / "work/.dx-out/check.log").exists() and not (tmp_path / "work/.dx-out/pre-pr.json").exists()


def test_the_end_rule_gets_the_check_s_path():
    end = step("autopilot.yml", "end", job="apply")
    assert "python3 .dx-central/scripts/autopilot.py end" in end["run"]
    assert end["env"]["CHECK_LOG"] == ".dx-out/check.log"
