"""#1045 #1304: a change to workflows is kept as a patch and pushed by the
engine, never by a person's command. The autopilot's token cannot push a
file under `.github/workflows/` (on purpose: an agent that may change CI
could print the secrets). Outside the engine repository, the `apply` job of
autopilot.yml pushes the rest of the agent's commits with those files as
the branch has them (`autopilot.py workflows-split`), and keeps the
workflow change on the pull request's board (`autopilot.py
workflows-patch`). The `workflows` job then checks it and pushes it itself
(test_autopilot_workflow_widening.py): no comment and no board asks a
person for `/autopilot workflows`, and `next_step` never waits on one
(#1304 C3). Run here with gh stood in, real git repositories and the
fixture boards (RECEIPTS_FIXTURE), as test_autopilot_more.py does."""
import base64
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
COMMAND = "/autopilot " + "workflows"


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


# --- the split: the rest is pushed, the workflow change kept -----------------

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


# --- #1304 C3: nobody is asked for `/autopilot workflows` ---------------------

def test_c3_the_patch_is_kept_on_the_board_with_no_comment(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    assert w.patch(PATCH) == 0
    sha = hashlib.sha256(PATCH.encode("utf-8")).hexdigest()
    entry = board(w.fx, 8)["workflows"]
    assert (entry["sha256"], entry["head"]) == (sha, "a" * 40)
    assert base64.b64decode(entry["patch_b64"]).decode("utf-8") == PATCH
    # No comment carries it, none asks anyone for it, and no label calls a person.
    assert w.posted == [] and w.marked() == []
    assert "needs-human" not in w.labels["8"] + w.labels["7"]
    # The same patch again changes nothing; a new one replaces the entry.
    assert w.patch(PATCH) == 0 and board(w.fx, 8)["workflows"] == entry
    other = PATCH.replace("node-version: 26", "node-version: 24")
    assert w.patch(other) == 0
    assert board(w.fx, 8)["workflows"]["sha256"] == hashlib.sha256(other.encode("utf-8")).hexdigest()
    # A patch too large for the board is kept for the job, never a stop.
    big = PATCH + "+" + "x" * 70000 + "\n"
    assert w.patch(big) == 0
    entry = board(w.fx, 8)["workflows"]
    assert entry["sha256"] == hashlib.sha256(big.encode("utf-8")).hexdigest() and "patch_b64" not in entry
    assert "needs-human" not in w.labels["8"] and w.posted == []


def test_c3_next_step_never_waits_on_a_person_for_the_patch():
    ap = autopilot()
    left = "<!-- dx-checklist -->\n- [x] **C1** a\n- [ ] **C2** b\n<!-- /dx-checklist -->\n"
    pr = {"number": 8, "author_is_bot": True, "draft": True, "body": left, "labels": ["autopilot"], "merge": "clean", "head": "h",
          # A board written before #1304 still holds the old entry.
          "workflows": {"sha256": "s", "comment": PR_URL + "#issuecomment-1", "id": 1, "head": "h"}}
    state = {"issue": {"state": "OPEN", "labels": ["accepted"]}, "prs": [], "lane": "human-issue", "may_start": [True, ""],
             "seal": "match", "pr": pr, "runs": 1, "cap": 5}
    step = ap.next_step(state)
    assert step["action"] == "work", step
    assert (step["action"], step.get("for")) != ("wait", "workflows")
    assert COMMAND not in json.dumps(step)
    assert "workflows" not in ap.PERSON_DECISIONS


def test_c3_the_end_lets_the_workflows_job_continue():
    ap = autopilot()
    for v in ("continue", "silent", "ready"):
        assert ap.workflows_verdict(v, True) == "workflows"
    assert ap.workflows_verdict("stopped", True) == "stopped" and ap.workflows_verdict("asked", True) == "asked"
    assert ap.workflows_verdict("continue", False) == "continue"


def test_c3_the_apply_job_keeps_the_patch_for_the_workflows_job():
    jobs = wf("autopilot.yml")["jobs"]
    applied = next(s for s in jobs["apply"]["steps"] if s.get("id") == "applied")["run"]
    assert "autopilot.py workflows-split" in applied and "autopilot.py workflows-patch" in applied
    assert applied.index("workflows-patch") < applied.index("ready-goes")
    assert "-describe,ready" in applied and "waiting" not in applied
    assert jobs["apply"]["outputs"]["workflows"] == "${{ steps.applied.outputs.workflows }}"
    assert "needs.apply.outputs.workflows == 'pending'" in jobs["workflows"]["if"]
    # The work job commits what the agent left under .github/workflows too.
    left = next(s for s in jobs["work"]["steps"] if "work.bundle" in str(s.get("run", "")))["run"]
    assert "':(exclude).github/workflows'" not in left
    # A continue never reads a wait on the patch.
    prep = "\n".join(str(s.get("run", "")) for s in jobs["prep"]["steps"])
    assert "workflows-waiting" not in prep and "wait workflows" not in prep


def test_c3_no_workflow_script_or_doc_asks_for_the_command():
    paths = [*sorted((ROOT / ".github/workflows").glob("*.yml")), *sorted((ROOT / "workflow-templates").glob("*.yml")),
             *sorted((ROOT / "scripts").glob("*")), *sorted((ROOT / "docs").rglob("*.md")), ROOT / "CONTRIBUTING.md",
             ROOT / "README.md", ROOT / "AGENTS.md", ROOT / "agents-block.md"]
    found = [str(p.relative_to(ROOT)) for p in paths if p.is_file() and COMMAND in p.read_text(encoding="utf-8", errors="replace")]
    assert found == []
    # Nor the command's job, nor its exclusion in the claim job.
    jobs = wf("issue-claim.yml")["jobs"]
    assert "workflows" not in jobs and COMMAND not in json.dumps(jobs)
    ap = autopilot()
    for gone in ("workflows_plan", "workflows_stale", "workflows_reply", "workflows_command", "workflows_mention", "workflows_comment"):
        assert not hasattr(ap, gone), gone


def test_c3_the_prompts_say_the_engine_checks_the_patch():
    ap = autopilot()
    other = ap.protected_rule(None, 7, "o/r")
    assert "left as a patch" in other and "never print a secret" in other and COMMAND not in other
    rule = ap.workflows_rule("o/r", "change")
    assert not rule.startswith("Never change .github/workflows")
    assert "the engine" in rule and COMMAND not in rule


def test_c3_a_patch_that_no_longer_applies_is_made_again(tmp_path, monkeypatch):
    """A patch that can never be pushed as it stands (review of #1078) is
    dropped, and the next round makes it again: never a person's step."""
    repo, base, new = repo_with_work(tmp_path)
    w = World(tmp_path, monkeypatch, pr={"headRefOid": base})
    ap = w.ap
    git(repo, "checkout", "-q", "-b", "moved", base)
    (repo / ".github/workflows/ci.yml").write_text("on: workflow_dispatch\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "ci: moved")
    w.pr["headRefOid"] = git(repo, "rev-parse", "HEAD").strip()
    patch = subprocess.run(["git", "diff", "--binary", "--no-renames", f"{base}..{new}", "--", ".github/workflows/"],
                           cwd=repo, capture_output=True).stdout.decode("utf-8")
    sha = hashlib.sha256(patch.encode("utf-8")).hexdigest()
    ap.set_board("o/r", 8, "pr", workflows={"sha256": sha, "head": base, "patch_b64": base64.b64encode(patch.encode("utf-8")).decode()})
    monkeypatch.setattr(ap, "workflows_checkout", lambda r, h, d: (git(tmp_path, "clone", "-q", str(repo), str(d)), git(d, "checkout", "-q", h)))
    monkeypatch.setattr(ap.subprocess, "run", (lambda real: lambda a, *x, **k: subprocess.CompletedProcess(a, 0, "", "")
                                               if list(a[:3]) == ["gh", "label", "create"] else real(a, *x, **k))(ap.subprocess.run))
    monkeypatch.setenv("WORKDIR", str(tmp_path / "head"))
    assert ap.main(["workflows-check"]) == 0
    st = board(w.fx, 8)
    assert "workflows" not in st and "no longer applies" in st["workflows_redo"]["why"]
    assert "autopilot:continue" in w.labels["7"] and "needs-human" not in w.labels["7"] + w.labels["8"]
    io = tmp_path / "io"
    io.mkdir()
    monkeypatch.setenv("DX_IO", str(io))
    assert ap.main(["workflows-note"]) == 0
    note = (io / ap.WF_NOTE).read_text(encoding="utf-8")
    assert patch in note and "no longer applies" in note
    pw = ap.prompt_work("o/r", "7", "8", "feat/7-node-26", "x", [], True, workflows_redo=True)
    assert f"{ap.IO_DIR}/{ap.WF_NOTE}" in pw and "again" in pw
    assert ap.WF_NOTE not in ap.prompt_work("o/r", "7", "8", "feat/7-node-26", "x", [], True)


def test_c3_a_board_from_before_reads_its_patch_from_the_bots_comment():
    """The four pull requests stalled on 17 December 2026 hold an entry with
    the id of dilux-bot's marked comment: their next round pushes it."""
    ap = autopilot()
    patch = PATCH
    sha = hashlib.sha256(patch.encode("utf-8")).hexdigest()
    fence = "`````"
    body = (f"<!-- dx-autopilot-workflows v1 head={'a' * 40} sha256={sha} -->\n### old\n\n"
            f"{fence}diff\n{patch}{fence}\n\nold words\n")
    comments = [{"id": 5, "user": {"login": BOT_REST}, "body": body}, {"id": 6, "user": {"login": "mallory"}, "body": body}]
    assert ap.workflows_read({"sha256": sha, "id": 5}, "", lambda: comments) == patch
    # Never someone else's comment, nor a text that no longer hashes.
    assert ap.workflows_read({"sha256": sha, "id": 6}, "", lambda: comments) is None
    assert ap.workflows_read({"sha256": "0" * 64, "id": 5}, "", lambda: comments) is None


# --- the agent's token never may write workflows ----------------------------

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
                if k == "claude_code_oauth_token":
                    # #1400: the model's token, from its chooser's output.
                    assert str(v).strip() in ("${{ steps.token.outputs.token }}", "${{ steps.token-next.outputs.token }}"), (name, s.get("name"), k, v)
                elif "token" in k.lower() and "secrets." not in str(v):
                    assert str(v).strip() == "${{ github.token }}", (name, s.get("name"), k, v)


def test_c5_only_the_engine_and_the_checked_patch_may_write_workflows():
    here = "github.repository == format('{0}/.github', github.repository_owner)"
    for name in ("autopilot.yml", "issue-claim.yml"):
        for jname, job in wf(name)["jobs"].items():
            for s in job.get("steps") or []:
                asks = (s.get("with") or {}).get("permission-workflows")
                if asks is None:
                    continue
                assert name == "autopilot.yml", (name, jname)
                if jname == "apply":
                    # The apply job, which runs no agent, in the engine alone (#498).
                    assert here in str(asks), (name, jname)
                else:
                    assert (jname, s.get("id"), asks) == ("workflows", "wf", "write"), (name, jname)
    wf_token = next(s for s in wf("autopilot.yml")["jobs"]["workflows"]["steps"] if s.get("id") == "wf")["with"]
    assert {k: v for k, v in wf_token.items() if k.startswith("permission-")} == {"permission-contents": "write", "permission-workflows": "write"}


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
