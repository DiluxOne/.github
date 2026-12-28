"""#1809 C6: the merge queue sync (`sync-repos.py merge-queue`) does not turn
the queue on in a repository while a workflow that runs on `merge_group`
can go over the limit of jobs at once (org.yml `max-jobs-per-run`, a
repos.yml exception), or its count cannot be told: the whole file is
counted, the output names the workflow, and the run ends normally. A queue
that is already on is never turned off for this."""
import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("sync_repos_c6", ROOT / "scripts" / "sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def need(mod, name):
    """MOD's NAME, asserted there: a function this change adds fails the
    test on an assertion where it is missing, not on an AttributeError."""
    assert hasattr(mod, name), f"{mod.__name__} has no `{name}`"
    return getattr(mod, name)


class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


def matrix(n, on="[pull_request, merge_group]"):
    return f"on: {on}\njobs:\n  lint: {{runs-on: x}}\n  m:\n    runs-on: x\n    strategy:\n      matrix:\n        n: [{', '.join(str(i) for i in range(n))}]\n"


RUNTIME = "on: merge_group\njobs:\n  plan: {runs-on: x}\n  m:\n    runs-on: x\n    strategy:\n      matrix: ${{ fromJSON(needs.plan.outputs.m) }}\n"


def sync_queue(monkeypatch, files, conf=None, queue_exists=False):
    sync = load()
    calls = []
    queue = {"id": 5, "name": sync.QUEUE, "source_type": "Repository", "rules": [sync.QUEUE_RULE]}

    def gh(*args, check=True, input_text=None):
        joined = " ".join(args)
        calls.append(joined)
        if joined == "api repos/o/r/contents/.github/workflows":
            return Out(json.dumps([{"name": Path(p).name, "path": p} for p in files]))
        for p in files:
            if joined.startswith(f"api repos/o/r/contents/{p} "):
                return Out(files[p])
        if joined.startswith("api --paginate --slurp repos/o/r/rulesets"):
            return Out(json.dumps([[queue]] if queue_exists else [[]]))
        if joined == "api repos/o/r/rulesets/5":
            return Out(json.dumps(queue))
        if joined.startswith("api --paginate --slurp orgs/o/rulesets"):
            return Out("[[]]")
        if joined.startswith("api -X"):
            return Out("{}")
        if check:
            raise RuntimeError(f"gh {joined}: HTTP 404")
        return Out("", 1, "HTTP 404")
    monkeypatch.setattr(sync, "ORG", "o")
    monkeypatch.setattr(sync, "gh", gh)
    conf = conf or {"repos": {"r": {}}}
    monkeypatch.setattr(sync, "listed", lambda name: conf["repos"].get(name))
    repo = {"name": "r", "visibility": "PUBLIC", "defaultBranchRef": {"name": "main"}}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        got = sync.sync_merge_queue(repo, conf, False)
    return got, out.getvalue(), calls


def created(calls):
    return any(c.startswith("api -X POST repos/o/r/rulesets") for c in calls)


def variable(calls):
    return [c for c in calls if "DX_MERGE_QUEUE" in c and c.startswith("api -X")]


def test_c6_a_merge_group_workflow_over_the_limit_keeps_the_queue_off_and_is_named(monkeypatch):
    files = {".github/workflows/mutations.yml": matrix(150), ".github/workflows/small.yml": matrix(3)}
    got, out, calls = sync_queue(monkeypatch, files)
    assert got is None  # it ends normally
    assert not created(calls), calls
    assert ".github/workflows/mutations.yml" in out and "151" in out and "100" in out, out
    assert "small.yml" not in out
    assert any("value=off" in c for c in variable(calls)), calls


def test_c6_a_merge_group_workflow_whose_count_cannot_be_told_keeps_it_off(monkeypatch):
    got, out, calls = sync_queue(monkeypatch, {".github/workflows/runtime.yml": RUNTIME})
    assert not created(calls), calls
    assert ".github/workflows/runtime.yml" in out and "cannot be told" in out, out


def test_c6_a_big_workflow_that_does_not_run_on_merge_group_does_not_hold_it(monkeypatch):
    files = {".github/workflows/nightly.yml": matrix(500, on="schedule"), ".github/workflows/ci.yml": matrix(3)}
    _, out, calls = sync_queue(monkeypatch, files)
    assert created(calls), out
    assert "nightly.yml" not in out


def test_c6_the_repositorys_own_limit_is_the_one_held_to(monkeypatch):
    conf = {"repos": {"r": {"max-jobs-per-run": 200}}}
    _, out, calls = sync_queue(monkeypatch, {".github/workflows/mutations.yml": matrix(150)}, conf)
    assert created(calls), out


def test_c6_a_queue_already_on_is_never_turned_off_for_this(monkeypatch):
    got, out, calls = sync_queue(monkeypatch, {".github/workflows/mutations.yml": matrix(150)}, queue_exists=True)
    assert got is None
    assert not any(c.startswith("api -X DELETE") for c in calls), calls
    assert not any("value=off" in c for c in variable(calls)), calls


def test_c6_the_pure_hold_counts_the_whole_file():
    sync = load()
    files = {".github/workflows/a.yml": matrix(150), ".github/workflows/b.yml": RUNTIME, ".github/workflows/c.yml": matrix(150, on="push")}
    held = need(sync, "queue_job_blockers")(files, lambda *a: None, 100)
    assert [(p, n) for p, n, _ in held] == [(".github/workflows/a.yml", 151), (".github/workflows/b.yml", None)]
