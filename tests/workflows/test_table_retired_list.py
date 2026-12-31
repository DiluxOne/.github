"""tests/table/retired.yml says what the table of the next step (#1984) takes
the place of (#2027): the ten passes the maintainer named, each a real
command, step and function of the sweep, and every board key by which they
remember that something was tried at a head or an engine version. A key that
says why something waits is not one."""
import ast
import importlib.util
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LIST = ROOT / "tests/table/retired.yml"
TEN = ["decision-rerun", "engine-stops", "infra-rerun", "infra-retry", "limit-stops", "model-limited", "pr-rate-limited", "rate-limited",
       "required-start", "setup-rerun"]
# Keys the ten write that name a head, a version or a retry and are no memory
# of a try, each with what it says.
WHY_IT_WAITS = {
    "rate_limited_head": "the head whose job waits for GitHub's API rate limit",
    "required_unstarted_head": "the head at which a required workflow did not start: a person finds why",
    "stop_head": "the head of the stop itself (record_stop)",
    "stop_ref": "the engine the stop itself was made under (record_stop)",
    "red_checks_head": "the head whose red checks the next round reads",
    "run_attempt": "the attempt of a run, as GitHub's API names it: no key of a board",
}


def retired():
    assert LIST.exists(), "tests/table/retired.yml is not there: nothing says what the table takes the place of"
    return yaml.safe_load(LIST.read_text(encoding="utf-8"))


def autopilot():
    return ast.parse((ROOT / "scripts/autopilot.py").read_text(encoding="utf-8"))


def named(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def test_the_passes_are_the_ten_the_maintainer_named():
    listed = retired()
    assert set(listed) == {"passes", "fields"}
    assert sorted(p["sweep"] for p in listed["passes"]) == TEN
    assert all(set(p) == {"sweep", "step", "function"} for p in listed["passes"])
    assert len(set(listed["fields"])) == len(listed["fields"])


def test_each_pass_is_a_command_a_step_and_a_function_that_exist():
    steps = {}
    for job in yaml.safe_load((ROOT / ".github/workflows/autopilot-sweep.yml").read_text(encoding="utf-8"))["jobs"].values():
        for step in job.get("steps") or []:
            for command in re.findall(r"autopilot\.py sweep ([a-z-]+)", str(step.get("run") or "")):
                steps.setdefault(command, set()).add(step.get("name"))
    tree = autopilot()
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    branches = {}
    for node in ast.walk(main):
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and isinstance(node.test.comparators[0], ast.List):
            words = [getattr(e, "value", None) for e in node.test.comparators[0].elts]
            if words[:1] == ["sweep"] and len(words) == 2:
                branches[words[1]] = set().union(*(named(n) for n in node.body))
    for one in retired()["passes"]:
        assert steps.get(one["sweep"]) == {one["step"]}, one
        assert one["function"] in branches.get(one["sweep"], ()), f"`sweep {one['sweep']}` does not call {one['function']}"
    shared = sorted(p["sweep"] for p in retired()["passes"] if p["step"] == "Bring each one in step")
    assert shared == ["infra-rerun", "infra-retry", "rate-limited"]


def reached(tree, roots):
    """The functions and the tables of the module that ROOTS use, and what
    those use."""
    there = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            there.update({n.id: node for target in node.targets for n in ast.walk(target) if isinstance(n, ast.Name)})
    found, todo = {}, list(roots)
    while todo:
        name = todo.pop()
        if name not in found:
            found[name] = there[name]
            todo += [n for n in named(there[name]) if n in there]
    return list(found.values())


def test_the_fields_are_the_keys_the_ten_remember_a_try_by():
    spec = importlib.util.spec_from_file_location("facts_boundary", ROOT / "scripts/facts-boundary.py")
    listed = retired()
    assert (ROOT / "scripts/facts-boundary.py").exists(), "nothing tells which keys remember a try"
    boundary = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(boundary)
    tree = autopilot()
    code = reached(tree, [p["function"] for p in listed["passes"]])
    written = {key for key, line in boundary.python_keys((ROOT / "scripts/autopilot.py").read_text(encoding="utf-8"))
               if any(node.lineno <= line <= node.end_lineno for node in code)}
    assert set(listed["fields"]) <= written, f"no pass writes {sorted(set(listed['fields']) - written)}"
    assert written - set(listed["fields"]) == set(WHY_IT_WAITS), "a key the ten write is a memory of a try, or says why something waits: name it as one or the other"
    # What the maintainer's answer leaves out by name.
    assert not {"rate_limited", "model_limited", "infra_rerun", "infra_retry", "infra_retries"} & set(listed["fields"])
