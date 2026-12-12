"""#1045: a change to workflows waits as a patch for a decider, never as a
stop. The autopilot's token cannot push a file under `.github/workflows/`
(on purpose: an agent that may change CI could print the secrets). Outside
the engine repository, the `apply` job of autopilot.yml pushes the rest of
the agent's commits with those files as the branch has them
(`autopilot.py workflows-split`), and leaves the workflow change as one
marked comment on the pull request (`autopilot.py workflows-patch`), with
its entry on the pull request's board; `next_step` then waits on a
maintainer, not on `needs-human`. `/autopilot workflows` on the pull
request (issue-claim.yml's `workflows` job) pushes exactly that patch, on
the word of someone `who-decides` allows, with a token that may write
workflows in that repository alone, minted after every check. Run here
with gh stood in, real git repositories and the fixture boards
(RECEIPTS_FIXTURE), as test_autopilot_more.py does."""
import hashlib
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BOT = "app/dilux-bot"
BOT_REST = "dilux-bot[bot]"
PR_URL = "https://github.com/o/r/pull/8"
AI = "🤖 AI-generated · Claude Opus 5.5 (Anthropic)"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_workflows", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wf(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def board(fx, number):
    path = fx / "comments" / str(number) / "board.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = re.search(r"<!-- dx-state v1 (.*?) -->", text, re.S)
    data = json.loads(m.group(1)) if m else {}
    data.pop("sha256", None)
    return data


def git(cwd, *args, check=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {r.stderr}")
    return r.stdout


def repo_with_work(tmp_path):
    """A repository whose base has a workflow and a file, and the agent's
    two commits on top: one changes both, one adds a workflow and a file."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.com")
    (repo / ".github/workflows").mkdir(parents=True)
    (repo / ".github/workflows/ci.yml").write_text("on: push\njobs:\n  t:\n    steps:\n      - with:\n          node-version: 22\n", encoding="utf-8")
    (repo / "package.json").write_text('{"engines": {"node": ">=22"}}\n', encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: base")
    base = git(repo, "rev-parse", "HEAD").strip()
    (repo / ".github/workflows/ci.yml").write_text("on: push\njobs:\n  t:\n    steps:\n      - with:\n          node-version: 26\n", encoding="utf-8")
    (repo / "package.json").write_text('{"engines": {"node": ">=26"}}\n', encoding="utf-8")
    git(repo, "commit", "-q", "-am", "feat: node 26 (C1)")
    (repo / ".github/workflows/lint.yml").write_text("on: push\n# ```` a fence inside\n", encoding="utf-8")
    (repo / ".nvmrc").write_text("26\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feat: lint on node 26 (C2)")
    new = git(repo, "rev-parse", "HEAD").strip()
    return repo, base, new


class World:
    """Pull request #8 of o/r, the autopilot's draft for issue #7: gh stood
    in, logging what is written."""

    def __init__(self, tmp_path, monkeypatch, comments=(), pr=None):
        self.fx = tmp_path / "fx"
        self.fx.mkdir()
        self.tmp = tmp_path
        self.calls = []
        self.posted = []
        self.comments = list(comments)
        self.labels = {"7": ["accepted"], "8": ["autopilot"]}
        self.pr = dict({"number": 8, "url": PR_URL, "state": "OPEN", "isCrossRepository": False,
                        "headRepository": {"name": "r"}, "headRepositoryOwner": {"login": "o"},
                        "headRefName": "feat/7-node-26", "headRefOid": "h" * 40, "author": {"login": BOT},
                        "labels": [{"name": "autopilot"}], "closingIssuesReferences": [{"number": 7}]}, **(pr or {}))
        monkeypatch.setenv("RECEIPTS_FIXTURE", str(self.fx))
        monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
        monkeypatch.setenv("DX_BOT_APP", "dilux-bot")
        monkeypatch.setenv("DX_BOT_LOGIN", BOT_REST)
        monkeypatch.setenv("PR", "8")
        monkeypatch.setenv("NUMBER", "7")
        monkeypatch.delenv("DX_IO", raising=False)
        monkeypatch.delenv("REPO_AUTONOMY", raising=False)
        monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
        self.ap = ap = autopilot()

        def fake_gh(*args, input_text=None):
            line = " ".join(str(a) for a in args)
            self.calls.append(line)
            if args[:4] == ("api", "-X", "POST", "repos/o/r/issues/8/comments"):
                body = json.loads(input_text)["body"]
                n = 1000 + len(self.comments)
                c = {"id": n, "html_url": f"{PR_URL}#issuecomment-{n}", "user": {"login": BOT_REST}, "body": body,
                     "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z"}
                self.comments.append(c)
                self.posted.append(body)
                return json.dumps(c)
            if args[:2] == ("api", "repos/o/r/issues/8/comments"):
                return json.dumps([self.comments])
            if args[:2] == ("pr", "view"):
                return json.dumps(self.pr)
            if args[:2] in (("pr", "comment"), ("issue", "comment")):
                body = args[args.index("--body") + 1]
                self.posted.append(body)
                return ""
            if args[:2] in (("pr", "edit"), ("issue", "edit")) and "--add-label" in args:
                self.labels.setdefault(str(args[2]), []).append(args[args.index("--add-label") + 1])
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
        self.monkeypatch = monkeypatch

    def patch(self, text):
        path = self.tmp / "workflows.patch"
        path.write_bytes(text.encode("utf-8"))
        self.monkeypatch.setenv("PATCH", str(path))
        self.monkeypatch.setenv("HEAD", "a" * 40)
        return self.ap.main(["workflows-patch"])

    def marked(self):
        return [c for c in self.comments if c["body"].startswith("<!-- dx-autopilot-workflows v1 ")]


PATCH = (
    "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n"
    "index 1111111..2222222 100644\n"
    "--- a/.github/workflows/ci.yml\n"
    "+++ b/.github/workflows/ci.yml\n"
    "@@ -1,2 +1,2 @@\n"
    " on: push\n"
    "-          node-version: 22\n"
    "+          node-version: 26\n"
    "diff --git a/.github/workflows/lint.yml b/.github/workflows/lint.yml\n"
    "new file mode 100644\n"
    "index 0000000..3333333\n"
    "--- /dev/null\n"
    "+++ b/.github/workflows/lint.yml\n"
    "@@ -0,0 +1,2 @@\n"
    "+on: push\n"
    "+# ```` a fence inside\n"
)


# --- C1: the autopilot pushes the rest and leaves the patch -----------------

def test_c1_the_split_pushes_the_rest_and_keeps_the_exact_patch(tmp_path):
    ap = autopilot()
    split = getattr(ap, "workflows_split", None)
    assert callable(split), "autopilot.py has no workflows_split"
    repo, base, new = repo_with_work(tmp_path)
    head, patch = split(base, new, cwd=str(repo))
    # Nothing under .github/workflows/ changes in what is pushed ...
    assert git(repo, "diff", "--name-only", base, head, "--", ".github/workflows/") == ""
    # ... and everything else is the agent's, commit by commit, message by message.
    assert git(repo, "diff", "--name-only", head, new, "--", ".", ":(exclude).github/workflows") == ""
    assert git(repo, "log", "--format=%B", f"{base}..{head}") == git(repo, "log", "--format=%B", f"{base}..{new}")
    # The patch is git's own diff of the workflows, byte for byte.
    want = subprocess.run(["git", "diff", "--binary", "--no-renames", f"{base}..{new}", "--", ".github/workflows/"],
                          cwd=repo, capture_output=True).stdout
    assert patch == want and b"node-version: 26" in patch and b"lint.yml" in patch


def test_c1_a_round_that_changed_only_workflows_pushes_nothing(tmp_path):
    ap = autopilot()
    repo, base, _ = repo_with_work(tmp_path)
    git(repo, "checkout", "-q", base)
    (repo / ".github/workflows/ci.yml").write_text("on: pull_request\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "ci: only a workflow (C1)")
    head, patch = ap.workflows_split(base, git(repo, "rev-parse", "HEAD").strip(), cwd=str(repo))
    assert head == base and b"on: pull_request" in patch


def test_c1_the_comment_shows_each_file_whole_and_reads_back_exactly():
    ap = autopilot()
    body = ap.workflows_comment(PATCH, "a" * 40)
    sha = hashlib.sha256(PATCH.encode("utf-8")).hexdigest()
    assert body.startswith(f"<!-- dx-autopilot-workflows v1 head={'a' * 40} sha256={sha} -->")
    # One fenced diff per file, under its name, the fence longer than any
    # run of backticks in the diff.
    assert "`.github/workflows/ci.yml`" in body and "`.github/workflows/lint.yml`" in body
    assert body.count("`````diff\n") == 2
    assert "/autopilot workflows" in body and body.rstrip().endswith(AI)
    assert ap.workflows_patch_of(body) == PATCH
    # A patch too large for one comment cannot be shown whole: none.
    assert ap.workflows_comment(PATCH + "+" + "x" * 70000 + "\n", "a" * 40) is None


def test_c1_the_patch_is_one_marked_comment_on_the_board_and_waits(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    assert w.patch(PATCH) == 0
    [c] = w.marked()
    sha = hashlib.sha256(PATCH.encode("utf-8")).hexdigest()
    assert board(w.fx, 8)["workflows"] == {"sha256": sha, "comment": c["html_url"], "id": c["id"], "head": "a" * 40}
    # It waits on a maintainer: never `needs-human`, never a stop.
    assert "needs-human" not in w.labels["8"] + w.labels["7"]
    assert not any(b.startswith("<!-- dx-autopilot-stop") for b in w.posted)
    # The same patch again posts nothing; a new one replaces the entry.
    assert w.patch(PATCH) == 0 and len(w.marked()) == 1
    other = PATCH.replace("node-version: 26", "node-version: 24")
    assert w.patch(other) == 0 and len(w.marked()) == 2
    assert board(w.fx, 8)["workflows"]["id"] == w.marked()[-1]["id"]
    assert board(w.fx, 8)["workflows"]["sha256"] == hashlib.sha256(other.encode("utf-8")).hexdigest()


def test_c1_a_patch_too_large_stops_and_says_why(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    w.patch(PATCH + "+" + "x" * 70000 + "\n")
    assert w.marked() == [] and "workflows" not in board(w.fx, 8)
    assert "needs-human" in w.labels["8"]
    assert any("too large" in b for b in w.posted)


def test_c1_next_step_waits_on_a_maintainer_for_the_patch():
    ap = autopilot()
    left = "<!-- dx-checklist -->\n- [x] **C1** a\n- [ ] **C2** b\n<!-- /dx-checklist -->\n"
    pr = {"number": 8, "author_is_bot": True, "draft": True, "body": left, "labels": ["autopilot"], "merge": "clean", "head": "h",
          "workflows": {"sha256": "s", "comment": PR_URL + "#issuecomment-1", "id": 1, "head": "h"}}
    state = {"issue": {"state": "OPEN", "labels": ["accepted"]}, "prs": [], "lane": "human-issue", "may_start": [True, ""],
             "seal": "match", "pr": pr, "runs": 5, "cap": 5}
    step = ap.next_step(state)
    assert (step["action"], step["for"], step["who"]) == ("wait", "workflows", "a maintainer")
    assert "/autopilot workflows" in step["why"] and "needs-human" not in step["why"]
    # A patch that waits never spends a run: before the runs cap.
    assert ap.next_step(dict(state, runs=9))["for"] == "workflows"
    assert "workflows" in ap.PERSON_DECISIONS
    # Applied, the entry is gone and the work goes on.
    assert ap.next_step(dict(state, runs=1, pr=dict(pr, workflows=None)))["action"] == "work"


def test_c1_the_end_waits_instead_of_continuing_or_stopping():
    ap = autopilot()
    for v in ("continue", "silent", "ready"):
        assert ap.workflows_verdict(v, True) == "workflows"
    assert ap.workflows_verdict("stopped", True) == "stopped" and ap.workflows_verdict("asked", True) == "asked"
    assert ap.workflows_verdict("continue", False) == "continue"


def test_c1_the_apply_job_splits_instead_of_refusing():
    jobs = wf("autopilot.yml")["jobs"]
    applied = next(s for s in jobs["apply"]["steps"] if s.get("id") == "applied")["run"]
    assert "change .github/workflows: nothing is pushed" not in applied
    assert "autopilot.py workflows-split" in applied and "autopilot.py workflows-patch" in applied
    # The patch is posted before the ready's push is decided, and a waiting
    # patch keeps the pull request a draft.
    assert applied.index("workflows-patch") < applied.index("ready-goes")
    assert "-describe,ready" in applied
    end = next(s for s in jobs["apply"]["steps"] if s.get("id") == "end")
    assert "steps.applied.outputs.workflows" in end["env"]["WORKFLOWS"]
    # The work job commits what the agent left under .github/workflows too.
    left = next(s for s in jobs["work"]["steps"] if "work.bundle" in str(s.get("run", "")))["run"]
    assert "':(exclude).github/workflows'" not in left
    # A continue reads the board's entry and waits.
    prep = "\n".join(str(s.get("run", "")) for s in jobs["prep"]["steps"])
    assert "workflows-waiting" in prep


def test_c1_the_prompts_leave_a_workflow_change_as_a_patch():
    ap = autopilot()
    other = ap.protected_rule(None, 7, "o/r")
    assert "the autopilot cannot push one" not in other
    assert "left as a patch" in other and "never print a secret" in other
    rule = ap.workflows_rule("o/r", "change")
    assert not rule.startswith("Never change .github/workflows")
    assert "left as a patch" in rule


# --- C2: a decider's `/autopilot workflows` pushes exactly the patch ---------

def comment_of(w, body, at="2026-12-01T10:00:00Z", login=BOT_REST, n=None):
    n = n or 1000 + len(w.comments)
    c = {"id": n, "html_url": f"{PR_URL}#issuecomment-{n}", "user": {"login": login}, "body": body, "created_at": at, "updated_at": at}
    w.comments.append(c)
    return c


class Command:
    """The patch of repo_with_work on #8's board and in dilux-bot's comment,
    the pull request's head at the base: what the `workflows` job reads."""

    def __init__(self, tmp_path, monkeypatch, pr=None):
        self.repo, self.base, self.new = repo_with_work(tmp_path)
        self.patch = subprocess.run(["git", "diff", "--binary", "--no-renames", f"{self.base}..{self.new}", "--", ".github/workflows/"],
                                    cwd=self.repo, capture_output=True).stdout.decode("utf-8")
        self.w = w = World(tmp_path, monkeypatch, pr=dict({"headRefOid": self.base}, **(pr or {})))
        ap = w.ap
        self.marked = comment_of(w, ap.workflows_comment(self.patch, self.base))
        sha = hashlib.sha256(self.patch.encode("utf-8")).hexdigest()
        ap.set_board("o/r", 8, "pr", workflows={"sha256": sha, "comment": self.marked["html_url"], "id": self.marked["id"], "head": self.base})
        self.pushed = []

        def checkout(repo, head, workdir):
            git(tmp_path, "clone", "-q", str(self.repo), str(workdir))
            git(workdir, "checkout", "-q", head)

        def api_push(branch, workdir):
            self.pushed.append((branch, git(workdir, "rev-parse", "HEAD").strip()))
            return "c" * 40

        monkeypatch.setattr(ap, "workflows_checkout", checkout)
        monkeypatch.setattr(ap, "workflows_api_push", api_push)
        self.out = tmp_path / "out.txt"
        self.out.write_text("", encoding="utf-8")
        monkeypatch.setenv("GITHUB_OUTPUT", str(self.out))
        monkeypatch.setenv("WORKDIR", str(tmp_path / "head"))
        monkeypatch.setenv("PATCH", str(tmp_path / "apply.patch"))
        monkeypatch.setenv("DX_BOT_ID", "1")
        self.tmp = tmp_path
        self.monkeypatch = monkeypatch

    def say(self, login, allowed, body="/autopilot workflows", at="2026-12-01T11:00:00Z"):
        (self.tmp / "command.md").write_text(body, encoding="utf-8")
        for k, v in (("LOGIN", login), ("ALLOWED", allowed), ("COMMENT", str(self.tmp / "command.md")),
                     ("COMMENT_URL", f"{PR_URL}#issuecomment-2000"), ("COMMAND_AT", at)):
            self.monkeypatch.setenv(k, v)
        return self.w.ap.main(["workflows"])

    def outputs(self):
        return dict(line.split("=", 1) for line in self.out.read_text(encoding="utf-8").splitlines() if "=" in line)

    def push(self):
        o = self.outputs()
        for k in ("head", "branch"):
            self.monkeypatch.setenv(k.upper(), o[k])
        return self.w.ap.main(["workflows-push"])


def test_c2_the_planner_goes_only_with_a_decider_and_the_patch_it_read():
    ap = autopilot()
    body = ap.workflows_comment(PATCH, "h")
    sha = hashlib.sha256(PATCH.encode("utf-8")).hexdigest()
    entry = {"sha256": sha, "comment": PR_URL + "#issuecomment-5", "id": 5, "head": "h"}
    comment = {"id": 5, "login": BOT_REST, "body": body, "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z"}
    plan = ap.workflows_plan(True, False, False, entry, comment, "2026-12-01T11:00:00Z", True)
    assert plan["go"] is True and plan["patch"] == PATCH


def test_c2_a_decider_pushes_exactly_the_patch_and_the_autopilot_goes_on(tmp_path, monkeypatch):
    c = Command(tmp_path, monkeypatch)
    assert c.say("boss", "0") == 0
    o = c.outputs()
    assert o["go"] == "true" and o["head"] == c.base and o["branch"] == "feat/7-node-26"
    # Nothing is said and nothing pushed before the token that may write
    # workflows is minted, in the job's next step.
    assert c.pushed == [] and not any(b.startswith("<!-- dx-autopilot-workflows-") for b in c.w.posted)
    assert (tmp_path / "apply.patch").read_text(encoding="utf-8") == c.patch
    assert c.push() == 0
    [(branch, commit)] = c.pushed
    head = tmp_path / "head"
    assert branch == "feat/7-node-26"
    # One commit on the head it checked, which changes exactly the patch.
    assert git(head, "rev-parse", f"{commit}^") .strip() == c.base
    got = subprocess.run(["git", "diff", "--binary", "--no-renames", c.base, commit], cwd=head, capture_output=True).stdout.decode("utf-8")
    assert got == c.patch
    msg = git(head, "log", "-1", "--format=%B", commit)
    assert msg.startswith("chore(autopilot): apply the workflow patch") and "Assisted-by: Claude Opus 5.5 (Anthropic)" in msg
    # The board's entry is cleared, and who applied which comment is kept.
    st = board(w_fx(c), 8)
    assert "workflows" not in st
    [applied] = st["workflows_applied"]
    assert (applied["by"], applied["comment"], applied["commit"]) == ("boss", c.marked["html_url"], "c" * 40)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", applied["at"])
    # The reply names the commit, the files and the comment it came from.
    [reply] = [b for b in c.w.posted if b.startswith("<!-- dx-autopilot-workflows-reply -->")]
    assert "c" * 40 in reply and ".github/workflows/ci.yml" in reply and ".github/workflows/lint.yml" in reply
    assert c.marked["html_url"] in reply and reply.rstrip().endswith(AI)
    # The autopilot goes on: its continue on the issue.
    assert "autopilot:continue" in c.w.labels["7"]


def w_fx(c):
    return c.w.fx


def test_c2_the_workflows_job_reads_it_on_a_pull_request():
    jobs = wf("issue-claim.yml")["jobs"]
    assert "workflows" in jobs, "issue-claim.yml has no `workflows` job"
    job = jobs["workflows"]
    cond = job["if"]
    assert "github.event_name == 'issue_comment'" in cond and "github.event.issue.pull_request" in cond
    assert "!github.event.issue.pull_request" not in cond
    assert "startsWith(github.event.comment.body, '/autopilot workflows')" in cond
    assert "github.event.comment.user.type != 'Bot'" in cond
    # The claim job and the more job leave it alone.
    assert "!startsWith(github.event.comment.body, '/autopilot workflows')" in jobs["claim"]["if"]
    assert "'/autopilot workflows'" not in jobs["more"]["if"]
    assert job["permissions"] == {} and job["runs-on"].startswith("ubuntu-latest")
    assert job["concurrency"]["cancel-in-progress"] is False and "github.event.issue.number" in job["concurrency"]["group"]
    steps = job["steps"]
    check = next(i for i, s in enumerate(steps) if s.get("id") == "check")
    run = steps[check]["run"]
    assert 'deciders.py may continue "$LOGIN"' in run and "autopilot.py workflows" in run and "${{" not in run
    push = next(i for i, s in enumerate(steps) if s.get("id") == "push")
    assert "autopilot.py workflows-push" in steps[push]["run"] and "${{" not in steps[push]["run"]
    assert steps[push]["if"].replace(" ", "") == "steps.check.outputs.go=='true'"


# --- C3: someone `who-decides` does not allow -------------------------------

def test_c3_the_planner_pushes_nothing_and_answers_once():
    ap = autopilot()
    body = ap.workflows_comment(PATCH, "h")
    entry = {"sha256": hashlib.sha256(PATCH.encode("utf-8")).hexdigest(), "id": 5}
    comment = {"id": 5, "login": BOT_REST, "body": body, "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z"}
    first = ap.workflows_plan(False, False, False, entry, comment, "2026-12-01T11:00:00Z", True)
    again = ap.workflows_plan(False, True, False, entry, comment, "2026-12-01T11:00:00Z", True)
    assert (first["go"], first["reply"]) == (False, "refused")
    assert (again["go"], again["reply"]) == (False, "")


def test_c3_a_contributor_gets_one_reply_and_nothing_is_pushed(tmp_path, monkeypatch):
    c = Command(tmp_path, monkeypatch)
    before = board(c.w.fx, 8)
    assert c.say("fork-dev", "1") == 0
    # No go: the job never mints the token that may write workflows.
    assert "go" not in c.outputs() and c.pushed == []
    assert board(c.w.fx, 8) == before
    assert not any("--add-label" in x for x in c.w.calls)
    [reply] = [b for b in c.w.posted if b.startswith("<!-- dx-autopilot-workflows-")]
    assert reply.startswith("<!-- dx-autopilot-workflows-refused -->")
    assert "A maintainer decides" in reply and reply.rstrip().endswith(AI)
    # The same command again: nothing more is said.
    comment_of(c.w, reply, at="2026-12-01T11:00:01Z")
    assert c.say("fork-dev", "1", at="2026-12-01T12:00:00Z") == 0
    assert len([b for b in c.w.posted if b.startswith("<!-- dx-autopilot-workflows-")]) == 1


def test_c3_who_decides_unread_is_never_a_yes(tmp_path, monkeypatch):
    c = Command(tmp_path, monkeypatch)
    assert c.say("boss", "2") == 0
    assert "go" not in c.outputs() and c.pushed == []
    [reply] = [b for b in c.w.posted if b.startswith("<!-- dx-autopilot-workflows-")]
    assert "could not be read" in reply


def test_c3_the_push_is_gated_on_the_checks_in_the_job():
    steps = wf("issue-claim.yml")["jobs"]["workflows"]["steps"]
    token = next(s for s in steps if s.get("id") == "wf")
    assert token["if"].replace(" ", "") == "steps.check.outputs.go=='true'"


# --- C4: a patch that no longer stands, or a fork's pull request -------------

def test_c4_the_planner_refuses_a_fork_and_says_why():
    ap = autopilot()
    body = ap.workflows_comment(PATCH, "h")
    entry = {"sha256": hashlib.sha256(PATCH.encode("utf-8")).hexdigest(), "id": 5}
    comment = {"id": 5, "login": BOT_REST, "body": body, "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z"}
    plan = ap.workflows_plan(True, False, True, entry, comment, "2026-12-01T11:00:00Z", True)
    assert (plan["go"], plan["reply"]) == (False, "fork") and "fork" in plan["why"]
    assert "fork" in ap.workflows_reply("fork", why=plan["why"])


def test_c4_the_planner_says_which_check_failed():
    ap = autopilot()
    body = ap.workflows_comment(PATCH, "h")
    sha = hashlib.sha256(PATCH.encode("utf-8")).hexdigest()
    entry = {"sha256": sha, "id": 5}
    good = {"id": 5, "login": BOT_REST, "body": body, "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z"}
    at = "2026-12-01T11:00:00Z"
    outside = PATCH.replace(".github/workflows/lint.yml", "src/lint.yml")
    forged = ap.workflows_comment(outside, "h")
    cases = {
        "no workflow patch waits": (None, good, at, True),
        "not the bot's own newest": (entry, dict(good, id=6), at, True),
        "not the bot's own": (entry, dict(good, login="mallory"), at, True),
        "edited after the command": (entry, dict(good, updated_at="2026-12-01T11:30:00Z"), at, True),
        "made before the patch's comment": (entry, good, "2026-12-01T09:00:00Z", True),
        "no longer hashes": (entry, dict(good, body=body.replace("node-version: 26", "node-version: 99")), at, True),
        "outside `.github/workflows/`": ({"sha256": hashlib.sha256(outside.encode("utf-8")).hexdigest(), "id": 5}, dict(good, body=forged), at, True),
        "no longer applies at the pull request's head": (entry, good, at, False),
    }
    for words, (b, c, when, applies) in cases.items():
        plan = ap.workflows_plan(True, False, False, b, c, when, applies)
        assert (plan["go"], plan["reply"]) == (False, "stale"), words
        assert words in plan["why"], (words, plan["why"])
        assert words in ap.workflows_reply("stale", why=plan["why"])
        # Only a patch that can never be pushed as it stands is dropped: a
        # command made too early, or nothing on the board, leaves it be.
        lasting = words not in ("no workflow patch waits", "edited after the command", "made before the patch's comment")
        assert plan["drop"] is lasting, words


def test_c4_a_patch_that_no_longer_applies_at_the_head_pushes_nothing(tmp_path, monkeypatch):
    c = Command(tmp_path, monkeypatch)
    # The head moved on: ci.yml changed there, so the patch does not apply.
    git(c.repo, "checkout", "-q", "-b", "moved", c.base)
    (c.repo / ".github/workflows/ci.yml").write_text("on: workflow_dispatch\n", encoding="utf-8")
    git(c.repo, "commit", "-q", "-am", "ci: moved")
    c.w.pr["headRefOid"] = git(c.repo, "rev-parse", "HEAD").strip()
    assert c.say("boss", "0") == 0
    assert "go" not in c.outputs() and c.pushed == []
    [reply] = [b for b in c.w.posted if b.startswith("<!-- dx-autopilot-workflows-")]
    assert "Nothing is pushed" in reply and "no longer applies at the pull request's head" in reply
    # A patch that can never be pushed no longer waits (review of #1078):
    # its entry comes off, the autopilot continues and makes it again.
    st = board(c.w.fx, 8)
    assert "workflows" not in st and st["workflows_redo"]["id"] == c.marked["id"]
    assert "no longer applies" in st["workflows_redo"]["why"]
    assert "autopilot:continue" in c.w.labels["7"] and "no longer waits" in reply


def test_c4_a_forks_pull_request_never_gets_a_workflow_push(tmp_path, monkeypatch):
    for i, fork in enumerate(({"isCrossRepository": True}, {"headRepositoryOwner": {"login": "someone"}})):
        (tmp_path / str(i)).mkdir()
        c = Command(tmp_path / str(i), monkeypatch, pr=fork)
        checked = []
        monkeypatch.setattr(c.w.ap, "workflows_checkout", lambda *a: checked.append(a))
        assert c.say("boss", "0") == 0
        # Refused before its head is even fetched.
        assert "go" not in c.outputs() and c.pushed == [] and checked == []
        [reply] = [b for b in c.w.posted if b.startswith("<!-- dx-autopilot-workflows-")]
        assert "Nothing is pushed" in reply and "fork" in reply


def test_c4_a_branch_that_moved_before_the_push_changes_nothing(tmp_path, monkeypatch):
    c = Command(tmp_path, monkeypatch)
    assert c.say("boss", "0") == 0

    def refused(branch, workdir):
        raise RuntimeError("the push was refused: feat/7-node-26 on GitHub (d00d) is not under HEAD")
    monkeypatch.setattr(c.w.ap, "workflows_api_push", refused)
    assert c.push() == 1
    assert "workflows" in board(c.w.fx, 8) and "workflows_applied" not in board(c.w.fx, 8)
    assert "autopilot:continue" not in c.w.labels["7"]
    [reply] = [b for b in c.w.posted if b.startswith("<!-- dx-autopilot-workflows-")]
    assert "Nothing is pushed" in reply and "moved" in reply


def test_c4_a_stale_patch_is_made_again_by_the_next_round(tmp_path, monkeypatch):
    """Review of #1078: a stale patch's entry blocked every continue, so the
    autopilot could never leave the new patch its reply promised."""
    c = Command(tmp_path, monkeypatch)
    git(c.repo, "checkout", "-q", "-b", "moved", c.base)
    (c.repo / ".github/workflows/ci.yml").write_text("on: workflow_dispatch\n", encoding="utf-8")
    git(c.repo, "commit", "-q", "-am", "ci: moved")
    c.w.pr["headRefOid"] = git(c.repo, "rev-parse", "HEAD").strip()
    assert c.say("boss", "0") == 0
    ap = c.w.ap
    # The continue is no longer blocked: next-step reads the board's
    # (cleared) entry as the prep does, and the work runs.
    assert ap.main(["workflows-waiting"]) == 0
    left = "<!-- dx-checklist -->\n- [x] **C1** a\n- [ ] **C2** b\n<!-- /dx-checklist -->\n"
    pr = {"number": 8, "author_is_bot": True, "draft": True, "body": left, "labels": ["autopilot"], "merge": "clean", "head": "h",
          "workflows": board(c.w.fx, 8).get("workflows")}
    state = {"issue": {"state": "OPEN", "labels": ["accepted"]}, "prs": [], "lane": "human-issue", "may_start": [True, ""],
             "seal": "match", "pr": pr, "runs": 1, "cap": 5}
    assert ap.next_step(state)["action"] == "work"
    # The next round's agent reads the dropped patch and why, and is asked
    # to make that change again at the head.
    io = tmp_path / "io"
    io.mkdir()
    monkeypatch.setenv("DX_IO", str(io))
    assert ap.main(["workflows-note"]) == 0
    note = (io / ap.WF_NOTE).read_text(encoding="utf-8")
    assert c.patch in note and "no longer applies" in note
    pw = ap.prompt_work("o/r", "7", "8", "feat/7-node-26", "x", [], True, workflows_redo=True)
    assert f"{ap.IO_DIR}/{ap.WF_NOTE}" in pw and "again" in pw
    assert ap.WF_NOTE not in ap.prompt_work("o/r", "7", "8", "feat/7-node-26", "x", [], True)
    # Its new patch is a new marked comment that waits, and the redo is spent.
    assert c.w.patch(PATCH.replace("node-version: 26", "node-version: 24")) == 0
    st = board(c.w.fx, 8)
    assert st["workflows"]["id"] == c.w.marked()[-1]["id"] != c.marked["id"]
    assert not st.get("workflows_redo")


def test_c4_a_patch_already_on_the_head_stops_waiting(tmp_path, monkeypatch):
    """Review of #1078: a push whose board could not be written left the
    entry, and every later command was refused as the patch did not apply."""
    c = Command(tmp_path, monkeypatch)
    git(c.repo, "checkout", "-q", "-b", "applied", c.base)
    subprocess.run(["git", "apply", "--index", "-"], cwd=c.repo, input=c.patch.encode("utf-8"), check=True)
    git(c.repo, "commit", "-q", "-m", "chore(autopilot): apply the workflow patch")
    c.w.pr["headRefOid"] = git(c.repo, "rev-parse", "HEAD").strip()
    assert c.say("boss", "0") == 0
    assert "go" not in c.outputs() and c.pushed == []
    st = board(c.w.fx, 8)
    assert "workflows" not in st and not st.get("workflows_redo")
    assert st["workflows_applied"][-1]["comment"] == c.marked["html_url"]
    assert "autopilot:continue" in c.w.labels["7"]
    [reply] = [b for b in c.w.posted if b.startswith("<!-- dx-autopilot-workflows-")]
    assert "already" in reply


def test_c4_the_prep_hands_the_dropped_patch_to_the_agent():
    prep = "\n".join(str(s.get("run", "")) for s in wf("autopilot.yml")["jobs"]["prep"]["steps"])
    assert "autopilot.py workflows-note" in prep
    assert prep.index("autopilot.py workflows-note") < prep.index("autopilot.py prompt work")


# --- C5: the agent's token never may write workflows ------------------------

AGENT_JOBS = ("spec", "work", "verify")


def test_c5_the_agents_jobs_hold_only_the_jobs_own_token_that_reads():
    jobs = wf("autopilot.yml")["jobs"]
    for name in AGENT_JOBS:
        job = jobs[name]
        assert job["permissions"] == {"contents": "read"}, name
        steps = job["steps"]
        # No App token is minted beside the agent, and no step reads one.
        assert not any("create-github-app-token" in str(s.get("uses", "")) for s in steps), name
        text = json.dumps(steps)
        assert "steps.bot" not in text and "steps.wf" not in text and "permission-workflows" not in text, name
        for s in steps:
            for k, v in list((s.get("with") or {}).items()) + list((s.get("env") or {}).items()):
                if "token" in k.lower() and "secrets." not in str(v):
                    assert str(v).strip() == "${{ github.token }}", (name, s.get("name"), k, v)


def test_c5_only_the_engine_and_the_deciders_command_may_write_workflows():
    here = "github.repository == format('{0}/.github', github.repository_owner)"
    for name in ("autopilot.yml", "issue-claim.yml"):
        for jname, job in wf(name)["jobs"].items():
            for s in job.get("steps") or []:
                asks = (s.get("with") or {}).get("permission-workflows")
                if asks is None:
                    continue
                if name == "autopilot.yml":
                    # The apply job, which runs no agent, in the engine alone (#498).
                    assert jname == "apply" and here in str(asks), (name, jname)
                else:
                    assert (jname, s.get("id")) == ("workflows", "wf"), (name, jname)
    # In the `workflows` job the token is minted after the checks, on their
    # go, and only the push reads it.
    steps = wf("issue-claim.yml")["jobs"]["workflows"]["steps"]
    ids = [s.get("id") for s in steps]
    assert ids.index("check") < ids.index("wf") < ids.index("push")
    readers = [s.get("id") for s in steps if "steps.wf.outputs.token" in json.dumps(s)]
    assert readers == ["push"]
    first = next(s for s in steps if s.get("id") == "bot")["with"]
    assert "permission-workflows" not in first and first["permission-contents"] == "read"
    wf_token = next(s for s in steps if s.get("id") == "wf")["with"]
    assert {k: v for k, v in wf_token.items() if k.startswith("permission-")} == {"permission-contents": "write", "permission-workflows": "write"}
    assert wf_token["repositories"] == "${{ github.event.repository.name }}"
    # No checkout of the repository's code, and no credentials kept: the
    # head is fetched and patched by the central scripts alone.
    assert not any("actions/checkout" in str(s.get("uses", "")) for s in steps)


def test_c5_the_write_token_reaches_the_push_alone(tmp_path, monkeypatch):
    ap = autopilot()
    seen = {}

    def run(args, cwd=None, env=None, capture_output=None, text=None, **k):
        if "api-commit.py" in " ".join(map(str, args)):
            seen["token"] = env.get("GH_TOKEN")
            return subprocess.CompletedProcess(args, 0, "", "")
        return subprocess.CompletedProcess(args, 0, "c" * 40 + "\n", "")
    monkeypatch.setenv("GH_TOKEN", "comment-token")
    monkeypatch.setenv("WF_TOKEN", "workflows-token")
    monkeypatch.setattr(ap.subprocess, "run", run)
    assert ap.workflows_api_push("b", str(tmp_path)) == "c" * 40
    assert seen["token"] == "workflows-token"
    import os
    assert os.environ["GH_TOKEN"] == "comment-token"


def test_1100_the_split_runs_with_the_checkout_at_the_base(tmp_path):
    """#1100: in the apply job the checkout is at the base, where the
    workflow is as before; the split's own index must not be checked
    against it (git rm --cached refused there)."""
    repo, base, new = repo_with_work(tmp_path)
    git(repo, "checkout", "-q", base)
    ap = autopilot()
    try:
        head, patch, err = *ap.workflows_split(base, new, cwd=str(repo)), None
    except RuntimeError as e:
        head, patch, err = None, b"", str(e)
    assert err is None, err
    assert git(repo, "show", f"{head}:.github/workflows/ci.yml") == git(repo, "show", f"{base}:.github/workflows/ci.yml")
    assert git(repo, "show", f"{head}:package.json") == git(repo, "show", f"{new}:package.json")
    assert b"node-version: 26" in patch and b"lint.yml" in patch
