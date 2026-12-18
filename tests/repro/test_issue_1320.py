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
import subprocess
from pathlib import Path

import pytest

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
    403 unless ENGINE=true, and `refuse_trees` refuses every tree."""

    def __init__(self, origin, tmp):
        self.origin, self.tmp = str(origin), str(tmp)
        self.calls = []
        self.blobs = []
        self.tree_paths = []
        self.refuse_trees = False

    def __call__(self, method, path, body=None):
        self.calls.append((method, path))
        o = self.tmp
        g = f"--git-dir={self.origin}"
        if path.endswith("/git/blobs"):
            data = base64.b64decode(body["content"])
            self.blobs.append(data)
            return {"sha": git(o, g, "hash-object", "-w", "--stdin", data=data).decode().strip()}
        if "/git/commits/" in path and method == "GET":
            return {"tree": {"sha": git(o, g, "rev-parse", path.rsplit("/", 1)[1] + "^{tree}").strip()}}
        if path.endswith("/git/trees"):
            paths = [e["path"] for e in body["tree"]]
            self.tree_paths += paths
            if self.refuse_trees or (os.environ.get("ENGINE") != "true" and any(p.startswith(".github/workflows/") for p in paths)):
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
            sha, ref = path.split("/compare/")[1].split("...")
            under = subprocess.run(["git", g, "merge-base", "--is-ancestor", sha, f"refs/heads/{ref}"], cwd=o).returncode == 0
            return {"status": "ahead" if under else "diverged"}
        if "/git/ref/heads/" in path:
            out = subprocess.run(["git", g, "rev-parse", "--verify", "-q", "refs/heads/" + path.split("/git/ref/heads/")[1]],
                                 cwd=o, capture_output=True, text=True)
            if out.returncode != 0:
                raise RuntimeError("HTTP 404 Not Found")
            return {"object": {"sha": out.stdout.strip()}}
        if path.endswith("/git/refs") and method == "POST":
            git(o, g, "update-ref", body["ref"], body["sha"])
            return {}
        if "/git/refs/heads/" in path and method == "PATCH":
            git(o, g, "update-ref", "refs/heads/" + path.split("/git/refs/heads/")[1], body["sha"])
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
    text = (ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")
    said = text.index("The agent's commits change .github/workflows")
    assert 'if [ -s "$wf_patch" ]; then' in text[said - 200:said]
