"""#1320: a fix round merges `main` into an autopilot branch, cleanly, and
`main` changed a file under `.github/workflows/` since the branch started
(the organisation's sync). `api-commit.py push` built the merge's tree on
the branch's, so `main`'s workflow files were sent as new tree entries,
which the bot's token may not write: GitHub answered 403 and the round
ended silent. The merge's tree is now built on `main`'s (already on
GitHub), so only the branch's own files are sent (C1, C4); a workflow
change of the round's own still goes through the engine's patch (C2); and
a push the API refuses is named on the board (C3). Real git repositories;
GitHub stood in by a bare one, which refuses, as GitHub does, any tree
entry under `.github/workflows/` outside the engine's repository."""
import base64
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflows"))
from steps import step  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REFUSAL = "gh: Resource not accessible by integration (HTTP 403)"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(cwd, *args, check=True, data=None, env=None):
    if Path(str(cwd)).name.endswith(".git"):
        args, cwd = (f"--git-dir={cwd}", *args), Path(str(cwd)).parent
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=data is None or isinstance(data, str), input=data, env=env)
    if check and r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {r.stderr}")
    return r.stdout


class GitHub:
    """api-commit.py's `api`, played by the bare repository `origin`: blobs,
    trees and commits are made there with git's plumbing. Each request is
    recorded; a tree entry under .github/workflows/ is refused with GitHub's
    403 unless ENGINE=true, as GitHub does for the App's token."""

    def __init__(self, origin, tmp):
        self.origin, self.tmp = str(origin), str(tmp)
        self.calls = []
        self.blobs = []
        self.tree_paths = []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path))
        o = self.tmp
        g = f"--git-dir={self.origin}"
        if path.endswith("/git/blobs"):
            data = base64.b64decode(body["content"])
            self.blobs.append(data)
            return {"sha": git(o, g, "hash-object", "-w", "--stdin", data=data).decode().strip()}
        if "/git/commits/" in path and method == "GET":
            return {"tree": {"sha": git(o, g, "rev-parse", path.removeprefix("repos/o/r/git/commits/") + "^{tree}").strip()}}
        if path.endswith("/git/trees"):
            paths = [e["path"] for e in body["tree"]]
            self.tree_paths += paths
            if os.environ.get("ENGINE") != "true" and any(p.startswith(".github/workflows/") for p in paths):
                raise RuntimeError(f"POST {path}: {REFUSAL}")
            idx = os.path.join(self.tmp, "idx")
            env = {**os.environ, "GIT_INDEX_FILE": idx}
            git(o, g, "read-tree", body["base_tree"], env=env)
            for e in body["tree"]:
                if e["sha"] is None:
                    git(o, g, "update-index", "--force-remove", e["path"], env=env)
                else:
                    git(o, g, "update-index", "--add", "--cacheinfo", f"{e['mode']},{e['sha']},{e['path']}", env=env)
            sha = git(o, g, "write-tree", env=env).strip()
            os.remove(idx)
            return {"sha": sha}
        if path.endswith("/git/commits") and method == "POST":
            ps = [a for p in body["parents"] for a in ("-p", p)]
            return {"sha": git(o, g, "-c", "user.name=g", "-c", "user.email=g@g", "commit-tree", body["tree"], *ps, "-m", body["message"]).strip()}
        if path == "repos/o/r":
            return {"default_branch": "main"}
        if "/compare/" in path:
            sha, ref = re.fullmatch(r"repos/o/r/compare/(\w+)\.\.\.(.+)", path).groups()
            under = subprocess.run(["git", g, "merge-base", "--is-ancestor", sha, f"refs/heads/{ref}"], cwd=o).returncode == 0
            return {"status": "ahead" if under else "diverged"}
        if "/git/ref/heads/" in path:
            out = subprocess.run(["git", g, "rev-parse", "--verify", "-q", "refs/heads/" + path.removeprefix("repos/o/r/git/ref/heads/")],
                                 cwd=o, capture_output=True, text=True)
            if out.returncode != 0:
                raise RuntimeError("HTTP 404 Not Found")
            return {"object": {"sha": out.stdout.strip()}}
        if path.endswith("/git/refs") and method == "POST":
            git(o, g, "update-ref", body["ref"], body["sha"])
            return {}
        if "/git/refs/heads/" in path and method == "PATCH":
            git(o, g, "update-ref", "refs/heads/" + path.removeprefix("repos/o/r/git/refs/heads/"), body["sha"])
            return {}
        raise AssertionError(f"unexpected {method} {path}")

    def workflow_sent(self, contents=()):
        """The workflow paths the requests carried, and whether a blob holds
        one of `contents` (a workflow's bytes)."""
        return sorted({p for p in self.tree_paths if p.startswith(".github/workflows/")}), any(b in self.blobs for b in contents)


class Repo:
    def __init__(self, tmp):
        self.origin = tmp / "origin.git"
        self.work = tmp / "work"
        git(tmp, "init", "-q", "--bare", str(self.origin))
        git(tmp, "init", "-q", "-b", "main", str(self.work))
        for k, v in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
            git(self.work, "config", k, v)
        git(self.work, "remote", "add", "origin", str(self.origin))

    def commit(self, msg, files=(), remove=()):
        for p, text in dict(files).items():
            full = self.work / p
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(text, encoding="utf-8")
        for p in remove:
            (self.work / p).unlink()
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "--allow-empty", "-m", msg)
        return self.head()

    def head(self, ref="HEAD"):
        return git(self.work, "rev-parse", ref).strip()

    def checkout(self, *args):
        git(self.work, "checkout", "-q", *args)


def branch_and_main(tmp, workflows=(".github/workflows/x.yml",)):
    """A branch pushed to GitHub, then `main` changing `workflows` and a
    plain file (the organisation's sync), merged into the branch cleanly.
    Returns (repo, the branch on GitHub, main, the merge)."""
    r = Repo(tmp)
    r.commit("chore: base", {"a.txt": "a\n", **{w: "on: push\n" for w in workflows}})
    git(r.work, "push", "-q", "origin", "main")
    r.checkout("-b", "feat/107-x")
    r.commit("feat: the branch's work (C1)", {"b.txt": "b\n"})
    git(r.work, "push", "-q", "origin", "feat/107-x")
    branch = r.head()
    r.checkout("main")
    main = r.commit("chore: sync the workflows", {"m.txt": "m\n", **{w: f"on: [push]\n# synced {w}\n" for w in workflows}})
    git(r.work, "push", "-q", "origin", "main")
    r.checkout("feat/107-x")
    git(r.work, "merge", "-q", "--no-edit", "main")
    git(r.work, "fetch", "-q", "origin")
    return r, branch, main, r.head()


def pushed(commit, repo, api, branch="feat/107-x"):
    """push's new head on GitHub, or its refusal as a string (never raised,
    so the base fails on an assertion)."""
    try:
        return commit.push("o/r", branch, api=api, cwd=str(repo.work))
    except RuntimeError as exc:
        return f"refused: {exc}"


@pytest.fixture(autouse=True)
def no_engine(monkeypatch):
    monkeypatch.delenv("ENGINE", raising=False)


# --- C1: a clean merge of a main that changed a workflow is pushed -----------

def test_c1_a_clean_merge_of_main_that_changed_a_workflow_is_pushed_without_it(tmp_path):
    commit = load("api_commit_1320_c1", "api-commit.py")
    r, branch, main, merge = branch_and_main(tmp_path)
    api = GitHub(r.origin, tmp_path)
    local_tree = r.head("HEAD^{tree}")
    head = pushed(commit, r, api)
    assert not head.startswith("refused"), head
    assert git(r.origin, "rev-parse", f"{head}^{{tree}}").strip() == local_tree
    assert git(r.origin, "rev-list", "--parents", "-n", "1", head).split()[1:] == [branch, main]
    assert git(r.origin, "rev-parse", "refs/heads/feat/107-x").strip() == head
    synced = git(r.work, "show", "main:.github/workflows/x.yml").encode()
    assert api.workflow_sent([synced]) == ([], False)


def test_c1_the_engine_s_own_repository_pushes_it_as_before(tmp_path, monkeypatch):
    commit = load("api_commit_1320_c1e", "api-commit.py")
    r, branch, main, merge = branch_and_main(tmp_path)
    monkeypatch.setenv("ENGINE", "true")
    head = pushed(commit, r, GitHub(r.origin, tmp_path))
    assert not head.startswith("refused"), head
    assert git(r.origin, "rev-parse", f"{head}^{{tree}}").strip() == r.head("HEAD^{tree}")


# --- C2: plus a workflow change of the round's own: through the patch --------

def test_c2_the_round_s_own_workflow_goes_through_the_patch_the_rest_is_pushed(tmp_path):
    ap = load("autopilot_1320_c2", "autopilot.py")
    commit = load("api_commit_1320_c2", "api-commit.py")
    r, branch, main, merge = branch_and_main(tmp_path)
    new = r.commit("fix: the round's own change (C2)", {".github/workflows/y.yml": "on: pull_request\n", "c.txt": "c\n"})
    head, patch = ap.workflows_split("origin/feat/107-x", new, cwd=str(r.work))
    git(r.work, "checkout", "-q", "-B", "feat/107-x", head)
    api = GitHub(r.origin, tmp_path)
    pushed_head = pushed(commit, r, api)
    assert not pushed_head.startswith("refused"), pushed_head
    # The merge (main its other parent) and the round's plain file are on GitHub.
    assert git(r.origin, "rev-parse", f"{pushed_head}^^2").strip() == main
    assert git(r.origin, "show", f"{pushed_head}:c.txt") == "c\n"
    assert git(r.origin, "show", f"{pushed_head}:m.txt") == "m\n"
    assert git(r.origin, "show", f"{pushed_head}:.github/workflows/x.yml") == git(r.work, "show", "main:.github/workflows/x.yml")
    # GitHub's tree is the round's but for the round's own workflow change.
    assert git(r.work, "diff", "--name-only", pushed_head, new).split() == [".github/workflows/y.yml"]
    # No request carried a workflow path; the patch is y.yml's change alone.
    synced = git(r.work, "show", "main:.github/workflows/x.yml").encode()
    assert api.workflow_sent([synced, b"on: pull_request\n"]) == ([], False)
    assert ap.workflows_files(patch.decode())[0][0] == ".github/workflows/y.yml" and len(ap.workflows_files(patch.decode())) == 1
    assert b"+on: pull_request" in patch and b"x.yml" not in patch


def test_c2_the_workflow_message_is_said_only_for_a_patch():
    applied = step("autopilot.yml", "applied")["run"]
    assert re.search(r'\[ ! -s "\$wf_patch" \] \|\| echo "The agent\'s commits change \.github/workflows', applied)


# --- C3: a push the API refuses is named on the board -------------------------

def refused_line(tmp_path, monkeypatch, capsys):
    """api-commit.py's `Not pushed:` line, and its exit code, when GitHub
    refuses a POST git/trees with its 403: the clean merge goes, then a
    commit that writes `.github/workflows/z.yml` and a plain file (one the
    split would have kept out) is refused."""
    commit = load("api_commit_1320_c3", "api-commit.py")
    r, branch, main, merge = branch_and_main(tmp_path)
    r.commit("fix: one more (C3)", {".github/workflows/z.yml": "on: push\n", "d.txt": "d\n"})
    api = GitHub(r.origin, tmp_path)
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.chdir(r.work)
    real = commit.push
    monkeypatch.setattr(commit, "push", lambda repo, branch, onto=None, force=False: real(repo, branch, onto=onto, force=force, api=api))
    code = commit.main(["push", "feat/107-x"])
    err = capsys.readouterr().err
    return code, next((l for l in err.splitlines() if l.startswith("Not pushed:")), err)


def test_c3_a_refused_push_names_the_api_s_error_and_the_path(tmp_path, monkeypatch, capsys):
    code, line = refused_line(tmp_path, monkeypatch, capsys)
    assert code == 1
    assert "Resource not accessible by integration (HTTP 403)" in line and "git/trees" in line
    assert ".github/workflows/z.yml" in line, line


def test_c3_the_silent_end_quotes_the_refusal_never_no_reason(tmp_path, monkeypatch, capsys):
    ap = load("autopilot_1320_c3", "autopilot.py")
    assert hasattr(ap, "push_refused_why") and hasattr(ap, "silent_end_why"), "the end rule has no reason for a refused push"
    code, line = refused_line(tmp_path, monkeypatch, capsys)
    why = ap.push_refused_why(line)
    assert why.startswith("GitHub refused the push of the round's commits: ")
    assert "Resource not accessible by integration (HTTP 403)" in why and ".github/workflows/z.yml" in why
    # The end rule's reason in a fix round with PUSH_REFUSED set, and its comment.
    reason = ap.silent_end_why("fix", "The agent finished without marking the pull request ready or saying why it stopped.", "", "", line)
    assert reason == why
    body = ap.silent_comment(reason, "https://example.com/run")
    assert "Resource not accessible by integration (HTTP 403)" in body and ".github/workflows/z.yml" in body
    assert "did not say why" not in body
    # Without it, as before.
    assert ap.silent_end_why("fix", "generic", "", "", "") == "The fix round pushed nothing and the agent did not say why."


def test_c3_the_workflow_keeps_the_refusal_and_the_end_rule_reads_it(tmp_path):
    # The applied step's push, run as the runner does, with a push GitHub
    # refuses: it ends the step and keeps its `Not pushed:` line.
    applied = step("autopilot.yml", "applied")["run"]
    block = re.search(r"(?ms)^( *)push_log=.*?^\1fi\n", applied)
    assert block, "the applied step keeps no refused push"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python3").write_text("#!/bin/sh\necho 'pushing'\n"
                                     "echo 'Not pushed: abc: POST repos/o/r/git/trees: gh: Resource not accessible by integration (HTTP 403) "
                                     "(writing .github/workflows/z.yml, d.txt)' >&2\nexit 1\n")
    (bin_dir / "python3").chmod(0o755)
    out = tmp_path / "out"
    out.write_text("")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(out)}
    ran = subprocess.run(["bash", "-euo", "pipefail", "-c", block.group(0)], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert ran.returncode == 1
    kept = [l for l in out.read_text().splitlines() if l.startswith("push_refused=")]
    assert kept == ["push_refused=Not pushed: abc: POST repos/o/r/git/trees: gh: Resource not accessible by integration (HTTP 403) "
                    "(writing .github/workflows/z.yml, d.txt)"]
    assert "Not pushed:" in ran.stdout
    # The end rule gets it as PUSH_REFUSED, and `end` reads it.
    assert step("autopilot.yml", "end")["env"]["PUSH_REFUSED"] == "${{ steps.applied.outputs.push_refused }}"
    assert 'os.environ.get("PUSH_REFUSED"' in (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")


# --- C4: the shape of DiluxOne/diluxone-mail-wordpress#107 -------------------

def test_c4_the_107_shape_pushes_the_merge_and_its_retitle(tmp_path):
    ap = load("autopilot_1320_c4", "autopilot.py")
    commit = load("api_commit_1320_c4", "api-commit.py")
    flows = (".github/workflows/issues.yml", ".github/workflows/plugin-checks.yml")
    r, branch, main, merge = branch_and_main(tmp_path, flows)
    retitle = r.commit(ap.RETITLE_COMMIT)
    api = GitHub(r.origin, tmp_path)
    local_tree = r.head("HEAD^{tree}")
    head = pushed(commit, r, api)
    assert not head.startswith("refused"), head
    assert git(r.origin, "rev-parse", f"{head}^{{tree}}").strip() == local_tree
    assert git(r.origin, "log", "-1", "--format=%s", head).strip() == git(r.work, "log", "-1", "--format=%s", retitle).strip()
    assert git(r.origin, "rev-list", "--parents", "-n", "1", f"{head}^").split()[1:] == [branch, main]
    synced = [git(r.work, "show", f"main:{f}").encode() for f in flows]
    assert api.workflow_sent(synced) == ([], False)
