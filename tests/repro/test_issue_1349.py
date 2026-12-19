"""#1349: Test first refused a pull request with more than 20 tests
(`MAX_TESTS`, the reason `too-many`) and ran none of them, asking to split
it, which no fix round can do. There is no limit now: every test the pull
request adds or changes runs at the base and at the head, spread over
parallel jobs (the plan's `shards`, up to the declaration's `jobs:`), and
one "Test first" verdict comes from all of them (C1, C3). Three tests are
one job, as today (C2). A job that runs out of time leaves the tests it did
not reach `unreached`, neither passed nor failed; the job `again` runs them,
and those it still does not reach fail the check, named, as not run (C4). A
fix whose tests all pass at the base still fails (C5).

Real git repositories for the plan; the results of the jobs as the
workflow's artifacts carry them. Every lookup of what is new goes through
getattr or .get, so that at the base each test fails on an assertion."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TF = load("test_first_1349", "test-first.py")


def policy(jobs=None, minutes=2):
    return ("repro:\n  ways:\n    py:\n      layer: logic\n      test: tests/repro/test_issue_{n}.py\n"
            f"      run: python3 {{test}}\n      junit: build/j.xml\n      minutes: {minutes}\n"
            "test-first:\n  setup: []\n" + (f"  jobs: {jobs}\n" if jobs is not None else "") +
            "  tests:\n    - paths: ['tests/**/test_*.py']\n      way: py\n")


class Repo:
    def __init__(self, path):
        self.path = path
        path.mkdir()
        self.git("init", "-q", ".")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.path, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files, message):
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
                 "commit", "-qm", message)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("REPO", "Acme/none-such")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    return Repo(tmp_path / "repo")


def planned(repo, count, jobs=None, folders=1):
    base = repo.commit({".github/review-policy.yml": policy(jobs), "src/a.txt": "old\n"}, "chore: base")
    files = {f"tests/f{i % folders}/test_{i:03d}.py": "assert True\n" for i in range(count)}
    head = repo.commit({"src/a.txt": "new\n", **files}, "fix: many tests")
    return TF.plan(str(repo.path), str(ROOT), "fix: many tests", base, head, "none-such", 7), sorted(files)


def in_shards(plan):
    return [t["test"] for s in plan.get("shards") or [] for t in s["tests"]]


def results_of(paths, proving=()):
    return [{"test": p, "base": "reproduced" if p in proving else "passed", "head": "passed"} for p in paths]


# C1: 61 tests all run, and the verdict comes from them.

def test_c1_a_pull_request_with_61_tests_is_planned_whole_spread_over_shards(repo):
    plan, paths = planned(repo, 61, jobs=6)
    assert plan["result"] == "run", plan["message"]
    assert plan.get("reason") != "too-many"
    assert not hasattr(TF, "MAX_TESTS"), "the limit on the number of tests is still there"
    assert sorted(in_shards(plan)) == paths, "every test is in one shard, once"
    assert 1 < len(plan.get("shards") or []) <= 6
    assert [s["id"] for s in plan["shards"]] == list(range(len(plan["shards"])))


def test_c1_the_verdict_is_given_from_61_results():
    paths = [f"tests/f/test_{i:03d}.py" for i in range(61)]
    ok, message = TF.verdict("fix", results_of(paths, proving={paths[40]}))
    assert ok, message
    assert f"`{paths[40]}` fails at the base and passes at the head" in message
    ok, message = TF.verdict("fix", results_of(paths, proving={paths[40]})[:-1] + [{"test": paths[-1], "base": "passed", "head": "reproduced"}])
    assert not ok and f"`{paths[-1]}` does not pass at the head" in message


def test_c1_the_testing_document_no_longer_asks_to_split():
    text = (ROOT / "docs" / "testing-and-quality.md").read_text(encoding="utf-8")
    assert "asked to split" not in text
    assert "too-many" not in (ROOT / "scripts" / "test-first.py").read_text(encoding="utf-8")


# C2: three tests are one job, as today.

def test_c2_three_tests_of_one_way_are_one_shard(repo):
    plan, paths = planned(repo, 3, jobs=6)
    assert plan["result"] == "run", plan["message"]
    assert [[t["test"] for t in s["tests"]] for s in plan.get("shards") or []] == [paths]


def test_c2_without_jobs_the_tests_run_in_one_job(repo):
    plan, paths = planned(repo, 30)
    assert plan["result"] == "run", plan["message"]
    assert len(plan.get("shards") or []) == 1 and plan.get("jobs") == 1


def test_c2_the_split_keeps_a_folder_together_and_is_the_same_every_run():
    tests = [{"test": f"tests/{d}/test_{i}.py", "way": "py", "spec": {"minutes": 2}} for d in ("a", "b") for i in range(3)]
    split = getattr(TF, "shards", lambda *a, **k: [])(tests[::-1], 6, budget=12)
    assert [[t["test"] for t in s["tests"]] for s in split] == [[t["test"] for t in tests[:3]], [t["test"] for t in tests[3:]]]
    assert split == TF.shards(tests, 6, budget=12)


@pytest.mark.parametrize("jobs", [0, 21, True, "3"])
def test_c2_the_cap_is_an_integer_from_1_to_20(jobs):
    decl = TF.merged({"setup": [], "tests": [{"paths": ["t/*.py"], "way": "py"}], "jobs": jobs})
    assert any(p.startswith("test-first.jobs:") for p in TF.problems(decl, {"py": {}}))


@pytest.mark.parametrize("kind", sorted(p.parent.name for p in (ROOT / "kinds").glob("*/pack.yml")))
def test_c2_every_pack_that_declares_test_first_caps_its_jobs(kind):
    import yaml
    pack = yaml.safe_load((ROOT / "kinds" / kind / "pack.yml").read_text(encoding="utf-8"))
    if "test-first" in pack:
        assert isinstance(pack["test-first"].get("jobs"), int) and 1 <= pack["test-first"]["jobs"] <= 20, kind


# C3: one check, today's name, one verdict from every job.

def shard_files(tmp_path, docs):
    d = tmp_path / "results"
    d.mkdir()
    for i, doc in enumerate(docs):
        (d / f"results-{i}.json").write_text(json.dumps(doc), encoding="utf-8")
    return d


def gather(tmp_path, tests, docs, kind="fix"):
    env = {**os.environ, "TESTS": json.dumps([{"test": p, "way": "py", "spec": {"minutes": 2}} for p in tests]), "TYPE": kind,
           "RESULTS_DIR": str(shard_files(tmp_path, docs)), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md")}
    env.pop("GITHUB_OUTPUT", None)
    return subprocess.run(["python3", str(ROOT / "scripts" / "test-first.py"), "gather"], env=env, capture_output=True, text=True)


def test_c3_the_results_of_several_shards_merge_into_one_verdict():
    paths = [f"tests/f/test_{i}.py" for i in range(6)]
    docs = [{"results": results_of(paths[:3], proving={paths[1]}), "unreached": []}, {"results": results_of(paths[3:]), "unreached": []}]
    merged = getattr(TF, "gathered", lambda *a: ([], paths))(paths, docs)
    assert merged == (results_of(paths, proving={paths[1]}), [])
    docs[1]["results"][2]["head"] = "reproduced"
    results, unreached = TF.gathered(paths, docs)
    ok, message = TF.verdict("fix", results, unreached)
    assert not ok and f"`{paths[5]}` does not pass at the head" in message


def test_c3_the_cli_gives_one_verdict_from_every_shards_file(tmp_path):
    paths = [f"tests/f/test_{i}.py" for i in range(4)]
    good = [{"ok": True, "results": results_of(paths[:2], proving={paths[0]}), "unreached": []},
            {"ok": True, "results": results_of(paths[2:]), "unreached": []}]
    (tmp_path / "a").mkdir()
    done = gather(tmp_path / "a", paths, good)
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"`{paths[0]}` fails at the base and passes at the head" in (tmp_path / "a" / "summary.md").read_text(encoding="utf-8")
    bad = [good[0], {"ok": False, "results": [results_of(paths[2:3])[0], {"test": paths[3], "base": "passed", "head": "broken"}], "unreached": []}]
    (tmp_path / "b").mkdir()
    done = gather(tmp_path / "b", paths, bad)
    assert done.returncode == 1 and f"`{paths[3]}` does not pass at the head" in done.stdout


def test_c3_the_workflow_runs_the_shards_in_parallel_and_one_job_named_test_first_needs_every_job():
    import yaml
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "test-first.yml").read_text(encoding="utf-8"))["jobs"]
    assert [k for k, j in jobs.items() if j.get("name") == "Test first"] == ["verdict"]
    run = jobs["run"]
    assert "strategy" in run, "the tests run in one job"
    assert run["strategy"]["fail-fast"] is False
    assert run["strategy"]["matrix"]["shard"] == "${{ fromJSON(needs.plan.outputs.shards) }}"
    assert set(jobs["verdict"]["needs"]) == set(jobs) - {"verdict"}
    assert jobs["verdict"]["permissions"] == {}


# C4: a job that runs out of time; what it did not reach runs again.

def entries(paths, minutes=2):
    return [{"test": p, "way": "py", "sandbox": "", "spec": {"minutes": minutes}} for p in paths]


def test_c4_a_run_past_its_deadline_leaves_the_rest_unreached_neither_passed_nor_failed(monkeypatch, tmp_path):
    import time
    paths = [f"tests/f/test_{i}.py" for i in range(4)]
    ran = []
    monkeypatch.setattr(TF, "changed", lambda *a: list(paths))
    monkeypatch.setattr(TF, "run_one", lambda root, central, test, *a, **k: ran.append(test["test"]) or "passed")
    reaching = getattr(TF, "run_reaching", None)
    assert callable(reaching), "test-first.py has no run that keeps to a deadline"
    saved = tmp_path / "results.json"
    ok, message, results, unreached = reaching(str(tmp_path), str(ROOT), entries(paths, minutes=5), "fix", "b", "h",
                                               deadline=time.time() + 5 * 60, saved=str(saved))
    # The job's first test always starts; each next one only if its way's
    # minutes, at the base and at the head, still fit.
    assert [r["test"] for r in results] == paths[:1] and unreached == paths[1:]
    assert set(ran) == set(paths[:1])
    assert not ok and all(f"`{p}`" in message for p in paths[1:]) and "did not run" in message
    assert json.loads(saved.read_text(encoding="utf-8"))["unreached"] == paths[1:]


def test_c4_still_unreached_the_verdict_fails_naming_them_and_saying_they_did_not_run():
    import inspect
    assert "unreached" in inspect.signature(TF.verdict).parameters, "the verdict knows no test that did not run"
    paths = [f"tests/f/test_{i}.py" for i in range(3)]
    ok, message = TF.verdict("fix", results_of(paths[:1], proving={paths[0]}), paths[1:])
    assert not ok
    assert f"`{paths[1]}`, `{paths[2]}` did not run" in message
    assert "neither as passed nor as failed" in message


def test_c4_again_plans_the_tests_no_job_reached_and_the_check_names_those_still_unreached(tmp_path):
    paths = [f"tests/f/test_{i}.py" for i in range(5)]
    folder = shard_files(tmp_path, [{"results": results_of(paths[:2]), "unreached": paths[2:4]}])  # a job lost: paths[4]
    out = tmp_path / "out.txt"
    env = {**os.environ, "TESTS": json.dumps(entries(paths)), "JOBS": "3", "RESULTS_DIR": str(folder), "GITHUB_OUTPUT": str(out)}
    done = subprocess.run(["python3", str(ROOT / "scripts" / "test-first.py"), "again"], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    said = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines() if "=" in line)
    assert said.get("count") == "3"
    assert sorted(t["test"] for s in json.loads(said["shards"]) for t in s["tests"]) == paths[2:]
    (tmp_path / "g").mkdir()
    done = gather(tmp_path / "g", paths, [{"results": results_of(paths[:2], proving={paths[0]}) + results_of(paths[2:4])}])
    assert done.returncode == 1 and f"`{paths[4]}` did not run" in done.stdout


def test_c4_the_workflow_runs_the_unreached_again_once_and_gathers_both_passes():
    import yaml
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "test-first.yml").read_text(encoding="utf-8"))["jobs"]
    assert "again" in jobs and "left" in jobs, "no job runs again the tests no job reached"
    again = jobs["again"]
    assert again["strategy"]["matrix"]["shard"] == "${{ fromJSON(needs.left.outputs.shards) }}"
    assert again["strategy"]["fail-fast"] is False and again["timeout-minutes"] == jobs["run"]["timeout-minutes"] == TF.JOB_MINUTES
    assert "left" in again["needs"] and "again" in jobs["gather"]["needs"] and "left" in jobs["gather"]["needs"]
    for job in ("run", "again"):
        step = next(s for s in jobs[job]["steps"] if s.get("name") == "Each test at the base and at the head")
        assert "STARTED" in step["env"], job
    assert "again" not in jobs["left"]["needs"], "again runs once, never in a loop"


def test_c4_a_cancelled_run_starts_no_tests_again():
    # always() is true in a cancelled run too: `left` and `again` would read
    # every test as unreached and start the whole suite again after the
    # cancel. They run on !cancelled(); a job out of time is not a cancelled
    # run, so its unreached tests still run again. gather and verdict keep
    # always(), cheap, so the check still reports red.
    import yaml
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "test-first.yml").read_text(encoding="utf-8"))["jobs"]
    for job in ("left", "again"):
        cond = jobs[job]["if"]
        assert "always()" not in cond and cond.startswith("${{ !cancelled() && "), (job, cond)
    for job in ("gather", "verdict"):
        assert jobs[job]["if"].startswith("always()"), job


# C5: a fix whose tests all pass at the base fails, as today.

def test_c5_a_fix_whose_tests_all_pass_at_the_base_across_shards_fails(tmp_path):
    paths = [f"tests/f/test_{i}.py" for i in range(30)]
    docs = [{"ok": True, "results": results_of(paths[:15]), "unreached": []}, {"ok": True, "results": results_of(paths[15:]), "unreached": []}]
    done = gather(tmp_path, paths, docs)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "The test does not show the bug" in done.stdout
    (tmp_path / "feat").mkdir()
    done = gather(tmp_path / "feat", paths, docs, kind="feat")
    assert done.returncode == 1 and "A test that fails before the change is missing" in done.stdout


def test_c3_one_job_of_several_never_fails_on_its_part_alone(repo, tmp_path):
    """A shard's tests may all pass at the base while the one that fails
    there is another job's: a red job of its own would be a failed
    "test-first /" job the fix round reads, under a green check."""
    base = repo.commit({".github/review-policy.yml": policy(), "src/a.txt": "old\n"}, "chore: base")
    head = repo.commit({"src/a.txt": "new\n"}, "fix: x")
    env = {**os.environ, "DIR": str(repo.path), "CENTRAL": str(ROOT), "TESTS": "[]", "TYPE": "fix", "BASE": base, "HEAD": head,
           "RESULTS_FILE": str(tmp_path / "r.json")}
    env.pop("GITHUB_STEP_SUMMARY", None)
    alone = subprocess.run(["python3", str(ROOT / "scripts" / "test-first.py"), "run"], env=env, capture_output=True, text=True)
    assert alone.returncode == 1
    part = subprocess.run(["python3", str(ROOT / "scripts" / "test-first.py"), "run"], env={**env, "GATHERED": "1"}, capture_output=True, text=True)
    assert part.returncode == 0 and "the verdict comes from every job's results" in part.stdout
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["results"] == []
    import yaml
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "test-first.yml").read_text(encoding="utf-8"))["jobs"]
    for job in ("run", "again"):
        step = next(s for s in jobs[job]["steps"] if s.get("name") == "Each test at the base and at the head")
        assert step["env"].get("GATHERED") == "1", job
