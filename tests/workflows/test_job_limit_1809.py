"""#1809: the most jobs one workflow run may have at once.

C5: a workflow whose jobs can add up to more jobs at once than the limit,
or with a matrix computed at run time and no `max-parallel`, is reported
by the daily check (`sync-repos.py check`, its `drift()`) with the
workflow, the number when it can be told, and the limit.

The count (scripts/run-jobs.py) is per workflow file, its worst case with
`needs` ignored: the sum over its jobs of the size of the job's matrix
(its static values, `include` and `exclude` applied), or `max-parallel`
when lower; a job with no matrix counts 1; a matrix from `fromJSON` counts
as its `max-parallel`; a job that calls a reusable workflow counts as that
workflow's own jobs, read at the ref it names; one that cannot be read
makes it "cannot be told"."""
import importlib.util
import inspect
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def jobs():
    assert (ROOT / "scripts" / "run-jobs.py").is_file(), "there is no scripts/run-jobs.py"
    return load("run_jobs_1809", "run-jobs.py")


def need(mod, name):
    """MOD's NAME, asserted there: a function this change adds fails the
    test on an assertion where it is missing, not on an AttributeError."""
    assert hasattr(mod, name), f"{mod.__name__} has no `{name}`"
    return getattr(mod, name)


def nothing(repo, path, ref):
    return None


def count(text, read=nothing):
    return need(jobs(), "count")(text, read)


def test_c5_a_job_with_no_matrix_counts_one_and_needs_is_ignored():
    text = "on: push\njobs:\n  a: {runs-on: x}\n  b: {runs-on: x, needs: a}\n  c: {runs-on: x, needs: [a, b]}\n"
    assert count(text)[0] == 3


def test_c5_a_static_matrix_counts_its_combinations_with_include_and_exclude():
    text = """
on: push
jobs:
  suite:
    runs-on: x
    strategy:
      matrix:
        os: [ubuntu, macos, windows]
        py: ["3.11", "3.12"]
        exclude:
          - {os: windows, py: "3.11"}
        include:
          - {os: ubuntu, py: "3.12", extra: yes}
          - {os: freebsd, py: "3.12"}
  lint: {runs-on: x}
"""
    # 3 x 2 = 6, one excluded = 5; the first include joins a combination,
    # the second is a new one: 6; and lint: 7.
    assert count(text)[0] == 7


def test_c5_max_parallel_lower_than_the_matrix_counts():
    text = "on: push\njobs:\n  m:\n    runs-on: x\n    strategy:\n      max-parallel: 4\n      matrix:\n        n: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]\n"
    assert count(text)[0] == 4
    text = text.replace("max-parallel: 4", "max-parallel: 40")
    assert count(text)[0] == 10


def test_c5_a_matrix_from_fromjson_counts_as_its_max_parallel_or_cannot_be_told():
    text = "on: push\njobs:\n  m:\n    runs-on: x\n    strategy:\n      max-parallel: 20\n      matrix: ${{ fromJSON(needs.plan.outputs.m) }}\n  plan: {runs-on: x}\n"
    assert count(text)[0] == 21
    n, why = count(text.replace("      max-parallel: 20\n", ""))
    assert n is None and "`m`" in why
    # One value of it computed at run time is the same.
    text = "on: push\njobs:\n  m:\n    runs-on: x\n    strategy:\n      matrix:\n        os: [a, b]\n        mutant: ${{ fromJSON(needs.plan.outputs.ids) }}\n"
    assert count(text)[0] is None


def test_c5_a_reusable_workflow_counts_as_its_own_jobs_read_at_its_ref():
    called = "on: workflow_call\njobs:\n  x:\n    runs-on: y\n    strategy:\n      matrix:\n        k: [1, 2, 3]\n  z: {runs-on: y}\n"
    seen = []

    def read(repo, path, ref):
        seen.append((repo, path, ref))
        return called
    text = ("on: push\njobs:\n  local: {uses: ./.github/workflows/called.yml}\n"
            "  remote:\n    strategy:\n      matrix:\n        v: [a, b]\n    uses: acme/tools/.github/workflows/called.yml@v3\n")
    assert count(text, read)[0] == 4 + 2 * 4
    assert (None, ".github/workflows/called.yml", None) in seen
    assert ("acme/tools", ".github/workflows/called.yml", "v3") in seen


def test_c5_a_reusable_workflow_that_cannot_be_read_cannot_be_told():
    n, why = count("on: push\njobs:\n  c: {uses: acme/private/.github/workflows/x.yml@main}\n")
    assert n is None and "`c`" in why


def test_c5_a_cycle_of_calls_cannot_be_told():
    loop = "on: workflow_call\njobs:\n  again: {uses: ./.github/workflows/loop.yml}\n"
    assert count(loop, lambda repo, path, ref: loop)[0] is None


def test_c5_the_script_carries_its_test():
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "run-jobs.py"), "--test"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    flow = (ROOT / ".github" / "workflows" / "pull-request.yml").read_text(encoding="utf-8")
    assert "python3 scripts/run-jobs.py --test" in flow


# The daily check's lines.

class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


BIG = "on: [pull_request, push]\njobs:\n  mutants:\n    runs-on: x\n    strategy:\n      matrix:\n        n: [" + ", ".join(str(i) for i in range(120)) + "]\n  lint: {runs-on: x}\n"
RUNTIME = "on: pull_request\njobs:\n  plan: {runs-on: x}\n  m:\n    runs-on: x\n    strategy:\n      matrix: ${{ fromJSON(needs.plan.outputs.m) }}\n"
SMALL = "on: pull_request\njobs:\n  a: {runs-on: x}\n"


def test_c5_the_lines_name_the_workflow_the_number_and_the_limit():
    sync = load("sync_repos_c5", "sync-repos.py")
    files = {".github/workflows/big.yml": BIG, ".github/workflows/runtime.yml": RUNTIME, ".github/workflows/small.yml": SMALL}
    lines = need(sync, "job_lines")(files, nothing, 100)
    assert len(lines) == 2, lines
    big = next(l for l in lines if "big.yml" in l)
    assert "`.github/workflows/big.yml`" in big and "121" in big and "100" in big and "max-jobs-per-run" in big
    runtime = next(l for l in lines if "runtime.yml" in l)
    assert "cannot be told" in runtime and "100" in runtime and "`m`" in runtime


def whole_drift(monkeypatch, files, conf, org_conf=None):
    sync = load("sync_repos_c5w", "sync-repos.py")

    def gh(*args, check=True, input_text=None):
        joined = " ".join(args)
        if joined == "api repos/o/r/contents/.github/workflows":
            return Out(json.dumps([{"name": Path(p).name, "path": p} for p in files]))
        for p in files:
            if joined.startswith(f"api repos/o/r/contents/{p} "):
                return Out(files[p])
        if args[:2] == ("label", "list"):
            return Out("[]")
        if joined == "api repos/o/r":
            return Out("{}")
        if "rules/branches/" in joined:
            return Out(json.dumps([[{"type": "merge_queue"}]]))
        if joined.startswith("api --paginate --slurp repos/o/r/rulesets"):
            return Out("[[]]")
        if check:
            raise RuntimeError(f"gh {joined}: HTTP 404")
        return Out("", 1, "HTTP 404")
    monkeypatch.setattr(sync, "ORG", "o")
    monkeypatch.setattr(sync, "gh", gh)
    monkeypatch.setattr(sync, "listed", lambda name: conf["repos"].get(name))
    if org_conf is not None:
        loaded = sys.modules["org"].load()
        monkeypatch.setattr(sys.modules["org"], "load", lambda *a, **k: {**loaded, **org_conf})
    repo = {"name": "r", "visibility": "PUBLIC", "defaultBranchRef": {"name": "main"}}
    return sync, sync.drift(repo, conf, [], "", current=7)


def test_c5_drift_reports_a_workflow_over_the_organisations_limit(monkeypatch):
    conf = {"repos": {"r": {"pre-pr": False}}}
    files = {".github/workflows/big.yml": BIG, ".github/workflows/small.yml": SMALL}
    sync, found = whole_drift(monkeypatch, files, conf)
    over = [l for l in found if "max-jobs-per-run" in l]
    assert len(over) == 1 and "big.yml" in over[0] and "121" in over[0] and "100" in over[0], found
    assert "job_lines(" in inspect.getsource(sync.drift)


def test_c5_the_organisations_limit_is_org_yml_100():
    import yaml
    data = yaml.safe_load((ROOT / "org.yml").read_text(encoding="utf-8"))
    assert data.get("max-jobs-per-run") == 100
    sync = load("sync_repos_c5l", "sync-repos.py")
    assert need(sync, "job_limit")("anything", {"repos": {"anything": {}}}, data) == 100


# C7: a repository's exception in repos.yml wins over org.yml's limit.

def test_c7_drift_holds_a_repository_to_its_own_limit(monkeypatch):
    files = {".github/workflows/big.yml": BIG}
    conf = {"repos": {"r": {"pre-pr": False, "max-jobs-per-run": 150}}}
    _, found = whole_drift(monkeypatch, files, conf)
    assert not any("max-jobs-per-run" in l for l in found), found
    conf = {"repos": {"r": {"pre-pr": False, "max-jobs-per-run": 50}}}
    small = "on: push\njobs:\n  m:\n    runs-on: x\n    strategy:\n      matrix:\n        n: [" + ", ".join(str(i) for i in range(60)) + "]\n"
    _, found = whole_drift(monkeypatch, {".github/workflows/mid.yml": small}, conf)
    over = [l for l in found if "max-jobs-per-run" in l]
    assert len(over) == 1 and "60" in over[0] and "limit of 50" in over[0], found


def test_c7_the_exception_wins_over_org_yml():
    sync = load("sync_repos_c7", "sync-repos.py")
    job_limit = need(sync, "job_limit")
    assert job_limit("r", {"repos": {"r": {"max-jobs-per-run": 150}}}, {"max-jobs-per-run": 100}) == 150
    assert job_limit("r", {"repos": {"r": {}}}, {"max-jobs-per-run": 100}) == 100


def test_c7_dilux_agentic_workflow_says_150():
    import yaml
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    assert conf["repos"]["dilux-agentic-workflow"].get("max-jobs-per-run") == 150


def test_c7_repos_config_takes_a_positive_whole_number_and_refuses_the_rest():
    mod = load("repos_config_c7", "repos-config.py")
    kinds, systems = mod.dirs(str(ROOT / "kinds")), mod.dirs(str(ROOT / "design-systems"))

    def problems(entry):
        return [p for p in mod.problems({"repos": {"b": {"kinds": [], **entry}}}, kinds, systems) if "max-jobs-per-run" in p]
    assert problems({"max-jobs-per-run": 150}) == []
    assert problems({}) == []
    for bad in (0, -1, "150", True, 1.5):
        assert problems({"max-jobs-per-run": bad}) == ["repos.b.max-jobs-per-run: a positive whole number"], bad
