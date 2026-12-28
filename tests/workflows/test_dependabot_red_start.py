"""#1494: the round of a `dependabot-red` issue starts its branch at
Dependabot's head, set by the engine before the agent runs, so the agent
never merges Dependabot's branch and api-commit.py never sees a merge whose
other parent is off the default branch (the guard of #550, unchanged)."""
import importlib.util
import re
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


def github(work):
    """GitHub's API for api-commit.py, played by the clone WORK and its
    origin: objects are made in WORK with git's plumbing, a ref is pushed to
    the origin, and a commit is on the default branch only when the
    origin's main holds it (the guard of #550 asks that)."""
    import os

    def plumb(*a, env=None, data=None):
        return subprocess.run(["git", *a], cwd=work, check=True, capture_output=True, text=True, input=data,
                              env={**os.environ, **(env or {})}).stdout.strip()

    def api(method, path, body=None):
        if method == "GET" and "/git/ref/heads/" in path:
            raise RuntimeError("HTTP 404: Not Found")
        if method == "GET" and path == f"repos/{REPO}":
            return {"default_branch": "main"}
        if method == "GET" and "/compare/" in path:
            sha = re.search(r"/compare/([0-9a-f]+)\.\.\.", path).group(1)
            plumb("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
            ok = subprocess.run(["git", "merge-base", "--is-ancestor", sha, "origin/main"], cwd=work).returncode == 0
            return {"status": "behind" if ok else "diverged"}
        if method == "GET" and "/git/commits/" in path:
            return {"tree": {"sha": plumb("rev-parse", os.path.basename(path) + "^{tree}")}}
        if path.endswith("/git/blobs"):
            import base64
            return {"sha": subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=work, check=True, capture_output=True,
                                          input=base64.b64decode(body["content"])).stdout.decode().strip()}
        if path.endswith("/git/trees"):
            index = {"GIT_INDEX_FILE": str(work / ".git" / "fake-index")}
            plumb("read-tree", body["base_tree"], env=index)
            for e in body["tree"]:
                if e["sha"] is None:
                    plumb("update-index", "--force-remove", e["path"], env=index)
                else:
                    plumb("update-index", "--add", "--cacheinfo", f"{e['mode']},{e['sha']},{e['path']}", env=index)
            return {"sha": plumb("write-tree", env=index)}
        if path.endswith("/git/commits"):
            parents = [x for p in body["parents"] for x in ("-p", p)]
            return {"sha": plumb(*IDENT, "commit-tree", body["tree"], *parents, data=body["message"])}
        if path.endswith("/git/refs"):
            plumb("push", "-q", "origin", f"{body['sha']}:{body['ref']}")
            return {}
        raise AssertionError(f"unexpected request {method} {path}")
    return api


def test_the_rounds_push_merges_nothing_off_the_default_branch_and_is_accepted(tmp_path):
    """The round as the lane runs it: the draft step, then the agent, which
    follows its instructions (Dependabot's update merged in only when the
    branch lacks it), fixes the code, and pushes through api-commit.py."""
    work, _, head = origin_with_update(tmp_path)
    draft(tmp_path, head)
    if subprocess.run(["git", "merge-base", "--is-ancestor", head, "HEAD"], cwd=work).returncode != 0:
        git(work, "fetch", "-q", "origin", DEP_BRANCH)
        git(work, "merge", "-q", "--no-edit", "FETCH_HEAD")
    (work / "src.php").write_text("<?php // works with v2\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "fix: work with the new version (C1)")
    pushed = git(work, "rev-list", "--first-parent", f"{head}..HEAD").split() if \
        subprocess.run(["git", "merge-base", "--is-ancestor", head, "HEAD"], cwd=work).returncode == 0 else []
    merges = [c for c in git(work, "rev-list", "--merges", "HEAD").split() if c]
    assert not merges, f"the round's branch merges {merges}, a commit outside the default branch"
    ac = load("api_commit_dependabot_start", "api-commit.py")
    try:
        at = ac.push(REPO, "chore/7-dependabot", onto=head, api=github(work), cwd=str(work), sleep=lambda s: None)
    except RuntimeError as err:
        raise AssertionError(f"the round's push is refused: {err}") from err
    assert len(pushed) == 2, "the empty start commit and the fix, on top of the update"
    assert git(work, "ls-remote", "origin", "refs/heads/chore/7-dependabot").split()[0] == at, "the branch is on the origin"
    assert subprocess.run(["git", "merge-base", "--is-ancestor", head, at], cwd=work).returncode == 0, "the update is in what was pushed"
    assert git(work, "show", f"{at}:composer.lock") == "v2"


ASKS_DEPENDABOTS_BRANCH = ("start from its branch", "start from dependabot", "merged into this issue", "merge dependabot's branch into")


def asks_for_dependabots_branch(text):
    low = " ".join(str(text).split()).lower()
    return [p for p in ASKS_DEPENDABOTS_BRANCH if p in low]


def lane_body(ap, sha="b" * 40):
    fix = [{"step": "fix", "check": "unit", "url": f"https://github.com/{REPO}/actions/runs/5/job/6", "conclusion": "failure",
            "why": "`unit` failed twice at this head", "output": "FAILED"}]
    return ap.dependabot_red_issue(REPO, dependabot_pr(headRefName=DEP_BRANCH, headRefOid=sha), fix)["body"]


def test_the_lane_issue_says_its_branch_already_holds_the_update():
    ap = load()
    body = lane_body(ap)
    scope = dict(ap.schema.parse(body)[0])["Scope"]
    assert not asks_for_dependabots_branch(scope), scope
    assert "already starts at" in scope and DEP_BRANCH in scope and "b" * 12 in scope, scope
    assert "never merge" in scope.lower(), scope
    assert "never push to dependabot's branch" in scope.lower(), "it still never pushes to Dependabot's branch"


def test_the_lane_issue_still_names_its_group_in_both_wordings():
    """The maintainer's answer on #1494: the group reader (#1525) follows the
    new wording and still reads the old one, or a group's duplicates come
    back."""
    ap = load()
    assert ap.dependabot_issue_branch(lane_body(ap)) == DEP_BRANCH
    old = f"- Make the code work with the version Dependabot's #41 brings: start from its branch `{DEP_BRANCH}`, merged into it."
    assert ap.dependabot_issue_branch(old) == DEP_BRANCH


def work_prompt(ap, prd, **kw):
    assert "dependabot" in ap.prompt_work.__code__.co_varnames, "the work's prompt takes no Dependabot start"
    return ap.prompt_work(REPO, 7, 8, "chore/7-dependabot", prd, [("C1", "the checks pass", "")], False, **kw)


def test_the_rounds_instructions_do_not_ask_to_start_from_or_merge_dependabots_branch():
    ap = load()
    body = lane_body(ap)
    prompt = work_prompt(ap, ap.schema.part_text(body, "prd"), dependabot=(41, "b" * 40))
    assert not asks_for_dependabots_branch(prompt), asks_for_dependabots_branch(prompt)
    assert "already holds Dependabot's update #41" in prompt and "b" * 12 in prompt
    assert "never merge Dependabot's branch" in prompt.lower().replace("dependabot", "Dependabot")
    plain = work_prompt(ap, "### Problem\n\nx\n")
    assert "Dependabot" not in plain, "a round of any other issue says nothing of Dependabot"


def test_an_issue_opened_before_says_the_round_follows_its_start_not_the_old_sentence():
    ap = load()
    prompt = work_prompt(ap, "### Scope\n\n- start from its branch `dependabot/npm/x`, merged into this issue's own branch.\n", dependabot=(41, ""))
    assert "already holds Dependabot's update #41" in prompt
    assert "overrides" in prompt
    assert ap.dependabot_of(lane_body(ap)) == (41, "b" * 12)
    assert ap.dependabot_of("### Problem\n") is None
    assert "overrides" not in work_prompt(ap, ap.schema.part_text(lane_body(ap), "prd"), dependabot=(41, "b" * 12)), \
        "a PRD in the new wording needs nothing overridden"


# The review of #1853: with the branch starting at Dependabot's head, the
# draft changes Dependabot's files before the agent wrote anything, so its
# `changedFiles` alone (#1654) would supersede Dependabot's pull request at
# once. The autopilot's own commits, after its start commit, decide.
START = {"oid": "s" * 40, "messageHeadline": "chore(autopilot): start on #30"}
UPDATE = {"oid": "b" * 40, "messageHeadline": "Bump the composer group with 2 updates"}
WORK = {"oid": "w" * 40, "messageHeadline": "fix(deps): work with the new version"}
MERGE = {"oid": "m" * 40, "messageHeadline": "Merge origin/main"}
MINE_URL = f"https://github.com/{REPO}/pull/31"


def lane_issue(mine, **kw):
    issue = {"number": 30, "state": "OPEN", "labels": ["lane:dependabot-red"], "prs": [mine],
             "url": f"https://github.com/{REPO}/issues/30"}
    issue.update(kw)
    return issue


def test_the_autopilots_own_commits_count_only_after_its_start():
    ap = load("autopilot_1853_own")
    # Looked up so that the base, which has no such count, fails an assertion (#845).
    own = getattr(ap, "dependabot_red_own", None)
    assert callable(own), "the sweep counts no commit of the autopilot's own"
    assert ap.dependabot_red_own([UPDATE, START], 30) == 0
    assert ap.dependabot_red_own([UPDATE, START, MERGE], 30) == 0
    assert ap.dependabot_red_own([UPDATE, START, WORK], 30) == 1
    # A start of another issue is not this one's; no start at all: not known.
    assert ap.dependabot_red_own([UPDATE, dict(START, messageHeadline="chore(autopilot): start on #3"), WORK], 30) is None
    assert ap.dependabot_red_own([], 30) is None
    assert ap.dependabot_red_own(None, 30) == -1
    assert ap.dependabot_red_own("x", 30) == -1


def test_a_draft_that_holds_only_dependabots_files_supersedes_nothing():
    ap = load("autopilot_1853_step")
    pr = dependabot_pr()
    fix = [{"step": "fix", "check": "unit", "why": "`unit` is red"}]
    only_update = {"number": 31, "url": MINE_URL, "state": "OPEN", "changedFiles": 2, "own": 0}
    what, why = ap.dependabot_red_step("DiluxOne/p", pr, fix, lane_issue(only_update))
    assert what == "" and MINE_URL in why and "no commit of its own" in why
    unread = dict(only_update, own=-1)
    what, why = ap.dependabot_red_step("DiluxOne/p", pr, fix, lane_issue(unread))
    assert what == "" and "could not be read" in why
    worked = dict(only_update, own=1)
    assert ap.dependabot_red_step("DiluxOne/p", pr, fix, lane_issue(worked)) == ("supersede", MINE_URL)
    # A merged one carries the work whatever its commits say.
    merged = dict(only_update, state="MERGED")
    done = lane_issue(merged, state="CLOSED", stateReason="COMPLETED")
    assert ap.dependabot_red_step("DiluxOne/p", pr, fix, done) == ("supersede", MINE_URL)
    # The stop still closes both.
    stopped = lane_issue(only_update, labels=["lane:dependabot-red", "needs-human"], stop="pin it")
    assert ap.dependabot_red_step("DiluxOne/p", pr, fix, stopped)[0] == "close"


def test_the_sweep_reads_the_commits_of_each_open_autopilot_pull_request():
    import json
    ap = load("autopilot_1853_items")
    body = ap.dependabot_red_issue(REPO, dependabot_pr(), [])["body"]
    issue = {"number": 30, "state": "OPEN", "labels": [{"name": "lane:dependabot-red"}], "url": lane_issue({})["url"], "body": body}
    mine = {"number": 31, "url": MINE_URL, "state": "OPEN", "changedFiles": 2, "closingIssuesReferences": [{"number": 30}]}

    def read_with(commits):
        def read(*args):
            if args[:2] == ("pr", "list") and "app/dependabot" in args:
                return json.dumps([dependabot_pr()])
            if args[:2] == ("issue", "list"):
                return json.dumps([issue])
            if args[:2] == ("pr", "list"):
                return json.dumps([mine])
            if args[:3] == ("pr", "view", "31") and "commits" in args:
                if commits is None:
                    raise RuntimeError("HTTP 502")
                return json.dumps({"commits": commits})
            return "[]"
        return read

    for commits, own in (([UPDATE, START], 0), ([UPDATE, START, WORK], 1), (None, -1)):
        pairs = ap.dependabot_red_items(REPO, read_with(commits))
        assert pairs[0][1]["prs"][0].get("own") == own, commits


def test_a_lane_round_whose_helper_says_nothing_opens_no_draft(tmp_path):
    # The review of #1853 (minor): the lane said, but no start printed
    # (a body without the mark), never falls back to starting from main.
    origin_with_update(tmp_path)
    ran = draft(tmp_path, "", said="")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "no Dependabot pull request" in ran.output["why"]
    assert not ran.of("api-commit.py")
