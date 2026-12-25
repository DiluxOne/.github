"""#1672: the merge verdict follows a workflow that sets a `run-name`. GitHub
gives such a run's `workflow_run.name` as that title, so merge-verdict.yml
knows the run it follows by `workflow.name`, the workflow's own, which the
title does not change."""
import importlib.util
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows"
sys.path.insert(0, str(ROOT / "scripts"))
ENGINE = "Pull request engine"
HEAD, MAIN = "a" * 40, "b" * 40

spec = importlib.util.spec_from_file_location("pr_run_1672", ROOT / "scripts" / "pr-run.py")
pr_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr_run)


def followed():
    """{name: whether it sets a run-name} of each workflow the verdict follows."""
    text = (WF / "merge-verdict.yml").read_text(encoding="utf-8")
    names = yaml.safe_load(text)[True]["workflow_run"]["workflows"]
    files = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in WF.glob("*.yml")]
    return {d["name"]: "run-name" in d for d in files if d.get("name") in names}


def event(workflow, on, title, run_head):
    """The payload as GitHub sends it: a run-name is the run's `name`."""
    name = title if followed()[workflow] else workflow
    return {"workflow": {"name": workflow},
            "workflow_run": {"name": name, "event": on, "display_title": title, "head_sha": run_head}}


def evaluate(expression, payload):
    """An expression of ==, && and || over `github.event`, as GitHub reads it."""
    def value(m):
        got = payload
        for key in m.group(1).split("."):
            got = got.get(key) if isinstance(got, dict) else None
        return repr(got)
    code = re.sub(r"github\.event\.([a-z_.]+)", value, " ".join(expression.split()))
    return eval(code.replace("&&", " and ").replace("||", " or "), {"__builtins__": {}})  # noqa: S307 (this repository's own workflow)


def verdict(payload):
    """(the job runs, the head it decides on, its concurrency group)."""
    data = yaml.safe_load((WF / "merge-verdict.yml").read_text(encoding="utf-8"))
    job = data["jobs"]["verdict"]
    env = next(s for s in job["steps"] if s.get("id") == "head")["env"]
    read = {k: evaluate(re.fullmatch(r"\$\{\{ (.*) \}\}", v).group(1), payload) for k, v in env.items()}
    group = evaluate(re.search(r"\$\{\{ (.*) \}\}", data["concurrency"]["group"]).group(1), payload)
    return bool(evaluate(job["if"], payload)), pr_run.head_of(read["WORKFLOW"], read["TITLE"], read["RUN_HEAD"]), group


def test_the_engine_sets_a_run_name():
    assert followed()[ENGINE] is True


def test_c1_the_engines_run_is_decided_on_the_pull_requests_head():
    assert verdict(event(ENGINE, "workflow_run", HEAD, MAIN)) == (True, HEAD, HEAD)


def test_c2_an_engines_run_of_no_pull_request_publishes_nothing():
    assert verdict(event(ENGINE, "workflow_run", "not a pull request", MAIN))[1] == ""


@pytest.mark.parametrize("workflow, on", [("Pull request", "pull_request"), ("Pull request edited", "pull_request"),
                                          ("Pull request", "merge_group"), ("Merge queue", "merge_group")])
def test_c3_any_other_run_is_decided_on_its_own_head(workflow, on):
    assert verdict(event(workflow, on, "a title", HEAD)) == (True, HEAD, HEAD)


def test_c3_a_push_is_never_decided():
    assert verdict(event("Pull request", "push", "a title", MAIN))[0] is False
