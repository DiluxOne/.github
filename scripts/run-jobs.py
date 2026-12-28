#!/usr/bin/env python3
"""How many jobs one run of a workflow can have at once (#1809).

The organisation limits it (org.yml `max-jobs-per-run`, a repository's
exception in repos.yml): the daily check of repositories out of step
reports a workflow that can go over it, and the merge queue is not turned
on while a workflow that runs on `merge_group` can (scripts/sync-repos.py).
This counts it, from the workflow's text alone, its worst case:

  - the sum over its jobs, `needs` ignored (as if every job ran at once);
  - a job with no matrix counts 1;
  - a job with a matrix counts its combinations: the product of its static
    values, `exclude` removed, `include` applied as GitHub does (merged
    into each combination it matches, else a new one), or its
    `max-parallel` when that is lower;
  - a matrix, or one of its values, computed at run time (an expression
    such as `fromJSON`) counts as its `max-parallel`, and with none the
    count cannot be told;
  - a job that calls a reusable workflow (`uses:`) counts as that
    workflow's own count, times its matrix; it is read through READ, a
    callback (repo, path, ref) -> text or None, `repo` and `ref` None for
    a workflow of the same repository (`./.github/workflows/...`). One
    that cannot be read, a cycle of calls, or a nesting deeper than
    GitHub's MAX_LEVELS makes the count "cannot be told".

The text is untrusted YAML: parsed with yaml.safe_load only, never run,
and no expression is evaluated. A matrix's combinations are enumerated up
to BOUND; beyond it the product of its sizes is used.

    run-jobs.py count FILE        prints the count of a local workflow file
    run-jobs.py --test
"""
import itertools
import re
import sys

# GitHub's levels of workflows: a caller and up to three called below it.
MAX_LEVELS = 4
# Combinations enumerated at most; GitHub's own cap is 256 jobs a matrix.
BOUND = 4096
REMOTE_RE = re.compile(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/([^@\s]+)@([^\s]+)$")
LOCAL_PREFIX = "./"


def _parse(text):
    import yaml
    try:
        return yaml.safe_load(text), ""
    except yaml.YAMLError as exc:
        return None, f"it does not parse ({str(exc).splitlines()[0][:80]})"


def _expression(value):
    return isinstance(value, str) and "${{" in value


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def matrix_size(strategy):
    """(n, why) for a job's `strategy`: how many of its combinations can
    run at once; n None when it cannot be told. Pure."""
    if strategy is None:
        return 1, ""
    if not isinstance(strategy, dict):
        return None, "its strategy is computed at run time"
    cap = _int(strategy.get("max-parallel"))
    matrix = strategy.get("matrix")
    if matrix is None:
        return 1, ""
    if not isinstance(matrix, dict):
        return (cap, "") if cap else (None, "its matrix is computed at run time and it declares no `max-parallel`")
    vectors, include, exclude = {}, matrix.get("include") or [], matrix.get("exclude") or []
    for key, values in matrix.items():
        if key in ("include", "exclude"):
            continue
        if not isinstance(values, list):
            return (cap, "") if cap else (None, f"its matrix's `{key}` is computed at run time and it declares no `max-parallel`")
        vectors[key] = values
    if not isinstance(include, list) or not isinstance(exclude, list):
        return (cap, "") if cap else (None, "its matrix's `include` or `exclude` is computed at run time and it declares no `max-parallel`")
    size = 1
    for values in vectors.values():
        size *= len(values)
    if not vectors:
        size = 0
    if size > BOUND:
        n = size
    else:
        keys = list(vectors)
        combos = [dict(zip(keys, c)) for c in itertools.product(*(vectors[k] for k in keys))] if keys else []
        combos = [c for c in combos if not any(isinstance(e, dict) and e and all(k in c and c[k] == v for k, v in e.items()) for e in exclude)]
        added = 0
        for extra in include:
            if not isinstance(extra, dict):
                continue
            # It joins each combination whose original values it does not
            # change; one that joins none is a combination of its own.
            if not any(all(c[k] == v for k, v in extra.items() if k in vectors) for c in combos):
                added += 1
        n = len(combos) + added
    return (min(n, cap) if cap else n), ""


def split_uses(uses):
    """(repo, path, ref) of a job's `uses:`; repo and ref None for one of
    the same repository; None when it is not a reusable workflow it can
    read (an expression, a malformed reference). Pure."""
    if not isinstance(uses, str) or _expression(uses):
        return None
    if uses.startswith(LOCAL_PREFIX):
        return None, uses[len(LOCAL_PREFIX):], None
    m = REMOTE_RE.match(uses.strip())
    return (m.group(1), m.group(2), m.group(3)) if m else None


def count(text, read, depth=0, seen=(), origin=(None, None)):
    """(n, why): how many jobs one run of the workflow TEXT can have at
    once; n None when it cannot be told, WHY then names the job and the
    reason. ORIGIN, (repo, ref), is where TEXT was read: a `./` call in it
    is of that repository at that ref. Pure but for READ."""
    data, why = _parse(text)
    if why:
        return None, why
    if not isinstance(data, dict):
        return None, "it is not a workflow"
    jobs = data.get("jobs") or {}
    if not isinstance(jobs, dict):
        return None, "its `jobs` is not a map"
    total = 0
    for name, job in jobs.items():
        if not isinstance(job, dict):
            return None, f"job `{name}` is not a map"
        size, why = matrix_size(job.get("strategy"))
        if size is None:
            return None, f"job `{name}`: {why}"
        each = 1
        if "uses" in job:
            ref = split_uses(job.get("uses"))
            if ref is not None and ref[0] is None:
                ref = (origin[0], ref[1], origin[1])
            if ref is None:
                return None, f"job `{name}` calls a workflow it cannot name (`{str(job.get('uses'))[:120]}`)"
            if depth + 2 > MAX_LEVELS:
                return None, f"job `{name}` calls a workflow deeper than GitHub's {MAX_LEVELS} levels"
            if ref in seen:
                return None, f"job `{name}` calls a workflow that calls it back"
            called = read(*ref)
            if called is None:
                return None, f"job `{name}` calls `{job.get('uses')}`, which could not be read"
            each, why = count(called, read, depth + 1, seen + (ref,), (ref[0], ref[2]))
            if each is None:
                return None, f"job `{name}` calls `{job.get('uses')}`, whose count cannot be told ({why})"
        total += size * each
    return total, ""


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    none = lambda repo, path, ref: None  # noqa: E731
    n = lambda text, read=none: count(text, read)[0]  # noqa: E731
    check("no job: 0", n("on: push\njobs: {}\n"), 0)
    check("a job with no matrix counts 1, needs ignored", n("jobs:\n  a: {}\n  b: {needs: a}\n"), 2)
    check("a matrix counts its product", matrix_size({"matrix": {"a": [1, 2, 3], "b": [1, 2]}}), (6, ""))
    check("exclude removes each combination it matches",
          matrix_size({"matrix": {"a": [1, 2], "b": [1, 2], "exclude": [{"a": 1}]}}), (2, ""))
    check("an include that matches joins it; one that does not is new",
          matrix_size({"matrix": {"a": [1, 2], "include": [{"a": 1, "x": 9}, {"a": 3}]}}), (3, ""))
    check("an include alone: each a combination", matrix_size({"matrix": {"include": [{"a": 1}, {"a": 2}]}}), (2, ""))
    check("max-parallel lower wins", matrix_size({"max-parallel": 2, "matrix": {"a": [1, 2, 3]}}), (2, ""))
    check("max-parallel higher does not", matrix_size({"max-parallel": 9, "matrix": {"a": [1, 2, 3]}}), (3, ""))
    check("fromJSON with max-parallel counts it", matrix_size({"max-parallel": 5, "matrix": "${{ fromJSON(x) }}"}), (5, ""))
    check("fromJSON without cannot be told", matrix_size({"matrix": "${{ fromJSON(x) }}"})[0], None)
    check("one value at run time without max-parallel cannot be told", matrix_size({"matrix": {"a": [1], "b": "${{ x }}"}})[0], None)
    check("an include at run time without max-parallel cannot be told", matrix_size({"matrix": {"a": [1], "include": "${{ x }}"}})[0], None)
    check("beyond the bound, the product", matrix_size({"matrix": {"a": list(range(100)), "b": list(range(100))}}), (10000, ""))
    check("split_uses: local, remote, expression",
          (split_uses("./.github/workflows/x.yml"), split_uses("o/r/.github/workflows/x.yml@v1"), split_uses("${{ x }}")),
          ((None, ".github/workflows/x.yml", None), ("o/r", ".github/workflows/x.yml", "v1"), None))
    called = "on: workflow_call\njobs:\n  a: {}\n  b: {}\n"
    check("a called workflow counts its own jobs, times the caller's matrix",
          n("jobs:\n  c:\n    strategy: {matrix: {k: [1, 2, 3]}}\n    uses: o/r/.github/workflows/c.yml@v1\n", lambda *a: called), 6)
    check("one that cannot be read cannot be told", n("jobs:\n  c: {uses: ./.github/workflows/c.yml}\n"), None)
    loop = "jobs:\n  c: {uses: ./.github/workflows/loop.yml}\n"
    check("a cycle cannot be told", n(loop, lambda *a: loop), None)
    asked = []
    inner = {".github/workflows/outer.yml": "jobs:\n  c: {uses: ./.github/workflows/inner.yml}\n", ".github/workflows/inner.yml": "jobs:\n  a: {}\n"}
    n("jobs:\n  c: {uses: o/r/.github/workflows/outer.yml@v2}\n", lambda repo, path, ref: asked.append((repo, path, ref)) or inner.get(path))
    check("a `./` call in another repository's workflow is read there, at its ref", asked[-1], ("o/r", ".github/workflows/inner.yml", "v2"))
    chain = {f".github/workflows/l{i}.yml": f"jobs:\n  c: {{uses: ./.github/workflows/l{i + 1}.yml}}\n" for i in range(1, 5)}
    chain[".github/workflows/l5.yml"] = "jobs:\n  a: {}\n"
    read = lambda repo, path, ref: chain.get(path)  # noqa: E731
    check("four levels are counted", n(chain[".github/workflows/l2.yml"], read), 1)
    check("a fifth cannot be told", n(chain[".github/workflows/l1.yml"], read), None)
    check("a workflow that does not parse cannot be told", n("jobs: [\n"), None)
    check("why names the job", "`m`" in count("jobs:\n  m: {strategy: {matrix: '${{ x }}'}}\n", none)[1], True)
    print("all tests passed" if not failed else "some tests failed")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if len(argv) == 2 and argv[0] == "count":
        with open(argv[1], encoding="utf-8") as fh:
            got, why = count(fh.read(), lambda repo, path, ref: None)
        print(got if got is not None else f"cannot be told: {why}")
        return 0
    print(__doc__.split("\n\n")[-1], file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
