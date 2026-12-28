"""#1494: the round of a `dependabot-red` issue starts its branch at
Dependabot's head, set by the engine before the agent runs, so the agent
never merges Dependabot's branch and api-commit.py never sees a merge whose
other parent is off the default branch (the guard of #550, unchanged)."""
import importlib.util
import subprocess
import sys
from pathlib import Path
from unittest import mock

try:
    import steps  # tests/workflows/steps.py: it runs a workflow's step with stubs
except ModuleNotFoundError:  # Test first's base has no steps.py (#845): there each call to it fails an assertion
    steps = mock.Mock(**{f"{n}.side_effect": AssertionError("tests/workflows/steps.py is missing") for n in ("evaluate", "run", "step", "workflow")})
run, step = steps.run, steps.step

ROOT = Path(__file__).resolve().parents[2]
REPO = "o/r"
DEP_BRANCH = "dependabot/composer/composer-c15cba939e"
IDENT = ["-c", "user.name=a", "-c", "user.email=a@b", "-c", "commit.gpgsign=false"]

# The engine's scripts the draft step calls, as stand-ins (as in
# test_claim_wiring.py): each records its argv and answers from
# FAKE_<SCRIPT>_<SUBCOMMAND> (stdout) and FAKE_<SCRIPT>_<SUBCOMMAND>_RC.
FAKE = """import json, os, subprocess, sys
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
rec = [name] + args
if name == "api-commit.py":
    rec += [[subprocess.run(["git", "rev-parse", *a], capture_output=True, text=True).stdout.strip()
             for a in (["--abbrev-ref", "HEAD"], ["HEAD~1"])]]
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps(rec) + "\\n")
key = "FAKE_" + "".join(c if c.isalnum() else "_" for c in name[:-3] + "_" + (args[0] if args else "")).upper()
sys.stdout.write(os.environ.get(key, ""))
sys.exit(int(os.environ.get(key + "_RC", "0")))
"""
CENTRAL = {f".dx-central/scripts/{n}": FAKE for n in ("autopilot.py", "api-commit.py", "issue-schema.py", "receipts.py")}


def load(name="autopilot_dependabot_start", script="autopilot.py"):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / script)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def git(cwd, *a):
    return subprocess.run(["git", *IDENT, *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def dependabot_pr(number=41, **kw):
    pr = {"number": number, "title": "Bump the composer group with 2 updates", "author": {"login": "app/dependabot"},
          "state": "OPEN", "headRefName": DEP_BRANCH, "headRefOid": "b" * 40, "isCrossRepository": False,
          "url": f"https://github.com/{REPO}/pull/{number}"}
    pr.update(kw)
    return pr


def marked(number=41):
    return f"<!-- dx-lane: dependabot-red pr: {number} -->\n### Problem\n\nRed.\n"


def start_of(ap, body, pr):
    assert hasattr(ap, "dependabot_start"), "the lane reads no start from Dependabot's pull request"
    return ap.dependabot_start(body, pr, REPO)


def test_the_start_is_dependabots_head_only_when_it_may_be_used():
    ap = load()
    assert start_of(ap, marked(), dependabot_pr())[0] == "b" * 40
    assert start_of(ap, "### Problem\n", dependabot_pr()) == (None, ""), "an issue without the mark has no Dependabot start"
    for why, body, pr in [
        ("another pull request", marked(42), dependabot_pr()),
        ("not Dependabot's", marked(), dependabot_pr(author={"login": "ana"})),
        ("closed", marked(), dependabot_pr(state="CLOSED")),
        ("a fork's head", marked(), dependabot_pr(isCrossRepository=True)),
        ("unknown whether a fork's", marked(), dependabot_pr(isCrossRepository=None)),
        ("not a full sha", marked(), dependabot_pr(headRefOid="b" * 12)),
        ("not Dependabot's branch", marked(), dependabot_pr(headRefName="feat/x")),
    ]:
        sha, said = start_of(ap, body, pr)
        assert sha is None, why
        assert said, why


def origin_with_update(tmp_path):
    """A bare origin with main and Dependabot's branch one commit ahead of
    it, and a clone on main: (work, main sha, Dependabot's head H)."""
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(work))
    (work / "composer.lock").write_text("v1\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "chore: base")
    main = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", "origin", "main")
    git(work, "checkout", "-q", "-b", DEP_BRANCH)
    (work / "composer.lock").write_text("v2\n")
    git(work, "commit", "-q", "-am", "chore(deps): bump the composer group")
    head = git(work, "rev-parse", "HEAD")
    git(work, "push", "-q", "origin", DEP_BRANCH)
    git(work, "checkout", "-q", "main")
    git(work, "branch", "-q", "-D", DEP_BRANCH)
    for key in ("user.name", "user.email"):
        git(work, "config", key, "a")
    return work, main, head


GH = """case "$*" in
  *"--json comments"*) echo 0 ;;
  *"--json title"*) echo "Dependabot's update fails its checks" ;;
  "api repos/o/r/issues/7 "*) echo Task ;;
  *) echo "<!-- dx-lane: dependabot-red pr: 41 -->" ;;
esac"""


def draft(tmp_path, sha, rc=0, said=None):
    """The draft step of a `dependabot-red` issue whose helper answers SHA
    (exit RC, or SAID on stdout)."""
    out = said if said is not None else f'{{"pr": 41, "sha": "{sha}", "branch": "{DEP_BRANCH}"}}'
    env = {"NUMBER": "7", "DEFAULT": "main", "LANE": "dependabot-red", "STARTED": "2026-11-01T00:00:00Z", "DX_BOT_APP": "dilux-bot",
           "FAKE_AUTOPILOT_DRAFT": '{"branch": "chore/7-dependabot", "body": "b", "title": "chore: dependabot"}',
           "FAKE_AUTOPILOT_DEPENDABOT_START": out, "FAKE_AUTOPILOT_DEPENDABOT_START_RC": str(rc),
           "FAKE_API_COMMIT_PUSH_RC": "1"}
    return run(step("autopilot.yml", "draft", job="draft"), tmp_path, env=env, files=CENTRAL, central=False, stubs={"gh": GH})


def test_the_round_of_a_dependabot_red_issue_starts_at_dependabots_head(tmp_path):
    work, _, head = origin_with_update(tmp_path)
    ran = draft(tmp_path, head)
    assert ["autopilot.py", "dependabot-start"] in [c[:2] for c in ran.calls], ran.stdout + ran.stderr
    assert ran.of("api-commit.py") == [["push", "chore/7-dependabot", "--onto", head, ["chore/7-dependabot", head]]], ran.stdout + ran.stderr
    assert subprocess.run(["git", "merge-base", "--is-ancestor", head, "HEAD"], cwd=work).returncode == 0
    assert git(work, "rev-list", "--count", f"{head}..HEAD") == "1", "only the empty start commit is on top of the update"


def test_a_dependabot_branch_that_moved_opens_no_draft(tmp_path):
    _, main, _ = origin_with_update(tmp_path)
    ran = draft(tmp_path, main)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "is not at the commit" in ran.output["why"]
    assert not ran.of("api-commit.py")


def test_a_start_the_helper_refuses_opens_no_draft(tmp_path):
    origin_with_update(tmp_path)
    ran = draft(tmp_path, "", rc=1, said="#41 is not open")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "#41 is not open" in ran.output["why"]
    assert not ran.of("api-commit.py")


def helper(tmp_path, body, pr_json, rc=0):
    """`autopilot.py dependabot-start` on BODY, with `gh pr view` answering
    PR_JSON (exit RC): (exit code, stdout, gh's argv)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (tmp_path / "pr.json").write_text(pr_json)
    gh = bin_dir / "gh"
    gh.write_text(f'#!/bin/sh\necho "$*" >> "{tmp_path}/gh.log"\ncat "{tmp_path}/pr.json"\nexit {rc}\n')
    gh.chmod(0o755)
    (tmp_path / "body.md").write_text(body)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "GITHUB_REPOSITORY": REPO, "NUMBER": "7", "BODY": str(tmp_path / "body.md"), "HOME": str(tmp_path)}
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "dependabot-start"], env=env, capture_output=True, text=True)
    log = tmp_path / "gh.log"
    return out.returncode, out.stdout, log.read_text() if log.exists() else ""


def test_the_helper_prints_dependabots_head_and_refuses_one_it_cannot_use(tmp_path):
    import json
    good = dependabot_pr(headRefOid="c" * 40)
    code, out, log = helper(tmp_path, marked(), json.dumps(good))
    assert code == 0, out
    assert json.loads(out) == {"pr": 41, "sha": "c" * 40, "branch": DEP_BRANCH}
    assert "pr view 41 --repo o/r" in log
    code, out, _ = helper(tmp_path, marked(), json.dumps(dict(good, isCrossRepository=True)))
    assert code == 1 and "not on a branch of o/r" in out
    code, out, _ = helper(tmp_path, marked(), "", rc=1)
    assert code == 1 and "could not be read" in out
    (tmp_path / "gh.log").unlink()
    code, out, log = helper(tmp_path, "### Problem\n", json.dumps(good))
    assert (code, out, log) == (0, "", ""), "an issue without the mark reads nothing and prints nothing"
