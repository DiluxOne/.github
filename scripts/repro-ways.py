#!/usr/bin/env python3
"""The ways a repository reproduces a bug (#352): which test, where, with
what, for the layer the bug lives in.

A bug lives in a layer: `logic`, `browser`, `cli`, `api` or `workflow` (a
CI workflow's wiring: its triggers, its steps' order and conditions, #376).
The triage says which (on the issue's board, its state's `repro` layer,
#801; it was the `layer:<name>` label), knowing nothing of the
repository's tools. The repository says how it reproduces each layer: its
kind's pack gives the default (kinds/<kind>/pack.yml, `repro:`), and its own
.github/review-policy.yml may add a way, change one, or switch one off
(`repro: {ways: {name: false}}`). Nothing about a tool is written here or in
the workflows: a repository whose kind and policy declare no way for a layer
has none, whatever its stack, and `resolve` says why and how to declare one
(`why`) instead of guessing a stack (#376). The organisation's repos.yml
may hold a repository's `repro:` too (#377: `repro:`, under its name), read
between its pack's and its own policy's, so the repository still wins; the
installer proposes one there, from the repository's stack, for a
repository that declares none (policy/repro-stacks.yml, the stacks every
kind shares, recognised by scripts/detect.py).

A way is one entry of `repro.ways`:
  layer     the layer it reproduces, or a list of them; for a layer two
            ways cover, the repository's own comes first, then the pack's
            in the order written
  noun      what the comments call its test ("unit test", "browser test")
  test      the file the agent writes, `{n}` the issue's number
  needs     paths that must exist for the way to work (a trailing / is a folder)
  sandbox   `php-unit`: scripts/repro-sandbox.sh runs it (no network, no
            environment, read-only). Otherwise the way is a command:
  setup     commands, before the test is in the tree, with the network
  theme     a command that installs the theme a report names ({theme})
  run       the command that runs the test ({test}); scripts/repro-run.sh
            runs it with no environment and no network but the machine's own
  junit     the JUnit report `run` writes, which gives the verdict
  case      what that report names the test by (`{n}`), when no test case
            carries the test's file name (Go's TestIssue{n}, a .NET class
            Issue{n}Tests); the test's file name by default
  assertion a regular expression a failure's text matches when it is an
            assertion's and not the test breaking, for a framework whose
            words the built-in one does not know (Go's `file_test.go:9:`,
            .NET's `Assert.`); an exception's failure is never one
  teardown  a command after the verdict, best effort
  minutes   the most setup and run may take together
  context   files the writer reads whole; list: globs it sees by name;
  example   a glob whose first match it reads as the house style
  guide     what the writer must do and avoid, for this way
  lint      a command that checks the written test against the repository's
            own rules ({test}, #1974), run once, before the test is, by the
            reproduction alone: exit 0 accepts the test, exit 1 refuses it
            with the command's output, which goes to the writer for its
            second try, and anything else (or more than LINT_SECONDS) is a
            lint that could not run, after which the test is judged as
            without one; a tool that says "refused" with another code is
            wrapped. It runs from the repository's root on a plain checkout
            (with Composer's tools when there is a composer.json), before
            `setup`, with no environment but PATH, CI and an empty HOME, and
            with no shell: its words are split as a shell splits them, and
            `&&`, `|` or `$X` are plain text (a script holds those). The
            test is untrusted: the command only reads it, never executes it.
            It is no part of `spec`, so a sealed test never meets it again
  runs-step true when the way's test must run a step (#841): a test that
            does not run the step's command (the `run:` it took from the
            workflow, or a script a workflow of the repository calls,
            as its own word or a shell string's command, never a name a
            string only mentions) through a call that runs a process (`subprocess.run`, `call`,
            `check_call`, `check_output`, `Popen`, `os.system`, under any
            name) is broken, "the test runs no step", whatever its report
            says; one too deep to check is broken, saying so
  relay     {bin, script} (#1047): a command way whose run calls a tool
            that needs the runner's Docker daemon (wp-env), which the
            confined run cannot reach. scripts/repro-run.sh starts
            `script` (`{kind}` its pack's folder; the wordpress-plugin
            kind's wp-env-relay.py) as the runner's user before the run and
            puts a shim in the place of `bin` (a relative path, after
            setup: node_modules/.bin/wp-env) that hands it each call; it
            runs only `run <cli|tests-cli> <command...>`, inside wp-env's
            containers, from a copy of `bin`'s package (and what it loads)
            made outside the checkout before the test is in place, which
            the containers can write; `bin` is a link to that copy, and
            the checkout's .npmrc, package.json and .wp-env*.json are
            put back as they were, before the teardown, which runs as
            that copy's `stop` with a PATH that holds nothing of the
            checkout; its run that writes no report is `limit`, any
            other way's broken
  shots     for a browser way, the command that runs a pull request's
            affected specs ({tests}) through the screenshot configuration
            (scripts/screenshots.py, #564)
  fixed     a test no model writes (#707): the file (`{kind}` its pack's
            folder) the reproduction copies to `test` instead of calling the
            writer, `{n}` the issue's number and `{scenario}` its release
            scenario (`dx-scenario` mark, else the number) filled; a command
            way's, as the engine's test repository has (kinds/engine-test/)
`repro.affected` maps paths to the tests a pull request that touches them
runs (`{paths: [globs], tests: [paths]}`), instead of the whole suite.
`repro.smoke` (#479) lists the few specs a pull request runs beside the
mapped ones where the merge queue runs every suite (scripts/e2e-run.sh,
LEVEL=pr): the pack's, then the repository's.

  repro-ways.py resolve   the way for LAYER (default logic) in the repository
                          at DIR (default .): key=value lines (also to
                          $GITHUB_OUTPUT), way= empty when it declares none,
                          ready=yes|no for its `needs`, why= what keeps it
                          from reproducing (no way, settings not valid,
                          `needs` missing) and how to fix it; empty when ready
  repro-ways.py brief     the way's part of the writer's brief (markdown)
  repro-ways.py lint FILE exit 1, saying why, when FILE reads a stylesheet
                          as text: never a reproduction of how a page looks
  repro-ways.py way-lint SRC DIR
                          the way's `lint` (LINT, from resolve) on the test
                          SRC, put at TEST while it runs (#1974): when it
                          refuses it, outcome=refused (also to
                          $GITHUB_OUTPUT) and its output, cut at LINT_BYTES,
                          in DIR/output-tail.txt; nothing when it accepts it;
                          a warning with the reason when it could not run
  repro-ways.py failures JUNIT
                          what each failed or errored test case of a JUnit
                          report says (#1098): its name, then its message and
                          text, at most FAILURE_LINES lines of FAILURE_WIDTH
                          characters each, FAILURE_CASES cases and
                          FAILURE_CHARS in all, for the log; nothing for a
                          report with none or none that can be read
  repro-ways.py verdict JUNIT NAME [ASSERTION]
                          reproduced|passed|broken|environment from a JUnit
                          report, for the test file NAME (every case, when
                          no case names it nor any file: node:test's, #501);
                          broken, its reason on stderr after `dx-reason: `,
                          when SPEC (the way's, JSON from resolve) has
                          `runs-step` and its `test` runs no step (#841)
  repro-ways.py affected  the tests a pull request runs, from the changed
                          paths on stdin: JSON {"targeted", "tests", "repro",
                          "smoke"}
  repro-ways.py propose   the stack recognised in the repository at DIR and
                          the way it proposes (#377), as `repro:` takes it;
                          exit 1 when no stack is recognised
  repro-ways.py fixed     the way's `fixed` test (FIXED, from resolve),
                          filled for issue NUMBER whose body is BODY, written
                          to TEST (#707); exit 1 when the way has none
  repro-ways.py missing   exit 1, saying which way to declare (the one its
                          stack proposes, or the keys to write), when the
                          repository at DIR declares no way for `logic`:
                          neither its kind's pack, nor the organisation's
                          repos.yml, nor its own policy
  repro-ways.py --test    self-test

Environment: DIR, LAYER, NUMBER, CENTRAL (the organisation's checkout, for
`{kind}`: its kinds/<kind>/ folder, and its repos.yml), REPO_POLICY (default
DIR/.github/review-policy.yml), REPO (default GITHUB_REPOSITORY: its name in
repos.yml).
"""
import fnmatch
import importlib.util
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import repos_conf  # noqa: E402  repos.yml's one entry per repository (#562)
LAYERS = ("logic", "browser", "cli", "api", "workflow")
KEYS = {"layer", "noun", "test", "needs", "sandbox", "setup", "theme", "run", "junit", "case", "assertion", "teardown",
        "minutes", "context", "list", "example", "guide", "shots", "fixed", "runs-step", "relay", "lint"}
SANDBOXES = ("php-unit",)
# How the comments say each layer is reproduced.
WHERE = {"logic": "with a test of the code's logic", "browser": "in a browser", "cli": "through a command's output",
         "api": "through its API", "workflow": "with a test that runs the workflow's step with stubs (its script, its conditions, what it calls)"}
HOW = ("declare one in `repro.ways` of the repository's .github/review-policy.yml (or of its kind's pack, "
       "kinds/<kind>/pack.yml in DiluxOne/.github): the `layer` it reproduces, the `test` the agent writes "
       "(with `{n}`), the `run` command and the `junit` report it writes; scripts/repro-ways.py says what each key means")


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


schema = _load("issue_schema", "issue-schema.py")


def read(path):
    data = schema.read_yaml(path) if path and os.path.exists(path) else {}
    return data if isinstance(data, dict) else {}


def merged(pack, repo, org=None):
    """The pack's `repro:` with the repository's over it: a way named in both
    is the pack's with the repository's keys over it; `false` switches a way
    off; `affected` is the pack's entries and then the repository's. `org`,
    the organisation's repos.yml `repro:` for the repository (#377), goes
    between the two, the same way."""
    if org:
        pack = {"repro": merged(pack, {"repro": org})}
    base = pack.get("repro") if isinstance(pack.get("repro"), dict) else {}
    mine = repo.get("repro") if isinstance(repo.get("repro"), dict) else {}
    ways = {}
    for name, way in (base.get("ways") or {}).items():
        if isinstance(way, dict):
            ways[name] = dict(way)
    for name, way in (mine.get("ways") or {}).items():
        if way is False:
            ways.pop(name, None)
        elif isinstance(way, dict):
            ways[name] = {**ways.get(name, {}), **way}
    # The repository's ways first: for a layer two ways cover, its own wins.
    # Neither saying anything is no way at all: no stack is assumed (#376).
    own = [n for n in (mine.get("ways") or {}) if n in ways]
    ways = {**{n: ways[n] for n in own}, **{n: w for n, w in ways.items() if n not in own}}
    affected = [a for a in (base.get("affected") or []) + (mine.get("affected") or []) if isinstance(a, dict)]
    # #479: the smoke set, the few specs a pull request runs beside the
    # mapped ones where the merge queue runs every suite: the pack's, then
    # the repository's, each once.
    smoke = []
    for t in (base.get("smoke") or []) + (mine.get("smoke") or []):
        if isinstance(t, str) and t and t not in smoke:
            smoke.append(t)
    return {"ways": ways, "affected": affected, "smoke": smoke}


def problems(conf):
    """What is wrong with a merged `repro:`; empty when it is right."""
    out = []
    for name, way in conf["ways"].items():
        if not re.fullmatch(r"[a-z][a-z0-9-]*", str(name)):
            out.append(f"repro.ways: '{name}' is not a name")
        unknown = set(way) - KEYS
        if unknown:
            out.append(f"repro.ways.{name}: unknown keys {sorted(unknown)}")
        if not layers(way) or any(x not in LAYERS for x in layers(way)):
            out.append(f"repro.ways.{name}.layer: one of {', '.join(LAYERS)}, or a list of them")
        test = str(way.get("test") or "")
        if "{n}" not in test or test.startswith("/") or ".." in test.split("/"):
            out.append(f"repro.ways.{name}.test: a relative path with {{n}}")
        if way.get("sandbox") is not None and way.get("sandbox") not in SANDBOXES:
            out.append(f"repro.ways.{name}.sandbox: one of {', '.join(SANDBOXES)}")
        if way.get("assertion") is not None:
            try:
                re.compile(str(way["assertion"]))
            except re.error:
                out.append(f"repro.ways.{name}.assertion: a regular expression")
        if way.get("sandbox") is None and not (way.get("run") and way.get("junit")):
            out.append(f"repro.ways.{name}: a command way needs `run` and `junit`")
        if way.get("runs-step") is not None and not isinstance(way["runs-step"], bool):
            out.append(f"repro.ways.{name}.runs-step: true or false")
        if way.get("lint") is not None and not (isinstance(way["lint"], str) and "{test}" in way["lint"]):
            out.append(f"repro.ways.{name}.lint: a command with {{test}}")
        if way.get("fixed") is not None:
            fixed = str(way["fixed"])
            if not fixed or fixed.startswith("/") or ".." in fixed.split("/"):
                out.append(f"repro.ways.{name}.fixed: a relative path, or {{kind}}/<file>")
            if way.get("sandbox") is not None:
                out.append(f"repro.ways.{name}.fixed: a command way's, never a sandbox's")
        if way.get("relay") is not None:
            relay = way["relay"]
            if (not isinstance(relay, dict) or set(relay) != {"bin", "script"}
                    or not all(isinstance(v, str) and v and not v.startswith("/") and ".." not in v.split("/") for v in relay.values())):
                out.append(f"repro.ways.{name}.relay: {{bin, script}}, two relative paths (`script` may start with {{kind}}/)")
            elif way.get("sandbox") is not None:
                out.append(f"repro.ways.{name}.relay: a command way's, never a sandbox's")
    return out


def pack_of(kinds_dir, conf, name, policy):
    """(kind, its pack) for a repository: the first of its kinds in repos.yml
    (`conf`) with a pack in KINDS_DIR, else the kind its own policy names;
    ("", {}) when none has one."""
    entry = (conf.get("repos") or {}).get(name) if isinstance(conf.get("repos"), dict) else None
    kinds = [k.get("kind") for k in ((entry or {}).get("kinds") or []) if isinstance(k, dict)] or [policy.get("kind")]
    for kind in kinds:
        kind = str(kind or "").strip()
        if re.fullmatch(r"[a-z0-9-]+", kind) and os.path.isfile(os.path.join(kinds_dir, kind, "pack.yml")):
            return kind, read(os.path.join(kinds_dir, kind, "pack.yml"))
    return "", {}


def org_repro(conf, name):
    """The organisation's repos.yml `repro:` for repository NAME (#377), {}
    when it holds none or `false`."""
    entry = repos_conf.value(conf, name, "repro")
    return entry if isinstance(entry, dict) else {}


def by_design(conf, name):
    """repos.yml `repro: {NAME: false}`: the repository has no way by
    design (a disposable one, one with no code of its own); its bugs are
    still not handed to the autopilot, but the audit does not list it."""
    return repos_conf.value(conf, name, "repro") is False


def declares(conf, name, policy, kinds_dir):
    """The ways that reproduce a `logic` bug in repository NAME: its kind's
    pack, the organisation's repos.yml (`conf`) and its own policy, merged.
    Empty is a repository with no way (#377)."""
    _, pack = pack_of(kinds_dir, conf, name, policy)
    return [n for n, w in merged(pack, policy, org_repro(conf, name))["ways"].items() if "logic" in layers(w)]


def repo_name():
    return (os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY") or "").split("/")[-1]


def config(root, central, name=None):
    repo = read(os.environ.get("REPO_POLICY") or os.path.join(root, ".github", "review-policy.yml"))
    conf = read(os.path.join(central, "repos.yml"))
    name = repo_name() if name is None else name
    kind, pack = pack_of(os.path.join(central, "kinds"), conf, name, repo)
    return kind, merged(pack, repo, org_repro(conf, name))


# What a stack is recognised by is never under these: what a repository
# installs, builds or keeps of git.
SKIP_DIRS = {".git", "node_modules", "vendor", "build", "bin", "obj"}


def tree_of(root, limit=20000):
    """The repository's files at ROOT, relative, at most LIMIT; never a
    symbolic link, nor what it installs or builds."""
    out = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not os.path.islink(os.path.join(base, d)))
        rel = os.path.relpath(base, root)
        for f in sorted(files):
            if not os.path.islink(os.path.join(base, f)):
                out.append(f if rel == "." else f"{rel}/{f}")
            if len(out) >= limit:
                return out
    return out


def propose(root):
    """(stack, the way's name, the way) the repository at ROOT's stack
    proposes (policy/repro-stacks.yml, through scripts/detect.py), checked
    by problems() so it is always a valid way; None when none is."""
    detect = _load("detect", "detect.py")

    def text(path):
        try:
            with open(os.path.join(root, path), encoding="utf-8", errors="replace") as fh:
                return fh.read(65536)
        except OSError:
            return ""
    try:
        found = detect.stack_way(tree_of(root), text)
    except RuntimeError:  # too many files to read: no proposal, never a wrong one
        return None
    if not found or problems({"ways": {found[1]: found[2]}}):
        return None
    return found


def way_yaml(found):
    """A proposal as the `repro:` block that declares it."""
    detect = _load("detect", "detect.py")
    return "repro:\n  ways:\n" + detect.way_yaml(found[1], found[2], 4)


def missing(root, central, name=None):
    """"" when the repository at ROOT declares a way for `logic`; otherwise
    what to declare, with the way its stack proposes (#377)."""
    _, conf = config(root, central, name)
    if any("logic" in layers(w) for w in conf["ways"].values()):
        return ""
    found = propose(root)
    how = (f"its stack ({found[0]}) proposes this one, to correct where it is wrong:\n\n```yaml\n{way_yaml(found)}```" if found
           else f"no stack of policy/repro-stacks.yml is recognised in it; {HOW}")
    return f"this repository declares no way to reproduce a bug; {how}"


def layers(way):
    """The layers a way reproduces: `layer` is one, or a list."""
    value = way.get("layer")
    return [value] if isinstance(value, str) else [x for x in value] if isinstance(value, list) else []


def pick(conf, layer):
    """The first way, in the order declared, for LAYER; None when none."""
    for name, way in conf["ways"].items():
        if layer in layers(way):
            return name, way
    return None, None


def ready(root, needs):
    for path in needs or []:
        p = os.path.join(root, str(path))
        if str(path).endswith("/"):
            if not os.path.isdir(p):
                return False
        elif not os.path.exists(p):
            return False
    return True


def fill(text, number, central, kind, test=""):
    text = str(text).replace("{n}", str(number)).replace("{kind}", os.path.join(central, "kinds", kind))
    return text.replace("{test}", test) if test else text


def filled(value, number, central, kind, test=""):
    """VALUE, a way's key, with `fill` applied to every string in it (a
    list's items, a mapping's values: `relay`)."""
    if isinstance(value, str):
        return fill(value, number, central, kind, test)
    if isinstance(value, list):
        return [filled(x, number, central, kind, test) for x in value]
    if isinstance(value, dict):
        return {k: filled(v, number, central, kind, test) for k, v in value.items()}
    return value


def resolve(root, central, layer, number):
    layer = layer if layer in LAYERS else "logic"
    kind, conf = config(root, central)
    bad = problems(conf)
    name, way = pick(conf, layer)
    out = {"layer": layer, "way": "", "ready": "no", "problems": "; ".join(bad), "why": "", "proposed": ""}
    if bad:
        out["why"] = f"its reproduction settings are not valid ({out['problems']}); to fix them, {HOW}"
        return out
    if not way:
        covered = sorted({x for w in conf["ways"].values() for x in layers(w)})
        out["why"] = (f"this repository declares no way to reproduce a {layer} bug {WHERE[layer]} (its ways cover "
                      f"{', '.join(covered)}); to add one, {HOW}" if covered else
                      f"this repository declares no way to reproduce a bug; to reproduce one {WHERE[layer]}, {HOW}")
        # What its stack proposes, when it covers the layer (#377).
        found = propose(root)
        if found and layer in layers(found[2]):
            out["why"] += f"; its stack ({found[0]}) proposes the `{found[1]}` way below, in repos.yml `repro:` or its own policy"
            out["proposed"] = way_yaml(found)
        return out
    test = fill(way["test"], number, central, kind)
    is_ready = ready(root, way.get("needs"))
    out.update({
        "way": name,
        "test": test,
        "dir": os.path.dirname(test),
        "noun": str(way.get("noun") or "test"),
        "sandbox": str(way.get("sandbox") or ""),
        # #707: a test no model writes, copied as it is (`fixed`).
        "fixed": fill(way["fixed"], number, central, kind) if way.get("fixed") else "",
        # #1974: what checks the written test, beside `spec` and never in it:
        # `spec` is sealed, and a sealed test never meets the lint again.
        "lint": fill(way["lint"], number, central, kind, test) if way.get("lint") else "",
        "minutes": str(int(way.get("minutes") or 15)),
        "ready": "yes" if is_ready else "no",
        "why": "" if is_ready else (f"its `{name}` way needs {', '.join(str(x) for x in way.get('needs') or [])}, "
                                    "which this repository does not have yet; add them, or switch the way off "
                                    f"(`repro: {{ways: {{{name}: false}}}}`) and declare another"),
        # The command way whole, as JSON, for scripts/repro-run.sh.
        "spec": json.dumps({k: filled(v, number, central, kind, test)
                            for k, v in way.items() if k in ("setup", "theme", "run", "junit", "case", "assertion", "teardown", "minutes", "test", "runs-step", "relay")}, separators=(",", ":")),
    })
    return out


SCENARIO = re.compile(r"^\s*<!--\s*dx-scenario:\s*([a-z0-9-]+)\s*-->", re.M)


def fixed_test(text, number, body):
    """A way's `fixed` test for issue NUMBER (#707): `{n}` its number,
    `{scenario}` the release scenario its BODY's `dx-scenario` mark names
    (scripts/autopilot.py scenario_of), else its number. Nothing else of the
    report reaches it. Pure."""
    m = SCENARIO.search(body or "")
    return str(text).replace("{n}", str(int(number))).replace("{scenario}", m.group(1) if m else str(int(number)))


def write_fixed(src, dest, number, body):
    """The `fixed` test at SRC written to DEST for issue NUMBER."""
    with open(src, encoding="utf-8") as fh:
        text = fixed_test(fh.read(), number, body)
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write(text)


def brief(root, central, layer, number):
    kind, conf = config(root, central)
    name, way = pick(conf, layer if layer in LAYERS else "logic")
    if not way:
        return ""
    parts = [f"## How this repository reproduces a {layer} bug: the `{name}` way", "",
             f"Write ONE {way.get('noun') or 'test'} at `{fill(way['test'], number, central, kind)}`.", ""]
    if way.get("guide"):
        parts += [str(way["guide"]).strip(), ""]
    budget = 40000
    for path in way.get("context") or []:
        p = os.path.join(root, path)
        if os.path.isfile(p) and budget > 0:
            text = open(p, encoding="utf-8", errors="replace").read()[:min(budget, 15000)]
            budget -= len(text)
            parts += [f"## Repository file: {path}", "", "```", text, "```", ""]
    files = []
    for dirpath, _, names in os.walk(root):
        # Hidden folders are skipped but .github, where the workflows a
        # `workflow` way reads live (#376).
        if any(p.startswith(".") and p != ".github" for p in dirpath[len(root):].split("/")) or "node_modules" in dirpath or "vendor" in dirpath:
            continue
        for n in names:
            files.append(os.path.relpath(os.path.join(dirpath, n), root))
    files.sort()
    listed = [f for f in files if any(fnmatch.fnmatch(f, g) for g in way.get("list") or [])][:200]
    if listed:
        parts += ["## Test files there", ""] + [f"- {f}" for f in listed] + [""]
    if way.get("example"):
        example = next((f for f in files if fnmatch.fnmatch(f, way["example"]) and "/repro/" not in f), None)
        if example and budget > 0:
            parts += [f"## Example: {example}", "", "```", open(os.path.join(root, example), encoding="utf-8", errors="replace").read()[:min(budget, 12000)], "```", ""]
    return "\n".join(parts)


# A stylesheet read as text: a file-reading call with a .css path, in PHP,
# JavaScript or Python. How a page looks is the browser's to say (#352).
CSS_AS_TEXT = re.compile(
    r"\b(file_get_contents|fopen|file|readFileSync|readFile|open|read_text)\s*\([^;]*?\.css['\"]"
    r"|\bPath\s*\([^;)]*?\.css['\"]\s*\)\s*\.\s*read_(text|bytes)\b"
    r"|\b(Sabberworm|CssParser|csstree|postcss)\b")


def lint(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    m = CSS_AS_TEXT.search(text)
    return f"it reads a stylesheet as text ({m.group(0)[:60]}): how a page looks is reproduced in a browser" if m else ""


# How long a way's `lint` may take, and how much of its output is kept (#1974).
LINT_SECONDS = 120
LINT_BYTES = 4000


def lint_result(command, root, home, seconds):
    """(result, why, output) of the lint COMMAND run from ROOT: `accepted`
    (exit 0), `refused` (exit 1) or `unknown`, one that could not run, with
    why in one line. It is an argument list, never a shell's text, and `env`
    starts it with the three variables it gets, as repro-run.sh starts a
    test. Its whole process group ends with it."""
    try:
        words = shlex.split(command)
    except ValueError as err:  # a quote left open
        return "unknown", one_line(f"{err}: {command}"), ""
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(["env", "-i", f"PATH={os.environ.get('PATH') or os.defpath}", "CI=1", f"HOME={home}", *words],
                                cwd=root, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = proc.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        out.seek(0)
        text = out.read(LINT_BYTES).decode("utf-8", "replace")
    if code in (0, 1):
        return ("refused" if code else "accepted"), "", text
    if code is None:
        return "unknown", f"it took longer than {seconds} seconds", text
    if code < 0:
        return "unknown", f"signal {-code} ended it", text
    last = next((line for line in reversed(text.splitlines()) if line.strip()), "")
    return "unknown", one_line(f"exit {code}" + (f": {last}" if last else "")), text


def one_line(text, width=300):
    """TEXT as one line of at most WIDTH printable characters."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:width]


def way_lint(command, test, src, root=".", seconds=LINT_SECONDS):
    """`lint_result` of the way's lint COMMAND on the test SRC, which is at
    its own path TEST of ROOT only while the command runs: the way's setup
    comes after it, before the test is in the tree (#1974)."""
    if not command or not test or os.path.isabs(test) or ".." in test.split("/"):
        return "unknown", "no command, or not a test path", ""
    dest, made, moved, placed = os.path.join(root, test), [], False, False
    with tempfile.TemporaryDirectory() as tmp:
        before, home = os.path.join(tmp, "before"), os.path.join(tmp, "home")
        try:
            os.mkdir(home)
            folder = os.path.dirname(dest)
            while folder and not os.path.isdir(folder):
                made.append(folder)
                folder = os.path.dirname(folder)
            os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
            if os.path.lexists(dest):
                shutil.move(dest, before)
                moved = True
            placed = True
            shutil.copyfile(src, dest)
            return lint_result(command, root, home, seconds)
        except OSError as err:
            return "unknown", one_line(str(err)), ""
        finally:
            # Only what was put there: a file that could not be moved stays.
            if placed and os.path.lexists(dest):
                os.remove(dest)
            if moved:
                shutil.move(before, dest)
            for folder in made:
                try:
                    os.rmdir(folder)
                except OSError:  # never made, or the command left a file there
                    pass


def quoted(text):
    """TEXT, which may quote an untrusted test, for the log: no line of it is
    a workflow command, and only the random token gives them back."""
    token = secrets.token_hex(16)
    return f"::stop-commands::{token}\n{text}\n::{token}::"


# The calls that run a process, as `subprocess.<name>` or imported by name,
# and `os.system` (#841).
PROCESS_CALLS = {"run", "call", "check_call", "check_output", "Popen"}
NO_STEP = "the test runs no step"
# How the verdict's own reason starts on stderr, so that only it, never
# another line there, becomes the lane's reason (scripts/repro-run.sh).
REASON = "dx-reason: "


def too_big(err):
    """The reason a test the checker could not walk is refused (#841)."""
    return f"the test could not be checked for a step it runs ({type(err).__name__}: it is nested too deep or too large)"


# A script a step may call, by its file's name.
SCRIPT_FILE = re.compile(r"[\w.-]+\.(?:sh|bash|py|js|mjs|cjs|ts|rb|php|pl)(?![\w-])")


# What runs a script given as its next word: a shell (whose -c takes a
# command string) or an interpreter.
SHELLS = {"bash", "sh"}
INTERPRETERS = re.compile(r"(?:bash|sh|python[\d.]*|node|ruby|php|perl)")


def runs_script(text, called):
    """Whether the string TEXT, as a word or a shell command, runs one of the
    scripts CALLED: its command (its first word, after a shell or an
    interpreter and their flags, and inside a shell's -c string) is the
    script itself. A name it only mentions (`echo scripts/x.sh`) runs
    nothing (#841)."""
    import shlex

    def split(s):
        try:
            return shlex.split(s)
        except ValueError:
            return s.split()
    words = split(text)
    for _ in range(8):
        if not words or not INTERPRETERS.fullmatch(os.path.basename(words[0])):
            break
        shell, words, command = os.path.basename(words[0]) in SHELLS, words[1:], False
        while words and words[0][:1] in "-+" and len(words[0]) > 1:
            flag, words = words[0], words[1:]
            if shell and flag in ("-o", "+o") and words:
                words = words[1:]
            elif shell and not flag.startswith("--") and "c" in flag[1:]:
                command = True
        if command and words:
            words = split(words[0])
    if not words:
        return False
    first = words[0]
    return any(m.group(0) in called and m.end() == len(first) for m in SCRIPT_FILE.finditer(first))


def workflow_text(root):
    """Every workflow and action of the repository at ROOT, as one text: what
    a step's `run:` may call is named there."""
    import glob
    pats = (".github/workflows/*.yml", ".github/workflows/*.yaml", "workflow-templates/*.yml", "workflow-templates/*.yaml",
            ".github/actions/**/action.yml", ".github/actions/**/action.yaml", "action.yml", "action.yaml")
    out = []
    for pat in pats:
        for f in sorted(glob.glob(os.path.join(root, pat), recursive=True)):
            try:
                out.append(open(f, encoding="utf-8", errors="replace").read())
            except OSError:
                pass
    return "\n".join(out)


def process_calls(tree):
    """The calls in TREE that run a process: subprocess's run, call,
    check_call, check_output or Popen and os.system, through the module
    under any name (`import subprocess as sp`) or imported by name, under
    any name (`from subprocess import run as r`)."""
    import ast
    modules, named = {"subprocess": "subprocess", "os": "os"}, set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name in ("subprocess", "os"):
                    modules[a.asname or a.name] = a.name
        elif isinstance(node, ast.ImportFrom) and node.module in ("subprocess", "os"):
            want = PROCESS_CALLS if node.module == "subprocess" else {"system"}
            named |= {a.asname or a.name for a in node.names if a.name in want}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in modules and (
                f.attr in (PROCESS_CALLS if modules[f.value.id] == "subprocess" else {"system"})):
            yield node
        elif isinstance(f, ast.Name) and f.id in named:
            yield node


def step_names(tree, workflows):
    """The names in TREE that hold the step's command (#841), followed
    through assignments, a helper's parameters and its return value: what
    the test took from a step (`step["run"]`, `.get("run")`), or a string
    naming a script that a workflow of WORKFLOWS calls (`scripts/x.py`,
    `ROOT / "scripts" / "x.py"`). Returns (is_step, names): is_step(node)
    says whether an expression holds the step's command."""
    import ast
    called = {m.group(0) for m in SCRIPT_FILE.finditer(workflows)} if workflows else set()
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    names, returning = set(), set()

    def seed(n):
        if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value == "run":
            return True
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args
                and isinstance(n.args[0], ast.Constant) and n.args[0].value == "run"):
            return True
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return runs_script(n.value, called)
        if isinstance(n, ast.JoinedStr):
            # An f-string is one shell string: its placeholders stand for a word's part.
            text = "".join(v.value if isinstance(v, ast.Constant) else "X" for v in n.values)
            return runs_script(text, called)
        return False

    def walk(expr):
        """ast.walk, but an f-string's text is judged whole, not piece by piece."""
        todo = [expr]
        while todo:
            n = todo.pop()
            yield n
            kids = list(ast.iter_child_nodes(n))
            if isinstance(n, ast.JoinedStr):
                kids = [v.value for v in n.values if isinstance(v, ast.FormattedValue)]
            todo.extend(kids)

    def is_step(expr):
        for n in walk(expr):
            if seed(n) or (isinstance(n, ast.Name) and n.id in names):
                return True
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in returning:
                return True
        return False

    def targets(t):
        return [n.id for n in ast.walk(t) if isinstance(n, ast.Name)]

    grew = True
    while grew:
        before = (len(names), len(returning))
        for n in ast.walk(tree):
            if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)) and n.value is not None and is_step(n.value):
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                    names.update(targets(t))
            elif isinstance(n, ast.NamedExpr) and is_step(n.value):
                names.add(n.target.id)
            elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)) and is_step(n.iter):
                names.update(targets(n.target))
            elif isinstance(n, ast.withitem) and n.optional_vars is not None and is_step(n.context_expr):
                names.update(targets(n.optional_vars))
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in funcs:
                params = funcs[n.func.id].args
                pos = [a.arg for a in params.posonlyargs + params.args]
                for i, a in enumerate(n.args):
                    if i < len(pos) and is_step(a):
                        names.add(pos[i])
                for k in n.keywords:
                    if k.arg and is_step(k.value):
                        names.add(k.arg)
        for name, f in funcs.items():
            if any(isinstance(r, ast.Return) and r.value is not None and is_step(r.value) for r in ast.walk(f)):
                returning.add(name)
        grew = (len(names), len(returning)) != before
    return is_step


def runs_step(path, root="."):
    """"" when the Python test at PATH runs the step's command through a
    process call (subprocess's run, call, check_call, check_output or Popen,
    or os.system, under any name, see process_calls): the `run:` it took
    from the workflow, or a script that a workflow of the repository at ROOT
    calls (step_names). "the test runs no step" otherwise: one that only
    reads files and asserts on their text, or runs some other command (`echo
    hi`), reproduces nothing (#841). A file that cannot be read or parsed is
    pytest's to judge: ""; one too deep or too large to walk (RecursionError,
    MemoryError) is refused, saying so."""
    import ast
    try:
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    except (OSError, SyntaxError, ValueError):
        return ""
    except (RecursionError, MemoryError) as err:
        return too_big(err)
    try:
        is_step = step_names(tree, workflow_text(root))
        for call in process_calls(tree):
            if any(is_step(a) for a in call.args) or any(k.arg in (None, "args") and is_step(k.value) for k in call.keywords):
                return ""
    except (RecursionError, MemoryError) as err:
        return too_big(err)
    return NO_STEP


def gate(spec):
    """Why the way's SPEC (resolve's JSON) makes its test no verdict
    whatever its report says: its `runs-step` and a test that runs none
    (#841); "" otherwise, and for a way without the key."""
    try:
        spec = json.loads(spec) if isinstance(spec, str) else spec
    except ValueError:
        return ""
    if not isinstance(spec, dict) or spec.get("runs-step") is not True or not spec.get("test"):
        return ""
    return runs_step(spec["test"])


def judged(junit, name, assertion=None, spec=""):
    """The lane's verdict and why, when its way's gate decides it: broken,
    "the test runs no step", for a `runs-step` way's test that runs none,
    whatever the report says (#841); the report's verdict otherwise."""
    why = gate(spec)
    return ("broken", why) if why else (verdict(junit, name, assertion), "")


# What a failure that is an assertion's says, in the frameworks the packs
# use; a way's `assertion` replaces it.
ASSERTION = r"\bexpect\(|AssertionError|toBe|toEqual|toHave|assert|DID NOT RAISE"

# A classname that names a source file (Playwright's, Vitest's): a path, or
# a file's extension.
SOURCE_FILE = re.compile(r"/|\.(?:[cm]?[jt]sx?|py|php|go|rb|java|cs|rs|kt)$")


def verdict(junit, name, assertion=None):
    """reproduced when a test of NAME failed an assertion; passed when every
    test of NAME ran and passed; environment when the repository's setup
    beside it failed (the site, not the test, whatever became of the test),
    or its teardown failed and the test reached no verdict of its own; broken
    otherwise (no report, no test of NAME, an error that is not an
    assertion). A teardown that fails after the test failed an assertion,
    or passed, does not undo what the test showed."""
    report = report_of(junit, name)
    return report_verdict(*report, assertion=assertion) if report else "broken"


def report_of(junit, name):
    """(cases, mine) of a JUnit report: its every test case, and those of
    the test NAME; None when it cannot be read."""
    try:
        root = ET.parse(junit).getroot()
    except (OSError, ET.ParseError):
        return None
    cases = list(root.iter("testcase"))
    mine = [c for c in cases if name in " ".join(filter(None, (c.get("classname"), c.get("name"), c.get("file"))))]
    # node:test's junit reporter names no file: the title is `name` and
    # classname is "test" (#501). A report that attributes no case to any
    # file is the test's alone, as the reproduction runs it alone.
    if not mine and not any(c.get("file") or SOURCE_FILE.search(c.get("classname") or "") for c in cases):
        mine = cases
    return cases, mine


def report_verdict(cases, mine, assertion=None, left_out=()):
    """`verdict` of a report's CASES, those of the test being MINE. LEFT_OUT
    (#1966): the cases of MINE another run of the test answers for; "" when
    that is all of them, so the report says nothing of the test."""
    others = [c for c in cases if c not in mine and (c.find("failure") is not None or c.find("error") is not None)]
    after = [c for c in others if "teardown" in " ".join(filter(None, (c.get("classname"), c.get("name"), c.get("file")))).lower()]
    if len(after) < len(others):
        return "environment"
    kept = [c for c in mine if c not in left_out]
    own = "" if mine and not kept else mine_verdict(kept, assertion)
    return "environment" if after and own in ("broken", "") else own


def is_skipped(case):
    """Whether a test case was skipped and nothing else, as mine_verdict
    reads it."""
    return case.find("skipped") is not None and case.find("error") is None and case.find("failure") is None


def case_key(case):
    """What names a test case in two reports of the same test: its class
    and its name."""
    return case.get("classname") or case.get("class") or "", case.get("name") or ""


def has_skipped(junit, name):
    """Whether the report has a case of the test NAME that was skipped
    (#1966); False for one that cannot be read."""
    report = report_of(junit, name)
    return report is not None and any(is_skipped(c) for c in report[1])


def verdict_of_runs(junits, name, assertion=None):
    """One verdict for the test NAME from the reports of several runs of it
    (#1966: on a single site, then on a network). A case skipped in one
    report is left out of it only when another report has the same case and
    ran it; one that no run ran keeps the test broken, as in `verdict`. A
    report left with no case says nothing. Of what the reports say, the
    first of environment, broken, reproduced and passed."""
    reports = [report_of(junit, name) for junit in junits]
    ran = []
    for _, mine in (r or ((), ()) for r in reports):
        skipped = {case_key(c) for c in mine if is_skipped(c)}
        ran.append({case_key(c) for c in mine} - skipped)
    said = set()
    for i, report in enumerate(reports):
        if report is None:
            said.add("broken")
            continue
        elsewhere = set().union(*(keys for j, keys in enumerate(ran) if j != i))
        left_out = [c for c in report[1] if is_skipped(c) and case_key(c) in elsewhere]
        said.add(report_verdict(*report, assertion=assertion, left_out=left_out))
    return next((v for v in ("environment", "broken", "reproduced", "passed") if v in said), "broken")


def mine_verdict(mine, assertion=None):
    if not mine:
        return "broken"
    failed = False
    for c in mine:
        if c.find("error") is not None:
            return "broken"
        f = c.find("failure")
        if f is not None:
            text = " ".join(filter(None, (f.get("message"), f.get("type"), f.text)))
            # An exception that is not an assertion's (pytest's TypeError,
            # ImportError, KeyError) is a test that did not run, whatever
            # `assert` its traceback quotes from the test's source (#376).
            raised = re.match(r"\s*(?:[A-Za-z_]\w*\.)*([A-Za-z_]\w*(?:Error|Exception))\b", f.get("message") or "")
            if raised and raised.group(1) not in ("AssertionError", "Error", "AssertionFailedError", "ExpectationFailedException"):
                return "broken"
            # pytest.raises that saw nothing raised is an assertion too.
            if not re.search(assertion or ASSERTION, text):
                return "broken"
            # An element the test never found says its selector is wrong as
            # often as that the bug is there: no verdict. Only Playwright's
            # own words for it: its call log says "waiting for locator" on
            # every failed expect(locator), the element there or not (#366).
            if re.search(r"element\(s\) not found", text):
                return "broken"
            failed = True
        elif c.find("skipped") is not None:
            return "broken"
    return "reproduced" if failed else "passed"


def glob_rx(pattern):
    """fnmatch's pattern as a regular expression, where ** spans folders and
    * stays inside one."""
    return re.escape(pattern).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")


def glob_match(path, pattern):
    """fnmatch where ** spans folders and * stays inside one."""
    return re.fullmatch(glob_rx(pattern), path) is not None


def repro_tests(conf):
    """What a command way's reproduction test is called, as a pattern: its
    `test` with any issue number."""
    return [re.compile(re.escape(str(w["test"])).replace(r"\{n\}", "[1-9][0-9]*"))
            for w in conf["ways"].values() if w.get("sandbox") is None and w.get("test")]


# #1146: a test of an `affected` entry may name the changed file itself
# (`{path}`: the spec the pull request changes, as its head has it) or,
# through a glob, the specs named after it (`{stem}`: its name without
# folder or extension, `class-`, `trait-`, `interface-` or `abstract-` taken
# off and CamelCase written as kebab-case, so
# `includes/class-account-closing.php` and `src/AccountClosing.php` both
# give `account-closing`; a block's own file, edit.js or render.php, its
# folder's name). `{stem}` matches whole parts of a spec's name, between
# `-`, `_`, `.` or `/`, never part of a word: `log` is not `login`. The specs
# it names are the base branch's that the head still has, so a pull request
# cannot narrow its own run by adding one, nor by deleting one. A path for which it names none is not covered by that
# entry; a name too short or too common to say which specs it is gives none.
PLAIN_STEMS = {"index", "main", "block", "edit", "save", "view", "style", "styles", "editor", "script",
               "render", "frontend", "functions", "init", "plugin", "app"}


def stem_of(path, folder=True):
    name = os.path.splitext(os.path.basename(path))[0]
    name = re.sub(r"^(class|trait|interface|abstract)[-_.]", "", name)
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", name).lower().replace("_", "-")
    if name in PLAIN_STEMS and folder and os.path.dirname(path):
        return stem_of(os.path.dirname(path), folder=False)
    return "" if len(name) < 3 or name in PLAIN_STEMS or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", name) else name


STEM_MARK = "DXSTEMDX"


def convention(test, path, files, root="."):
    """The tests `test` names for the changed `path` (#1146), or None when it
    has no placeholder: then it is a test as it is written. `files` are the
    base branch's; `{path}` is the file as the head has it."""
    if "{path}" not in test and "{stem}" not in test:
        return None
    if "{stem}" not in test:
        want = test.replace("{path}", path)
        return [want] if os.path.isfile(os.path.join(root, want)) else []
    stem = stem_of(path)
    if not stem:
        return []
    rx = re.compile(glob_rx(test.replace("{path}", path).replace("{stem}", STEM_MARK)).replace(
        STEM_MARK, r"(?<![a-zA-Z0-9])(?i:" + re.escape(stem) + r")(?![a-zA-Z0-9])"))
    # The base's specs that the head still has: one the pull request deletes
    # runs nothing, so it covers nothing.
    return [f for f in files if rx.fullmatch(f) and os.path.isfile(os.path.join(root, f))]


def affected(conf, paths, root=".", base_files=None):
    """The tests a pull request runs: the reproduction tests it carries (the
    files there now, named as a way names its test), and the tests mapped to
    the paths it touches. Targeted only when every path it touches is one of
    those, or matches an entry of `affected` (one with no tests: what no test
    covers, such as a readme; one whose tests follow a convention, #1146,
    only when the convention names a test for it), and there is something to
    run; otherwise the whole suite runs, as before: a path no entry names may
    break any test."""
    named = repro_tests(conf)
    repro = sorted(p for p in paths if any(rx.fullmatch(p) for rx in named) and os.path.isfile(os.path.join(root, p)))
    tests, covered, files = [], set(repro), None
    for entry in conf["affected"]:
        hit = [p for p in paths if any(glob_match(p, g) for g in entry.get("paths") or [])]
        for p in hit:
            # A reproduction test runs as one (above), never through a suite.
            if p in repro:
                continue
            mine, plain = [], True
            for test in entry.get("tests") or []:
                if files is None and "{stem}" in test:
                    files = tree_of(root) if base_files is None else base_files
                found = convention(test, p, files or [], root)
                if found is None:
                    mine.append(test)
                else:
                    plain = False
                    mine += found
            if plain or mine:
                covered.add(p)
            for t in mine:
                if t not in tests:
                    tests.append(t)
    covered.update(p for p in paths if p in tests)
    every = bool(paths) and covered >= set(paths)
    # `mapped`: every path is named by an entry, even with nothing to run (a
    # unit test, a workflow), which the merge queue's group reads as "the
    # mapped specs and the smoke set" instead of the whole suite (#1146).
    mapped = bool(conf["affected"]) and every
    return {"targeted": mapped and bool(repro or tests), "mapped": mapped, "tests": tests, "repro": repro}


def emit(pairs):
    lines = []
    for k, v in pairs.items():
        v = str(v)
        lines.append(f"{k}<<DX_EOF\n{v}\nDX_EOF" if "\n" in v else f"{k}={v}")
    text = "\n".join(lines)
    print(text)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


FAILURE_LINES = 20
FAILURE_CASES = 5
FAILURE_WIDTH = 300
# The whole block, under what test-first.py keeps of a run's output (its
# last 4000 characters), with the outcome line after it (#1098).
FAILURE_CHARS = 3000


def failures(junit):
    """Lines saying what each failed or errored case of JUNIT says (#1098):
    `<classname> › <name>`, then its message and text, bounded. Empty when
    the report cannot be read or no case failed. Pure but for the read."""
    try:
        root = ET.parse(junit).getroot()
    except (ET.ParseError, OSError):
        return []
    out, shown = [], 0
    for case in root.iter("testcase"):
        bad = case.find("failure")
        if bad is None:
            bad = case.find("error")
        if bad is None:
            continue
        if shown == FAILURE_CASES:
            out.append("(more failed cases in the JUnit report)")
            break
        shown += 1
        text = "\n".join(x for x in ((bad.get("message") or "").strip(), (bad.text or "").strip()) if x)
        lines = text.splitlines() or ["(no message)"]
        block = [f"{case.get('classname') or ''} › {case.get('name') or ''}"[:FAILURE_WIDTH]]
        block += ["  " + line[:FAILURE_WIDTH] for line in lines[:FAILURE_LINES]]
        if len(lines) > FAILURE_LINES:
            block.append(f"  ({len(lines) - FAILURE_LINES} more lines)")
        if out and sum(len(x) + 1 for x in out + block) > FAILURE_CHARS:
            out.append("(more failed cases in the JUnit report)")
            break
        out.extend(block)
    total = 0
    for i, line in enumerate(out):
        total += len(line) + 1
        if total > FAILURE_CHARS:
            return out[:i] + ["(cut: more in the JUnit report)"]
    return out


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        ok = got == want
        failed += 0 if ok else 1
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": got {got!r}, want {want!r}"))

    central = os.path.dirname(HERE)
    # The repository it runs in is none of repos.yml's, whatever the runner says.
    os.environ["REPO"] = "Acme/none-such"
    with tempfile.TemporaryDirectory() as d:
        def repo(policy, files=()):
            for entry in os.listdir(d):
                shutil.rmtree(os.path.join(d, entry)) if os.path.isdir(os.path.join(d, entry)) else os.remove(os.path.join(d, entry))
            for f in (".github",) + tuple(os.path.dirname(x) for x in files if os.path.dirname(x)):
                os.makedirs(os.path.join(d, f), exist_ok=True)
            with open(os.path.join(d, ".github", "review-policy.yml"), "w") as fh:
                fh.write(policy)
            for f in files:
                if f.endswith("/"):
                    os.makedirs(os.path.join(d, f), exist_ok=True)
                else:
                    open(os.path.join(d, f), "w").write("x")

        wp = "kind: wordpress-plugin\n"
        repo(wp, ["tests/bootstrap.php", "tests/Unit/", ".wp-env.json", "package.json", "playwright.config.ts"])
        r = resolve(d, central, "browser", 69)
        check("C1 a wordpress plugin reproduces a browser bug with its browser way", (r["way"], r["test"], r["ready"], r["sandbox"]),
              ("browser", "tests/e2e/repro/issue-69.spec.ts", "yes", ""))
        spec = json.loads(r["spec"])
        check("C1 the command runs only the new test, in chromium", ("{test}" not in spec["run"], "chromium" in spec["run"], "tests/e2e/repro/issue-69.spec.ts" in spec["run"]), (True, True, True))
        r = resolve(d, central, "logic", 12)
        check("C2 a logic bug keeps the unit test", (r["way"], r["test"], r["sandbox"], r["ready"]), ("unit", "tests/Unit/Repro/Issue12Test.php", "php-unit", "yes"))
        check("C2 no layer is a logic bug", resolve(d, central, "", 12)["way"], "unit")
        check("C6 a plugin with no reproduction settings gets the pack's unit and browser",
              sorted({x for w in config(d, central)[1]["ways"].values() for x in layers(w)}), ["api", "browser", "cli", "logic"])
        check("a WP-CLI or REST bug in a plugin is a unit test there", (resolve(d, central, "cli", 3)["way"], resolve(d, central, "api", 3)["way"]), ("unit", "unit"))
        # #1032, #1132: the pack's other browser ways, the network's and the
        # single site's, come after `browser`; a repository that switches
        # all three off has none.
        repo(wp + "repro:\n  ways:\n    browser: false\n    browser-network: false\n    browser-single: false\n", ["tests/bootstrap.php", "tests/Unit/"])
        r = resolve(d, central, "browser", 69)
        check("C3 a repository with no browser way declares nothing for that layer", (r["way"], r["ready"]), ("", "no"))
        repo("kind: library\n")
        check("C3 a kind with no ways reproduces nothing in a browser", resolve(d, central, "browser", 1)["way"], "")
        # #376: no stack is assumed. A repository whose kind and policy
        # declare nothing has no way, and says how to declare one.
        r = resolve(d, central, "logic", 1)
        check("#376 C3 a repository that declares nothing has no way, not a PHP unit test",
              (r["way"], r["ready"], "declares no way to reproduce a bug" in r["why"], "repro.ways" in r["why"]), ("", "no", True, True))
        repo("high-risk: [scripts/**]\n", ["pyproject.toml", "tests/bootstrap.php", "tests/Unit/"])
        check("#376 C3 whatever files it has (Python, or PHP's own) it gets no way of a stack",
              (resolve(d, central, "logic", 1)["way"], resolve(d, central, "workflow", 1)["way"]), ("", ""))
        repo(wp, ["tests/bootstrap.php", "tests/Unit/"])
        check("#376 a plugin keeps its unit way: the pack declares it, nothing falls back",
              (resolve(d, central, "logic", 1)["way"], resolve(d, central, "logic", 1)["sandbox"], resolve(d, central, "logic", 1)["why"]), ("unit", "php-unit", ""))
        r = resolve(d, central, "workflow", 1)
        check("#376 C3 a layer no way covers says which it covers and how to add one",
              (r["way"], "no way to reproduce a workflow bug" in r["why"], "api, browser, cli, logic" in r["why"]), ("", True, True))
        repo(wp)
        check("#376 C3 a way whose files are missing says which", "tests/bootstrap.php, tests/Unit/" in resolve(d, central, "logic", 1)["why"], True)
        repo(wp + "repro:\n  ways:\n    bad:\n      layer: screen\n")
        check("#376 C3 settings that are not valid say so", "not valid" in resolve(d, central, "logic", 1)["why"], True)
        # This repository's own ways (#376): a Python test for a script's
        # logic, one that reads the workflow's file for its wiring.
        here = {"REPO_POLICY": os.path.join(central, ".github", "review-policy.yml")}
        saved = {k: os.environ.get(k) for k in here}
        os.environ.update(here)
        try:
            logic, wf, cli = (resolve(central, central, x, 366) for x in ("logic", "workflow", "cli"))
            spec = json.loads(logic["spec"])
            check("#376 C1 a logic bug here is a Python test, run by pytest with a JUnit report",
                  (logic["way"], logic["test"], logic["ready"], logic["sandbox"], "pytest" in spec["run"], "tests/repro/test_issue_366.py" in spec["run"], spec["junit"]),
                  ("python", "tests/repro/test_issue_366.py", "yes", "", True, True, "build/dx-repro-junit.xml"))
            check("#376 pytest is installed in setup, before the test is in the tree", any("pytest" in s for s in spec["setup"]), True)
            check("#376 C2 a workflow bug here is a workflow test (#841: one that runs the step)",
                  (wf["way"], wf["test"], wf["ready"], wf["noun"]), ("workflow", "tests/repro/test_issue_366.py", "yes", "workflow test"))
            check("#376 a script's command is a Python test too", cli["way"], "python")
            b = brief(central, central, "workflow", 375)
            check("#376 C2 the workflow way's brief lists the workflows and shows its example",
                  (".github/workflows/weekly-failure.yml" in b, "## Example: tests/examples/test_workflow.py" in b, "subprocess.run([\"bash\", \"-c\", script]" in b), (True, True, True))
            b = brief(central, central, "logic", 366)
            check("#376 C1 the logic way's brief shows how a script is loaded", ("## Example: tests/examples/test_logic.py" in b, "spec_from_file_location" in b), (True, True))
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        repo(wp + "repro:\n  ways:\n    cli:\n      layer: cli\n      noun: CLI test\n      test: tests/cli/issue-{n}.sh\n      run: bash {test}\n      junit: build/cli.xml\n")
        r = resolve(d, central, "cli", 5)
        check("a repository adds a way of its own", (r["way"], r["test"]), ("cli", "tests/cli/issue-5.sh"))
        repo(wp + "repro:\n  ways:\n    browser:\n      minutes: 30\n")
        check("a repository changes one key of the pack's way", resolve(d, central, "browser", 1)["minutes"], "30")
        repo(wp + "repro:\n  ways:\n    bad:\n      layer: screen\n      test: /etc/x\n")
        check("a wrong way says so and resolves to none", (resolve(d, central, "browser", 1)["way"] == "", "layer" in resolve(d, central, "browser", 1)["problems"]), (True, True))
        repo(wp, [".wp-env.json"])
        check("a way whose files are missing is not ready", resolve(d, central, "browser", 1)["ready"], "no")
        repo(wp, ["playwright.config.ts", "tests/e2e/specs/a.spec.ts"])
        b = brief(d, central, "browser", 69)
        check("C7 the brief asks for a phone, dark mode or another theme only when the report says so",
              ("only when the report talks about a phone" in b, "only when the report mentions it" in b, "another only when the report names it" in b,
               "tests/e2e/repro/issue-69.spec.ts" in b, "tests/e2e/specs/a.spec.ts" in b), (True, True, True, True, True))
        check("the brief forbids screenshots compared pixel by pixel", "toHaveScreenshot" in b, True)

        def lint_of(text, ext="php"):
            p = os.path.join(d, f"t.{ext}")
            open(p, "w").write(text)
            return bool(lint(p))
        check("C4 a unit test that reads CSS as text is rejected",
              (lint_of("$css = file_get_contents( DIR . '/assets/css/front.css' );"), lint_of("const css = fs.readFileSync('assets/front.css', 'utf8');", "ts")), (True, True))
        check("C4 a browser test that measures the page is not", lint_of("const box = await page.locator('.card').boundingBox();\nawait expect(page).toHaveCSS", "ts"), False)
        check("C4 a test naming a stylesheet in a URL is not", lint_of("await page.goto('/wp-admin/');\nexpect(href).toContain('front.css');", "ts"), False)
        check("C4 a logic test that builds a stylesheet's path is not",
              lint_of("$url = plugin_dir_path( __FILE__ ) . 'css/front.css';\nwp_enqueue_style( 'x', $url );"), False)
        check("C4 a Python test reading it through pathlib is", lint_of("css = Path('assets/front.css').read_text()", "py"), True)
        check("C4 one that reads it through a built path is",
              lint_of("$css = file_get_contents( plugin_dir_path( __FILE__ ) . 'css/front.css' );"), True)

        def junit_any(xml, name):
            p = os.path.join(d, "j.xml")
            open(p, "w").write(xml)
            return verdict(p, name)

        def junit(xml):
            return junit_any(xml, "issue-69.spec.ts")
        ok_setup = '<testcase name="sign in" classname="global.setup.ts"/>'
        check("C1 an assertion that fails reproduces",
              junit(f'<testsuites><testsuite>{ok_setup}<testcase name="x" classname="issue-69.spec.ts"><failure message="Error: expect(received).toBe(expected)"/></testcase></testsuite></testsuites>'), "reproduced")
        check("a test that passes does not", junit('<testsuites><testsuite><testcase name="x" classname="issue-69.spec.ts"/></testsuite></testsuites>'), "passed")
        check("C8 an error that is not an assertion is no verdict",
              junit('<testsuites><testsuite><testcase name="x" classname="issue-69.spec.ts"><failure message="TypeError: page.lokator is not a function"/></testcase></testsuite></testsuites>'), "broken")
        check("C8 a setup that failed is the environment, not the test",
              junit('<testsuites><testsuite><testcase name="s" classname="global.setup.ts"><failure message="Timeout"/></testcase><testcase name="x" classname="issue-69.spec.ts"><failure message="expect(x)"/></testcase></testsuite></testsuites>'), "environment")
        check("a teardown that fails after the test failed an assertion does not undo the reproduction",
              junit('<testsuites><testsuite><testcase name="x" classname="issue-69.spec.ts"><failure message="Error: expect(received).toBe(expected)"/></testcase><testcase name="t" classname="global.teardown.ts"><failure message="TypeError: Invalid URL"/></testcase></testsuite></testsuites>'), "reproduced")
        teardown = '<testcase name="t" classname="global.teardown.ts"><failure message="TypeError: Invalid URL"/></testcase>'
        check("a teardown that fails after the test passed does not undo the pass",
              junit(f'<testsuites><testsuite><testcase name="x" classname="issue-69.spec.ts"/>{teardown}</testsuite></testsuites>'), "passed")
        check("C8 a teardown that fails when the test errored is the environment",
              junit(f'<testsuites><testsuite><testcase name="x" classname="issue-69.spec.ts"><failure message="page.goto: Invalid URL"/></testcase>{teardown}</testsuite></testsuites>'), "environment")
        check("C8 even when the test itself never ran",
              junit('<testsuites><testsuite><testcase name="s" classname="global.setup.ts"><failure message="page.goto: Protocol error"/></testcase><testcase name="t" classname="global.teardown.ts"><failure message="TypeError: Invalid URL"/></testcase></testsuite></testsuites>'), "environment")
        check("C8 no test of the file is no verdict", junit("<testsuites><testsuite/></testsuites>"), "broken")
        # Playwright's report of a failed expect(locator): its message, and
        # the details with the call log as the failure's text (#366).
        def report(message, details):
            return ('<testsuites><testsuite><testcase name="x" classname="issue-69.spec.ts">'
                    f'<failure message="{message}">{details}</failure></testcase></testsuite></testsuites>')
        underline = ("Locator: .diluxone-users-account--guest a.diluxone-users-button\nExpected: &quot;none&quot;\n"
                     "Received: &quot;underline&quot;\nTimeout: 10000ms\nCall log:\n  - Expect &quot;toHaveCSS&quot; with timeout 10000ms\n"
                     "  - waiting for locator('.diluxone-users-account--guest a.diluxone-users-button')\n")
        check("#366 C1 an assertion on an element that exists reproduces, whatever its call log says",
              junit(report("Error: expect(locator).toHaveCSS(expected) failed", underline)), "reproduced")
        not_found = "Locator: .nope\nExpected: visible\nReceived: &lt;element(s) not found&gt;\nCall log:\n  - waiting for locator('.nope')\n"
        check("#366 C2 an element the test never found is no verdict (a wrong selector)",
              junit(report("Error: expect(locator).toBeVisible() failed", not_found)), "broken")
        check("C8 an element the test never found is no verdict (a wrong selector)",
              junit('<testsuites><testsuite><testcase name="x" classname="issue-69.spec.ts"><failure message="Error: expect(locator).toBeVisible() failed. Locator: .nope Expected: visible Received: &lt;element(s) not found&gt;"/></testcase></testsuite></testsuites>'), "broken")
        check("C8 no report is no verdict", verdict(os.path.join(d, "none.xml"), "issue-69.spec.ts"), "broken")
        # node:test's junit reporter: the title as name, classname="test",
        # no `file` (#501).
        def node_test(inner):
            return junit_any('<testsuites name="test"><testsuite name="test">'
                             f'<testcase name="the player keeps its volume" classname="test">{inner}</testcase></testsuite></testsuites>', "issue-239.test.mts")
        check("#501 a node:test assert that fails reproduces, with no file named",
              node_test('<failure type="testCodeFailure" message="Expected values to be strictly equal:">AssertionError [ERR_ASSERTION]: Expected values</failure>'), "reproduced")
        check("#501 a node:test report that passes passes", node_test(""), "passed")
        check("#501 a node:test TypeError is no verdict",
              node_test('<failure type="testCodeFailure" message="TypeError: x is not a function">TypeError: x is not a function</failure>'), "broken")
        check("#501 a report naming another file and none of the test's stays no verdict",
              junit('<testsuites><testsuite><testcase name="x" classname="other.spec.ts"/></testsuite></testsuites>'), "broken")
        # pytest's report (#376, junit_family=xunit1, so `file` names the test).
        def pytest_report(*cases):
            p = os.path.join(d, "p.xml")
            body = "".join(f'<testcase classname="tests.repro.test_issue_7" name="t{i}" file="tests/repro/test_issue_7.py">{c}</testcase>' for i, c in enumerate(cases))
            open(p, "w").write(f"<testsuites><testsuite>{body}</testsuite></testsuites>")
            return verdict(p, "test_issue_7.py")
        trace = "def test_x():\n&gt;       assert f() == 2\nE       TypeError: unsupported operand"
        check("#376 C1 a pytest assertion that fails reproduces", pytest_report('<failure message="assert 1 == 2">E  assert 1 == 2</failure>'), "reproduced")
        check("#376 a pytest exception is no verdict, whatever assert its traceback quotes",
              pytest_report(f'<failure message="TypeError: unsupported operand type(s)">{trace}</failure>'), "broken")
        check("#376 a dotted exception is no verdict either", pytest_report('<failure message="json.decoder.JSONDecodeError: Expecting value">assert x</failure>'), "broken")
        # #841: a `runs-step` way's test that runs no process is broken,
        # whatever its report says; one that runs the step is the report's.
        failed_report = pytest_report('<failure message="AssertionError: assert \'--flag\' in run">assert</failure>')
        grep_only = os.path.join(d, "grep_only.py")
        open(grep_only, "w").write("import yaml\n\ndef test_x():\n    assert '--flag' in open('w.yml').read()\n")
        stubbed = os.path.join(d, "stubbed.py")
        open(stubbed, "w").write("import subprocess\nimport yaml\n\ndef test_x(tmp_path):\n    script = yaml.safe_load(open('w.yml'))['jobs']['a']['steps'][0]['run']\n"
                                 "    subprocess.run(['bash', '-c', script])\n    assert False\n")

        def fixture(name, text):
            p = os.path.join(d, name)
            open(p, "w").write(text)
            return p
        named = fixture("named.py", "from subprocess import Popen as P\n\ndef test_x(s):\n    P(['bash', '-c', s.get('run')]).wait()\n")
        system = fixture("system.py", "import os\n\ndef test_x():\n    assert os.system('python3 scripts/fix-it.py') == 1\n")
        mention = fixture("mention.py", "import subprocess\n\ndef test_x():\n    assert 'subprocess.run' in open('w.yml').read()\n")
        broken = fixture("broken.py", "def test_x(:\n")
        # #841 (the maintainer's round): the step's command, not any command.
        echo = fixture("echo.py", "import subprocess\n\ndef test_x():\n    assert subprocess.run(['echo', 'hi']).returncode == 1\n")
        echo_bash = fixture("echo_bash.py", "import subprocess\nimport yaml\n\ndef test_x():\n    wf = yaml.safe_load(open('w.yml'))['jobs']['a']['steps'][0]['run']\n"
                            "    assert subprocess.run(['bash', '-c', 'echo hi']).returncode == 1\n")
        script = fixture("script.py", "import subprocess, sys\nfrom pathlib import Path\nROOT = Path(__file__).parent\nSCRIPT = ROOT / 'scripts' / 'fix-it.py'\n\n"
                         "def go(cmd, env):\n    return subprocess.run(cmd, env=env)\n\ndef test_x():\n    assert go([sys.executable, str(SCRIPT)], {}).returncode == 1\n")
        other = fixture("other.py", "import subprocess\n\ndef test_x():\n    assert subprocess.run(['python3', 'scripts/not-called.py']).returncode == 1\n")
        helper = fixture("helper.py", "import subprocess\nimport yaml\n\ndef step(name):\n    return next(s for s in yaml.safe_load(open('w.yml'))['steps'] if s['name'] == name)\n\n"
                         "def run_step(script):\n    return subprocess.run(['bash', '-c', script])\n\ndef test_x():\n    assert run_step(step('a')['run']).returncode == 1\n")
        env_only = fixture("env_only.py", "import subprocess\nimport yaml\n\ndef test_x():\n    s = yaml.safe_load(open('w.yml'))['steps'][0]\n"
                           "    assert subprocess.run(['true'], env={'X': s['run']}).returncode == 1\n")
        aliased = fixture("aliased.py", "import subprocess as sp\n\ndef test_x(step):\n    assert sp.run(['bash', '-c', step['run']]).returncode == 1\n")
        by_name = fixture("by_name.py", "from subprocess import run\n\ndef test_x(step):\n    assert run(['bash', '-c', step['run']]).returncode == 1\n")
        os_alias = fixture("os_alias.py", "import os as o\n\ndef test_x(step):\n    assert o.system(step['run']) == 1\n")
        aliased_echo = fixture("aliased_echo.py", "import subprocess as sp\n\ndef test_x():\n    assert sp.run(['echo', 'hi']).returncode == 1\n")
        os.makedirs(os.path.join(d, ".github", "workflows"), exist_ok=True)
        open(os.path.join(d, ".github", "workflows", "w.yml"), "w").write("jobs:\n  a:\n    steps:\n      - run: python3 .dx-central/scripts/fix-it.py --go\n")
        check("#841 runs_step: a call that runs the step runs a step; reading and mentioning one does not; a file that does not parse is pytest's",
              [runs_step(x, d) for x in (grep_only, stubbed, named, system, mention, broken, os.path.join(d, "none.py"))],
              [NO_STEP, "", "", "", NO_STEP, "", ""])
        check("#841 runs_step: echo hi is no step, nor a script no workflow calls, nor the step's run handed only as env",
              [runs_step(x, d) for x in (echo, echo_bash, other, env_only, aliased_echo)], [NO_STEP] * 5)
        check("#841 runs_step: the script a step calls, and the step's run through a helper, are the step",
              [runs_step(x, d) for x in (script, helper)], ["", ""])
        # #841 (the maintainer's last round): a script's name in a shell
        # string counts only when the string's command is the script.
        mentions = [fixture(f"mentions_{i}.py", "import subprocess\nfrom pathlib import Path\nROOT = Path('.')\n\ndef test_x():\n    assert " + call + ".returncode == 1\n")
                    for i, call in enumerate(("subprocess.run(['bash', '-c', 'echo scripts/fix-it.py'])",
                                              "subprocess.run('echo scripts/fix-it.py', shell=True)",
                                              "subprocess.run(['bash', '-c', f'echo {ROOT}/scripts/fix-it.py'])",
                                              "subprocess.run(['bash', '-c', 'cat fix-it.py.bak'])"))]
        check("#841 runs_step: a script's name a shell string only mentions runs no step", [runs_step(x, d) for x in mentions], [NO_STEP] * 4)
        runs = [fixture(f"runs_{i}.py", "import subprocess\nfrom pathlib import Path\nROOT = Path('.')\n\ndef test_x():\n    assert " + call + ".returncode == 1\n")
                for i, call in enumerate(("subprocess.run(['bash', '-c', 'scripts/fix-it.py --go'])",
                                          "subprocess.run('bash -e -o pipefail scripts/fix-it.py', shell=True)",
                                          "subprocess.run(['sh', '-ec', 'python3 -u .dx-central/scripts/fix-it.py --go'])",
                                          "subprocess.run(['bash', '-c', f'{ROOT}/scripts/fix-it.py'])",
                                          "subprocess.run(['bash', 'scripts/fix-it.py'])"))]
        check("#841 runs_step: a shell string whose command is the script runs the step", [runs_step(x, d) for x in runs], [""] * 5)
        check("#841 runs_script: the first word after bash/sh and their flags",
              [runs_script(s, {"x.sh"}) for s in ("x.sh", "bash -x x.sh a", "sh -c 'x.sh'", "bash -c \"echo x.sh\"", "echo x.sh", "bash --norc x.sh", "", "bash -c")],
              [True, True, True, False, False, True, False, False])
        check("#841 runs_step: an aliased module or a function imported by name is a process call",
              [runs_step(x, d) for x in (aliased, by_name, os_alias)], ["", "", ""])
        import ast as ast_mod
        real_parse = ast_mod.parse
        for err in (RecursionError, MemoryError):
            def boom(*a, _e=err, **k):
                raise _e()
            ast_mod.parse = boom
            try:
                got = runs_step(grep_only, d)
                gated = judged(os.path.join(d, "none.xml"), "x", None, json.dumps({"runs-step": True, "test": grep_only}))
            finally:
                ast_mod.parse = real_parse
            check(f"#841 a {err.__name__} from ast.parse is a refusal with its reason, not a crash",
                  (err.__name__ in got, "could not be checked" in got, gated[0], gated[1] == got), (True, True, "broken", True))
        deep = fixture("deep.py", "def test_x():\n    assert " + "-" * 200000 + "1\n")
        try:
            real_parse(open(deep).read())
            want = ""
        except (RecursionError, MemoryError) as err:
            want = too_big(err)
        except SyntaxError:
            want = ""
        check("#841 a test too deep for this Python's parser is refused with its reason, not a crash", runs_step(deep, d), want)
        p_xml = os.path.join(d, "p.xml")
        check("#841 C1 a grep-only workflow test is broken, the test runs no step, though its report failed an assertion",
              (failed_report, judged(p_xml, "test_issue_7.py", None, json.dumps({"runs-step": True, "test": grep_only}))),
              ("reproduced", ("broken", NO_STEP)))
        check("#841 C2 a stubbed-step workflow test that fails an assertion reproduces",
              judged(p_xml, "test_issue_7.py", None, json.dumps({"runs-step": True, "test": stubbed})), ("reproduced", ""))
        check("#841 a way without the key, or no SPEC, is the report's verdict",
              [judged(p_xml, "test_issue_7.py", None, s) for s in (json.dumps({"test": grep_only}), "", "not json")],
              [("reproduced", "")] * 3)
        check("#841 problems: runs-step is true or false",
              problems({"ways": {"w": {"layer": "workflow", "test": "t/{n}", "run": "x", "junit": "j", "runs-step": "yes"}}}),
              ["repro.ways.w.runs-step: true or false"])
        linted = {"layer": "logic", "test": "t/{n}", "run": "x", "junit": "j"}
        check("#1974 problems: a lint is a command with {test}",
              [problems({"ways": {"w": {**linted, "lint": v}}}) for v in ("x {test}", "x", "", ["x {test}"])],
              [[]] + [["repro.ways.w.lint: a command with {test}"]] * 3)
        with tempfile.TemporaryDirectory() as tree:
            src = os.path.join(tree, "src")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("the test")
            check("#1974 way_lint: exit 1 refuses with the command's output, exit 0 accepts, and the test is out of the tree after",
                  ([way_lint(c, "t/r/7.py", src, tree) for c in ("bash -c 'cat t/r/7.py; exit 1'", "cat t/r/7.py")], os.path.exists(os.path.join(tree, "t"))),
                  ([("refused", "", "the test"), ("accepted", "", "the test")], False))
            check("#1974 way_lint: another exit, a signal, a time that ran out or no test at all is a lint that could not run, with why in one line",
                  [way_lint(c, "t/7.py", f, tree, 1)[:2] for c, f in (("bash -c \"printf 'a\\nb\\t c\\n\\n'; exit 2\"", src), ("bash -c 'kill -9 $$'", src), ("sleep 9", src), ("true", src + ".none"))]
                  + [way_lint("true", "../7.py", src, tree)[0]],
                  [("unknown", "exit 2: b c"), ("unknown", "signal 9 ended it"), ("unknown", "it took longer than 1 seconds"),
                   ("unknown", f"[Errno 2] No such file or directory: '{src}.none'"), "unknown"])
            check("#1974 way_lint: no more than LINT_BYTES of its output",
                  len(way_lint("bash -c 'yes | head -c 9999; exit 1'", "t/7.py", src, tree)[2]), LINT_BYTES)
            check("#1974 way_lint: no shell reads the command, and a quote left open is a lint that could not run",
                  [way_lint(c, "t/7.py", src, tree)[::2] for c in ("echo t/7.py; exit 1 && $HOME", "x 't/7.py")],
                  [("accepted", "t/7.py; exit 1 && $HOME\n"), ("unknown", "")])
        said = quoted("::error::x").splitlines()
        check("#1974 quoted: no line of the output is a workflow command",
              (said[0].startswith("::stop-commands::"), said[1], said[2] == f"::{said[0].removeprefix('::stop-commands::')}::"), (True, "::error::x", True))
        relayed = {"layer": "browser", "test": "t/{n}", "run": "x", "junit": "j"}
        check("#1047 problems: a relay is {bin, script}, two relative paths, of a command way",
              [problems({"ways": {"w": {**relayed, "relay": r}}}) for r in
               ({"bin": "node_modules/.bin/wp-env", "script": "{kind}/wp-env-relay.py"}, {"bin": "/usr/bin/docker", "script": "x"},
                {"bin": "a"}, "wp-env")],
              [[]] + [["repro.ways.w.relay: {bin, script}, two relative paths (`script` may start with {kind}/)"]] * 3)
        check("#1047 a relay's paths are filled like the way's other keys",
              filled({"bin": "node_modules/.bin/wp-env", "script": "{kind}/r.py"}, 7, "/c", "k"),
              {"bin": "node_modules/.bin/wp-env", "script": "/c/kinds/k/r.py"})
        check("#376 an AssertionError with a message reproduces", pytest_report('<failure message="AssertionError: the bot has a cap">assert</failure>'), "reproduced")
        check("#376 a pytest.raises that saw nothing raised reproduces",
              pytest_report('<failure message="Failed: DID NOT RAISE &lt;class \'ValueError\'&gt;">E   Failed: DID NOT RAISE</failure>'), "reproduced")
        check("#376 a passing pytest test passes", pytest_report(""), "passed")
        check("#376 a test file that does not import is no verdict",
              junit_any('<testsuites><testsuite><testcase classname="" name="tests.repro.test_issue_7" file="tests/repro/test_issue_7.py"><error message="collection failure"/></testcase></testsuite></testsuites>', "test_issue_7.py"), "broken")

        way = {"browser": {"layer": "browser", "test": "tests/e2e/repro/issue-{n}.spec.ts", "run": "x", "junit": "y"}}
        conf = merged({"repro": {"ways": way, "affected": [{"paths": ["assets/**/*.css", "templates/**"], "tests": ["tests/e2e/specs/layout.spec.ts"]}]}}, {})
        repo(wp, ["tests/e2e/repro/issue-69.spec.ts", "tests/e2e/repro/helpers.ts"])
        check("C5 a pull request touching mapped paths runs the reproduction and the mapped tests",
              affected(conf, ["assets/css/front.css", "tests/e2e/repro/issue-69.spec.ts"], d),
              {"targeted": True, "mapped": True, "tests": ["tests/e2e/specs/layout.spec.ts"], "repro": ["tests/e2e/repro/issue-69.spec.ts"]})
        check("C5 a file beside the reproduction tests that is not one is not run, and keeps it whole",
              affected(conf, ["assets/css/front.css", "tests/e2e/repro/helpers.ts"], d), {"targeted": False, "mapped": False, "tests": ["tests/e2e/specs/layout.spec.ts"], "repro": []})
        check("C5 a reproduction test the pull request deletes is not run",
              affected(conf, ["assets/css/front.css", "tests/e2e/repro/issue-70.spec.ts"], d)["repro"], [])
        check("C5 one touching nothing mapped runs the whole suite", affected(conf, ["includes/a.php"], d)["targeted"], False)
        check("C5 one touching a mapped path and an unmapped one runs the whole suite",
              affected(conf, ["assets/css/front.css", "includes/a.php"], d)["targeted"], False)
        docs = merged({"repro": {"ways": way, "affected": [{"paths": ["assets/**/*.css"], "tests": ["tests/e2e/specs/layout.spec.ts"]}, {"paths": ["readme.txt"], "tests": []}]}}, {})
        check("C5 a path an entry maps to no tests (the changelog) keeps it targeted",
              affected(docs, ["assets/css/front.css", "readme.txt"], d)["targeted"], True)
        check("#1146 C3 a change mapped only to paths with no tests runs nothing, yet is mapped for the queue",
              {k: v for k, v in affected(docs, ["readme.txt"], d).items() if k in ("targeted", "mapped")}, {"targeted": False, "mapped": True})
        check("C5 a change to a mapped test itself keeps it targeted",
              affected(docs, ["assets/css/front.css", "tests/e2e/specs/layout.spec.ts"], d)["targeted"], True)
        check("C5 a repository that maps nothing runs the whole suite", affected(merged({}, {}), ["assets/a.css"], d)["targeted"], False)
        # #1146: the tests a convention names, from the repository's files.
        repo(wp, ["tests/e2e/specs/account-closing.spec.ts", "tests/e2e/network/account-closing-network.spec.ts",
                  "tests/e2e/specs/layout.spec.ts", "tests/e2e/support/ui.ts", "node_modules/x/account-closing.spec.ts"])
        conv = merged({"repro": {"ways": way, "affected": [
            {"paths": ["tests/e2e/**/*.spec.ts"], "tests": ["{path}"]},
            {"paths": ["includes/**", "src/**", "assets/**"], "tests": ["tests/e2e/**/*{stem}*.spec.ts"]},
            {"paths": ["readme.txt"], "tests": []}]}}, {})
        check("#1146 C1 a source file runs the specs named after it, nothing outside the repository's own",
              affected(conv, ["includes/class-account-closing.php", "readme.txt"], d),
              {"targeted": True, "mapped": True, "tests": ["tests/e2e/network/account-closing-network.spec.ts", "tests/e2e/specs/account-closing.spec.ts"], "repro": []})
        check("#1146 C1 CamelCase is the same name", affected(conv, ["src/AccountClosing.php"], d)["tests"],
              ["tests/e2e/network/account-closing-network.spec.ts", "tests/e2e/specs/account-closing.spec.ts"])
        check("#1146 C1 a spec the pull request changes runs itself", affected(conv, ["tests/e2e/specs/layout.spec.ts"], d),
              {"targeted": True, "mapped": True, "tests": ["tests/e2e/specs/layout.spec.ts"], "repro": []})
        check("#1146 C2 a source file no spec is named after runs the whole suite",
              affected(conv, ["includes/class-account-closing.php", "includes/billing.php"], d)["targeted"], False)
        check("#1146 C2 a name too common says nothing", affected(conv, ["includes/index.php"], d)["targeted"], False)
        check("#1146 C2 a test helper nothing maps runs the whole suite", affected(conv, ["tests/e2e/support/ui.ts"], d)["targeted"], False)
        check("#1146 C2 a deleted spec runs nothing of itself, so the whole suite", affected(conv, ["tests/e2e/specs/gone.spec.ts"], d)["targeted"], False)
        repo(wp, ["tests/e2e/repro/issue-69.spec.ts", "tests/e2e/specs/layout.spec.ts"])
        check("#1146 a reproduction test runs as one, not as its own spec too",
              affected(conv, ["tests/e2e/repro/issue-69.spec.ts"], d), {"targeted": True, "mapped": True, "tests": [], "repro": ["tests/e2e/repro/issue-69.spec.ts"]})
        check("#1146 the names", [stem_of(p) for p in ["a/class-foo-bar.php", "src/FooBar.php", "x/foo_bar.js", "x/ab.css", "main.js", "blocks/calendar/edit.js", "blocks/edit/index.js"]],
              ["foo-bar", "foo-bar", "foo-bar", "", "", "calendar", ""])
        repo(wp, ["tests/e2e/specs/login.spec.ts", "tests/e2e/specs/editor.spec.ts", "tests/e2e/specs/blocks.spec.ts", "tests/e2e/specs/calendar-view.spec.ts"])
        check("#1146 C2 a name matches whole parts, never part of a word: log is not login, block not blocks",
              [affected(conv, [p], d)["targeted"] for p in ["includes/log.php", "assets/block.json", "assets/edit.js"]], [False, False, False])
        check("#1146 C1 a block's own file runs the specs named after its folder",
              affected(conv, ["assets/calendar/edit.js"], d)["tests"], ["tests/e2e/specs/calendar-view.spec.ts"])
        check("#1146 C2 the specs come from the base: one the pull request adds does not narrow its own run",
              affected(conv, ["includes/login.php", "tests/e2e/specs/login.spec.ts"], d, base_files=[])["targeted"], False)
        check("#1146 C2 nor by deleting one the base has",
              affected(conv, ["includes/billing.php"], d, base_files=["tests/e2e/specs/billing.spec.ts"])["targeted"], False)
        check("#1146 C1 and one the base has does",
              affected(conv, ["includes/login.php"], d, base_files=["tests/e2e/specs/login.spec.ts"])["tests"], ["tests/e2e/specs/login.spec.ts"])
        check("#479 C3 the smoke set is the pack's, then the repository's, each once, never a non-string",
              merged({"repro": {"smoke": ["tests/e2e/specs/smoke.spec.ts"]}}, {"repro": {"smoke": ["tests/e2e/specs/smoke.spec.ts", "tests/e2e/specs/login.spec.ts", 3]}})["smoke"],
              ["tests/e2e/specs/smoke.spec.ts", "tests/e2e/specs/login.spec.ts"])
        check("#479 C3 none said is none", merged({}, {})["smoke"], [])
        check("** spans folders, * does not", (glob_match("assets/css/a.css", "assets/**/*.css"), glob_match("assets/a.css", "assets/**/*.css"), glob_match("assets/css/a.css", "assets/*.css")), (True, True, False))

        # #377: the organisation's repos.yml between the pack and the
        # repository, and the way a repository's stack proposes.
        unit = {"layer": "logic", "test": "tests/repro/test_issue_{n}.py", "run": "pytest {test}", "junit": "build/repro.xml"}
        both = merged({"repro": {"ways": {"a": {"layer": "logic", "test": "p/{n}", "run": "p", "junit": "p.xml"}}}},
                      {"repro": {"ways": {"a": {"run": "mine"}}}}, {"ways": {"a": {"run": "org", "junit": "org.xml"}, "b": unit}})
        check("#377 org's ways go over the pack's, the repository's over both, its own first",
              (list(both["ways"]), both["ways"]["a"]["run"], both["ways"]["a"]["junit"]), (["a", "b"], "mine", "org.xml"))
        check("#377 a way the organisation declares, the repository may switch off",
              list(merged({}, {"repro": {"ways": {"b": False}}}, {"ways": {"b": unit}})["ways"]), [])
        org_conf = {"repos": {"api": {"kinds": []}, "plugin": {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}]}},
                    "repro": {"api": {"ways": {"pytest": unit}}}}
        kinds_dir = os.path.join(central, "kinds")
        check("#377 declares: repos.yml's way, the pack's (by repos.yml's kind, else the policy's), none for one that says nothing",
              (declares(org_conf, "api", {}, kinds_dir), declares(org_conf, "plugin", {}, kinds_dir), declares(org_conf, "site", {}, kinds_dir),
               declares(org_conf, "site", {"kind": "wordpress-plugin"}, kinds_dir)), (["pytest"], ["unit", "integration"], [], ["unit", "integration"]))
        # #1517: the plugin pack's integration way covers logic too, after
        # `unit`, so a reproduction (the first way of its layer) still
        # writes a unit test.
        check("#1517 a plugin's first logic way is still the unit one",
              declares(org_conf, "plugin", {}, kinds_dir)[0], "unit")
        check("#377 `false` in repos.yml: no way, by design", (by_design({"repro": {"x": False}}, "x"), by_design(org_conf, "api"),
                                                               declares({"repro": {"x": False}}, "x", {}, kinds_dir)), (True, False, []))
        check("#377 a way only for the browser is no way for a logic bug",
              declares({}, "x", {"repro": {"ways": {"e2e": {"layer": "browser", "test": "e/{n}", "run": "x", "junit": "j"}}}}, kinds_dir), [])
        with tempfile.TemporaryDirectory() as c:
            os.makedirs(os.path.join(c, "kinds"))
            with open(os.path.join(c, "repos.yml"), "w") as fh:
                fh.write("repos:\n  api: {kinds: []}\nrepro:\n  api:\n    ways:\n      pytest: {layer: logic, test: 'tests/repro/test_issue_{n}.py', run: 'pytest {test}', junit: build/repro.xml}\n")
            repo("", [])
            r = resolve(d, c, "logic", 7)
            check("#377 the organisation's way of another repository is not this one's", r["way"], "")
            os.environ["REPO"] = "Acme/api"
            try:
                r = resolve(d, c, "logic", 7)
                check("#377 resolve reads the organisation's repos.yml for the repository it runs in", (r["way"], r["test"]), ("pytest", "tests/repro/test_issue_7.py"))
                check("#377 missing: nothing for a repository the organisation declares a way for", missing(d, c), "")
            finally:
                os.environ["REPO"] = "Acme/none-such"
        # C2: a .NET test project proposes `dotnet test` with a JUnit logger.
        repo("", ["src/Api/Api.csproj", "Api.sln"])
        os.makedirs(os.path.join(d, "tests", "Api.Tests"))
        with open(os.path.join(d, "tests", "Api.Tests", "Api.Tests.csproj"), "w") as fh:
            fh.write('<Project Sdk="Microsoft.NET.Sdk"><ItemGroup><PackageReference Include="Microsoft.NET.Test.Sdk" /></ItemGroup></Project>')
        found = propose(d)
        check("C2 a *.csproj test project proposes a dotnet test way with a JUnit logger",
              (found[0], "dotnet test tests/Api.Tests/Api.Tests.csproj" in found[2]["run"], '--logger "junit;LogFilePath=' in found[2]["run"], found[2]["junit"]),
              ("dotnet-test", True, True, "build/repro.xml"))
        check("C2 the proposal is a valid way", problems({"ways": {found[1]: found[2]}}), [])
        r = resolve(d, central, "logic", 9)
        check("#377 a repository with no way: why names the proposed way, and proposed is its repro: block",
              ("proposes the `dotnet-test` way" in r["why"], r["proposed"].startswith("repro:\n  ways:\n    dotnet-test:\n")), (True, True))
        check("#377 a browser bug gets no proposal of a logic way", resolve(d, central, "browser", 9)["proposed"], "")
        said = missing(d, central)
        check("#377 missing: says it declares none, with the way to declare", ("declares no way" in said, "dotnet-test:" in said), (True, True))
        repo("", ["README.md"])
        check("#377 no stack recognised: no proposal, and missing gives the keys to write",
              (propose(d), "no stack of policy/repro-stacks.yml" in missing(d, central), "`junit`" in missing(d, central)), (None, True, True))
        repo("", ["node_modules/x/pytest.ini"])
        check("#377 what a repository installs is not its stack", propose(d), None)
        # Every stack's way reaches a verdict on the report its tools write
        # (issue 7): a failed assertion reproduces, an exception does not.
        reports = {
            "php-phpunit": ('<testsuites><testsuite name="Issue7Test" file="/w/tests/Repro/Issue7Test.php"><testcase name="test_sum" class="Issue7Test" classname="Issue7Test" file="/w/tests/Repro/Issue7Test.php" line="9"><failure type="PHPUnit\\Framework\\ExpectationFailedException">Issue7Test::test_sum\nFailed asserting that 1 is identical to 2.</failure></testcase></testsuite></testsuites>',
                            '<testsuites><testsuite><testcase name="test_sum" classname="Issue7Test" file="/w/tests/Repro/Issue7Test.php"><error type="Error">Error: Call to undefined function sum()</error></testcase></testsuite></testsuites>'),
            "python-pytest": ('<testsuites><testsuite name="pytest"><testcase classname="tests.repro.test_issue_7" name="test_sum" file="tests/repro/test_issue_7.py" line="3"><failure message="assert 1 == 2">def test_sum():\n&gt;       assert sum([1]) == 2\nE       assert 1 == 2</failure></testcase></testsuite></testsuites>',
                              '<testsuites><testsuite><testcase classname="tests.repro.test_issue_7" name="test_sum" file="tests/repro/test_issue_7.py"><failure message="ImportError: cannot import name \'x\'">E   ImportError</failure></testcase></testsuite></testsuites>'),
            "dotnet-test": ('<testsuites><testsuite name="Api.Tests.dll"><testcase classname="Api.Tests.Repro.Issue7Tests" name="Api.Tests.Repro.Issue7Tests.Sum_is_two" time="0.01"><failure type="failure" message="Assert.Equal() Failure: Values differ&#10;Expected: 2&#10;Actual:   1">at Api.Tests.Repro.Issue7Tests.Sum_is_two()</failure></testcase></testsuite></testsuites>',
                            '<testsuites><testsuite><testcase classname="Api.Tests.Repro.Issue7Tests" name="Sum_is_two"><failure type="failure" message="System.NullReferenceException : Object reference not set to an instance of an object.">at Api.Sum()</failure></testcase></testsuite></testsuites>'),
            "go-test": ('<testsuites><testsuite name="example.com/api/repro" tests="1" failures="1"><testcase classname="example.com/api/repro" name="TestIssue7" time="0.00"><failure message="Failed" type="">=== RUN   TestIssue7\n    issue7_test.go:12: Sum() = 1, want 2\n--- FAIL: TestIssue7 (0.00s)\n</failure></testcase></testsuite></testsuites>',
                        '<testsuites><testsuite><testcase classname="example.com/api/repro" name="TestIssue7"><failure message="Failed" type="">panic: runtime error: index out of range [recovered]\n\t/w/repro/issue7_test.go:12 +0x1d\n</failure></testcase></testsuite></testsuites>'),
            "node-vitest": ('<testsuites><testsuite name="tests/repro/issue-7.test.ts"><testcase classname="tests/repro/issue-7.test.ts" name="sum &gt; is two" time="0.002"><failure message="expected 1 to be 2 // Object.is equality" type="AssertionError">AssertionError: expected 1 to be 2</failure></testcase></testsuite></testsuites>',
                            '<testsuites><testsuite><testcase classname="tests/repro/issue-7.test.ts" name="sum"><failure message="sum is not a function" type="TypeError">TypeError: sum is not a function</failure></testcase></testsuite></testsuites>'),
            "node-jest": ('<testsuites><testsuite name="sum"><testcase classname="sum is two" name="sum is two" file="tests/repro/issue-7.test.js"><failure>Error: expect(received).toBe(expected)\n\nExpected: 2\nReceived: 1</failure></testcase></testsuite></testsuites>',
                          '<testsuites><testsuite><testcase classname="sum" name="sum" file="tests/repro/issue-7.test.js"><failure>TypeError: sum is not a function</failure></testcase></testsuite></testsuites>'),
        }
        detect = _load("detect", "detect.py")
        stacks = detect.stacks()
        check("#377 every stack has its reports here", sorted(reports), sorted(stacks))
        got = {}
        for stack, (asserted, broke) in reports.items():
            way = detect.filled(stacks[stack]["way"], "a/b.x")
            name = fill(way.get("case") or os.path.basename(way["test"]), 7, central, "")
            out = []
            for xml in (asserted, broke):
                with open(os.path.join(d, "r.xml"), "w") as fh:
                    fh.write(xml)
                out.append(verdict(os.path.join(d, "r.xml"), name, way.get("assertion")))
            got[stack] = tuple(out)
        check("#377 every stack's report: a failed assertion reproduces, an exception is no verdict", got, {s: ("reproduced", "broken") for s in reports})
        check("#377 an assertion that is not a regular expression is said", problems({"ways": {"go": {"layer": "logic", "test": "t/{n}", "run": "x", "junit": "j", "assertion": "("}}}),
              ["repro.ways.go.assertion: a regular expression"])
        os.symlink("/etc/hostname", os.path.join(d, "pytest.ini"))
        check("#377 a symbolic link is never read nor matched", propose(d), None)
        # #707 option A: the test repository reproduces a bug with a fixed
        # test, no model, as its pack's change calls none.
        org = _load("org", "org.py")
        test_repo = org.test_repo(org.load(os.path.join(central, "org.yml")))
        conf = read(os.path.join(central, "repos.yml"))
        check("#707 the test repository has a way to reproduce a bug: repos.yml says no `repro: false` for it, and its pack declares one",
              (by_design(conf, test_repo), declares(conf, test_repo, {}, os.path.join(central, "kinds")) != []), (False, True))
        repo("")
        os.environ["REPO"] = test_repo
        try:
            r = resolve(d, central, "logic", 41)
            spec = json.loads(r["spec"])
        finally:
            os.environ["REPO"] = "Acme/none-such"
        check("#707 its way is ready, a command's, with a fixed test of its pack (no model writes it)",
              (r["ready"], r["sandbox"], r["fixed"] == os.path.join(central, "kinds", "engine-test", "repro-fixed.py"), os.path.isfile(r["fixed"]), "{n}" in r["test"] + spec["run"]),
              ("yes", "", True, True, False))
        check("#707 every layer reproduces with it there (the triage's label never leaves it with no way)",
              {layer: bool(pick(config(d, central, test_repo)[1], layer)[1]) for layer in LAYERS}, {layer: True for layer in LAYERS})
        check("#707 fixed_test: {n} the issue's, {scenario} its mark's, else its number; nothing else of the report",
              (fixed_test("{scenario}/{n} {test}", 7, "<!-- dx-scenario: bug-reproduced -->\n### What happened?"), fixed_test("{scenario}", 7, "says <!-- dx-scenario: x y -->")),
              ("bug-reproduced/7 {test}", "7"))
        check("#707 problems: a fixed test is a relative path, and a command way's", (
              problems({"ways": {"f": {"layer": "logic", "test": "t/{n}", "run": "x", "junit": "j", "fixed": "../x"}}}),
              problems({"ways": {"f": {"layer": "logic", "test": "t/{n}", "sandbox": "php-unit", "fixed": "{kind}/x"}}})),
              (["repro.ways.f.fixed: a relative path, or {kind}/<file>"], ["repro.ways.f.fixed: a command way's, never a sandbox's"]))
        import subprocess
        got = []
        for greeting in ("helo\n", "hello\n", None):
            repo("", [] if greeting is None else ["scenarios/bug-reproduced/greeting.md"])
            if greeting is not None:
                open(os.path.join(d, "scenarios", "bug-reproduced", "greeting.md"), "w").write(greeting)
            write_fixed(r["fixed"], os.path.join(d, spec["test"]), 41, "<!-- dx-scenario: bug-reproduced -->\n")
            rc = subprocess.run(["bash", "-c", spec["run"]], cwd=d, capture_output=True).returncode
            got.append((rc, verdict(os.path.join(d, spec["junit"]), os.path.basename(spec["test"]), spec.get("assertion"))))
        check("#707 the fixed test reproduces while the scenario's greeting says helo, and passes when it does not or there is none",
              got, [(1, "reproduced"), (0, "passed"), (0, "passed")])
    with tempfile.TemporaryDirectory() as d:
        rep = os.path.join(d, "j.xml")
        long = "\n".join(f"line {i}" for i in range(FAILURE_LINES + 3))
        cases = "".join(f'<testcase name="t{i}" classname="c.spec.ts"><failure message="m{i}"/></testcase>' for i in range(FAILURE_CASES))
        open(rep, "w").write('<testsuites><testsuite><testcase name="ok" classname="a.spec.ts"/>'
                             '<testcase name="off" classname="a.spec.ts"><failure message="Error: expect(received).toBe(expected)">'
                             f'Expected: 1\nReceived: 2</failure></testcase><testcase name="long" classname="b.spec.ts"><error>{long}</error></testcase>'
                             f'{cases}</testsuite></testsuites>')
        got = failures(rep)
        check("#1098 C1 a failed case: its name, then its message and text",
              got[:4], ["a.spec.ts › off", "  Error: expect(received).toBe(expected)", "  Expected: 1", "  Received: 2"])
        check("#1098 C1 an errored case too, cut at FAILURE_LINES lines",
              (got[4], got[4 + FAILURE_LINES], got[5 + FAILURE_LINES]), ("b.spec.ts › long", f"  line {FAILURE_LINES - 1}", "  (3 more lines)"))
        check("#1098 C1 at most FAILURE_CASES cases, then a line saying there are more",
              (sum(1 for x in got if " › " in x), got[-1]), (FAILURE_CASES, "(more failed cases in the JUnit report)"))
        open(rep, "w").write('<testsuites><testsuite><testcase name="ok" classname="a"/></testsuite></testsuites>')
        wide = "".join(f'<testcase name="w{i}" classname="w.spec.ts"><failure message="{"x" * 900}">{(("y" * 900) + chr(10)) * 30}</failure></testcase>' for i in range(3))
        open(rep, "w").write(f"<testsuites><testsuite>{wide}</testsuite></testsuites>")
        got = failures(rep)
        check("#1098 the block stays under FAILURE_CHARS, its lines under FAILURE_WIDTH, and says it was cut",
              (sum(len(x) + 1 for x in got) <= FAILURE_CHARS + 40, max(len(x) for x in got) <= FAILURE_WIDTH + 2, got[-1].startswith("(")), (True, True, True))
        open(rep, "w").write('<testsuites><testsuite><testcase name="ok" classname="a"/></testsuite></testsuites>')
        check("#1098 C1 nothing for a report with no failure, nor one that cannot be read",
              (failures(rep), failures(os.path.join(d, "none.xml"))), ([], []))
        # #1966: one verdict from the runs of one test on two sites.
        def report(file, **states):
            tags = {"ran": "", "skipped": "<skipped/>", "failed": '<failure message="Failed asserting that 1 is 2."/>'}
            path = os.path.join(d, file)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("<testsuites><testsuite>" + "".join(f'<testcase class="T" file="T.php" name="{n}">{tags[s]}</testcase>'
                                                             for n, s in states.items()) + "</testsuite></testsuites>")
            return path

        def both(one, two):
            return verdict_of_runs([report("one.xml", **one), report("two.xml", **two)], "T.php")
        check("#1966 a case one run skipped and the other ran is the other's, whichever ran it",
              [both({"a": "ran", "b": "skipped"}, {"a": "ran", "b": "ran"}), both({"a": "ran", "b": "skipped"}, {"a": "skipped", "b": "ran"}),
               both({"b": "skipped"}, {"b": "ran"})], ["passed"] * 3)
        check("#1966 a failure in either run is reproduced", [both({"a": "ran", "b": "skipped"}, {"a": "ran", "b": "failed"}),
                                                              both({"a": "failed", "b": "skipped"}, {"a": "ran", "b": "ran"})], ["reproduced"] * 2)
        check("#1966 a case no run ran, one the other run has not, or a report that cannot be read, is broken",
              [both({"a": "ran", "b": "skipped"}, {"a": "ran", "b": "skipped"}), both({"a": "ran", "b": "skipped"}, {"a": "ran"}),
               verdict_of_runs([report("one.xml", a="ran", b="skipped"), os.path.join(d, "none.xml")], "T.php")], ["broken"] * 3)
        check("#1966 a report has skipped cases of the test, or none, or cannot be read",
              [has_skipped(report("one.xml", b="skipped"), "T.php"), has_skipped(report("one.xml", b="ran"), "T.php"),
               has_skipped(report("one.xml", b="skipped"), "Other.php"), has_skipped(os.path.join(d, "none.xml"), "T.php")],
              [True, False, False, False])
        check("#1966 one report alone still counts a skipped case as broken", verdict(report("one.xml", a="ran", b="skipped"), "T.php"), "broken")
    print(f"{'all tests passed' if not failed else f'{failed} failed'}")
    return 1 if failed else 0


def main():
    args = sys.argv[1:]
    root = os.environ.get("DIR") or "."
    central = os.environ.get("CENTRAL") or os.path.dirname(HERE)
    layer = os.environ.get("LAYER") or "logic"
    number = os.environ.get("NUMBER") or "0"
    if args == ["--test"]:
        return self_test()
    if args == ["resolve"]:
        r = resolve(root, central, layer, number)
        if r["problems"]:
            print(f"::warning::repro: {r['problems']}", file=sys.stderr)
        emit(r)
        return 0
    if args == ["brief"]:
        print(brief(root, central, layer, number))
        return 0
    if len(args) == 2 and args[0] == "lint":
        why = lint(args[1])
        if why:
            print(why)
            return 1
        return 0
    if len(args) == 3 and args[0] == "way-lint":
        result, why, text = way_lint(os.environ.get("LINT") or "", os.environ.get("TEST") or "", args[1], root)
        if text and result != "accepted":
            print(quoted(text))
        if result == "refused":
            os.makedirs(args[2], exist_ok=True)
            with open(os.path.join(args[2], "output-tail.txt"), "w", encoding="utf-8") as fh:
                fh.write(text)
            emit({"outcome": "refused"})
        elif result == "unknown":
            print("::warning::lint command could not run: " + why.replace("%", "%25"))
        return 0
    if len(args) == 2 and args[0] == "failures":
        for line in failures(args[1]):
            print(line)
        return 0
    if len(args) in (3, 4) and args[0] == "verdict":
        got, why = judged(args[1], args[2], args[3] if len(args) == 4 and args[3] else None, os.environ.get("SPEC") or "")
        if why:
            print(f"{REASON}{why}", file=sys.stderr)
        print(got)
        return 0
    if args == ["propose"]:
        found = propose(root)
        if not found:
            print("no stack of policy/repro-stacks.yml is recognised here")
            return 1
        print(f"# {found[0]}\n{way_yaml(found)}", end="")
        return 0
    if args == ["fixed"]:
        src, dest = os.environ.get("FIXED") or "", os.environ.get("TEST") or ""
        if not src or not dest or not os.path.isfile(src):
            print(f"the way has no fixed test to write ({src or 'none'})", file=sys.stderr)
            return 1
        write_fixed(src, dest, number, os.environ.get("BODY") or "")
        print(f"wrote {dest} from {src}")
        return 0
    if args == ["missing"]:
        why = missing(root, central)
        print(why or "this repository declares a way to reproduce a bug")
        return 1 if why else 0
    if args == ["affected"]:
        _, conf = config(root, central)
        paths = [line.strip() for line in sys.stdin if line.strip()]
        # #1146: the specs a convention names are the base's (BASE_REF).
        base_files, ref = None, os.environ.get("BASE_REF") or ""
        if ref and not ref.startswith("-"):
            done = subprocess.run(["git", "ls-tree", "-r", "--name-only", ref], cwd=root, capture_output=True, text=True, check=False)
            base_files = done.stdout.splitlines() if done.returncode == 0 else []
        print(json.dumps(dict(affected(conf, paths, root, base_files), smoke=conf.get("smoke") or [])))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
