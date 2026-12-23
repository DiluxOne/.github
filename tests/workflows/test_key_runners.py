"""#1529 C7: a job that holds an App's key never runs on a self-hosted runner.

A key is an App's private key (`secrets.<NAME>_PRIVATE_KEY`: dilux-bot's,
dilux-gate's, dilux-release's, the security App's). A job that names one
runs on GitHub's fresh runners, never on the organisation's VM
(`DX_RUNNER_HEAVY`, `self-hosted`), where an earlier job of any private
repository may have left something behind or reached the Docker socket.
`scripts/runner-route.py check` (the actionlint job) holds it for every job
it reads, and its line says why.

The workflows are read with yaml.safe_load; the route's check is run on
fixtures."""
import importlib.util
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github/workflows").glob("*.yml"))
KEY = re.compile(r"secrets\.[A-Z0-9_]+_PRIVATE_KEY\b")
HOSTED = re.compile(r"^(ubuntu|windows|macos)-[a-z0-9.]+$")


def route():
    spec = importlib.util.spec_from_file_location("runner_route", ROOT / "scripts/runner-route.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def key_jobs():
    for path in WORKFLOWS:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, job in (data.get("jobs") or {}).items():
            if "uses" in job:
                continue
            if KEY.search(yaml.safe_dump(job, width=10**6)):
                yield path.name, name, job.get("runs-on")


def test_some_job_holds_a_key():
    found = list(key_jobs())
    assert any(w == "merge-verdict.yml" for w, _, _ in found), found
    assert any(w == "claude-review.yml" for w, _, _ in found), found


def test_every_job_that_holds_a_key_runs_on_github_s_runners():
    wrong = [f"{w}: {j}: runs-on {r!r}" for w, j, r in key_jobs()
             if not isinstance(r, str) or not HOSTED.match(r.strip())]
    assert not wrong, "jobs that hold a key and may run on a self-hosted runner:\n" + "\n".join(wrong)


def test_the_route_check_refuses_a_key_on_the_vm():
    rr = route()
    heavy = rr.expression()
    shared = ("on:\n  workflow_call:\njobs:\n  a:\n    runs-on: " + heavy + "\n    steps:\n"
              "      - run: echo\n        env:\n          K: ${{ secrets.DILUX_BOT_PRIVATE_KEY }}\n")
    said = rr.problems("x.yml", shared)
    assert said and "#1529" in said[0], said
    # The same job with no key keeps the runner choice.
    assert rr.problems("x.yml", shared.replace("secrets.DILUX_BOT_PRIVATE_KEY", "github.token")) == []
    # On GitHub's runner, said on its line, it passes.
    fresh = shared.replace(heavy, "ubuntu-latest # fresh: it holds a key (#1529)")
    assert rr.problems("x.yml", fresh) == [], rr.problems("x.yml", fresh)


def test_the_route_check_reads_a_workflow_that_is_not_shared_too():
    rr = route()
    own = ("on:\n  push:\njobs:\n  a:\n    runs-on: [self-hosted, linux]\n    steps:\n"
           "      - run: echo\n        env:\n          K: ${{ secrets.DX_GATE_PRIVATE_KEY }}\n")
    assert rr.problems("x.yml", own), "a key on a self-hosted label in a workflow of this repository alone"


def test_the_route_check_passes_on_the_repository():
    rr = route()
    found = [p for path in WORKFLOWS for p in rr.problems(str(path), path.read_text(encoding="utf-8"))]
    assert not found, found
