#!/usr/bin/env python3
"""`make pre-pr`: the one check before a pull request, in every repository (#479).

Whatever the stack, a repository's Makefile has a `pre-pr` target that runs,
one after the other and stopping at the first failure, every check its pull
request and its merge queue run. It starts and stops what it needs (a
plugin's wp-env sites, say) and relies on nothing started before it. The
person, the agent and the autopilot run the same command before a pull
request (`dx check` runs it, then the local review), so what the queue finds
was found first on the branch.

What it must cover is data: a kind's pack says it (kinds/<kind>/pack.yml
`pre-pr`), and a repository with no kind says it in its own
.github/review-policy.yml (`pre-pr`, a list of what its target runs).

  pre-pr.py has [DIR]          exit 0 when DIR's Makefile (Makefile,
                               makefile or GNUmakefile; DIR defaults to .)
                               has a `pre-pr` target, 1 when not, saying so
  pre-pr.py covers [DIR]       what DIR's `pre-pr` must cover, one per line:
                               its kind's pack (`kind:` in its
                               .github/review-policy.yml), else that
                               policy's own `pre-pr`
  pre-pr.py required NAME      `required`, `optional` or `exempt`: org.yml
                               `pre-pr` (optional when unset) and repos.yml
                               `pre-pr` (NAME: false, a repository that has
                               none by design)
  pre-pr.py check NAME [DIR]   for the conventions check: exit 1 when NAME
                               must have one (`required`) and DIR has none
  pre-pr.py render [KIND [DIR]] the dx.mk of a repository of KIND, from its
                               pack's `pre-pr-make` (less the steps DIR's
                               .github/review-policy.yml `pre-pr-own` says
                               it runs itself, #1203), after the security
                               gate's lines (#956), every kind's; with no
                               KIND, that of a repository of no kind, the
                               gate alone (nothing, exit 1, for a KIND with
                               no pack)
  pre-pr.py tools [DIR]        the packages DIR's `make pre-pr` needs that
                               the runner lacks (#682): its kind's pack
                               `pre-pr-tools`, the package of each command
                               not on PATH, one per line (none for a
                               repository of no kind)
  pre-pr.py wp-env [DIR]       writes the pre-pr's own wp-env config (#1203)
                               into DIR (build/pre-pr): the checkout's
                               .wp-env.json and its override, its paths
                               read from DIR, on ports of its own, which
                               it prints ("PORT TESTS_PORT")
  pre-pr.py integration-targets [DIR]
                               where the integration suite runs, as the
                               checkout's caller of plugin-tests-wp.yml
                               says (#1203): "single", "network" or both,
                               single first; nothing when it is off
  pre-pr.py required-plugins [DIR]
                               the plugins DIR's plugin needs beside it
                               (#1506): its caller of plugin-tests-wp.yml's
                               `requires-plugins-from`, else its caller of
                               plugin-checks-wp.yml's; nothing when neither
                               names one
  pre-pr.py --test             self-test
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CENTRAL = os.path.join(HERE, "..")
sys.path.insert(0, HERE)
import policy  # noqa: E402  the YAML reader and the packs (scripts/policy.py)
import repos_conf as entries  # noqa: E402  repos.yml's one entry per repository (#562)

MAKEFILES = ("GNUmakefile", "makefile", "Makefile")
# A rule naming `pre-pr` among its targets: `pre-pr:`, `pre-pr check:`,
# `pre-pr: lint test`; not a variable (`pre-pr := x`, `pre-pr ?= x`).
TARGET_RE = re.compile(r"^(?:[^\s:#=]+[ \t]+)*pre-pr(?:[ \t]+[^\s:#=]+)*[ \t]*::?(?!=)", re.M)
CONTRACT = ("`make pre-pr` is the one check before a pull request (DiluxOne/.github#479, kinds/README.md `pre-pr`): "
            "every check the pull request and the merge queue run, one after the other, starting what it needs")


# The managed fragment (#479): `sync-repos.py pre-pr` writes it from the
# pack and the repository's Makefile includes it, so the organisation owns
# `pre-pr` and the repository's own targets stay its own.
FRAGMENT = "dx.mk"
INCLUDE = f"include {FRAGMENT}"
INCLUDE_RE = re.compile(r"^-?include[ \t]+(?:\S+[ \t]+)*dx\.mk[ \t]*$", re.M)


# The security gate (#956, scripts/security-gate.py), first in every dx.mk,
# whatever the kind: it installs the pinned tools (once, from the cache
# after), then reads what the change adds or modifies. Its result goes to
# the git directory, where the local review and the autopilot read it.
GATE = [
    "dx_central=${DX_CENTRAL:-.dx-central}",
    'test -f "$dx_central/scripts/security-gate.py" || { echo "pre-pr: DX_CENTRAL ($dx_central) is not a checkout of DiluxOne/.github" >&2; exit 1; }',
    'python3 "$dx_central/scripts/security-gate.py" install',
    'python3 "$dx_central/scripts/security-gate.py" run --json "$(git rev-parse --git-dir)/dx-review/security-gate.json"',
]


# Where `make pre-pr` keeps the tools it installs (#1068, #1203): the git
# directory's dx-tools (never the tree; outside a checkout, a folder of
# TMPDIR). dx.mk exports it as DX_TOOLS for every target, the repository's
# own too, so a target of its own finds the same tools.
DX_TOOLS = ('DX_TOOLS ?= $(shell d=$$(git rev-parse --absolute-git-dir 2>/dev/null || echo "$${TMPDIR:-/tmp}/dx-pre-pr"); '
            'echo "$$d/dx-tools")\nexport DX_TOOLS\n')

# The commands that never run on the host (#1203) when a pack's
# `pre-pr-make` names an `image`: each one a wrapper in $DX_TOOLS/bin, first
# on PATH, that runs it in that image through $(DX_RUN) (`docker run --rm
# -i` unless the person running it sets another), as the person's own user,
# with the checkout, DX_TOOLS, the organisation's checkout and TMPDIR
# mounted where they are, so every path a step names is the same inside.
# WP-CLI is the phar `tool.sh` puts in DX_TOOLS, run by the image's PHP.
IN_IMAGE = {"composer": "composer", "php": "php", "wp": 'php "$DX_TOOLS/wp"'}
DX_RUN_SCRIPT = r"""#!/usr/bin/env bash
# Written by `make pre-pr` (DiluxOne/.github#1203): runs a command in the pack's PHP image.
set -euo pipefail
mounts=() seen=" "
for dir in "$PWD" "$DX_TOOLS" "${DX_CENTRAL_DIR:-}" "${TMPDIR:-/tmp}"; do
  [ -n "$dir" ] && [ -d "$dir" ] || continue
  case "$seen" in *" $dir "*) continue ;; esac
  seen="$seen$dir " mounts+=(-v "$dir:$dir")
done
# shellcheck disable=SC2086 # DX_RUN is a command and its options
exec ${DX_RUN:-docker run --rm -i} -u "$(id -u):$(id -g)" -e HOME="$DX_TOOLS/home" -e COMPOSER_HOME="$DX_TOOLS/home/composer" "${mounts[@]}" -w "$PWD" "$DX_PHP_IMAGE" "$@"
"""


def in_image():
    """The script's lines that write the wrappers of IN_IMAGE and put them
    first on PATH (#1203)."""
    lines = ['mkdir -p "$DX_TOOLS/bin" "$DX_TOOLS/home"',
             'DX_CENTRAL_DIR=$(cd "${DX_CENTRAL:-.dx-central}" 2>/dev/null && pwd -P || true)',
             "export DX_CENTRAL_DIR",
             "cat > \"$DX_TOOLS/bin/dx-run\" <<'DX_RUN_EOF'"] + DX_RUN_SCRIPT.rstrip("\n").split("\n") + ["DX_RUN_EOF"]
    for name, command in IN_IMAGE.items():
        lines.append(f"printf '%s\\n' '#!/usr/bin/env bash' 'exec \"$DX_TOOLS/bin/dx-run\" {command} \"$@\"' > \"$DX_TOOLS/bin/{name}\"")
    lines += ['chmod 0755 "$DX_TOOLS"/bin/*', 'export PATH="$DX_TOOLS/bin:$PATH"']
    return lines


def own_steps(conf):
    """The steps of its pack a repository runs itself (#1203), from its
    .github/review-policy.yml (a dict, its text, or None): `pre-pr-own`,
    a list of names. Raises ValueError on one that is not a list of
    names, or on a text that is not YAML. Pure."""
    if isinstance(conf, str):
        import yaml
        try:
            conf = yaml.safe_load(conf)
        except yaml.YAMLError as e:
            raise ValueError(f"its .github/review-policy.yml is not YAML: {e}") from None
    own = (conf if isinstance(conf, dict) else {}).get("pre-pr-own") or []
    if not isinstance(own, list) or not all(isinstance(x, str) and x for x in own):
        raise ValueError("`pre-pr-own` is a list of the names of the pack's `pre-pr-make` steps")
    return [str(x) for x in own]


def skipped(make, own):
    """The `run` lines of a pack's `pre-pr-make` that the steps OWN name
    (#1203, its `steps`: each entry a text that exactly one line holds).
    Raises ValueError on a step the pack does not have, or an entry that
    does not name exactly one line. Pure."""
    steps = make.get("steps") if isinstance(make.get("steps"), dict) else {}
    run = [str(x) for x in make.get("run") or []]
    out = set()
    for name in own:
        if name not in steps:
            have = ", ".join(steps) or "none"
            raise ValueError(f"`pre-pr-own` names `{name}`, which is no step of the pack's `pre-pr-make` (its steps: {have})")
        for text in steps[name] or []:
            lines = [i for i, line in enumerate(run) if str(text) in line]
            if len(lines) != 1:
                raise ValueError(f"the pack's step `{name}` names `{text}`, which {len(lines)} lines of `run` hold, not one")
            out.add(lines[0])
    return out


def unneeded(make, own):
    """The `run` and `finally` lines of a pack's `pre-pr-make` that no step
    left needs (#1226, its `needed-by`: each entry the `steps` that need
    it and the texts of its lines in `run` and `finally`, each held by
    exactly one line), when every one of its steps is in OWN: two sets of
    indices. Raises ValueError on an entry that names a step the pack does
    not have, or a text that does not name exactly one line. Pure."""
    steps = make.get("steps") if isinstance(make.get("steps"), dict) else {}
    needed = make.get("needed-by") if isinstance(make.get("needed-by"), dict) else {}
    out = {"run": set(), "finally": set()}
    for name, entry in needed.items():
        entry = entry if isinstance(entry, dict) else {}
        by = [str(x) for x in entry.get("steps") or []]
        if not by or any(step not in steps for step in by):
            raise ValueError(f"the pack's `needed-by` `{name}` names steps {by}, not steps of its `pre-pr-make` (its steps: {', '.join(steps) or 'none'})")
        for part in ("run", "finally"):
            have = [str(x) for x in make.get(part) or []]
            for text in entry.get(part) or []:
                lines = [i for i, line in enumerate(have) if str(text) in line]
                if len(lines) != 1:
                    raise ValueError(f"the pack's `needed-by` `{name}` names `{text}`, which {len(lines)} lines of `{part}` hold, not one")
                if all(step in own for step in by):
                    out[part].add(lines[0])
    return out["run"], out["finally"]


def render(make, gate=True, own=()):
    """The dx.mk text for a pack's `pre-pr-make` ({run: [...], finally:
    [...], image: ...}): the security gate's lines (GATE), then its `run`;
    the gate alone when it has none (GATE left out with GATE=False, for a
    test of the rest), less the lines of the steps OWN names, which the
    repository runs itself (#1203, skipped()) and of the setup and teardown
    no step left needs (#1226, unneeded()). With an `image`, composer, php and wp run in it,
    never on the host (#1203, in_image()). The lines run as one bash script,
    stopping at the first failure; `finally` after it either way, keeping
    the exit code of `run`. Make expands `$`, so each one is doubled; the
    script travels in an exported variable, never on the command line.
    DX_TOOLS is exported for every target."""
    make = make if isinstance(make, dict) else {}
    image = str(make.get("image") or "")
    drop = skipped(make, own)
    drop_run, drop_after = unneeded(make, own)
    lines = [str(x) for i, x in enumerate(make.get("run") or []) if i not in drop | drop_run]
    run = (GATE if gate else []) + (in_image() if image else []) + lines
    after = [str(x) for i, x in enumerate(make.get("finally") or []) if i not in drop_after]
    body = []
    if after:
        body += ["dx_finally() {", "  rc=$?"] + [f"  {line} || true" for line in after] + ["  exit $rc", "}", "trap dx_finally EXIT"]
    body += run
    esc = [line.replace("$", "$$") for line in body]
    image_vars = (f"DX_PHP_IMAGE ?= {image}\nDX_RUN ?= docker run --rm -i\nexport DX_PHP_IMAGE DX_RUN\n" if image else "")
    return ("# Managed by DiluxOne/.github (scripts/sync-repos.py pre-pr, #479): the security gate\n"
            "# (#956), then its kind's pack (kinds/<kind>/pack.yml `pre-pr-make`), when it has\n"
            "# a kind. Do not edit it here, it is rewritten.\n"
            "# `make pre-pr` is the one check before a pull request. This repository's\n"
            "# Makefile includes it, and adds its own checks as prerequisites:\n"
            "#   pre-pr: my-check\n"
            + DX_TOOLS + image_vars +
            ".PHONY: pre-pr\n"
            "define DX_PRE_PR\n" + "\n".join(esc) + "\nendef\n"
            "export DX_PRE_PR\n"
            "pre-pr:\n"
            "\t@bash -euo pipefail -c \"$$DX_PRE_PR\"\n")


# The pre-pr's own wp-env (#1203): its config in a folder of its own
# (build/pre-pr), so wp-env, which names an environment after its config's
# path, never touches the one the checkout's .wp-env.json runs (`make env`),
# on ports of its own, and destroyed at the end.
WP_ENV_DIR = "build/pre-pr"
WP_ENV_LISTS = ("plugins", "themes")
# Where a wp-env environment runs when its config names no port.
WP_ENV_DEFAULT_PORTS = (8888, 8889)


def is_port_key(key):
    """A wp-env key that names a port: port, testsPort, mysqlPort,
    phpmyadminPort... (any env entry's too)."""
    return isinstance(key, str) and key.lower().endswith("port")


def taken_ports(conf, environ=None):
    """The ports the checkout's own environment may hold (#1203): wp-env's
    defaults, WP_ENV_PORT and WP_ENV_TESTS_PORT, and every port its config
    (CONF, override laid over it) names, at the root or in an `env` entry.
    Pure."""
    environ = os.environ if environ is None else environ
    out = set(WP_ENV_DEFAULT_PORTS)
    for name in ("WP_ENV_PORT", "WP_ENV_TESTS_PORT"):
        if str(environ.get(name, "")).isdigit():
            out.add(int(environ[name]))
    entries = [conf] + list((conf.get("env") or {}).values() if isinstance(conf.get("env"), dict) else [])
    for entry in entries:
        if isinstance(entry, dict):
            out.update(int(v) for k, v in entry.items() if is_port_key(k) and str(v).isdigit())
    return out


def port_free(port):
    """Whether nothing listens on PORT of this machine."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def pre_pr_ports(conf, environ=None, free=port_free):
    """The pre-pr's two ports (#1203): DX_PRE_PR_PORT and the next, when a
    person sets it; otherwise the first two free ones (FREE) after every
    port the checkout's environment may hold (taken_ports), so a running
    `make env`, the checkout's or another plugin's, keeps its own."""
    environ = os.environ if environ is None else environ
    given = str(environ.get("DX_PRE_PR_PORT", ""))
    if given:
        if not given.isdigit():
            raise ValueError(f"DX_PRE_PR_PORT is a port, not {given!r}")
        return int(given), int(given) + 1
    first = max(taken_ports(conf, environ)) + 1
    for port in range(first, min(first + 200, 65535)):
        if free(port) and free(port + 1):
            return port, port + 1
    raise ValueError(f"no two free ports from {first}: set DX_PRE_PR_PORT")


def merged_config(base, over):
    """OVER laid over BASE as wp-env lays .wp-env.override.json over
    .wp-env.json: `config`, `mappings` and `lifecycleScripts` merged, each
    `env` entry merged the same way, any other key replaced. Pure."""
    out = dict(base)
    for key, value in over.items():
        if key in ("config", "mappings", "lifecycleScripts") and isinstance(out.get(key), dict) and isinstance(value, dict):
            out[key] = {**out[key], **value}
        elif key == "env" and isinstance(out.get(key), dict) and isinstance(value, dict):
            out[key] = {name: merged_config(out[key].get(name) or {}, v or {}) for name, v in value.items()} | \
                       {name: v for name, v in out[key].items() if name not in value}
        else:
            out[key] = value
    return out


def wp_env_config(own, override, port, tests_port, back="../.."):
    """The pre-pr's .wp-env.json (#1203): the checkout's (OWN, {} for none:
    the checkout as the one plugin) with its .wp-env.override.json laid
    over it (merged_config), every local path ("." and what starts with
    "./" or "../") read from the folder it is written in (BACK the
    checkout from there), and PORT and TESTS_PORT its ports, every other port it names dropped (the
    checkout's environment holds those). Pure."""
    def local(value):
        if isinstance(value, str) and (value == "." or value.startswith(("./", "../")) or value == ".."):
            return os.path.normpath(os.path.join(back, value))
        return value

    def rebased(conf):
        conf = dict(conf)
        if "core" in conf:
            conf["core"] = local(conf["core"])
        for key in WP_ENV_LISTS:
            if isinstance(conf.get(key), list):
                conf[key] = [local(x) for x in conf[key]]
        if isinstance(conf.get("mappings"), dict):
            conf["mappings"] = {k: local(v) for k, v in conf["mappings"].items()}
        return {k: v for k, v in conf.items() if not is_port_key(k)}

    own = own if isinstance(own, dict) and own else {"plugins": ["."]}
    conf = rebased(merged_config(own, override if isinstance(override, dict) else {}))
    if isinstance(conf.get("env"), dict):
        conf["env"] = {name: rebased(e) if isinstance(e, dict) else e for name, e in conf["env"].items()}
    conf["port"], conf["testsPort"] = int(port), int(tests_port)
    return conf


def write_wp_env(directory=WP_ENV_DIR):
    """Writes the pre-pr's .wp-env.json into DIRECTORY, from the checkout's
    (the current directory), on the ports pre_pr_ports() picks, and
    returns them."""
    def read(name):
        if not os.path.isfile(name):
            return {}
        with open(name, encoding="utf-8") as fh:
            return json.load(fh)
    own, override = read(".wp-env.json"), read(".wp-env.override.json")
    port, tests_port = pre_pr_ports(merged_config(own if isinstance(own, dict) else {}, override if isinstance(override, dict) else {}))
    conf = wp_env_config(own, override, port, tests_port, back=os.path.relpath(".", directory))
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, ".wp-env.json"), "w", encoding="utf-8") as fh:
        json.dump(conf, fh, indent=2)
        fh.write("\n")
    return port, tests_port


# The reusable workflow whose integration job the pack's pre-pr mirrors.
TESTS_WORKFLOW = "plugin-tests-wp.yml"


def caller_inputs(directory, workflow):
    """The `with:` of the checkout's first job that calls WORKFLOW (a
    reusable workflow of the organisation) and gives it inputs; {} when
    none does."""
    folder = os.path.join(directory, ".github", "workflows")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith((".yml", ".yaml")):
            continue
        data = policy.load_yaml(os.path.join(folder, name)) or {}
        for job in (data.get("jobs") or {}).values() if isinstance(data, dict) else []:
            if isinstance(job, dict) and str(job.get("uses") or "").split("@")[0].endswith("/" + workflow):
                given = job.get("with") if isinstance(job.get("with"), dict) else {}
                if given:
                    return given
                break
    return {}


def input_value(given, key):
    """GIVEN[KEY] as text, as CI would pass it; "" when absent or given as
    an expression (which counts as left out)."""
    v = given.get(key)
    if v is None or "${{" in str(v):
        return ""
    return json.dumps(v) if isinstance(v, list) else str(v).lower() if isinstance(v, bool) else str(v)


# The reusable workflows whose `requires-plugins-from` names the plugins a
# plugin needs beside it (#1506), the suites' first.
REQUIRES_FROM = (TESTS_WORKFLOW, "plugin-checks-wp.yml")


def required_plugins(directory="."):
    """The checkout's `requires-plugins-from` (#1506): its caller of
    plugin-tests-wp.yml says it, or else its caller of plugin-checks-wp.yml;
    "" when neither does (or gives it as an expression)."""
    for workflow in REQUIRES_FROM:
        value = input_value(caller_inputs(directory, workflow), "requires-plugins-from").strip()
        if value:
            return value
    return ""


def integration_targets(directory="."):
    """Where the integration suite runs (#1203), as the checkout's caller of
    plugin-tests-wp.yml says, read with the plan CI reads
    (scripts/test-targets.py integration): its `integration-targets`, or
    the network unless `multisite` is false; none when `integration` is
    false. Single first, the network converting the tests site for good.
    A caller with no such job: the workflow's defaults (the network). An
    input given as an expression counts as left out."""
    sites = {t["site"] for t in integration_plan(caller_inputs(directory, TESTS_WORKFLOW)) if t.get("enabled")}
    return [site for site in ("single", "network") if site in sites]


def integration_plan(given):
    """The integration targets CI plans (scripts/test-targets.py
    integration) for a caller of plugin-tests-wp.yml whose `with:` is
    GIVEN: [{check, site, timeout, enabled}]. Raises ValueError for inputs
    CI refuses. Pure."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("test_targets", os.path.join(os.path.dirname(os.path.abspath(__file__)), "test-targets.py"))
    targets = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(targets)

    def value(key):
        return input_value(given or {}, key)
    env = {"INTEGRATION": value("integration"), "MULTISITE": value("multisite"), "INTEGRATION_TARGETS": value("integration-targets")}
    try:
        return targets.integration(env)
    except targets.InputError as e:
        raise ValueError(f"its caller of {TESTS_WORKFLOW}: {e}") from None


def integration_checks(given, job):
    """The check names of the integration jobs a caller of
    plugin-tests-wp.yml runs (#1517), as GitHub names them: its job id JOB,
    then the plan's job name ("tests / Integration (single site)", "tests /
    Integration (network)", or the one legacy "tests / Integration tests
    (wp-env)" for a caller that leaves `integration-targets` out). GIVEN:
    the caller's `with:`. None when `integration` is false: its jobs run no
    test. Single first. Raises ValueError for inputs CI refuses. Pure."""
    order = {"single": 0, "network": 1}
    plan = sorted((t for t in integration_plan(given) if t.get("enabled")), key=lambda t: order.get(t.get("site"), 2))
    return [f"{job} / {t['check']}" for t in plan]


def render_kind(kind, own=(), gate=True):
    """render() for a kind's pack, less the steps OWN names (#1203); the
    gate alone for no kind (#956); None for a kind with no pack."""
    if not kind:
        return render({}, gate=gate)
    if not os.path.isfile(policy.pack_path(str(kind))):
        return None
    return render(policy.load_yaml(policy.pack_path(str(kind))).get("pre-pr-make"), gate=gate, own=own)


def with_include(text):
    """A Makefile's text (None for none) that includes dx.mk: unchanged when
    it does, the include last otherwise: make's default goal is the first
    target it reads, included files counted, so a bare `make` keeps running
    the repository's own first target, not dx.mk's `pre-pr`."""
    if text and INCLUDE_RE.search(text):
        return text
    if not text:
        return INCLUDE + "\n"
    return text + ("" if text.endswith("\n") else "\n") + "\n" + INCLUDE + "\n"


def own_recipe(text):
    """Whether a Makefile's own `pre-pr` rule has a recipe (a tab line after
    it, or one after `;`): including dx.mk then would give make two recipes,
    the repository's winning, so it waits until that one is a prerequisite."""
    if not text or INCLUDE_RE.search(text):
        return False
    for m in TARGET_RE.finditer(text):
        rest = text[m.end():].split("\n", 2)
        if ";" in rest[0].split("#", 1)[0] or (len(rest) > 1 and rest[1].startswith("\t")):
            return True
    return False


def default_distignore(kind):
    """The default .distignore of KIND's pack (`distignore`, a file of the
    pack, #1288), or None when it names none."""
    if not kind or not os.path.isfile(policy.pack_path(str(kind))):
        return None
    name = policy.load_yaml(policy.pack_path(str(kind))).get("distignore")
    if not name:
        return None
    with open(os.path.join(CENTRAL, "kinds", str(kind), str(name)), encoding="utf-8") as fh:
        return fh.read()


# wanted()'s `distignore` when the caller did not read the repository's:
# nothing is said about it. None is a repository that has none.
UNREAD = object()


def wanted(kind, have_fragment, have_makefile, name="Makefile", own=(), distignore=UNREAD):
    """The files a repository of KIND needs for its `make pre-pr`, {path:
    text}, given its dx.mk and its Makefile (text, None for none; `name` the
    one make picks) and the steps it runs itself (OWN, #1203). Empty for a
    kind with no pack, or one in step; a repository of no kind gets the
    gate's (#956). A repository with a .distignore (DISTIGNORE, its text)
    gets dx.mk listed there, its own lines kept, so its zip never ships it
    (#1255); one with none (None) gets its pack's default, when the pack
    names one (#1288). UNREAD, the default, leaves .distignore out."""
    fragment = render_kind(kind, own=own)
    if fragment is None:
        return {}
    out = {}
    if have_fragment != fragment:
        out[FRAGMENT] = fragment
    if with_include(have_makefile) != have_makefile and not own_recipe(have_makefile):
        out[name] = with_include(have_makefile)
    if distignore is None:
        default = default_distignore(kind)
        if default is not None:
            out[".distignore"] = default
    elif distignore is not UNREAD and FRAGMENT not in {line.strip().lstrip("/") for line in distignore.splitlines()}:
        out[".distignore"] = distignore + ("" if distignore.endswith("\n") or not distignore else "\n") + FRAGMENT + "\n"
    return out


def makefile(directory):
    """The text of DIR's Makefile, as make picks it, or None."""
    for name in MAKEFILES:
        path = os.path.join(directory, name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
    return None


def has_target(text):
    """Whether a Makefile's text has a `pre-pr` rule, its own or the one of
    the dx.mk it includes (whether that one is in step is the drift check's)."""
    return bool(text) and bool(TARGET_RE.search(text) or INCLUDE_RE.search(text))


def covers(directory):
    """What DIR's `pre-pr` must cover: the pack's list for its kind, else its
    policy's own `pre-pr`; [] when it says nothing."""
    own = policy.load_yaml(os.path.join(directory, ".github", "review-policy.yml"))
    own = own if isinstance(own, dict) else {}
    kind = own.get("kind")
    if kind:
        pack = policy.load_yaml(policy.pack_path(str(kind)))
        return [str(x) for x in (pack.get("pre-pr") or [])]
    return [str(x) for x in (own.get("pre-pr") or [])]


# A package name as apt takes it (#682): the pack's, never the repository's,
# and checked all the same before it reaches apt-get.
PACKAGE_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]*$")


def tools_of(pack):
    """[(command, package)] from a pack's `pre-pr-tools` (#682): each
    command its `pre-pr-make` runs that a bare runner may not have, and the
    apt package that provides it. Raises ValueError on an entry that is not
    one. Pure."""
    out = []
    for entry in (pack or {}).get("pre-pr-tools") or []:
        command = str((entry or {}).get("command") or "") if isinstance(entry, dict) else ""
        package = str((entry or {}).get("package") or "") if isinstance(entry, dict) else ""
        if not re.fullmatch(r"[A-Za-z0-9_.+-]+", command) or not PACKAGE_RE.match(package):
            raise ValueError(f"`pre-pr-tools` entry {entry!r}: {{command: <name>, package: <apt package>}}")
        out.append((command, package))
    return out


def pack_tools(pack):
    """tools_of() of a pack's `pre-pr-tools`, then of its `unit.tools`
    (#1069): the unit suite's own, which `make pre-pr` runs through
    scripts/unit-suite.py, in the same form. Pure."""
    unit = (pack or {}).get("unit")
    unit = unit if isinstance(unit, dict) else {}
    return tools_of(pack) + tools_of({"pre-pr-tools": unit.get("tools")})


def tools(directory, have=None):
    """The packages DIR's `make pre-pr` needs that the runner lacks (#682):
    those of its kind's `pre-pr-tools` and `unit.tools` whose command is not on PATH (`have`,
    shutil.which by default), each once, in the pack's order; [] for a
    repository of no kind, or of a kind with no pack."""
    import shutil
    have = have or shutil.which
    own = policy.load_yaml(os.path.join(directory, ".github", "review-policy.yml"))
    kind = (own if isinstance(own, dict) else {}).get("kind")
    if not kind or not os.path.isfile(policy.pack_path(str(kind))):
        return []
    out = []
    for command, package in pack_tools(policy.load_yaml(policy.pack_path(str(kind)))):
        if not have(command) and package not in out:
            out.append(package)
    return out


# The tools a check downloads, each at the one version written in
# tools/versions.yml (#1068, scripts/tool.sh): `make pre-pr` installs them
# from there, so a Makefile that names its own image of one runs another
# version than CI. Each entry: the tool, the Makefile variable that names
# its image, and the image's tag for a version.
TOOLS_FILE = os.path.join(CENTRAL, "tools", "versions.yml")
TOOL_IMAGES = (("wp-cli", "WP_CLI_IMAGE", "wordpress:cli-{version}"),)


def tool_versions(path=None):
    """{tool: version} from tools/versions.yml. Pure but for the read."""
    data = policy.load_yaml(path or TOOLS_FILE)
    return {str(k): str((v or {}).get("version") or "") for k, v in (data if isinstance(data, dict) else {}).items() if isinstance(v, dict)}


def tool_drift(text, versions=None):
    """What the drift check says of a Makefile (its text, None for none)
    that sets the image of a tool tools/versions.yml pins to another tag
    than that version's (#1068): one line each, [] when none. Pure but for
    reading the versions when `versions` is None."""
    if not text:
        return []
    versions = tool_versions() if versions is None else versions
    out = []
    for tool, var, image in TOOL_IMAGES:
        want = image.format(version=versions.get(tool, ""))
        for m in re.finditer(rf"^[ \t]*(?:override[ \t]+)?{var}[ \t]*[?:+]?=[ \t]*(\S*)", text, re.M):
            if versions.get(tool) and m.group(1) != want:
                out.append(f"its Makefile sets `{var}` to `{m.group(1) or '(empty)'}`, not the {tool} {versions[tool]} that tools/versions.yml "
                           f"pins (DiluxOne/.github#1068): `make pre-pr` and CI run that one; drop the variable, or set it to `{want}`")
    return out


def required(name, org_conf, repos_conf):
    """`required`, `optional` or `exempt` for repository NAME."""
    if entries.value(repos_conf or {}, name, "pre-pr") is False:
        return "exempt"
    mode = (org_conf or {}).get("pre-pr")
    mode = "optional" if mode in (None, "") else str(mode)
    if mode not in ("required", "optional"):
        raise ValueError(f"org.yml `pre-pr` is `{mode}`: required or optional")
    return mode


def confs():
    return policy.load_yaml(os.path.join(CENTRAL, "org.yml")), policy.load_yaml(os.path.join(CENTRAL, "repos.yml"))


def self_test():
    fails = []

    def check(name, got, want):
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        if got != want:
            fails.append(name)

    check("a pre-pr rule is a target", has_target("check:\n\tx\npre-pr: ## all\n\t$(MAKE) check\n"), True)
    check("a rule with more targets names it", (has_target("pre-pr check:\n"), has_target("all pre-pr: lint\n")), (True, True))
    check("a double-colon rule is one", has_target("pre-pr::\n"), True)
    check("a variable is not", (has_target("pre-pr := x\n"), has_target("pre-pr ?= x\n"), has_target("pre-pr = x\n")), (False, False, False))
    check("another target is not", (has_target("pre-pr-lite:\n"), has_target("check:\n\t$(MAKE) pre-pr\n"), has_target("# pre-pr: soon\n")), (False, False, False))
    check("no Makefile is none", has_target(None), False)
    check("C1 a Makefile that includes dx.mk has the organisation's", (has_target("include dx.mk\n"), has_target("-include dx.mk\n"), has_target("include other.mk\n")), (True, True, False))
    check("an exception by design is exempt", required("a", {"pre-pr": "required"}, {"pre-pr": {"a": False}}), "exempt")
    check("org.yml decides the others", (required("b", {"pre-pr": "required"}, {"pre-pr": {"a": False}}), required("b", {"pre-pr": "optional"}, {})), ("required", "optional"))
    check("unset is optional", required("b", {}, {}), "optional")
    try:
        required("b", {"pre-pr": "maybe"}, {})
        check("a mode that is neither fails", "passed", "raised")
    except ValueError:
        check("a mode that is neither fails", "raised", "raised")
    org_conf, repos_conf = confs()
    check("org.yml's own value is one of the two", required("x-not-listed", org_conf, repos_conf) in ("required", "optional"), True)
    pack = policy.load_yaml(policy.pack_path("wordpress-plugin"))
    items = [str(x) for x in pack.get("pre-pr") or []]
    for what in ("lint", "analysis", "unit", "translations", "Plugin Check", "integration", "E2E", "review rules"):
        check(f"the wordpress-plugin pack's pre-pr covers {what}", any(what.lower() in i.lower() for i in items), True)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, ".github"))
        check("a directory with no Makefile has none", has_target(makefile(d)), False)
        with open(os.path.join(d, "Makefile"), "w") as fh:
            fh.write(".PHONY: pre-pr\npre-pr:\n\tnpm test\n")
        check("a Makefile's target is found", has_target(makefile(d)), True)
        with open(os.path.join(d, ".github", "review-policy.yml"), "w") as fh:
            fh.write("pre-pr:\n  - npm test\n  - npx playwright test\n")
        check("a repository with no kind says what it covers in its policy", covers(d), ["npm test", "npx playwright test"])
        with open(os.path.join(d, ".github", "review-policy.yml"), "w") as fh:
            fh.write("kind: wordpress-plugin\npre-pr: [ignored]\n")
        check("a kind's repository covers its pack's list", covers(d), items)
    # #479 C1: the pack's steps, written into dx.mk, are what `make pre-pr` runs.
    import subprocess
    import shutil
    frag = render_kind("wordpress-plugin")
    check("C1 the wordpress-plugin pack renders a dx.mk with a pre-pr target", has_target(frag), True)
    for step in ("composer lint", "composer stan", "scripts/unit-suite.py\" run", "phpunit-integration.xml", "e2e-run.sh", "repro-ways.py\" affected", "review-rules.php"):
        check(f"C1 its pre-pr runs {step}", step.replace("$", "$$") in (frag or ""), True)
    check("C1 a kind with no pack gets none", render_kind("no-such-kind"), None)
    check("#956 no kind, or a pack with no steps, gets the security gate alone",
          (render_kind(None), render({}), render_kind("engine-test")), (render({"run": []}),) * 3)
    for kind in (None, "wordpress-plugin", "ai-agent-plugin", "engine-test"):
        check(f"#956 the {kind or 'no-kind'} dx.mk runs the security gate first",
              [line.replace("$$", "$") for line in render_kind(kind).split("define DX_PRE_PR\n", 1)[1].split("trap dx_finally EXIT\n")[-1].split("\n")[:len(GATE)]], GATE)
    check("C1 a Makefile without the include gets it last, its own rules kept", (with_include("check:\n\ttrue\n"), with_include("check:\n\ttrue")), ("check:\n\ttrue\n\ninclude dx.mk\n",) * 2)
    check("C1 one that includes it is unchanged, as is -include", (with_include("x:\ninclude dx.mk\n"), with_include("-include dx.mk\n")), ("x:\ninclude dx.mk\n", "-include dx.mk\n"))
    check("C1 no Makefile gets one that includes it", with_include(None), "include dx.mk\n")
    check("C1 a repository of the kind gets dx.mk and the include", sorted(wanted("wordpress-plugin", None, None)), ["Makefile", "dx.mk"])
    check("C1 one in step needs nothing", wanted("wordpress-plugin", frag, "include dx.mk\n"), {})
    check("C1 a Makefile with its own pre-pr recipe gets dx.mk, not the include (two recipes)",
          (own_recipe("pre-pr:\n\tnpm test\n"), own_recipe("pre-pr: ; npm test\n"), own_recipe("pre-pr: lint test\nlint:\n\tx\n"), sorted(wanted("wordpress-plugin", None, "pre-pr:\n\tnpm test\n"))),
          (True, True, False, ["dx.mk"]))
    check("C1 a repository of a kind with no pack gets nothing", wanted("no-such-kind", None, None), {})
    check("#1288 a plugin with no .distignore gets the pack's default, which lists dx.mk; unread, none is proposed",
          (wanted("wordpress-plugin", frag, "include dx.mk\n", distignore=None).get(".distignore") == default_distignore("wordpress-plugin"),
           "/dx.mk" in (default_distignore("wordpress-plugin") or "").splitlines(), ".distignore" in wanted("wordpress-plugin", None, None),
           default_distignore("ai-agent-plugin")),
          (True, True, False, None))
    check("#956 a repository of no kind gets dx.mk, the gate's, and the include", sorted(wanted(None, None, None)), ["Makefile", "dx.mk"])
    if shutil.which("make") and shutil.which("bash"):
        with tempfile.TemporaryDirectory() as d:
            mk = render({"run": ["x=${PWD##*/}", "echo \"run $x\" >> log", "test ! -f broken"], "finally": ["echo finally >> log"]}, gate=False)
            with open(os.path.join(d, FRAGMENT), "w") as fh:
                fh.write(mk)
            with open(os.path.join(d, "Makefile"), "w") as fh:
                fh.write(with_include("own:\n\t@echo own >> log\npre-pr: own\n"))
            ok = subprocess.run(["make", "-s", "pre-pr"], cwd=d, capture_output=True, text=True)
            log = open(os.path.join(d, "log")).read().split("\n")
            check("C1 make pre-pr runs the repository's own prerequisite, the steps as one script (variables kept, $ intact), then finally",
                  (ok.returncode, log[:3]), (0, ["own", "run " + os.path.basename(d), "finally"]))
            open(os.path.join(d, "broken"), "w").close()
            os.remove(os.path.join(d, "log"))
            bad = subprocess.run(["make", "-s", "pre-pr"], cwd=d, capture_output=True, text=True)
            check("C1 a failing step fails make pre-pr, and finally still runs", (bad.returncode != 0, "finally" in open(os.path.join(d, "log")).read()), (True, True))
        # The include must not take the default goal: a bare `make` runs the repository's first target, not pre-pr.
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, FRAGMENT), "w") as fh:
                fh.write(render({"run": ["echo pre-pr >> log"]}, gate=False))
            with open(os.path.join(d, "Makefile"), "w") as fh:
                fh.write(with_include(".PHONY: all\nall:\n\t@echo all >> log\npre-pr: all\n"))
            bare = subprocess.run(["make", "-s"], cwd=d, capture_output=True, text=True)
            check("C1 a bare make still runs the repository's first target, not dx.mk's pre-pr",
                  (bare.returncode, open(os.path.join(d, "log")).read()), (0, "all\n"))
            os.remove(os.path.join(d, "log"))
            named = subprocess.run(["make", "-s", "pre-pr"], cwd=d, capture_output=True, text=True)
            check("C1 with the include last, make pre-pr still runs the repository's prerequisite first",
                  (named.returncode, open(os.path.join(d, "log")).read()), (0, "all\npre-pr\n"))
    # #552 C4: a plugin for coding agents. Its pack's lines check the
    # manifests and run the kind's rules; its own suites (DAW's verify,
    # mutations and behavioral) are its Makefile's prerequisites, so make
    # runs them first, in order, and stops at the first that fails.
    frag = render_kind("ai-agent-plugin")
    check("C4 the ai-agent-plugin pack renders a dx.mk with a pre-pr target", has_target(frag), True)
    # The gate is tested on its own (tests/workflows/test_security_gate.py); here, the pack's lines.
    frag = render(policy.load_yaml(policy.pack_path("ai-agent-plugin")).get("pre-pr-make"), gate=False)
    for step in ("test -f \"$$central/scripts/agent-manifests.py\" || {", "agent-manifests.py\" check .", "review-rules.php\" --kind ai-agent-plugin --repo ."):
        check(f"C4 its pre-pr runs {step}", step in (frag or ""), True)
    items = [str(x) for x in policy.load_yaml(policy.pack_path("ai-agent-plugin")).get("pre-pr") or []]
    for what in ("own suites", "manifests", "review rules"):
        check(f"C4 the ai-agent-plugin pack's pre-pr covers {what}", any(what in i for i in items), True)
    if shutil.which("make") and shutil.which("bash"):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, FRAGMENT), "w") as fh:
                fh.write(frag)
            suites = "".join(f"{s}:\n\t@echo {s} >> log\n\t@test ! -f {s}.fails\n" for s in ("verify", "mutations", "behavioral"))
            with open(os.path.join(d, "Makefile"), "w") as fh:
                fh.write(with_include(".PHONY: verify mutations behavioral\n" + suites + "pre-pr: verify mutations behavioral\n"))
            os.makedirs(os.path.join(d, ".claude-plugin"))
            manifest = {"name": "daw", "version": "1.0.0", "description": "d"}
            with open(os.path.join(d, ".claude-plugin", "plugin.json"), "w") as fh:
                json.dump(manifest, fh)
            env = dict(os.environ, DX_CENTRAL=os.path.abspath(CENTRAL))
            open(os.path.join(d, "mutations.fails"), "w").close()
            first = subprocess.run(["make", "-s", "pre-pr"], cwd=d, env=env, capture_output=True, text=True)
            check("C4 make pre-pr runs verify, then mutations, and stops there when it fails: behavioral and the pack's lines never run",
                  (first.returncode != 0, open(os.path.join(d, "log")).read(), "agree" in first.stdout + first.stderr), (True, "verify\nmutations\n", False))
            os.remove(os.path.join(d, "mutations.fails"))
            os.remove(os.path.join(d, "log"))
            os.makedirs(os.path.join(d, ".codex-plugin"))
            with open(os.path.join(d, ".codex-plugin", "plugin.json"), "w") as fh:
                json.dump(dict(manifest, version="2.0.0"), fh)
            second = subprocess.run(["make", "-s", "pre-pr"], cwd=d, env=env, capture_output=True, text=True)
            out = second.stdout + second.stderr
            check("C4 with the suites green, two manifests that disagree stop it at that line: the rules never run",
                  (second.returncode != 0, open(os.path.join(d, "log")).read(), "disagree on the version" in out, "error(s)" in out),
                  (True, "verify\nmutations\nbehavioral\n", True, False))
            if shutil.which("php"):
                with open(os.path.join(d, ".codex-plugin", "plugin.json"), "w") as fh:
                    json.dump(manifest, fh)
                third = subprocess.run(["make", "-s", "pre-pr"], cwd=d, env=env, capture_output=True, text=True)
                check("C4 and with everything in step it passes, the rules run last", (third.returncode, "0 error(s)" in third.stdout), (0, True))
    # #682 C1: what a kind's `make pre-pr` needs on the runner.
    wp_tools = tools_of(policy.load_yaml(policy.pack_path("wordpress-plugin")))
    check("C1 the wordpress-plugin pack lists msgcat and msgfmt, from gettext", sorted(wp_tools), [("msgcat", "gettext"), ("msgfmt", "gettext")])
    check("C1 ai-agent-plugin and engine-test need none", (tools_of(policy.load_yaml(policy.pack_path("ai-agent-plugin"))),
                                                          tools_of(policy.load_yaml(policy.pack_path("engine-test")))), ([], []))
    for bad in ([{"command": "x; rm -rf /", "package": "p"}], [{"command": "x", "package": "p q"}], ["msgcat"], [{"command": "x"}]):
        try:
            tools_of({"pre-pr-tools": bad})
            check(f"C1 a pre-pr-tools entry that is not one is refused: {bad!r}", "passed", "raised")
        except ValueError:
            check(f"C1 a pre-pr-tools entry that is not one is refused: {bad!r}", "raised", "raised")
    check("#1069 the unit suite's tools are needed too", pack_tools({"unit": {"tools": [{"command": "msgfmt", "package": "gettext"}]}}),
          [("msgfmt", "gettext")])
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, ".github"))
        check("C1 a repository with no policy needs no tools", tools(d, have=lambda c: None), [])
        with open(os.path.join(d, ".github", "review-policy.yml"), "w") as fh:
            fh.write("kind: wordpress-plugin\n")
        check("C1 tools lists the package of each missing command, once", tools(d, have=lambda c: None), ["gettext"])
        check("C1 and nothing that is there", tools(d, have=lambda c: "/usr/bin/" + c), [])
        check("C1 one command missing still needs its package", tools(d, have=lambda c: None if c == "msgfmt" else "/usr/bin/" + c), ["gettext"])
        with open(os.path.join(d, ".github", "review-policy.yml"), "w") as fh:
            fh.write("kind: no-such-kind\n")
        check("C1 a kind with no pack needs none", tools(d, have=lambda c: None), [])
    # #1203 C2: the pre-pr's own wp-env config.
    conf = wp_env_config({"plugins": [".", "./vendor/x", "https://x.zip", "akismet"], "themes": ["/abs/t"], "core": None,
                          "mappings": {"a": "./m"}, "config": {"A": 1}, "env": {"tests": {"port": 1, "mappings": {"b": "../o"}}}},
                         {"config": {"B": 2}, "env": {"tests": {"config": {"C": 3}}}}, "8890", "8891")
    check("#1203 C2 local paths are read from build/pre-pr, others kept",
          (conf["plugins"], conf["themes"], conf["core"], conf["mappings"], conf["env"]["tests"]["mappings"]),
          (["../..", "../../vendor/x", "https://x.zip", "akismet"], ["/abs/t"], None, {"a": "../../m"}, {"b": "../../../o"}))
    check("#1203 C2 the override is laid over it, config merged", (conf["config"], conf["env"]["tests"]["config"]), ({"A": 1, "B": 2}, {"C": 3}))
    check("#1203 C2 its own ports, an env entry's dropped", (conf["port"], conf["testsPort"], "port" in conf["env"]["tests"]), (8890, 8891, False))
    check("#1203 C2 no config: the checkout is the plugin", wp_env_config({}, {}, 1, 2), {"plugins": ["../.."], "port": 1, "testsPort": 2})
    life = wp_env_config({"lifecycleScripts": {"afterStart": "npx wp-env run cli wp x"}}, {"lifecycleScripts": {"afterDestroy": "y"}}, 1, 2)
    check("#1203 C2 lifecycle scripts merged as wp-env does, kept as they are (run from build/pre-pr, so wp-env run reaches the pre-pr's)",
          life["lifecycleScripts"], {"afterStart": "npx wp-env run cli wp x", "afterDestroy": "y"})
    check("#1203 C2 every other port the checkout names is dropped",
          wp_env_config({"mysqlPort": 3306, "env": {"tests": {"phpmyadminPort": 9000, "port": 1}}}, {}, 5, 6),
          {"env": {"tests": {}}, "port": 5, "testsPort": 6})
    anything = lambda port: True  # noqa: E731
    check("#1203 C2 the default ports: past wp-env's", pre_pr_ports({}, {}, anything), (8890, 8891))
    check("#1203 C2 past the ones the checkout's config and WP_ENV_PORT name",
          (pre_pr_ports({"port": 8890, "testsPort": 8891}, {}, anything), pre_pr_ports({}, {"WP_ENV_PORT": "9100", "WP_ENV_TESTS_PORT": "9101"}, anything)),
          ((8892, 8893), (9102, 9103)))
    check("#1203 C2 past the ones another plugin's make env holds", pre_pr_ports({}, {}, lambda port: port not in (8890, 8892)), (8893, 8894))
    check("#1203 C2 DX_PRE_PR_PORT decides", pre_pr_ports({"port": 9999}, {"DX_PRE_PR_PORT": "7000"}), (7000, 7001))
    with tempfile.TemporaryDirectory() as d:
        check("#1203 C3 no caller: the network, the workflow's default", integration_targets(d), ["network"])
        os.makedirs(os.path.join(d, ".github", "workflows"))
        for given, want in (({"integration-targets": '["network","single"]'}, ["single", "network"]),
                            ({"multisite": False}, ["single"]), ({"integration": False}, []),
                            ({"multisite": "${{ inputs.m }}"}, ["network"])):
            with open(os.path.join(d, ".github", "workflows", "t.yml"), "w") as fh:
                json.dump({"jobs": {"t": {"uses": "DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7", "with": given}}}, fh)
            check(f"#1203 C3 the caller's {given} runs it on {want}", integration_targets(d), want)
    with tempfile.TemporaryDirectory() as d:
        check("#1506 no caller: no required plugin", required_plugins(d), "")
        os.makedirs(os.path.join(d, ".github", "workflows"))
        for jobs, want in (({"t": {"uses": "DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7", "with": {"requires-plugins-from": "a=O/a@main"}}}, "a=O/a@main"),
                           ({"c": {"uses": "DiluxOne/.github/.github/workflows/plugin-checks-wp.yml@v7", "with": {"requires-plugins-from": "b=O/b@v1"}}}, "b=O/b@v1"),
                           ({"t": {"uses": "DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7", "with": {"requires-plugins-from": "a=O/a@main"}},
                             "c": {"uses": "DiluxOne/.github/.github/workflows/plugin-checks-wp.yml@v7", "with": {"requires-plugins-from": "b=O/b@v1"}}}, "a=O/a@main"),
                           ({"t": {"uses": "DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7", "with": {"requires-plugins-from": "${{ inputs.r }}"}}}, ""),
                           ({"t": {"uses": "DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7", "with": {"integration": True}}}, "")):
            with open(os.path.join(d, ".github", "workflows", "t.yml"), "w") as fh:
                json.dump({"jobs": jobs}, fh)
            check(f"#1506 the callers {sorted(jobs)} require {want!r}", required_plugins(d), want)
    try:
        own_steps("pre-pr-own: [lint\n")
        check("#1203 C4 a policy that is not YAML is refused as a ValueError", "passed", "raised")
    except ValueError:
        check("#1203 C4 a policy that is not YAML is refused as a ValueError", "raised", "raised")
    # #1203 C4: the steps a repository runs itself.
    wp_make = policy.load_yaml(policy.pack_path("wordpress-plugin")).get("pre-pr-make")
    check("#1203 C4 every step of the pack names exactly one line", len(skipped(wp_make, list(wp_make.get("steps") or {}))),
          sum(len(v) for v in (wp_make.get("steps") or {}).values()))
    lean = render(wp_make, gate=False, own=["lint", "e2e"])
    check("#1203 C4 the steps it runs itself are left out, the others kept",
          ("composer lint" in lean, "e2e-run.sh\" run" in lean, "composer stan" in lean), (False, False, True))
    # #1226: the setup and teardown only some steps need.
    every = list(wp_make.get("steps") or {})
    check("#1226 every text of the pack's `needed-by` names exactly one line",
          tuple(len(x) for x in unneeded(wp_make, every)),
          tuple(sum(len(v.get(part) or []) for v in (wp_make.get("needed-by") or {}).values()) for part in ("run", "finally")))
    check("#1226 kept while one step that needs it is not the repository's own",
          (unneeded(wp_make, ["e2e"]), unneeded(wp_make, ["integration"]), unneeded(wp_make, [])), ((set(), set()),) * 3)
    for bad in ({"steps": []}, {"steps": ["nope"]}, {"steps": ["lint"], "run": ["composer"]}, {"steps": ["lint"], "finally": ["absent"]}):
        try:
            unneeded({"run": ["composer lint", "composer stan"], "finally": ["x"], "steps": {"lint": ["composer lint"]}, "needed-by": {"b": bad}}, [])
            check(f"#1226 `needed-by: {bad!r}` is refused", "passed", "raised")
        except ValueError:
            check(f"#1226 `needed-by: {bad!r}` is refused", "raised", "raised")
    for bad in (["lnit"], "lint", [1]):
        try:
            render(wp_make, own=own_steps({"pre-pr-own": bad}))
            check(f"#1203 C4 `pre-pr-own: {bad!r}` is refused", "passed", "raised")
        except ValueError:
            check(f"#1203 C4 `pre-pr-own: {bad!r}` is refused", "raised", "raised")
    check("#1203 C4 its policy's text or none", (own_steps("kind: x\npre-pr-own: [lint]\n"), own_steps(None), own_steps({})), (["lint"], [], []))
    check("#1203 C4 every dx.mk exports DX_TOOLS", all("export DX_TOOLS\n" in render_kind(k) for k in (None, "wordpress-plugin", "engine-test")), True)
    v = {"wp-cli": "2.12.0"}
    check("#1068 an unpinned wordpress:cli image is drift, and says the version",
          [("`wordpress:cli`" in l, "2.12.0" in l, "`wordpress:cli-2.12.0`" in l) for l in tool_drift("WP_CLI_IMAGE ?= wordpress:cli\n", v)], [(True, True, True)])
    check("#1068 so is another version, := and override alike",
          (len(tool_drift("WP_CLI_IMAGE   ?= wordpress:cli-3.0.1\n", v)), len(tool_drift("override WP_CLI_IMAGE := wordpress:cli\n", v))), (1, 1))
    check("#1068 the pinned version, a use of the variable and no Makefile are not",
          (tool_drift("WP_CLI_IMAGE ?= wordpress:cli-2.12.0\n", v), tool_drift("WP_CLI := $(DOCKER_RUN) $(WP_CLI_IMAGE)\n", v), tool_drift(None, v)), ([], [], []))
    check("#1068 the versions come from tools/versions.yml", tool_versions().get("wp-cli", "") != "", True)
    print("all tests passed" if not fails else f"{len(fails)} failed")
    return 1 if fails else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    if argv[:1] == ["has"] and len(argv) <= 2:
        directory = argv[1] if len(argv) == 2 else "."
        if has_target(makefile(directory)):
            return 0
        print(f"No `pre-pr` target in {os.path.join(directory, 'Makefile')}. {CONTRACT}.", file=sys.stderr)
        return 1
    if argv[:1] == ["covers"] and len(argv) <= 2:
        print("\n".join(covers(argv[1] if len(argv) == 2 else ".")))
        return 0
    if argv[:1] == ["required"] and len(argv) == 2:
        print(required(argv[1], *confs()))
        return 0
    if argv[:1] == ["check"] and len(argv) in (2, 3):
        directory = argv[2] if len(argv) == 3 else "."
        mode = required(argv[1], *confs())
        if mode != "required" or has_target(makefile(directory)):
            return 0
        print(f"::error::{argv[1]} has no `pre-pr` target in its Makefile. {CONTRACT}. "
              "A repository that has none by design is listed in DiluxOne/.github repos.yml `pre-pr`.")
        return 1
    if argv[:1] == ["tools"] and len(argv) <= 2:
        for package in tools(argv[1] if len(argv) == 2 else "."):
            print(package)
        return 0
    if argv[:1] == ["wp-env"] and len(argv) <= 2:
        try:
            print(*write_wp_env(argv[1] if len(argv) == 2 else WP_ENV_DIR))
        except (ValueError, OSError) as e:
            print(f"pre-pr: {e}", file=sys.stderr)
            return 1
        return 0
    if argv[:1] == ["required-plugins"] and len(argv) <= 2:
        value = required_plugins(argv[1] if len(argv) == 2 else ".")
        if value:
            print(value)
        return 0
    if argv[:1] == ["integration-targets"] and len(argv) <= 2:
        try:
            print(" ".join(integration_targets(argv[1] if len(argv) == 2 else ".")))
        except ValueError as e:
            print(f"pre-pr: {e}", file=sys.stderr)
            return 1
        return 0
    if argv[:1] == ["render"] and len(argv) <= 3:
        if len(argv) == 1:
            sys.stdout.write(render_kind(None))
            return 0
        try:
            own = own_steps(policy.load_yaml(os.path.join(argv[2], ".github", "review-policy.yml"))) if len(argv) == 3 else []
            text = render_kind(argv[1], own=own)
        except ValueError as e:
            print(f"pre-pr: {e}", file=sys.stderr)
            return 1
        if text is None:
            print(f"The {argv[1]} kind has no pack.", file=sys.stderr)
            return 1
        sys.stdout.write(text)
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
