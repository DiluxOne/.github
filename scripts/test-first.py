#!/usr/bin/env python3
"""The "Test first" check (#734, rules/test-first.md): a `fix` or `feat`
pull request carries a test that fails at its base and passes at its head;
the autopilot's of any other type (#1847) runs at its head the tests it
adds or changes whose entry names no `check:`, which must pass there.

The rule is held by this check and by the review. The check runs on every
pull request of every repository (.github/workflows/test-first.yml): it
reads what the pull request's title says it is, which files it adds or
changes, and where the repository's tests are and how they run, and runs
each test it adds or changes twice, at the base (the base's tree with the
head's test file in its own place, and the pull request's other files under
tests/, its helpers and fixtures, as the head has them, #1121) and at the
head.

Where the tests are is data, never written here: the repository's
`test-first:` declaration, from its kind's pack (kinds/<kind>/pack.yml),
then the organisation's repos.yml (under its name), then its own
.github/review-policy.yml, each over the one before (`setup` replaced,
`tests` and `not-tests` added to), read from the BASE commit, so a pull
request cannot exempt itself:

  setup      commands run at the BASE's checkout, with the network, before
             any test is in place (the repository's own dev tools; never
             the head's manifests, whose install scripts would run outside
             any sandbox in the job that gives the verdict)
  tests      [{paths: [globs], way: <name>}]: a file under one of `paths`
             is a test, run by the reproduction way `way` of the same
             declaration's `repro:` (scripts/repro-ways.py): its sandbox,
             or its `setup`, `run`, `junit`, `assertion`, `teardown`,
             `minutes` and `relay` (#1047), through scripts/repro-sandbox.sh or
             scripts/repro-run.sh, no network, no secret; `check:` (#842,
             optional) names the required check that runs them too, which
             gate G7 reads (scripts/autopilot.py criteria_evidence): none,
             and it is this check, "test-first / Test first", for a `fix`
             or `feat` pull request and (#1847) for the autopilot's of any
             other type, which runs these tests at the head; `skipped:`
             (#1966, optional, a command way's) `{target, setup}`: where a
             file runs once more when some of its cases were skipped, on
             another of the repository's integration targets (`target`,
             scripts/pre-pr.py integration_targets, from its workflows at
             the BASE; one that has no such target runs nothing more), with
             the commands `setup` after the way's own, in a fresh tree; the
             file has one verdict from both runs (scripts/repro-ways.py
             verdict_of_runs)
  folder     {glob, pattern} (#1136): the root file whose name, without its
             extension, names the folder each tree runs in (a plugin's
             slug); left out, the checkout's own name
  not-tests  [globs]: never a test, whatever `tests` says (release
             scenarios, fixtures, expected outputs)
  jobs       (#1349) the most parallel jobs the tests are spread over, an
             integer from 1 to 20; left out, 1. There is no limit on the
             number of tests: the plan's `shards` cut them in as many jobs
             as their ways' `minutes` (base and head) need within a job's
             budget (BUDGET_MINUTES), up to `jobs`; tests of one way and
             folder stay together, so a job's setup runs once for them

The verdict:
  - a pull request whose type is neither `fix` nor `feat` (`docs`, `style`,
    `ci`, `chore`, `refactor`, ...) passes, running nothing, and says why;
  - but the autopilot's (#1847, AUTOPILOT=1): the tests it adds or changes
    whose entry (read at the base) names no `check:` run at the head only,
    as type `head` (HEAD_ONLY), and each must pass there; with none, or no
    valid declaration, it passes running nothing, as above;
  - a `fix` or `feat` one in a repository that declares no `test-first:`
    fails, saying how to declare it;
  - one that adds or changes no test fails: a test that fails before the
    change is missing;
  - every test must pass at the head;
  - `fix`: one test at least fails at the base on an assertion
    (`reproduced`), else the test does not show the bug;
  - `feat`: one test at least fails at the base on an assertion
    (`reproduced`), the same as a `fix`; one that only breaks there (an
    ImportError, a missing file: `broken`) asserted nothing, so the test
    that fails before the change is missing (#845);
  - a test that could not run (`limit`: setup, time, or the run of a way
    with `relay:` that ended before any test reported) fails the check as "could not run", never
    passes it; it runs once more first (#1949, `again`), and the second
    result is the one read; the check says why, side by side, and shows
    the run's last error lines (#1047), in the summary and in its log,
    where the autopilot reads them (scripts/autopilot.py
    test_first_unrunnable).

  test-first.py plan     TITLE, BASE, HEAD, DIR (the checkout with both
                         commits), CENTRAL (the organisation's checkout),
                         REPO, NUMBER (the pull request's), DECLARATION_AT_BASE
                         (1: read kinds/ and repos.yml at BASE in DIR too,
                         the organisation's own repository), AUTOPILOT
                         (#1847, 1: the autopilot's pull request): result=pass|
                         fail|run, type, message, tests (JSON), setup
                         (JSON), shards (JSON [{id, tests}]), jobs, to
                         $GITHUB_OUTPUT too; exit 1 on fail;
                         PLAN_FILE (#1149): the plan as JSON there too
  test-first.py run      TESTS (plan's JSON, or a shard's), TYPE, BASE,
                         HEAD, DIR, CENTRAL, ALL_TESTS (#1349: the plan's,
                         kept out of the base's tree too), STARTED (#1349:
                         the job's start, epoch seconds; past the first, a
                         test whose way's minutes no longer fit the job's
                         budget is not started, and is unreached, and so is
                         one whose `skipped:` run no longer fits), GATHERED
                         (#1349: 1 for one job of several, which gives no
                         verdict and exits 0), AGAIN (#1949: 1 with GATHERED
                         for the job that runs a second time what could not
                         run: it exits 1 when one of its tests ended in
                         `limit` again, so GitHub's "re-run failed jobs"
                         runs that test too): each test
                         at the base and at the head (type `head`: at the
                         head only, the base `skipped`), then the verdict; exit 1
                         when it fails; RESULTS_FILE (#1149): {ok,
                         message, results, unreached} there
  test-first.py verdict  TYPE, RESULTS (JSON [{test, base, head}]): the
                         verdict alone; exit 1 when it fails
  test-first.py again    (#1349) TESTS (plan's), JOBS, RESULTS_DIR: the
                         tests no job reached, and those that could not
                         run (`limit`, #1949), as shards again (count,
                         shards, to $GITHUB_OUTPUT)
  test-first.py gather   (#1349) TESTS (plan's), TYPE, RESULTS_DIR (every
                         job's results file): one verdict from them all,
                         a test with no result counted as unreached, a
                         `limit` giving way to its second run's (#1949);
                         exit 1 when it fails
  test-first.py --test   self-test

The message goes to the job summary ($GITHUB_STEP_SUMMARY) too.
"""
import importlib.util
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repos_conf  # noqa: E402

# The types whose pull request alters behaviour the check tests.
TESTED = ("fix", "feat")
KEY = "test-first"
KEYS = {"setup", "tests", "not-tests", "folder", "jobs"}
# #1349: no limit on the number of tests; they are spread over parallel jobs
# (`shards`), as many as their ways' minutes need, up to the declaration's
# `jobs:` (1 when it has none, at most JOBS_MAX).
JOBS_MAX = 20
# The `run` job's timeout-minutes in .github/workflows/test-first.yml, and
# the margin kept for its setup and its upload: a job's budget for its tests.
JOB_MINUTES = 90
MARGIN_MINUTES = 15
BUDGET_MINUTES = JOB_MINUTES - MARGIN_MINUTES
# A way's `minutes` when it says none, as scripts/repro-run.sh reads it.
DEFAULT_MINUTES = 15
# What a test's path may hold: it reaches a shell through the scripts.
SAFE_PATH = re.compile(r"[A-Za-z0-9_@+.-]+(?:/[A-Za-z0-9_@+.-]+)*")
OUTCOMES = ("reproduced", "passed", "broken", "limit")
# #1966: what run_one gives when the time left does not hold a test's run on
# the target its skipped cases need; and that run's folder, in the test's own.
UNREACHED = "unreached"
SECOND_RUN = "skipped"
# A run that could not run (#1047): its reason, and its last error lines
# (those that say an error, else its last lines), cut and scrubbed.
ERROR_LINE = re.compile(r"error|Error|ERR_|failed")
LAST_LINES = 15
LINE_CHARS = 300
SIDES = (("base", "at the base"), ("head", "at the head"))
# The secrets scripts/autopilot.py scrub() redacts, the same.
SECRET = re.compile(r"(gh[opsu]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----)")
HOW = (f"declare `{KEY}:` in the repository's .github/review-policy.yml (or in its kind's pack, kinds/<kind>/pack.yml in "
       "DiluxOne/.github, or under its name in repos.yml): `tests`, a list of `{paths: [globs], way: <a way of its `repro:`>}`, "
       "`not-tests`, the globs that are never a test (fixtures, expected outputs), and `setup`, the commands that install its "
       "dev tools; scripts/test-first.py says what each key means")


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ways_mod = _load("repro_ways", "repro-ways.py")


def pr_type(title):
    """The Conventional Commit type of TITLE, and whether it has a `!`;
    ("", False) when it is none."""
    m = re.match(r"^([a-z]+)(?:\([^)]*\))?(!)?: ", title or "")
    return (m.group(1), bool(m.group(2))) if m else ("", False)


def merged(*layers):
    """The `test-first:` of the layers (pack, repos.yml's, the repository's),
    each over the one before: `setup` replaced, `tests` and `not-tests`
    added to. None when no layer declares one."""
    out = None
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        out = out or {"setup": [], "tests": [], "not-tests": []}
        if "setup" in layer:
            setup = layer["setup"]
            out["setup"] = [setup] if isinstance(setup, str) else list(setup or [])
        out["tests"] += list(layer.get("tests") or [])
        out["not-tests"] += list(layer.get("not-tests") or [])
        if "folder" in layer:
            out["folder"] = layer["folder"]
        if "jobs" in layer:
            out["jobs"] = layer["jobs"]
        out["unknown"] = sorted(set(out.get("unknown", [])) | (set(layer) - KEYS))
    return out


def problems(decl, ways):
    """What is wrong with a merged declaration, against the reproduction
    ways of the same declaration (WAYS, by name); empty when it is right."""
    out = []
    if decl.get("unknown"):
        out.append(f"{KEY}: unknown keys {decl['unknown']}")
    if not all(isinstance(s, str) and s for s in decl["setup"]):
        out.append(f"{KEY}.setup: a list of commands")
    if not decl["tests"]:
        out.append(f"{KEY}.tests: at least one `{{paths: [globs], way: <name>}}`")
    for i, entry in enumerate(decl["tests"]):
        if not isinstance(entry, dict) or set(entry) - {"paths", "way", "check", "skipped"}:
            out.append(f"{KEY}.tests[{i}]: `paths`, `way`, `check` and `skipped`, nothing else")
            continue
        check = entry.get("check")
        # #1545: a name, or a non-empty list of alternatives (names or globs).
        named = (isinstance(check, str) and check.strip()) or (
            isinstance(check, list) and check and all(isinstance(c, str) and c.strip() for c in check))
        if "check" in entry and not named:
            out.append(f"{KEY}.tests[{i}].check: the name of the required check that runs these tests")
        paths = entry.get("paths")
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p and not p.startswith("/") for p in paths):
            out.append(f"{KEY}.tests[{i}].paths: a list of relative globs")
        if entry.get("way") not in ways:
            out.append(f"{KEY}.tests[{i}].way: '{entry.get('way')}' is no way of its `repro:` ({', '.join(ways) or 'none'})")
        if "skipped" in entry:
            out += [f"{KEY}.tests[{i}].skipped: {why}" for why in skipped_problems(entry["skipped"], ways.get(entry.get("way")))]
    if not all(isinstance(g, str) and g for g in decl["not-tests"]):
        out.append(f"{KEY}.not-tests: a list of globs")
    jobs = decl.get("jobs")
    if jobs is not None and not (isinstance(jobs, int) and not isinstance(jobs, bool) and 1 <= jobs <= JOBS_MAX):
        out.append(f"{KEY}.jobs: an integer from 1 to {JOBS_MAX}, the most jobs the tests are spread over")
    folder = decl.get("folder")
    if folder is not None and not (isinstance(folder, dict) and set(folder) == {"glob", "pattern"}
                                   and all(isinstance(folder[k], str) and folder[k] for k in folder)):
        out.append(f"{KEY}.folder: `{{glob, pattern}}`, the root file whose name the tree's folder takes")
    return out


def skipped_problems(skipped, way):
    """What is wrong with an entry's `skipped:` (#1966), WAY being the
    entry's reproduction way (None when it names none). Pure."""
    out = []
    if not (isinstance(skipped, dict) and set(skipped) == {"target", "setup"}
            and isinstance(skipped["target"], str) and skipped["target"].strip()
            and isinstance(skipped["setup"], list) and skipped["setup"]
            and all(isinstance(c, str) and c.strip() for c in skipped["setup"])):
        out.append("`{target, setup}`, the integration target that runs the file again when some of its cases were skipped, "
                   "and the list of commands that make it, after the way's setup")
    if isinstance(way, dict) and way.get("sandbox"):
        out.append("a command way's, never a sandbox's")
    return out


def read(path):
    return ways_mod.read(path)


def git(root, *args):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)


def at(root, ref, path, dest):
    """The file PATH as committed at REF, written to DEST; False when REF
    has none."""
    got = subprocess.run(["git", "-C", root, "show", f"{ref}:{path}"], capture_output=True)
    if got.returncode != 0:
        return False
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    with open(dest, "wb") as fh:
        fh.write(got.stdout)
    return True


def declaration(root, central, name, base, at_base=False):
    """(kind, merged test-first or None, merged repro conf) of repository
    NAME, from BASE: its own policy at BASE, and, with AT_BASE, the kinds/
    and repos.yml of BASE too (the organisation's own repository, whose
    pull request could change them); otherwise CENTRAL's."""
    with tempfile.TemporaryDirectory() as tmp:
        policy_file = os.path.join(tmp, "policy.yml")
        policy = read(policy_file) if at(root, base, ".github/review-policy.yml", policy_file) else {}
        where = central
        if at_base:
            where = os.path.join(tmp, "central")
            os.makedirs(os.path.join(where, "kinds"))
            listed = git(root, "ls-tree", "-r", "--name-only", base, "--", "kinds", "repos.yml").stdout.split()
            for path in listed:
                if path == "repos.yml" or path.endswith("/pack.yml"):
                    at(root, base, path, os.path.join(where, path))
        conf = read(os.path.join(where, "repos.yml"))
        kind, pack = ways_mod.pack_of(os.path.join(where, "kinds"), conf, name, policy)
        org = repos_conf.value(conf, name, KEY)
        decl = merged(pack.get(KEY), org, policy.get(KEY))
        repro = ways_mod.merged(pack, policy, ways_mod.org_repro(conf, name))
    return kind, decl, repro


def declared(conf, name, policy, kinds_dir):
    """Whether repository NAME declares a `test-first:` (its kind's pack,
    repos.yml `conf`, its own policy): what the daily drift check lists
    when it does not (scripts/sync-repos.py)."""
    _, pack = ways_mod.pack_of(kinds_dir, conf, name, policy or {})
    return merged(pack.get(KEY), repos_conf.value(conf, name, KEY), (policy or {}).get(KEY)) is not None


FOLDER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


def folder_of(root, ref, rule):
    """The folder the tree runs in (#1136): RULE, the declaration's
    `folder: {glob, pattern}`, names the root file at REF whose first 8 KB
    match PATTERN, and the folder is that file's name without its extension
    (a WordPress plugin's main file, named as its slug: the folder
    wordpress.org installs it in). "" when there is no rule, no such file,
    more than one, or a name that is not a plain folder name."""
    if not isinstance(rule, dict) or not rule.get("glob") or not rule.get("pattern"):
        return ""
    listed = git(root, "ls-tree", "--name-only", ref)
    if listed.returncode != 0:
        return ""
    found = []
    for name in listed.stdout.splitlines():
        if "/" in name or not fnmatch.fnmatch(name, rule["glob"]):
            continue
        shown = git(root, "show", f"{ref}:{name}")
        if shown.returncode == 0 and re.search(rule["pattern"], shown.stdout[:8192]):
            found.append(os.path.splitext(name)[0])
    return found[0] if len(found) == 1 and FOLDER.fullmatch(found[0]) else ""


def changed(root, base, head):
    """The files the pull request adds or modifies, BASE...HEAD; a rename is
    a file added."""
    out = git(root, "diff", "--name-only", "--no-renames", "--diff-filter=AM", f"{base}...{head}")
    if out.returncode != 0:
        raise RuntimeError(f"git diff {base}...{head}: {out.stderr.strip()[:200]}")
    return [p for p in out.stdout.splitlines() if p]


def glob_match(path, pattern):
    return ways_mod.glob_match(path, pattern)


def tests_of(decl, paths):
    """[(path, way)] of PATHS that are tests: under a `tests` entry's paths
    and none of `not-tests`; the first entry that matches gives the way."""
    out = []
    for path in paths:
        if any(glob_match(path, g) for g in decl["not-tests"]):
            continue
        for entry in decl["tests"]:
            if any(glob_match(path, g) for g in entry["paths"]):
                out.append((path, entry["way"]))
                break
    return out


def test_side(decl, path):
    """Whether PATH is on the tests' side (#1264): a test, a not-test (a
    fixture, an expected output), or a file under the literal folder a
    test's glob starts with (`tests/` for `tests/unit/**/test_*.py`), such
    as a suite the check does not run itself. Only the tests' globs give a
    folder: a not-test's (`scripts/fixtures/**`) would make its code a test.
    Pure."""
    tests = [g for e in decl["tests"] for g in e["paths"]]
    if any(glob_match(path, g) for g in tests + list(decl["not-tests"])):
        return True
    roots = {g.split("/", 1)[0] for g in tests if "/" in g and not any(c in g.split("/", 1)[0] for c in "*?[")}
    return path.split("/", 1)[0] in roots


def spec_of(way, path, number, central, kind):
    """The way, filled for the test at PATH, as scripts/repro-run.sh takes
    it: its `test` is PATH; `{n}` the pull request's number. No `case` (it
    names a reproduction's test, not this one), no `theme`, no `fixed`."""
    spec = {k: ways_mod.filled(v, number, central, kind, path)
            for k, v in way.items() if k in ("setup", "run", "junit", "assertion", "teardown", "minutes", "relay")}
    spec["test"] = path
    return spec


def targets_at(root, base):
    """The integration targets of the repository as its workflows committed
    at BASE say them (#1966), read as `make pre-pr` reads them
    (scripts/pre-pr.py integration_targets); none for inputs CI refuses, or
    a workflow that cannot be read."""
    with tempfile.TemporaryDirectory() as tmp:
        listed = git(root, "ls-tree", "-z", "--name-only", base, "--", ".github/workflows/").stdout.split("\0")
        for path in listed:
            if path.endswith((".yml", ".yaml")):
                at(root, base, path, os.path.join(tmp, path))
        try:
            return _load("pre_pr", "pre-pr.py").integration_targets(tmp)
        except (ValueError, subprocess.CalledProcessError) as err:
            print(f"Test first: the integration targets at the base could not be read: {err}", file=sys.stderr)
            return []


def second_run(entry, way, path, number, central, kind):
    """The run of the test at PATH on the target its ENTRY's `skipped:`
    names (#1966): {target, spec}, the WAY's spec with that key's commands
    after its own setup."""
    own = way.get("setup") or []
    setup = [*([own] if isinstance(own, str) else own), *entry["skipped"]["setup"]]
    return {"target": entry["skipped"]["target"], "spec": spec_of({**way, "setup": setup}, path, number, central, kind)}


def missing_message(kind_of_pr, decl):
    where = ", ".join(f"`{g}`" for e in decl["tests"] for g in e["paths"])
    never = ", ".join(f"`{g}`" for g in decl["not-tests"])
    return (f"A test that fails before the change is missing: this {kind_of_pr} pull request adds or changes no test "
            f"under {where}" + (f" ({never} are never a test: a release scenario, a fixture or an expected output proves nothing)" if never else "") +
            ". Write the test first, see it fail on the code as it was, then change the code (rules/test-first.md).")


def entry_of(decl, path):
    """The `tests` entry of DECL that PATH falls under (the first whose
    paths match), never for a `not-tests` path; None when none. The same
    as scripts/autopilot.py entry_of (#1847). Pure."""
    if any(glob_match(path, g) for g in decl["not-tests"]):
        return None
    return next((e for e in decl["tests"] if any(glob_match(path, g) for g in e["paths"])), None)


def check_less(decl, tests):
    """Of TESTS ([(path, way)]), those whose entry names no `check:`
    (#1847): no other required check proves them, so "Test first" does,
    at the head. Pure."""
    return [(p, w) for p, w in tests if not (entry_of(decl, p) or {}).get("check")]


def plan(root, central, title, base, head, name, number, at_base=False, autopilot=False):
    """What the check does for the pull request: {result: pass|fail|run,
    type, message, tests: [{test, way, sandbox, spec}], setup: [commands]},
    shards: [{id, tests}] (#1349: the tests spread over parallel jobs),
    jobs (the declaration's cap on them), and, when it fails, its reason
    (#1149): `declaration` (the repository's, none or not valid), `no-test`
    or `path` (the change's). AUTOPILOT (#1847): the autopilot's pull
    request, whose changed tests with no `check:` run at the head (type
    HEAD_ONLY) whatever its type."""
    kind_of_pr, bang = pr_type(title)
    out = {"result": "pass", "type": kind_of_pr, "message": "", "tests": [], "setup": []}
    if kind_of_pr not in TESTED:
        said = f"`{kind_of_pr}`" if kind_of_pr else "untyped"
        out["message"] = (f"Test first: a {said} pull request alters no behaviour the check tests: no test is run "
                          "(only `fix` and `feat` pull requests carry a test that fails before the change).")
        if autopilot:
            return head_only(out, root, central, base, head, name, number, at_base)
        return out
    kind, decl, repro = declaration(root, central, name, base, at_base)
    out["result"] = "fail"
    if decl is None:
        out["reason"] = "declaration"
        out["message"] = (f"Test first: this repository declares no `{KEY}:`, so the check cannot tell its tests from its other "
                          f"files, and a {kind_of_pr} pull request needs a test that fails before the change; to {HOW}.")
        return out
    bad = problems(decl, repro["ways"])
    if bad:
        out["reason"] = "declaration"
        out["message"] = f"Test first: the repository's `{KEY}:` is not valid ({'; '.join(bad)}); to fix it, {HOW}."
        return out
    files = changed(root, base, head)
    # A change to tests alone (#1264: a flaky test's fix) has no behaviour of
    # the code to reproduce: its tests run at the head only, and must pass.
    if files and all(test_side(decl, f) for f in files):
        out["type"] = TESTS_ALONE
    tests = tests_of(decl, files)
    if not tests:
        out["reason"] = "no-test"
        out["message"] = missing_message(kind_of_pr, decl)
        return out
    unsafe = [p for p, _ in tests if not SAFE_PATH.fullmatch(p) or ".." in p.split("/")]
    if unsafe:
        out["reason"] = "path"
        out["message"] = f"Test first: a test's path holds characters the check does not run: {', '.join(repr(p) for p in unsafe[:5])}; rename it."
        return out
    planned(out, tests, decl, repro, root, central, base, head, number, kind)
    out["message"] = ("Test first: " + ", ".join(f"`{t['test']}` ({t['way']})" for t in out["tests"]) + " run at the base and at the head"
                      + (f", in {len(out['shards'])} jobs." if len(out["shards"]) > 1 else "."))
    return out


def planned(out, tests, decl, repro, root, central, base, head, number, kind):
    """OUT, a plan, made to run TESTS ([(path, way)])."""
    entries = {path: entry_of(decl, path) or {} for path, _ in tests}
    targets = targets_at(root, base) if any("skipped" in e for e in entries.values()) else []
    for path, way_name in tests:
        way = repro["ways"][way_name]
        # The kind goes with the test: the sandbox runs that kind's unit
        # suite (#1069, scripts/unit-suite.py), wherever the kind is declared.
        out["tests"].append({"test": path, "way": way_name, "sandbox": str(way.get("sandbox") or ""),
                             "spec": spec_of(way, path, number, central, kind), "kind": kind,
                             "folder": folder_of(root, head, decl.get("folder"))})
        # #1966: where it runs again when some of its cases were skipped.
        if (entries[path].get("skipped") or {}).get("target") in targets:
            out["tests"][-1]["skipped"] = second_run(entries[path], way, path, number, central, kind)
    out["setup"] = decl["setup"]
    out["jobs"] = decl.get("jobs") or 1
    out["shards"] = shards(out["tests"], out["jobs"])
    out["result"] = "run"
    return out


def head_only(out, root, central, base, head, name, number, at_base):
    """#1847: the autopilot's pull request of a type other than `fix` and
    `feat`: the tests it adds or changes whose entry (the declaration read
    at BASE) names no `check:` run at the head only (type HEAD_ONLY), and
    must pass there, so that gate G7 has their proof. OUT, the plan that
    runs nothing, as it is when there are none, or the declaration is
    missing or not valid (a type with nothing to prove is never failed
    for it)."""
    kind, decl, repro = declaration(root, central, name, base, at_base)
    if decl is None or problems(decl, repro["ways"]):
        return out
    tests = check_less(decl, tests_of(decl, changed(root, base, head)))
    if not tests:
        return out
    unsafe = [p for p, _ in tests if not SAFE_PATH.fullmatch(p) or ".." in p.split("/")]
    if unsafe:
        # Never a green check over a test it did not run: G7 reads it.
        out.update(result="fail", reason="path",
                   message=f"Test first: a test's path holds characters the check does not run: {', '.join(repr(p) for p in unsafe[:5])}; rename it.")
        return out
    out["type"] = HEAD_ONLY
    planned(out, tests, decl, repro, root, central, base, head, number, kind)
    out["message"] = ("Test first: " + ", ".join(f"`{t['test']}` ({t['way']})" for t in out["tests"])
                      + " run at the head only: the autopilot's pull request changes tests no other required check runs "
                      "(their `test-first:` entry names no `check:`), so this check is their proof, and they must pass"
                      + (f", in {len(out['shards'])} jobs." if len(out["shards"]) > 1 else "."))
    return out


def minutes_of(test):
    """The most minutes TEST (a plan's entry) takes on one side: its way's
    `minutes`, DEFAULT_MINUTES when it says none or nothing valid."""
    try:
        return max(1, int((test.get("spec") or {}).get("minutes") or DEFAULT_MINUTES))
    except (TypeError, ValueError):
        return DEFAULT_MINUTES


def shards(tests, cap, budget=BUDGET_MINUTES):
    """TESTS (a plan's entries) spread over parallel jobs (#1349):
    [{id, tests}]. As many as their ways' minutes, at the base and at the
    head, need within a job's BUDGET, at least 1, at most CAP (and never
    more than the tests). Ordered by way, then folder, then path, and cut
    in runs of about the same minutes, so tests of one way and folder stay
    together (a job's setup is done once for them) and the split is the
    same on every run. Pure."""
    if not tests:
        return []
    order = sorted(tests, key=lambda t: (str(t.get("way") or ""), os.path.dirname(t["test"]), t["test"]))
    costs = [2 * minutes_of(t) for t in order]
    total = sum(costs)
    try:
        cap = max(1, int(cap or 1))
    except (TypeError, ValueError):
        cap = 1
    n = max(1, min(cap, -(-total // max(1, budget)), len(order)))
    parts = [[] for _ in range(n)]
    done = 0
    for test, cost in zip(order, costs):
        parts[min(n - 1, int((done + cost / 2) * n / total))].append(test)
        done += cost
    return [{"id": i, "tests": part} for i, part in enumerate(p for p in parts if p)]


TESTS_ALONE = "tests"  # the type a change to tests alone is judged as (#1264)
HEAD_ONLY = "head"  # #1847: the autopilot's check-less tests, run and judged at the head only


def verdict(kind_of_pr, results, unreached=()):
    """(passed, message) from each test's outcome at the base and at the
    head ({test, base, head}, each one of OUTCOMES), of every job; UNREACHED,
    the tests no job reached (#1349)."""
    def names(rs):
        return ", ".join(f"`{r['test']}`" for r in rs)
    if unreached:
        # #1349: a test no job reached is neither passed nor failed, and
        # without it there is no verdict, which never passes the check.
        said = (f"Test first: {', '.join(f'`{p}`' for p in unreached)} did not run: no job reached "
                f"{'it' if len(unreached) == 1 else 'them'} before its time ran out, the job that runs again what was not reached "
                "included. A test that did not run counts neither as passed nor as failed, and the check has no verdict without it, "
                "which never passes it: the repository's `jobs:` (its `test-first:` declaration) spreads the tests over more jobs.")
        if results:
            said += " " + verdict(kind_of_pr, results)[1]
        return False, said
    if not results:
        return False, "A test that fails before the change is missing: no test ran."
    if kind_of_pr == HEAD_ONLY:
        return head_verdict(results)
    limited = [r for r in results if "limit" in (r["base"], r["head"]) or r["base"] not in OUTCOMES or r["head"] not in OUTCOMES]
    if limited:
        said = []
        for r in limited:
            why = r.get("why") or {}
            sides = [(side, words) for side, words in SIDES if r[side] not in OUTCOMES[:3]]
            if why and all(why.get(side, {}).get("reason") for side, _ in sides):
                said += [f"Test first: `{r['test']}` could not run {words}: {why[side]['reason']}" for side, words in sides]
            else:
                said.append(f"Test first: `{r['test']}` could not run (its setup failed or it took longer than its way's minutes).")
        return False, (" ".join(said) + " The check has no verdict, and no verdict never passes it: what keeps the test from "
                       "running (its last error lines, below, say what) is to fix, in the environment or in the test.")
    failing = [r for r in results if r["head"] != "passed"]
    if failing:
        return False, f"Test first: {names(failing)} does not pass at the head ({', '.join(r['head'] for r in failing)}): the change must make every test it carries pass."
    if kind_of_pr == TESTS_ALONE:
        return True, (f"Test first: this pull request changes tests alone, so nothing can fail before it: "
                      f"{names(results)} pass at the head.")
    if kind_of_pr == "fix":
        proving = [r for r in results if r["base"] == "reproduced"]
        if not proving:
            return False, (f"The test does not show the bug: {names(results)} also passes at the base, or breaks there without "
                           "failing an assertion. A fix's test fails on the code as it was, on an assertion of what the bug breaks, "
                           "and passes with the fix.")
    else:
        proving = [r for r in results if r["base"] == "reproduced"]
        if not proving:
            return False, (f"A test that fails before the change is missing: {names(results)} also passes at the base, or "
                           "breaks there without failing an assertion (an ImportError, a missing file), so it tests nothing "
                           "the feature adds. A feature's test asserts on what it runs (a script's exit code and output, a "
                           "function's result), so that the base fails an assertion.")
    return True, f"Test first: {names(proving)} fails at the base and passes at the head."


def head_verdict(results):
    """#1847: (passed, message) of the autopilot's check-less tests, judged
    at the head alone: each must pass there; one that could not run fails
    as such, as everywhere else."""
    def named(rs):
        return ", ".join(f"`{r['test']}`" for r in rs)
    limited = [r for r in results if r["head"] not in OUTCOMES[:3]]
    if limited:
        said = []
        for r in limited:
            reason = ((r.get("why") or {}).get("head") or {}).get("reason")
            said.append(f"Test first: `{r['test']}` could not run at the head: {reason}" if reason else
                        f"Test first: `{r['test']}` could not run (its setup failed or it took longer than its way's minutes).")
        return False, (" ".join(said) + " The check has no verdict, and no verdict never passes it: what keeps the test from "
                       "running (its last error lines, below, say what) is to fix, in the environment or in the test.")
    failing = [r for r in results if r["head"] != "passed"]
    if failing:
        return False, (f"Test first: {named(failing)} does not pass at the head "
                       f"({', '.join(r['head'] for r in failing)}): no other required check runs it, so it is the proof of what "
                       "it tests, and must pass.")
    return True, (f"Test first: {named(results)} pass at the head "
                  "(run at the head only: no other required check runs them).")


def no_verdict(result):
    """#1949: whether RESULT ({test, base, head}) gave no verdict: its run
    ended in `limit` at the base or at the head. A head-only result's
    `skipped` base (#1847) is none. Pure."""
    return "limit" in (result.get("base"), result.get("head"))


def gathered(expected, docs):
    """(results, unreached) of the tests EXPECTED (paths, the plan's) from
    the results files of every job (DOCS, each {results, ...}) (#1349):
    each test's first result, in the plan's order, but one that gave no
    verdict (`no_verdict`, #1949) gives way to the next, its second run's,
    whatever that says; a test no file has a result for (its job ran out of
    time before it, or was cancelled or lost and left no file) is
    unreached, never passed nor failed. A result for a test the plan did
    not name is left out. Pure."""
    found = {}
    for doc in docs:
        for r in (doc.get("results") if isinstance(doc, dict) else None) or []:
            if isinstance(r, dict) and r.get("test") in expected and (r["test"] not in found or no_verdict(found[r["test"]])):
                found[r["test"]] = r
    return [found[p] for p in expected if p in found], [p for p in expected if p not in found]


def read_results(folder):
    """The results files (*.json) under FOLDER, the jobs' artifacts: those
    that cannot be read are left out (their tests are then unreached)."""
    docs = []
    for here, _, names in sorted(os.walk(folder or ".")):
        for name in sorted(names):
            if name.endswith(".json"):
                try:
                    with open(os.path.join(here, name), encoding="utf-8") as fh:
                        docs.append(json.load(fh))
                except (OSError, ValueError):
                    continue
    return docs


def outcome_of(text):
    found = re.findall(r"^outcome=([a-z]+)$", text or "", re.M)
    return found[-1] if found else ""


def scrubbed(text):
    return SECRET.sub("[redacted]", text)


def unrunnable(out_dir):
    """Why a run in OUT_DIR (scripts/repro-run.sh's) could not run:
    {reason, lines}, the reason it wrote and its last error lines (up to
    LAST_LINES matching ERROR_LINE, else its last LAST_LINES), scrubbed and
    each cut to LINE_CHARS; {} when it left neither."""
    def text(name):
        try:
            with open(os.path.join(out_dir, name), encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""
    reason = " ".join(text("reason.txt").split())
    tail = [line.rstrip() for line in scrubbed(text("output-tail.txt")).splitlines() if line.strip()]
    errors = [line for line in tail if ERROR_LINE.search(line)]
    lines = [line[:LINE_CHARS] for line in (errors or tail)[-LAST_LINES:]]
    if not reason and not lines:
        return {}
    return {"reason": scrubbed(reason)[:LINE_CHARS], "lines": lines}


def fence(lines):
    """LINES in a code fence longer than any run of backticks in them."""
    longest = max([len(m) for line in lines for m in re.findall(r"`+", line)] + [0])
    mark = "`" * max(3, longest + 1)
    return "\n".join([mark, *lines, mark])


def support_files(files, test, tests=()):
    """The pull request's files under tests/ but its tests (TEST and TESTS,
    #1121): its helpers and fixtures, which the base's tree gets from the
    head so the test fails there on what the change fixes, not on a helper
    the base lacks. Another test stays out: a suite run at the base would
    fail on it. Plain paths only. Pure."""
    return [f for f in files if f.startswith("tests/") and f != test and f not in tests
            and SAFE_PATH.fullmatch(f) and ".." not in f and "//" not in f]


def run_way(cmd, root, env):
    """The outcome CMD, a run of a test through its way, ends with."""
    got = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True)
    sys.stderr.write(got.stdout + got.stderr)  # the whole run, setup groups included (#1260)
    found = outcome_of(got.stdout)
    return found if found in OUTCOMES else "limit"


def why_folder(out_dir):
    """The folder of the run that could not run (#1966): the one on the
    target the skipped cases need, which starts only once the first gave a
    result, else the test's own."""
    second = os.path.join(out_dir, SECOND_RUN)
    return second if os.path.isdir(second) else out_dir


def run_one(root, central, test, ref, test_ref, out_dir, support=(), start_by=None):
    """The outcome of TEST (plan's entry) as committed at TEST_REF, run
    against REF's tree, with SUPPORT (paths) from TEST_REF over it, through
    the way's sandbox or command. When the plan has another target for its
    skipped cases (#1966) and the run skipped some, it runs once more there,
    and the outcome is that of both; UNREACHED when that run would start
    after START_BY (epoch seconds), too late to end in the job's time."""
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_OUTPUT", "TEST_SUPPORT")}
    env["TEST_REF"] = test_ref
    if support:
        env["TEST_SUPPORT"] = "\n".join(support)
    env.pop("KIND", None)
    env.pop("TREE_NAME", None)
    if FOLDER.fullmatch(str(test.get("folder") or "")):
        env["TREE_NAME"] = test["folder"]
    if test.get("kind"):
        env["KIND"] = test["kind"]
    if test["sandbox"]:
        cmd = ["bash", os.path.join(central, "scripts", "repro-sandbox.sh"), "run-ref", ref, test["test"]]
    else:
        env["SPEC"] = json.dumps(test["spec"], separators=(",", ":"))
        env.pop("THEME", None)
        cmd = ["bash", os.path.join(central, "scripts", "repro-run.sh"), "run-ref", ref, test["test"], out_dir]
    found = run_way(cmd, root, env)
    second = test.get("skipped")
    name, junit = os.path.basename(test["test"]), os.path.join(out_dir, "junit.xml")
    if not second or test["sandbox"] or found == "limit" or not ways_mod.has_skipped(junit, name):
        return found
    if start_by is not None and time.time() > start_by:
        return UNREACHED
    again = os.path.join(out_dir, SECOND_RUN)
    sys.stderr.write(f"Test first: {test['test']} skipped some of its cases: it runs once more on the target {second['target']}.\n")
    env["SPEC"] = json.dumps(second["spec"], separators=(",", ":"))
    if run_way([*cmd[:-1], again], root, env) == "limit":
        return "limit"
    found = ways_mod.verdict_of_runs([junit, os.path.join(again, "junit.xml")], name, second["spec"].get("assertion"))
    return found if found in OUTCOMES else "limit"


def run(root, central, tests, kind_of_pr, base, head, others=()):
    ok, message, results, _ = run_reaching(root, central, tests, kind_of_pr, base, head, others=others)
    return ok, message, results


def run_reaching(root, central, tests, kind_of_pr, base, head, others=(), deadline=None, saved=None):
    """Each of TESTS at the base and at the head, then the verdict:
    (ok, message, results, unreached). OTHERS, the paths of the plan's
    other tests (another job's, #1349), stay out of the base's tree as
    these do. DEADLINE (epoch seconds): a test past the job's first whose
    way's minutes, at the base and at the head, no longer fit is not
    started, and is unreached, and so is one whose run on another target
    (#1966) no longer fits. SAVED: a file the results so far are written to
    after each test, the rest as unreached."""
    results, unreached = [], []
    files = changed(root, base, head)
    every = {t["test"] for t in tests} | set(others or ())

    def keep():
        # #1349: what the job has so far, so a job cut short still says it.
        if saved:
            with open(saved, "w", encoding="utf-8") as fh:
                json.dump({"ok": False, "message": "", "results": results,
                           "unreached": unreached + [t["test"] for t in tests[len(results) + len(unreached):]]}, fh)
    keep()
    with tempfile.TemporaryDirectory() as tmp:
        for i, test in enumerate(tests):
            if not SAFE_PATH.fullmatch(test["test"]) or ".." in test["test"].split("/"):
                raise ValueError(f"not a test path: {test['test']!r}")
            # #1349: past the first, a test whose way's minutes (both sides)
            # no longer fit before DEADLINE is not started: unreached.
            if deadline is not None and results and time.time() + 2 * 60 * minutes_of(test) > deadline:
                unreached.append(test["test"])
                keep()
                continue
            # #1966: past the first too, the latest a run on another target
            # may start: its minutes left, and at the base the head's after it.
            last = None if deadline is None or not results else deadline - 60 * minutes_of(test)
            # #1847: a head-only test needs no base, and its base is not run.
            at_base = "skipped" if kind_of_pr == HEAD_ONLY else run_one(
                root, central, test, base, head, os.path.join(tmp, f"{i}-base"), support_files(files, test["test"], every),
                start_by=None if last is None else last - 60 * minutes_of(test))
            at_head = UNREACHED if at_base == UNREACHED else run_one(
                root, central, test, head, head, os.path.join(tmp, f"{i}-head"), start_by=last)
            if at_head == UNREACHED:
                unreached.append(test["test"])
                keep()
                continue
            result = {"test": test["test"], "base": at_base, "head": at_head}
            # #1047: why a side could not run, read before its folder goes.
            why = {side: unrunnable(why_folder(os.path.join(tmp, f"{i}-{side}"))) for side, _ in SIDES if result[side] == "limit"}
            why = {side: w for side, w in why.items() if w}
            if why:
                result["why"] = why
            results.append(result)
            keep()
    ok, message = verdict(kind_of_pr, results, unreached)
    return ok, message, results, unreached


def summary(message, results=(), unreached=()):
    lines = ["### Test first", "", message, ""]
    if results or unreached:
        lines += ["| Test | At the base | At the head |", "| --- | --- | --- |"]
        lines += [f"| `{r['test']}` | {'not run' if r['base'] == 'skipped' else r['base']} | {r['head']} |" for r in results]
        lines += [f"| `{p}` | did not run | did not run |" for p in unreached]
        lines.append("")
        for r in results:
            for side, words in SIDES:
                why = (r.get("why") or {}).get(side) or {}
                if why.get("lines"):
                    lines += [f"Last error lines of `{r['test']}` {words}:", "", fence(why["lines"]), ""]
    text = "\n".join(lines)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return text


def emit(pairs):
    ways_mod.emit(pairs)


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        ok = got == want
        failed += 0 if ok else 1
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": got {got!r}, want {want!r}"))

    central = os.path.dirname(HERE)
    check("the type of a title", [pr_type(t) for t in ("fix: a", "feat(x)!: b", "docs: c", "nonsense")],
          [("fix", False), ("feat", True), ("docs", False), ("", False)])
    decl = merged({"setup": ["a"], "tests": [{"paths": ["tests/**/test_*.py"], "way": "unit"}], "not-tests": ["tests/fixtures/**"]},
                  None, {"tests": [{"paths": ["spec/*.py"], "way": "unit"}], "not-tests": ["tests/release/**"]})
    check("the layers merge: setup replaced, tests and not-tests added", (decl["setup"], len(decl["tests"]), decl["not-tests"]),
          (["a"], 2, ["tests/fixtures/**", "tests/release/**"]))
    check("no layer is no declaration", merged(None, None, {}.get(KEY)), None)
    check("a valid declaration has no problem", problems(decl, {"unit": {}}), [])
    check("a way of no repro: is a problem", problems(decl, {}) != [], True)
    named = merged({"tests": [{"paths": ["t/*.py"], "way": "unit", "check": "tests / Unit"}, {"paths": ["u/*.py"], "way": "unit", "check": 3}]})
    check("#842 an entry may name the required check that runs it, a name", problems(named, {"unit": {}}),
          ["test-first.tests[1].check: the name of the required check that runs these tests"])
    alts = merged({"tests": [{"paths": ["t/*.py"], "way": "unit", "check": ["a", "b *"]}, {"paths": ["u/*.py"], "way": "unit", "check": []},
                             {"paths": ["v/*.py"], "way": "unit", "check": ["a", " "]}]})
    check("#1545 a check may be a list of alternatives; an empty list or an empty name is refused",
          [p.split(":")[0] for p in problems(alts, {"unit": {}})], ["test-first.tests[1].check", "test-first.tests[2].check"])
    second = {"target": "network", "setup": ["make it one"]}
    check("#1966 an entry's `skipped` is a target and a list of commands, for a command way alone",
          [[p.split(":")[0] for p in problems(merged({"tests": [{"paths": ["t/*.py"], "way": w, "skipped": s}]}), {"unit": {}, "box": {"sandbox": "php-unit"}})]
           for w, s in (("unit", second), ("unit", {"target": "network"}), ("unit", {**second, "setup": []}), ("unit", {**second, "x": 1}), ("box", second))],
          [[]] + [["test-first.tests[0].skipped"]] * 4)
    check("C4: a scenario, a fixture or an expected output is never a test",
          tests_of(decl, ["tests/fixtures/test_x.py", "tests/release/test_s.py", "tests/a/test_b.py", "src/x.py"]),
          [("tests/a/test_b.py", "unit")])
    ok, msg = verdict("fix", [{"test": "t.py", "base": "reproduced", "head": "passed"}])
    check("C1: a test failing at the base and passing at the head passes, named", (ok, "`t.py` fails at the base and passes at the head" in msg), (True, True))
    ok, msg = verdict("fix", [{"test": "t.py", "base": "passed", "head": "passed"}])
    check("C3: a fix's test that passes at the base fails: it does not show the bug", (ok, msg.startswith("The test does not show the bug: `t.py`")), (False, True))
    ok, msg = verdict("fix", [{"test": "t.py", "base": "broken", "head": "passed"}])
    check("C3: one that only breaks at the base is named the same way", (ok, msg.startswith("The test does not show the bug")), (False, True))
    ok, msg = verdict("feat", [{"test": "t.py", "base": "broken", "head": "passed"}])
    check("#845: a feat's test that only breaks at the base (the code is new) fails as a missing test",
          (ok, msg.startswith("A test that fails before the change is missing") and "asserts on what it runs" in msg), (False, True))
    ok, msg = verdict("feat", [{"test": "t.py", "base": "reproduced", "head": "passed"}])
    check("#845: a feat's test that fails an assertion at the base passes", ok, True)
    ok, msg = verdict("feat", [{"test": "t.py", "base": "passed", "head": "passed"}])
    check("a feat's test that passes at the base fails as a missing test", (ok, msg.startswith("A test that fails before the change is missing")), (False, True))
    ok, msg = verdict("fix", [{"test": "t.py", "base": "reproduced", "head": "reproduced"}])
    check("a test that fails at the head fails, named", (ok, "`t.py` does not pass at the head" in msg), (False, True))
    ok, msg = verdict("fix", [{"test": "t.py", "base": "limit", "head": "passed"}])
    check("a test that could not run never passes", (ok, "could not run" in msg), (False, True))
    why = {"reason": "The run ended before any test reported (no JUnit report): the test could not run.", "lines": ["Error [ERR_X]"]}
    ok, msg = verdict("fix", [{"test": "t.py", "base": "limit", "head": "passed", "why": {"base": why}}])
    check("#1047 one that could not run says why, side by side, and never asks for a re-run",
          (ok, "`t.py` could not run at the base: The run ended before any test reported" in msg, "again" in msg), (False, True, False))
    check("#1047 its last error lines are fenced longer than any backticks in them", fence(["a ``` b"]), "````\na ``` b\n````")
    many = [{"test": f"tests/{d}/test_{i}.py", "way": "py", "spec": {"minutes": 2}} for d in ("a", "b") for i in range(3)]
    check("#1349 C2: three tests are one shard", [len(x["tests"]) for x in shards(many[:3], 6)], [3])
    check("#1349 C1: the shards hold every test once, a folder together, the same every run",
          ([[t["test"][6] for t in x["tests"]] for x in shards(many[::-1], 6, budget=12)], shards(many, 6, budget=12) == shards(many[::-1], 6, budget=12)),
          ([["a", "a", "a"], ["b", "b", "b"]], True))
    check("#1349 the shards never pass the cap", len(shards(many, 2, budget=1)), 2)
    check("#1349 no test, no shard", shards([], 3), [])
    check("#1349 a way with no minutes counts DEFAULT_MINUTES", minutes_of({"spec": {}}), DEFAULT_MINUTES)
    check("#1349 the cap is an integer from 1 to JOBS_MAX",
          [bool(problems(merged({"tests": [{"paths": ["t/*.py"], "way": "py"}], "jobs": j}), {"py": {}})) for j in (1, 20, 0, 21, True, "3")],
          [False, False, True, True, True, True])
    docs = [{"results": [{"test": "a", "base": "reproduced", "head": "passed"}, {"test": "z", "base": "passed", "head": "passed"}]},
            {"results": [{"test": "a", "base": "passed", "head": "passed"}]}, "not a dict"]
    check("#1349 C3: every job's results gathered, each test's first, a test with none unreached, one not planned left out",
          gathered(["a", "b"], docs), ([{"test": "a", "base": "reproduced", "head": "passed"}], ["b"]))
    first, second = {"test": "a", "base": "limit", "head": "passed"}, {"test": "a", "base": "reproduced", "head": "passed"}
    check("#1949 a result that could not run gives way to its second run's; any other stays the first",
          [gathered(["a"], [{"results": [r]} for r in pair])[0] for pair in ((first, second), (second, first), (first,))], [[second], [second], [first]])
    ok, msg = verdict("fix", [{"test": "a", "base": "reproduced", "head": "passed"}], ["b"])
    check("#1349 C4: a test no job reached fails the check, named, as not run", (ok, "`b` did not run" in msg, "`a` fails at the base" in msg), (False, True, True))

    with tempfile.TemporaryDirectory() as d:
        def sh(*args, cwd=d):
            subprocess.run(args, cwd=cwd, check=True, capture_output=True)

        def commit(files, msg):
            for path, text in files.items():
                os.makedirs(os.path.join(d, os.path.dirname(path)) or d, exist_ok=True)
                with open(os.path.join(d, path), "w") as fh:
                    fh.write(text)
            sh("git", "add", "-A")
            sh("git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg)
            return git(d, "rev-parse", "HEAD").stdout.strip()
        sh("git", "init", "-q", ".")
        policy = ("repro:\n  ways:\n    py:\n      layer: logic\n      test: tests/repro/test_issue_{n}.py\n      run: python3 {test}\n      junit: build/j.xml\n"
                  "test-first:\n  tests:\n    - paths: ['tests/**/test_*.py']\n      way: py\n  not-tests: ['tests/fixtures/**']\n")
        base = commit({".github/review-policy.yml": policy, "src/a.txt": "old\n"}, "chore: base")
        head = commit({"src/a.txt": "new\n", "tests/fixtures/test_f.py": "x"}, "fix: only a fixture")
        os.environ["REPO"] = "Acme/none-such"
        p = plan(d, central, "fix: only a fixture", base, head, "none-such", 1)
        check("C2/C4: a fix with only a fixture fails: the test is missing", (p["result"], p["message"].startswith("A test that fails before the change is missing")), ("fail", True))
        p = plan(d, central, "docs: words", base, head, "none-such", 1)
        check("C5: a docs pull request passes and says why, running nothing", (p["result"], "alters no behaviour" in p["message"], p["tests"]), ("pass", True, []))
        head2 = commit({"tests/unit/test_a.py": "x"}, "fix: with a test")
        p = plan(d, central, "fix: with a test", base, head2, "none-such", 7)
        check("C1: a fix with a test runs it, with its way's command filled", (p["result"], [t["test"] for t in p["tests"]], p["tests"][0]["spec"]["run"] if p["tests"] else ""),
              ("run", ["tests/unit/test_a.py"], "python3 tests/unit/test_a.py"))
        # The declaration is read at the base: a pull request widening
        # `not-tests` does not exempt itself.
        head3 = commit({".github/review-policy.yml": policy.replace("tests/fixtures/**", "tests/**")}, "fix: exempt")
        p = plan(d, central, "fix: exempt", base, head3, "none-such", 7)
        check("the declaration is the base's, never the pull request's", p["result"], "run")
        base4 = commit({".github/review-policy.yml": "high-risk: []\n"}, "chore: no declaration")
        head4 = commit({"tests/unit/test_b.py": "x"}, "fix: b")
        p = plan(d, central, "fix: b", base4, head4, "none-such", 7)
        check("B1: a fix in a repository that declares no test-first fails, saying how", (p["result"], f"declares no `{KEY}:`" in p["message"], "review-policy.yml" in p["message"]), ("fail", True, True))
    print("all tests passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


def main():
    args = sys.argv[1:]
    root = os.environ.get("DIR") or "."
    central = os.environ.get("CENTRAL") or os.path.dirname(HERE)
    if args == ["--test"]:
        return self_test()
    if args == ["plan"]:
        name = (os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY") or "").split("/")[-1]
        p = plan(root, central, os.environ.get("TITLE") or "", os.environ.get("BASE") or "HEAD^1", os.environ.get("HEAD") or "HEAD",
                 name, os.environ.get("NUMBER") or "0", os.environ.get("DECLARATION_AT_BASE") == "1",
                 autopilot=os.environ.get("AUTOPILOT") == "1")
        summary(p["message"])
        if os.environ.get("PLAN_FILE"):
            # #1149: the plan whole, for the autopilot's own run of the check.
            with open(os.environ["PLAN_FILE"], "w", encoding="utf-8") as fh:
                json.dump(p, fh)
        emit({"result": p["result"], "type": p["type"], "message": p["message"],
              "tests": json.dumps(p["tests"], separators=(",", ":")), "setup": json.dumps(p["setup"], separators=(",", ":")),
              "shards": json.dumps(p.get("shards") or [], separators=(",", ":")), "jobs": str(p.get("jobs") or 1)})
        if p["result"] == "fail":
            print(f"::error::{p['message']}")
            return 1
        return 0
    if args == ["run"]:
        tests = json.loads(os.environ.get("TESTS") or "[]")
        # #1349: the plan's every test, when these are one job's of several.
        others = [t["test"] for t in json.loads(os.environ.get("ALL_TESTS") or "[]") if isinstance(t, dict) and "test" in t]
        # #1349: the job's start (epoch seconds): its tests keep to its budget.
        started = os.environ.get("STARTED") or ""
        deadline = int(started) + BUDGET_MINUTES * 60 if started.isdigit() else None
        ok, message, results, unreached = run_reaching(root, central, tests, os.environ.get("TYPE") or "", os.environ.get("BASE") or "HEAD^1",
                                                       os.environ.get("HEAD") or "HEAD", others=others, deadline=deadline,
                                                       saved=(os.environ.get("RESULTS_FILE") or None) if os.environ.get("GATHERED") == "1" else None)
        if os.environ.get("RESULTS_FILE"):
            # #1149: the verdict and each test's outcomes, for the autopilot
            # and (#1349) for the job that gathers every job's.
            with open(os.environ["RESULTS_FILE"], "w", encoding="utf-8") as fh:
                json.dump({"ok": ok, "message": message, "results": results, "unreached": unreached}, fh)
        if os.environ.get("GATHERED") == "1":
            # #1349: one job of several: its part alone has no verdict (the
            # test that fails at the base may be another job's), so it never
            # fails on it; the job that gathers every job's results does.
            print(summary(f"Test first: this job's {len(tests)} tests ran, {len(unreached)} not reached; the verdict comes from "
                          "every job's results, in the job \"Test first (every job's results)\".", results, unreached))
            # #1949: the second pass of a test that could not run is a failed
            # job when it could not run again, or a re-run of the failed jobs
            # would only read the same results; one only unreached is not.
            return 1 if os.environ.get("AGAIN") == "1" and any(no_verdict(r) for r in results) else 0
        print(summary(message, results, unreached))
        if not ok:
            print(f"::error::{message}")
        return 0 if ok else 1
    if args == ["again"]:
        # #1349: the tests no job reached, and (#1949) those that could not
        # run, spread again over at most JOBS.
        plan_tests = [t for t in json.loads(os.environ.get("TESTS") or "[]") if isinstance(t, dict) and "test" in t]
        results, unreached = gathered([t["test"] for t in plan_tests], read_results(os.environ.get("RESULTS_DIR")))
        limited = [r["test"] for r in results if no_verdict(r)]
        left = [t for t in plan_tests if t["test"] in unreached or t["test"] in limited]
        jobs = os.environ.get("JOBS") or ""
        split = shards(left, int(jobs) if jobs.isdigit() else 1)
        said = [f"{', '.join(f'`{p}`' for p in paths)} {what}" for paths, what in ((unreached, "not reached"), (limited, "could not run")) if paths]
        print("Test first: " + (f"{'; '.join(said)}: they run again, once." if said else "every test was reached and gave a result."))
        emit({"count": str(len(left)), "shards": json.dumps(split, separators=(",", ":"))})
        return 0
    if args == ["gather"]:
        # #1349: one verdict from the results files of every job.
        expected = [t["test"] for t in json.loads(os.environ.get("TESTS") or "[]") if isinstance(t, dict) and "test" in t]
        results, unreached = gathered(expected, read_results(os.environ.get("RESULTS_DIR")))
        ok, message = verdict(os.environ.get("TYPE") or "", results, unreached)
        print(summary(message, results, unreached))
        if not ok:
            print(f"::error::{message}")
        return 0 if ok else 1
    if args == ["verdict"]:
        ok, message = verdict(os.environ.get("TYPE") or "", json.loads(os.environ.get("RESULTS") or "[]"))
        print(message)
        return 0 if ok else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
