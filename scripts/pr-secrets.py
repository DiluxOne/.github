#!/usr/bin/env python3
"""No secret in a workflow whose YAML is the pull request's own (#1610, C7).

A workflow of this repository that starts on `pull_request` runs the YAML of
the pull request's branch, so a secret it names is handed to code the pull
request wrote. Every job that needs one runs in pull-request-engine.yml, on
`workflow_run`, from main's files. This check keeps it so.

  pr-secrets.py check [--dir DIR]   reads every workflow of DIR
                                    (.github/workflows by default). For each
                                    one whose `on:` includes `pull_request`,
                                    it fails naming the file and the job for
                                    any job with `secrets: inherit`, a
                                    `secrets:` map, or a `secrets.` (or
                                    `secrets[`) expression anywhere in it,
                                    and for a `secrets.` in the workflow's
                                    own `env:`. A workflow with a key twice in
                                    one mapping fails too, whatever its `on`:
                                    GitHub rejects it, and a plain YAML
                                    loader keeps the last copy in silence.
  pr-secrets.py --test              its self-test

NOT_YET below is the list of the jobs it does not hold yet, each with its
reason. It only shrinks (tests/workflows/test_pr_secrets_1610.py): any other
job, or a new workflow, fails; and a listed job that no longer holds a
secret fails too, until it leaves the list. An entry is not a safe job: it
says why the job is not moved yet, not that it receives nothing.

The workflow-level `on` of a reusable file (`workflow_call` only) is out of
its reach by design: such a file runs with what its caller passes.
"""
import os
import re
import sys
import tempfile
from pathlib import Path

import yaml

DEFAULT_DIR = Path(__file__).resolve().parents[1] / ".github/workflows"

_ISSUES = ("issues.yml runs on `pull_request` only for claim, waiting and autopilot-sweep; "
           "this job's `if` runs it on issues, comments or the schedule, never on a pull request, "
           "but the YAML that decides it is the pull request's own")
_SAME_REPO = ("it does receive a secret on a same-repository pull request today "
              "(a fork's gets none): its own issue moves it out of `pull_request` (#1610's finding)")
_ORG = ("the products' pipeline: the organisation's ruleset runs it from this repository's `v7` "
        "in the other repositories, and its `if` skips it in DiluxOne/.github; out of #1610's scope")

NOT_YET = {
    ("issues.yml", "triage"): _ISSUES,
    ("issues.yml", "repro"): _ISSUES,
    ("issues.yml", "repro-triaged"): _ISSUES,
    ("issues.yml", "accepted"): _ISSUES,
    ("issues.yml", "claim"): "issues.yml's claim on a pull request's opening or close: " + _SAME_REPO,
    ("issues.yml", "waiting"): "issues.yml's waiting view of the issues a pull request closes: " + _SAME_REPO,
    ("issues.yml", "autopilot-sweep"): "issues.yml's sweep when a pull request closes or merges: " + _SAME_REPO,
    ("org-pull-request.yml", "assignee"): _ORG,
    ("org-pull-request.yml", "wake-vm"): _ORG,
    ("org-pull-request.yml", "review"): _ORG,
    ("org-pull-request.yml", "auto-merge"): _ORG,
    ("org-pull-request.yml", "waiting"): _ORG,
    ("org-pull-request.yml", "screenshots"): _ORG,
    ("org-pull-request.yml", "autopilot-fix"): _ORG,
    ("org-pull-request.yml", "autopilot-queue"): _ORG,
    ("runner-image.yml", "build"): (
        "the runner image's build: its App token step is skipped on a pull request (its `if`), "
        "but the YAML that decides it is the pull request's own; not moved by #1610"),
}

class UniqueKeyLoader(yaml.SafeLoader):
    """A safe loader that refuses a key twice in one mapping, as GitHub does."""


def _unique_mapping(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                None, None, f"key `{key}` is duplicated (line {key_node.start_mark.line + 1})", key_node.start_mark)
        seen.add(key)
    return loader.construct_mapping(node, deep=deep)


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def load(text):
    """TEXT as YAML; a key twice in one mapping is an error."""
    return yaml.load(text, Loader=UniqueKeyLoader)


SECRET_REF = re.compile(r"(?<![\w./-])secrets\s*(?:\.\s*([A-Za-z_][A-Za-z0-9_]*)|\[\s*['\"]([^'\"]+)['\"]\s*\])")


def on_of(doc):
    on = doc.get(True, doc.get("on")) if isinstance(doc, dict) else None
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {e: None for e in on}
    return on if isinstance(on, dict) else {}


def refs(value):
    """The secrets named by expressions anywhere in VALUE."""
    text = yaml.safe_dump(value) if not isinstance(value, str) else value
    return {a or b for a, b in SECRET_REF.findall(text)}


def secrets_of(job):
    """Every secret JOB receives: `inherit`, its `secrets:` map's keys and
    the secrets its expressions name."""
    if not isinstance(job, dict):
        return set()
    found = set()
    sec = job.get("secrets")
    if sec == "inherit":
        found.add("inherit")
    elif isinstance(sec, dict):
        found |= {str(k) for k in sec} | refs(sec)
    elif sec is not None:
        found |= refs(sec) or {"secrets"}
    return found | refs({k: v for k, v in job.items() if k != "secrets"})


def check(wf_dir):
    """The failures of WF_DIR, one line each."""
    errors = []
    for path in sorted(Path(wf_dir).glob("*.y*ml")):
        try:
            doc = load(path.read_text(encoding="utf-8"))
        except yaml.constructor.ConstructorError as e:
            errors.append(f"{path.name}: {e.problem}: GitHub rejects the workflow")
            continue
        except yaml.YAMLError as e:
            errors.append(f"{path.name}: not YAML ({e.__class__.__name__}), cannot check it")
            continue
        if "pull_request" not in on_of(doc):
            continue
        top = refs(doc.get("env") or {})
        if top:
            errors.append(f"{path.name}: the workflow's `env` names {sorted(top)} and it starts on `pull_request`")
        jobs = doc.get("jobs") or {}
        for name, job in jobs.items():
            got = secrets_of(job)
            listed = (path.name, str(name)) in NOT_YET
            if got and not listed:
                errors.append(f"{path.name} job `{name}` receives {sorted(got)} and the workflow starts on "
                              f"`pull_request`: move it to pull-request-engine.yml (workflow_run, main's files)")
            elif listed and not got:
                errors.append(f"{path.name} job `{name}` holds no secret any more: remove it from NOT_YET "
                              f"in scripts/pr-secrets.py (the list only shrinks)")
        for (file, name) in NOT_YET:
            if file == path.name and name not in jobs:
                errors.append(f"{path.name} job `{name}` is gone: remove it from NOT_YET in scripts/pr-secrets.py")
    return errors


def selftest():
    cases = [
        ("on: pull_request\njobs:\n  j:\n    secrets: inherit\n    uses: ./x.yml\n", ["`j`"]),
        ("on: [push, pull_request]\njobs:\n  j:\n    uses: ./x.yml\n    secrets:\n      k: ${{ secrets.K }}\n", ["`j`"]),
        ("on:\n  pull_request:\n    types: [opened]\njobs:\n  a:\n    runs-on: x\n    steps:\n      - run: true\n"
         "  b:\n    runs-on: x\n    steps:\n      - run: echo\n        env:\n          T: ${{ secrets.T }}\n", ["`b`"]),
        ("on: pull_request\njobs:\n  j:\n    uses: ./x.yml\n    with:\n      k: ${{ secrets['K'] }}\n", ["`j`"]),
        ("on: pull_request\nenv:\n  T: ${{ secrets.T }}\njobs:\n  j:\n    runs-on: x\n    steps:\n      - run: true\n", ["`env`"]),
        ("on:\n  push:\n  workflow_call:\njobs:\n  j:\n    secrets: inherit\n    uses: ./x.yml\n", []),
        ("on: pull_request\njobs:\n  j:\n    runs-on: x\n    steps:\n      - run: echo ${{ github.token }}\n", []),
        # A file named like it is not a secret.
        ("on: pull_request\njobs:\n  j:\n    runs-on: x\n    steps:\n      - run: python3 scripts/pr-secrets.py check\n", []),
        # A listed job elsewhere is not exempt; one that holds nothing must leave.
        ("on: pull_request\njobs:\n  claim:\n    secrets: inherit\n    uses: ./x.yml\n", ["`claim`"]),
        # A key twice (a merge that repeats the file) fails, whatever the `on`.
        ("name: a\non: workflow_run\njobs:\n  j:\n    runs-on: x\nname: a\njobs:\n  k:\n    runs-on: x\n",
         ["`name` is duplicated"]),
        ("on: workflow_call\njobs:\n  j:\n    runs-on: x\n    runs-on: y\n", ["`runs-on` is duplicated"]),
    ]
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for i, (text, want) in enumerate(cases):
            d = Path(tmp) / str(i)
            d.mkdir()
            (d / "w.yml").write_text(text, encoding="utf-8")
            errs = check(d)
            ok = (bool(errs) == bool(want)) and all(any(w in e and "w.yml" in e for e in errs) for w in want)
            if not ok:
                failed += 1
                print(f"FAIL case {i}: want {want}, got {errs}")
        d = Path(tmp) / "stale"
        d.mkdir()
        (d / "issues.yml").write_text("on: pull_request\njobs:\n  claim:\n    runs-on: x\n    steps:\n      - run: true\n",
                                      encoding="utf-8")
        errs = check(d)
        if not any("`claim`" in e and "holds no secret" in e for e in errs) or not any("`waiting`" in e and "gone" in e for e in errs):
            failed += 1
            print(f"FAIL stale: {errs}")
    for key, why in NOT_YET.items():
        if not why.strip():
            failed += 1
            print(f"FAIL {key}: no reason")
    print("pr-secrets self-test:", "FAIL" if failed else "ok")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return selftest()
    if argv and argv[0] == "check":
        rest = argv[1:]
        wf_dir = DEFAULT_DIR
        if rest[:1] == ["--dir"] and len(rest) == 2:
            wf_dir = Path(rest[1])
        elif rest:
            print(__doc__, file=sys.stderr)
            return 2
        errors = check(wf_dir)
        for e in errors:
            print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") else e)
        if not errors:
            print("pr-secrets: no workflow that starts on `pull_request` hands a job a secret, but the listed ones")
        return 1 if errors else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
