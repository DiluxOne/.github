"""#1308: a round's merge of `main` that resolves a conflict in a file under
`.github/workflows/`. The bot's token may not write that file, so the merge
is pushed with the file as the branch has it (`workflows_split` keeps the
first parent's entry for each conflicted workflow, and `api-commit.py`'s
`clean_merge` allows exactly that), and the resolution waits as the
workflow patch on the pull request's board, which the `workflows` job checks
and pushes itself (#1304): nothing else of the round is lost (C1), the
patch applied at the pushed head gives the round's tree on a merge whose
second parent is `main` (C2), and what the engine says of it names the file,
says the conflicts were resolved, and asks nobody to merge, rebase or
resolve anything (C3). Real git repositories; GitHub stood in."""
import hashlib
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WF = ".github/workflows/x.yml"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(cwd, *args, check=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {r.stderr}")
    return r.stdout


def write(repo, path, text):
    full = repo / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(text, encoding="utf-8")


def round_with_merge(tmp_path):
    """A repository where the branch and `main` both changed `x.yml` (the
    shard count) and `notes.txt` on the same lines, and the round merged
    `main` in, resolved both keeping both sides, then made one more commit.
    Returns (repo, base: the branch before the round, main, new: the
    round's head)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "commit.gpgsign", "false")
    write(repo, WF, "on: push\npermissions:\n  contents: read\njobs:\n  t:\n    strategy:\n      matrix:\n        shard: [1, 2]\n")
    write(repo, "notes.txt", "one\ntwo\nthree\n")
    write(repo, "keep.txt", "keep\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: base")
    git(repo, "checkout", "-q", "-b", "feat/9-x")
    write(repo, WF, "on: push\npermissions:\n  contents: read\njobs:\n  t:\n    strategy:\n      matrix:\n        shard: [1, 2, 3]\n")
    write(repo, "notes.txt", "one\nTWO-branch\nthree\n")
    git(repo, "commit", "-q", "-am", "feat: three shards")
    base = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "checkout", "-q", "main")
    write(repo, WF, "on: push\npermissions:\n  contents: read\njobs:\n  t:\n    strategy:\n      matrix:\n        shard: [1, 2, 4]\n")
    write(repo, "notes.txt", "one\nTWO-main\nthree\n")
    write(repo, "from-main.txt", "main's\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feat: main's shards")
    main = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "checkout", "-q", "feat/9-x")
    merged = subprocess.run(["git", "merge", "-q", "--no-edit", "main"], cwd=repo, capture_output=True, text=True)
    assert merged.returncode != 0, "the fixture's merge should conflict"
    write(repo, WF, "on: push\npermissions:\n  contents: read\njobs:\n  t:\n    strategy:\n      matrix:\n        shard: [1, 2, 3, 4]\n")
    write(repo, "notes.txt", "one\nTWO-branch\nTWO-main\nthree\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--no-edit")
    write(repo, "later.txt", "after the merge\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "fix: after the merge")
    new = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "checkout", "-q", base)
    return repo, base, main, new


def split(ap, base, new, repo):
    """workflows_split's (head, patch, resolved, error): at the base it
    raised, which the test reads as an assertion, never an exception."""
    resolved = []
    try:
        head, patch = ap.workflows_split(base, new, cwd=str(repo), resolved=resolved)
    except (RuntimeError, TypeError) as err:
        return None, b"", resolved, str(err)
    return head, patch, resolved, None


class GitHub:
    """api-commit.py's `api` stood in: `main` is the default branch, and
    the merge's second parent is on it."""
    def __call__(self, method, path, body=None):
        if path == "repos/o/r":
            return {"default_branch": "main"}
        if path.startswith("repos/o/r/compare/"):
            return {"status": "ahead"}
        raise AssertionError(f"unexpected {method} {path}")


# --- C1: the merge is pushed, the resolution waits as the patch ---------------

def test_c1_the_merge_is_kept_and_the_resolution_waits_as_the_patch(tmp_path, monkeypatch):
    ap = load("autopilot_1308", "autopilot.py")
    repo, base, main, new = round_with_merge(tmp_path)
    head, patch, resolved, err = split(ap, base, new, repo)
    assert err is None, f"the split refused the round's merge: {err}"
    # The resolved workflow is named, and nothing else is.
    assert resolved == [WF]
    # The rebuilt history: the merge (main its second parent), then the later commit.
    assert git(repo, "rev-list", "--parents", "-n", "1", f"{head}^").split()[1:] == [base, main]
    assert git(repo, "log", "-1", "--format=%s", head).strip() == "fix: after the merge"
    # The workflow as the branch has it: the bot writes no workflow byte.
    assert git(repo, "show", f"{head}:{WF}") == git(repo, "show", f"{base}:{WF}")
    # Nothing else of the round is lost: the other resolution, main's file, the later commit.
    assert git(repo, "diff", "--name-only", head, new, "--", ".", ":(exclude).github/workflows") == ""
    assert git(repo, "show", f"{head}:notes.txt") == "one\nTWO-branch\nTWO-main\nthree\n"
    assert git(repo, "show", f"{head}:from-main.txt") == "main's\n"
    assert git(repo, "show", f"{head}:later.txt") == "after the merge\n"
    # The patch is the resolution: from the pushed head to the round's.
    want = subprocess.run(["git", "diff", "--binary", "--no-renames", f"{head}..{new}", "--", ".github/workflows/"],
                          cwd=repo, capture_output=True).stdout
    assert patch == want and b"shard: [1, 2, 3, 4]" in patch
    # api-commit.py pushes that merge outside the engine: it writes no workflow.
    monkeypatch.delenv("ENGINE", raising=False)
    commit = load("api_commit_1308", "api-commit.py")
    merge = git(repo, "rev-parse", f"{head}^").strip()
    assert commit.clean_merge(merge, [base, main], GitHub(), "o/r", cwd=str(repo)) is None
    # The round's own merge, which writes the workflow, is still refused.
    theirs = git(repo, "rev-parse", f"{new}^").strip()
    why = commit.clean_merge(theirs, [base, main], GitHub(), "o/r", cwd=str(repo))
    assert why and WF in why


def test_c1_a_conflicted_workflow_deleted_on_the_branch_stays_deleted(tmp_path):
    ap = load("autopilot_1308_del", "autopilot.py")
    repo, base, main, _ = round_with_merge(tmp_path)
    git(repo, "checkout", "-q", "-b", "gone", base)
    git(repo, "rm", "-q", WF)
    git(repo, "commit", "-q", "-m", "chore: no x.yml")
    gone = git(repo, "rev-parse", "HEAD").strip()
    assert subprocess.run(["git", "merge", "-q", "--no-edit", "main"], cwd=repo, capture_output=True).returncode != 0
    write(repo, WF, "on: push\npermissions:\n  contents: read\njobs:\n  t:\n    strategy:\n      matrix:\n        shard: [1, 2, 4]\n")
    write(repo, "notes.txt", "one\nTWO-branch\nTWO-main\nthree\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--no-edit")
    new = git(repo, "rev-parse", "HEAD").strip()
    head, patch, resolved, err = split(ap, gone, new, repo)
    assert err is None, err
    assert resolved == [WF]
    assert git(repo, "ls-tree", "--name-only", head, "--", WF) == ""
    assert git(repo, "rev-parse", f"{head}^2").strip() == main
    assert b"shard: [1, 2, 4]" in patch


# --- C2: the engine's push of the patch completes the merge -------------------

def test_c2_the_patch_applied_at_the_pushed_head_gives_the_rounds_merge(tmp_path, monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", "dilux-bot[bot]")
    monkeypatch.setenv("DX_BOT_ID", "1")
    ap = load("autopilot_1308_c2", "autopilot.py")
    repo, base, main, new = round_with_merge(tmp_path)
    head, patch, _, err = split(ap, base, new, repo)
    assert err is None, f"the split refused the round's merge: {err}"
    # The `workflows` job's way: a checkout of the pushed head, the patch
    # applied with git alone and committed, checked for a widening.
    work = tmp_path / "work"
    git(tmp_path, "clone", "-q", str(repo), str(work))
    git(work, "checkout", "-q", "--detach", head)
    text = patch.decode("utf-8")
    assert ap.workflows_applies(text, str(work))
    commit = ap.workflows_commit(str(work), text, 8)
    lines, rc = ap.workflows_widening(str(work), head, commit)
    assert rc == 0, lines
    # The branch then holds the round's tree, on the merge commit with both
    # parents, `main` second, and its head contains `main`.
    assert git(work, "rev-parse", f"{commit}^{{tree}}").strip() == git(repo, "rev-parse", f"{new}^{{tree}}").strip()
    assert git(work, "rev-parse", f"{commit}^").strip() == head
    assert git(work, "rev-list", "--parents", "-n", "1", f"{head}^").split()[1:] == [base, main]
    assert subprocess.run(["git", "merge-base", "--is-ancestor", main, commit], cwd=work).returncode == 0
    assert git(work, "show", f"{commit}:{WF}").endswith("shard: [1, 2, 3, 4]\n")


# --- C3: what the engine says names the file and asks nobody for a step -------

# An instruction to work on the branch by hand: a sentence that starts by
# asking to merge, rebase or resolve, or to take the pull request over.
INSTRUCTION = re.compile(r"(?:^|[.:!]\s+|\*\*Next:\*\*\s*)(?:Merge|Rebase|Resolve|Take)\b|take the pull request over|by hand", re.M)
COMMAND = "/autopilot " + "workflows"


def test_c3_the_note_names_the_file_says_resolved_and_asks_nothing(monkeypatch):
    monkeypatch.setenv("DX_BOT_LOGIN", "dilux-bot[bot]")
    ap = load("autopilot_1308_c3", "autopilot.py")
    assert hasattr(ap, "workflows_merged_note"), "autopilot.py has no workflows_merged_note"
    body = ap.workflows_merged_note([WF, ".github/workflows/a`b.yml"])
    assert f"`{WF}`" in body and "``.github/workflows/a`b.yml``" in body
    assert "resolved" in body and "conflict" in body
    assert "no-widening.py workflow-patch" in body
    # #1305: nobody is asked for anything, `/autopilot workflows` included.
    assert COMMAND not in body and "needs-human" not in body
    assert not INSTRUCTION.search(body), INSTRUCTION.search(body)
    assert body.rstrip().endswith(ap.AI_LINE)


def test_c3_the_split_lists_the_resolved_workflows_and_the_patch_posts_the_note_once(tmp_path, monkeypatch):
    repo, base, _, new = round_with_merge(tmp_path)
    out = tmp_path / "workflows.patch"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "workflows-split", base, new, str(out)],
                       cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    sidecar = Path(f"{out}.merged")
    assert sidecar.exists(), "workflows-split wrote no list of the resolved workflows"
    assert sidecar.read_text(encoding="utf-8").split() == [WF]
    # workflows-patch keeps the patch on the board and says it once.
    spec = importlib.util.spec_from_file_location("workflows_patch_1308", Path(__file__).parent / "test_autopilot_workflows_patch.py")
    wp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wp)
    (tmp_path / "w").mkdir()
    w = wp.World(tmp_path / "w", monkeypatch)
    monkeypatch.setattr(w.ap, "synced_callers", lambda *a, **k: ())
    monkeypatch.setenv("PATCH", str(out))
    monkeypatch.setenv("HEAD", "a" * 40)
    text = out.read_bytes()
    assert w.ap.main(["workflows-patch"]) == 0
    notes = [b for b in w.posted if WF in b]
    assert len(notes) == 1 and "resolved" in notes[0] and COMMAND not in notes[0]
    assert "needs-human" not in w.labels["8"] + w.labels["7"]
    assert wp.board(w.fx, 8)["workflows"]["sha256"] == hashlib.sha256(text).hexdigest()
    # The same patch again: said once.
    out.write_bytes(text)
    assert w.ap.main(["workflows-patch"]) == 0
    assert len([b for b in w.posted if WF in b]) == 1


# --- C1 in the apply step: a merge's resolution alone still goes the split way --

FAKE = r'''import json, os, sys
with open(os.environ["DX_CALLS"], "a") as fh:
    fh.write(json.dumps(["autopilot.py"] + sys.argv[1:]) + "\n")
cmd = sys.argv[1:2]
if cmd == ["ready-goes"]:
    sys.exit(1)
if cmd == ["workflows-split"]:
    print(sys.argv[3])
'''


def test_c1_the_apply_step_splits_a_round_whose_only_workflow_change_is_the_merge(tmp_path):
    """The round's own commits (no merges) touch no workflow: its one
    workflow change is the merge's resolution. The apply step still makes
    the commits again through `workflows-split`, or api-commit.py would
    refuse the merge as before."""
    import steps

    def g(cwd, *args):
        return git(cwd, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args).strip()

    branch = "feat/9-x"
    origin, seed, agent, work = (tmp_path / d for d in ("origin.git", "seed", "agent", "work"))
    g(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    g(tmp_path, "clone", "-q", str(origin), str(seed))
    write(seed, WF, "on: push\nshard: [1, 2]\n")
    g(seed, "add", "-A")
    g(seed, "commit", "-q", "-m", "chore: base")
    g(seed, "push", "-q", "origin", "HEAD:main")
    g(seed, "checkout", "-q", "-b", branch)
    write(seed, WF, "on: push\nshard: [1, 2, 3]\n")
    g(seed, "commit", "-q", "-am", "feat: three")
    g(seed, "push", "-q", "origin", branch)
    start = g(seed, "rev-parse", "HEAD")
    g(seed, "checkout", "-q", "main")
    write(seed, WF, "on: push\nshard: [1, 2, 4]\n")
    g(seed, "commit", "-q", "-am", "feat: four")
    g(seed, "push", "-q", "origin", "main")
    g(tmp_path, "clone", "-q", "-b", branch, str(origin), str(agent))
    assert subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "merge", "-q", "--no-edit", "origin/main"],
                          cwd=agent, capture_output=True).returncode != 0
    write(agent, WF, "on: push\nshard: [1, 2, 3, 4]\n")
    g(agent, "add", "-A")
    g(agent, "commit", "-q", "--no-edit")
    (work / ".dx-out").mkdir(parents=True)
    g(agent, "bundle", "create", "-q", str(work / ".dx-out" / "work.bundle"), "HEAD")
    g(tmp_path, "clone", "-q", str(origin), str(work / "repo"))
    for p in (work / "repo").iterdir():
        p.rename(work / p.name)
    (work / "repo").rmdir()
    (work / ".dx-out" / "outbox.jsonl").write_text("")
    s = steps.step("autopilot.yml", "applied", job="apply")
    ran = steps.run(s, tmp_path, central=False, stubs={"gh": "echo", "sleep": ""},
                    files={".dx-central/scripts/autopilot.py": FAKE, ".dx-central/scripts/api-commit.py": FAKE},
                    env={"BRANCH": branch, "DEFAULT": "main", "ENGINE": "false", "NUMBER": "9", "PR": "10",
                         "REWORD_OK": "false", "PREPR": "", "GH_TOKEN": "x", "DX_BOT_LOGIN": "dilux-bot[bot]",
                         "DX_BOT_ID": "1", "START": start, "GIT_CONFIG_GLOBAL": "/dev/null"})
    split = [c for c in ran.calls if c[:2] == ["autopilot.py", "workflows-split"]]
    assert split, f"the apply step did not split the round's merge: {ran.calls}"
