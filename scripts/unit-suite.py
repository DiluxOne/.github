#!/usr/bin/env python3
"""The unit suite of a kind, as its pack declares it once (#1069).

A kind's pack (kinds/<kind>/pack.yml `unit:`) says how its unit tests run:
what to `prepare` in the tree before any test (a plugin's compiled
translations, which are never committed), the `tools` that needs, the
`command` and the `suite` it runs. The shared unit job, `make pre-pr`, the
"Test first" check and the reproduction sandbox (scripts/repro-sandbox.sh)
all read it here, so a test passes or fails the same in all four.

The kind is KIND, else the first kind repos.yml gives GITHUB_REPOSITORY,
else the `kind:` of DIR's .github/review-policy.yml (DIR defaults to .). A kind with no `unit:` (or no kind) prepares nothing and
runs PHPUnit on tests/Unit, as the sandbox always did. `unit:` is read from
the organisation's pack only, never from a repository's policy, which a
pull request controls: the kind a repository names only selects a pack.

  unit-suite.py prepare [DIR]   run the kind's `prepare` in DIR; exit 1
                                when a step fails
  unit-suite.py tools [DIR]     the apt packages of `tools` whose command is
                                not on PATH, one per line; with DIR, only
                                when a `prepare` step applies to it
  unit-suite.py command         the command, one argument per line
  unit-suite.py suite           the suite
  unit-suite.py run [ARGS...]   prepare ., then the command on the suite,
                                with ARGS after it
  unit-suite.py --test          self-test

`command` and `run` read the installed PHPUnit's major in . (#1110), or
in REPRO_VENDOR when set (Test first's run-ref mounts that vendor over a
clean copy, #1116): on PHPUnit 13 or later `--do-not-cache-result`, which
it deprecates (ending "OK, but there were issues!" with exit 1), is
dropped from the declared command; on 10 or later the command carries
`--cache-directory build/.phpunit.cache`, since the sandbox leaves only
build/ writable (#1116); 9 or older, or unknown, keep it as declared.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CENTRAL = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import policy  # noqa: E402  the YAML reader and the packs (scripts/policy.py)

DEFAULT = {"prepare": [], "tools": [], "command": ["php", "vendor/bin/phpunit", "--no-coverage", "--do-not-cache-result"],
           "suite": "tests/Unit"}
KIND_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
PACKAGE_RE = re.compile(r"[a-z0-9][a-z0-9+.-]*")
COMMAND_RE = re.compile(r"[A-Za-z0-9_.+-]+")


def kind_of(directory):
    """KIND, else the first kind repos.yml gives GITHUB_REPOSITORY (the
    organisation's word, as scripts/repro-ways.py reads it), else the kind
    DIR's policy names; '' for none."""
    kind = os.environ.get("KIND") or ""
    if not kind:
        listed = [k for k in policy.repo_kinds(os.environ.get("GITHUB_REPOSITORY") or "") if os.path.isfile(policy.pack_path(k))]
        kind = listed[0] if listed else ""
    if not kind:
        own = policy.load_yaml(os.path.join(directory, ".github", "review-policy.yml"))
        kind = (own if isinstance(own, dict) else {}).get("kind") or ""
    return str(kind).strip()


def declared(pack):
    """The `unit:` of PACK (a dict), checked, with the defaults for what it
    leaves out. Raises ValueError on one that is not a declaration."""
    unit = (pack or {}).get("unit")
    if unit is None:
        return dict(DEFAULT)
    if not isinstance(unit, dict):
        raise ValueError("`unit:` is a mapping: {prepare, tools, command, suite}")
    out = dict(DEFAULT)
    prepare = []
    for step in unit.get("prepare") or []:
        if not isinstance(step, dict) or not isinstance(step.get("run"), list) or not step["run"] or not isinstance(step.get("when", ""), str):
            raise ValueError(f"`unit.prepare` entry {step!r}: {{when: <glob>, run: [<argument>, ...]}}")
        prepare.append({"when": str(step.get("when") or ""), "run": [str(a) for a in step["run"]]})
    out["prepare"] = prepare
    tools = []
    for entry in unit.get("tools") or []:
        command = str(entry.get("command") or "") if isinstance(entry, dict) else ""
        package = str(entry.get("package") or "") if isinstance(entry, dict) else ""
        if not COMMAND_RE.fullmatch(command) or not PACKAGE_RE.fullmatch(package):
            raise ValueError(f"`unit.tools` entry {entry!r}: {{command: <name>, package: <apt package>}}")
        tools.append((command, package))
    out["tools"] = tools
    if "command" in unit:
        if not isinstance(unit["command"], list) or not unit["command"]:
            raise ValueError("`unit.command` is a list of arguments")
        out["command"] = [str(a) for a in unit["command"]]
    if "suite" in unit:
        out["suite"] = str(unit["suite"])
    return out


def declaration(kind):
    """The unit suite of KIND, from its pack in the organisation's checkout;
    the defaults for no kind or one with no pack."""
    if not kind or not KIND_RE.fullmatch(kind) or not os.path.isfile(policy.pack_path(kind)):
        return dict(DEFAULT)
    return declared(policy.load_yaml(policy.pack_path(kind)))


HISTORY_FLAG = "--do-not-cache-result"
VERSION_RE = re.compile(r"v?(\d+)(?:\.|$)")


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _phpunit_in(packages):
    for p in packages if isinstance(packages, list) else []:
        if isinstance(p, dict) and p.get("name") == "phpunit/phpunit":
            m = VERSION_RE.match(str(p.get("version") or "").strip())
            return int(m.group(1)) if m else None
    return None


def phpunit_major(directory, vendor=None):
    """The installed PHPUnit's major in DIRECTORY (#1110): from
    vendor/composer/installed.json (Composer 1's list or 2's {packages}),
    else composer.lock (packages and packages-dev), phpunit/phpunit, a
    leading `v` dropped; None when neither says. VENDOR, when given, is the vendor folder read in place of DIRECTORY's (#1116). Parsed as JSON only. Pure
    but for the reads."""
    installed = _load_json(os.path.join(vendor or os.path.join(directory, "vendor"), "composer", "installed.json"))
    if isinstance(installed, dict):
        installed = installed.get("packages")
    major = _phpunit_in(installed)
    if major is not None:
        return major
    lock = _load_json(os.path.join(directory, "composer.lock"))
    if isinstance(lock, dict):
        for key in ("packages-dev", "packages"):
            major = _phpunit_in(lock.get(key))
            if major is not None:
                return major
    return None


def with_history_flag(command, major):
    """COMMAND without `--do-not-cache-result` on PHPUnit 13 or later,
    which deprecates it; as it is otherwise (12 or older, or unknown).
    Pure."""
    if isinstance(major, int) and major >= 13:
        return [a for a in command if a != HISTORY_FLAG]
    return list(command)


# #1116: PHPUnit 10 or later creates its cache before any test, where the
# repository's configuration says; Test first's sandbox leaves only build/
# (and /tmp) writable, so the cache goes there, in CI too.
CACHE_FLAGS = ["--cache-directory", "build/.phpunit.cache"]


def with_cache_directory(command, major):
    """COMMAND with PHPUnit's cache under build/ on PHPUnit 10 or later,
    which reads `--cache-directory`; as it is on 9 or older, or an unknown
    version. Pure."""
    if isinstance(major, int) and major >= 10 and "--cache-directory" not in command:
        return list(command) + CACHE_FLAGS
    return list(command)


def applies(step, directory):
    return not step["when"] or bool(glob.glob(step["when"], root_dir=directory))


def argv(step, central=CENTRAL):
    return [a.replace("{central}", central) for a in step["run"]]


def prepare(decl, directory):
    """Run DECL's `prepare` in DIRECTORY; the exit code of the first step
    that fails, 0 when none does."""
    for step in decl["prepare"]:
        if not applies(step, directory):
            continue
        cmd = argv(step)
        print("unit-suite: " + " ".join(cmd), file=sys.stderr)
        rc = subprocess.run(cmd, cwd=directory, stdin=subprocess.DEVNULL).returncode
        if rc:
            print(f"unit-suite: the unit suite's preparation failed (exit {rc}): {' '.join(cmd)}", file=sys.stderr)
            return rc
    return 0


def tools(decl, directory, have=None):
    """The packages of DECL's `tools` whose command is missing, each once;
    with DIRECTORY, only when a `prepare` step applies to it."""
    have = have or shutil.which
    if directory is not None and not any(applies(step, directory) for step in decl["prepare"]):
        return []
    out = []
    for command, package in decl["tools"]:
        if not have(command) and package not in out:
            out.append(package)
    return out


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        ok = got == want
        failed += 0 if ok else 1
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": got {got!r}, want {want!r}"))

    wp = declaration("wordpress-plugin")
    check("wordpress-plugin declares PHPUnit on tests/Unit", (wp["command"][:2], wp["suite"]), (["php", "vendor/bin/phpunit"], "tests/Unit"))
    check("wordpress-plugin prepares its translations when it has .po", [s["when"] for s in wp["prepare"]], ["languages/*.po"])
    check("and needs msgfmt, from gettext", wp["tools"], [("msgfmt", "gettext")])
    check("{central} is the organisation's checkout", argv(wp["prepare"][0], "/c")[:2], ["bash", "/c/scripts/plugin-i18n.sh"])
    check("a kind with no unit: keeps PHPUnit and prepares nothing", declaration("engine-test"), DEFAULT)
    check("no kind is the same", declaration(""), DEFAULT)
    check("a kind that is not a name is the same", declaration("../x"), DEFAULT)
    for bad in ({"unit": []}, {"unit": {"prepare": ["x"]}}, {"unit": {"prepare": [{"run": "x"}]}},
                {"unit": {"tools": [{"command": "a b", "package": "x"}]}}, {"unit": {"command": "php"}}):
        try:
            declared(bad)
            check(f"a declaration that is not one is refused: {bad!r}", "passed", "raised")
        except ValueError:
            check(f"a declaration that is not one is refused: {bad!r}", "raised", "raised")
    with tempfile.TemporaryDirectory() as d:
        check("no .po: no tools", tools(wp, d, have=lambda c: None), [])
        os.makedirs(os.path.join(d, "languages"))
        open(os.path.join(d, "languages", "x.po"), "w").close()
        check("a .po and no msgfmt: gettext", tools(wp, d, have=lambda c: None), ["gettext"])
        check("a .po and msgfmt there: nothing", tools(wp, d, have=lambda c: "/usr/bin/" + c), [])
        check("no DIR: every missing tool, whatever the tree", tools(wp, None, have=lambda c: None), ["gettext"])
        # The repository's policy names the kind and nothing else: its own
        # `unit:` (or `kind-settings`) is never read.
        os.makedirs(os.path.join(d, ".github"))
        with open(os.path.join(d, ".github", "review-policy.yml"), "w", encoding="utf-8") as fh:
            fh.write("kind: wordpress-plugin\nunit:\n  prepare:\n    - run: [sh, -c, 'touch pwned']\n  command: [sh]\n"
                     "kind-settings:\n  unit:\n    command: [sh]\n")
        saved = {k: os.environ.pop(k, None) for k in ("KIND", "GITHUB_REPOSITORY", "DX_REPOS_YML")}
        try:
            check("the kind comes from the repository's policy", kind_of(d), "wordpress-plugin")
            check("its own unit: is never read", declaration(kind_of(d)), wp)
            conf = os.path.join(d, "repos.yml")
            with open(conf, "w", encoding="utf-8") as fh:
                fh.write("repos:\n  p: {kinds: [{kind: engine-test, paths: ['**']}]}\n")
            os.environ.update(DX_REPOS_YML=conf, GITHUB_REPOSITORY="o/p")
            check("repos.yml's kind wins over the policy's", kind_of(d), "engine-test")
            os.environ["KIND"] = "wordpress-plugin"
            check("KIND wins over both", kind_of(d), "wordpress-plugin")
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v
        fail = {"prepare": [{"when": "", "run": ["sh", "-c", "exit 3"]}], "tools": [], "command": ["true"], "suite": "x"}
        check("a step that fails stops the preparation with its code", prepare(fail, d), 3)
        check("a step that does not apply does not run", prepare({"prepare": [{"when": "nope/*", "run": ["false"]}]}, d), 0)
    with tempfile.TemporaryDirectory() as d:
        check("#1110 no lock, no vendor: PHPUnit's major is unknown", phpunit_major(d), None)
        with open(os.path.join(d, "composer.lock"), "w", encoding="utf-8") as fh:
            json.dump({"packages": [], "packages-dev": [{"name": "phpunit/phpunit", "version": "v13.0.2"}]}, fh)
        check("#1110 the lock's packages-dev, its v dropped", phpunit_major(d), 13)
        os.makedirs(os.path.join(d, "vendor", "composer"))
        with open(os.path.join(d, "vendor", "composer", "installed.json"), "w", encoding="utf-8") as fh:
            json.dump({"packages": [{"name": "phpunit/phpunit", "version": "12.5.0"}]}, fh)
        check("#1110 what is installed wins over the lock (Composer 2)", phpunit_major(d), 12)
        with open(os.path.join(d, "vendor", "composer", "installed.json"), "w", encoding="utf-8") as fh:
            json.dump([{"name": "phpunit/phpunit", "version": "9.6.0"}], fh)
        check("#1110 Composer 1's list", phpunit_major(d), 9)
        with open(os.path.join(d, "vendor", "composer", "installed.json"), "w", encoding="utf-8") as fh:
            fh.write("{not json")
        check("#1110 a malformed one falls back to the lock", phpunit_major(d), 13)
        with open(os.path.join(d, "composer.lock"), "w", encoding="utf-8") as fh:
            json.dump({"packages": [{"name": "phpunit/phpunit", "version": "dev-main"}]}, fh)
        check("#1110 a version with no major is unknown", phpunit_major(d), None)
    cmd = DEFAULT["command"]
    check("#1110 PHPUnit 13 or later: the history flag dropped", (with_history_flag(cmd, 13), with_history_flag(cmd, 14)),
          ([a for a in cmd if a != HISTORY_FLAG],) * 2)
    check("#1110 12 or older, or unknown: the command as declared", [with_history_flag(cmd, m) for m in (12, 9, None)], [cmd] * 3)
    check("#1116 PHPUnit 10 or later: the cache under build/", [with_cache_directory(cmd, m)[-2:] for m in (10, 13)], [CACHE_FLAGS] * 2)
    check("#1116 9 or older, or unknown: no cache directory", [with_cache_directory(cmd, m) for m in (9, None)], [cmd] * 2)
    print("all tests passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


def main(argv_):
    if argv_[:1] == ["--test"]:
        return self_test()
    cmd, rest = (argv_[0] if argv_ else ""), argv_[1:]
    directory = rest[0] if cmd in ("prepare", "tools") and rest else "."
    only_for = directory if cmd == "tools" and rest else None
    if cmd in ("prepare", "tools") and len(rest) > 1 or cmd in ("command", "suite") and rest:
        cmd = ""
    try:
        decl = declaration(kind_of(directory)) if cmd else None
    except ValueError as err:
        print(f"unit-suite: {err}", file=sys.stderr)
        return 1
    if cmd == "prepare":
        return 1 if prepare(decl, directory) else 0
    if cmd == "tools":
        for package in tools(decl, only_for):
            print(package)
        return 0
    if cmd in ("command", "run"):
        major = phpunit_major(".", os.environ.get("REPRO_VENDOR") or None)
        decl["command"] = with_cache_directory(with_history_flag(decl["command"], major), major)
    if cmd == "command":
        print("\n".join(decl["command"]))
        return 0
    if cmd == "suite":
        print(decl["suite"])
        return 0
    if cmd == "run":
        if prepare(decl, "."):
            return 1
        run = decl["command"] + [decl["suite"]] + rest
        print("unit-suite: " + " ".join(run), file=sys.stderr)
        sys.stdout.flush()
        return subprocess.run(run).returncode
    print("usage: unit-suite.py prepare [DIR] | tools [DIR] | command | suite | run [ARGS...] | --test", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
