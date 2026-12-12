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
