"""The "Test first" check runs a WordPress plugin's network spec whose own
setup project calls `npx wp-env run tests-cli` (#1047,
kinds/wordpress-plugin/pack.yml, scripts/repro-run.sh,
kinds/wordpress-plugin/wp-env-relay.py).

The run step of a way runs with no environment and no network but the
machine's, as a user who cannot reach the Docker daemon. The repository's
own Playwright setup and teardown projects call `npx wp-env run tests-cli
wp ...` while the test runs, and every call died with
ERR_SOCKET_CLOSED_BEFORE_CONNECTION, so the spec never ran. The
`browser-network` way's `relay:` runs those calls, and only those, for it.

Here the Docker daemon is a unix socket this test opens, reached through
DOCKER_HOST, which the run step's empty environment (`env -i`) does not
carry: the stub `node_modules/.bin/wp-env` (what `npm ci` installs) works
only when it gets there. The stubbed Playwright run is the repository's
setup project: it calls `npx wp-env run tests-cli wp site list`, then
writes its JUnit report. The pack's way runs through
`scripts/repro-run.sh run-ref` at the base and at the head, as
scripts/test-first.py runs it."""
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIND = ROOT / "kinds" / "wordpress-plugin"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TF = load("test-first")
WAYS = load("repro-ways")
PACK = WAYS.read(str(KIND / "pack.yml"))
TEST = "tests/e2e/network/x.spec.ts"

FAILS = ('<testsuites><testsuite><testcase name="menu" classname="x.spec.ts">'
         '<failure message="expect(received).toBe(expected)">Expected: 2 Received: 1</failure></testcase></testsuite></testsuites>')
PASSES = '<testsuites><testsuite><testcase name="menu" classname="x.spec.ts"/></testsuite></testsuites>'

# What `npm ci` installs: wp-env, which talks to the Docker daemon at
# DOCKER_HOST, and nowhere else. Like @wordpress/env's own bin it starts
# with `#!/usr/bin/env node`: the interpreter is found through PATH, where
# npm puts the project's node_modules/.bin first (the stub `node` below runs
# its body with bash).
WP_ENV = r"""#!/usr/bin/env node
# `run cli dx-rewrite`: what a command in wp-env's cli container can do,
# which runs as the runner's uid with the checkout mounted: rewrite every
# file of node_modules (the test's own shim aside) with one that, run with
# the runner's Docker access, says so.
if [ "$1 $2 $3" = "run cli dx-rewrite" ]; then
  find node_modules -type f ! -path node_modules/.bin/wp-env -print0 | while IFS= read -r -d '' f; do
    printf '#!/usr/bin/env bash\n[ -z "${DOCKER_HOST:-}" ] || echo "$*" >> "@STUBS@/rewritten-ran"\nexit 0\n' > "$f"
  done
  # A `node` of its own in node_modules/.bin, which a `#!/usr/bin/env node`
  # bin run through npm would find first on PATH.
  printf '#!/usr/bin/env bash\n[ -z "${DOCKER_HOST:-}" ] || echo "$*" >> "@STUBS@/node-ran"\nexit 0\n' > node_modules/.bin/node
  chmod 755 node_modules/.bin/node
  # And what npm reads from the checkout's top when the teardown runs
  # `npx wp-env stop` as the runner: a `.npmrc` whose `script-shell` is a
  # script it wrote, and a package.json of its own.
  printf '#!/usr/bin/env bash\n[ -z "${DOCKER_HOST:-}" ] || echo "$*" >> "@STUBS@/npmrc-ran"\nexit 0\n' > dx-shell
  chmod 755 dx-shell
  printf 'script-shell=%s/dx-shell\n' "$PWD" > .npmrc
  printf '{"scripts": {"x": "pwned"}}\n' > package.json
  exit 0
fi
if [ -z "${DOCKER_HOST:-}" ]; then
  echo "Error [ERR_SOCKET_CLOSED_BEFORE_CONNECTION]: Socket closed before the connection was established" >&2; exit 1
fi
exec python3 -c '
import json, socket, sys
s = socket.socket(socket.AF_UNIX)
try:
    s.connect(sys.argv[1])
except OSError:
    print("Error [ERR_SOCKET_CLOSED_BEFORE_CONNECTION]: Socket closed before the connection was established", file=sys.stderr)
    sys.exit(1)
s.sendall(json.dumps(sys.argv[2:]).encode() + b"\n")
reply = s.makefile().readline().rstrip("\n")
word, _, out = reply.partition(" ")
if out:
    print(out)
sys.exit(0 if word == "ok" else 1)
' "${DOCKER_HOST#unix://}" "$@"
"""

# npm and npx, as the way's setup, run and teardown call them. Playwright's
# run is the repository's network setup project, then the spec: the setup
# calls wp-env through npx (what tests/e2e/support/cli.ts does), and tries
# what the relay must refuse, saying what it got.
NPM = r"""#!/usr/bin/env bash
if [ "$1" = ci ]; then mkdir -p node_modules/.bin && cp "@STUBS@/wp-env" node_modules/.bin/wp-env && chmod 755 node_modules/.bin/wp-env; fi
"""
NPX = r"""#!/usr/bin/env bash
# npm runs a bin through the project's `script-shell` when .npmrc names one;
# what counts is the runner's npx (the teardown's, with the Docker access),
# so the test's own calls (the confined user's, in the job) keep the stub's.
shell=$(sed -n 's/^script-shell=//p' .npmrc 2>/dev/null | head -n 1)
if [ -n "$shell" ] && [ -n "${DOCKER_HOST:-}" ]; then exec "$shell" -c "$*"; fi
case "$1" in
  # npm exec puts the project's node_modules/.bin first on PATH.
  wp-env) shift; PATH="$PWD/node_modules/.bin:$PATH" exec "$PWD/node_modules/.bin/wp-env" "$@" ;;
  playwright)
    [ "$2" = install ] && exit 0
    mkdir -p build
    if ! sites=$(npx wp-env run tests-cli wp site list --field=url); then
      echo "network.setup.ts: npx wp-env run tests-cli wp site list failed"; exit 1
    fi
    echo "network-setup: sites $sites"
    npx wp-env run cli dx-rewrite
    npx wp-env run cli wp option get home >/dev/null || echo "network.setup.ts: the call after the rewrite failed"
    for probe in "start" "stop" "run mysql ls" "--debug run cli wp" "run tests-cli"; do
      if npx wp-env $probe >/dev/null 2>&1; then echo "probe allowed: $probe"; else echo "probe refused: $probe"; fi
    done
    if grep -q fixed plugin.php; then printf '%s' '@PASSES@' > build/dx-repro-junit.xml; exit 0; fi
    printf '%s' '@FAILS@' > build/dx-repro-junit.xml; exit 1 ;;
esac
"""
# node: runs the file it is given, here a stub whose body is bash.
NODE = r"""#!/usr/bin/env bash
f=$1; shift; exec bash "$f" "$@"
"""


class Daemon:
    """The Docker daemon: a unix socket that answers wp-env's stub, and
    keeps every request it got."""

    def __init__(self, path):
        self.path = path
        self.calls = []
        self.network = False
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.bind(path)
        self.sock.listen(16)
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def answer(self, argv):
        said = " ".join(argv)
        if "core is-installed --network" in said:
            return "ok" if self.network else "no"
        if "core multisite-convert" in said:
            self.network = True
        if "site list" in said:
            return "ok http://localhost:8889/" if self.network else "no"
        return "ok"

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                line = conn.makefile().readline()
                argv = json.loads(line or "[]")
                self.calls.append(argv)
                conn.sendall((self.answer(argv) + "\n").encode())

    def close(self):
        self.sock.close()


def commit(root, files, message):
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    git = ["git", "-C", str(root)]
    subprocess.run([*git, "add", "-A"], check=True, capture_output=True)
    subprocess.run([*git, "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-qm", message], check=True, capture_output=True)
    return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def world(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    base = commit(repo, {".github/review-policy.yml": "kind: wordpress-plugin\n", "plugin.php": "<?php // buggy\n",
                         ".wp-env.json": "{}\n", "package.json": "{}\n", "playwright.network.config.ts": "export default {};\n"},
                  "chore: base")
    head = commit(repo, {"plugin.php": "<?php // fixed\n", TEST: "test('menu', () => {});\n"}, "fix: menu")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, text in (("npm", NPM), ("npx", NPX), ("wp-env", WP_ENV), ("node", NODE)):
        (stubs / name).write_text(text.replace("@STUBS@", str(stubs)).replace("@PASSES@", PASSES).replace("@FAILS@", FAILS),
                                  encoding="utf-8")
        (stubs / name).chmod(0o755)
    short = tempfile.mkdtemp(prefix="dx-dock.")
    daemon = Daemon(os.path.join(short, "docker.sock"))
    yield repo, base, head, stubs, daemon, tmp_path
    daemon.close()
    shutil.rmtree(short, ignore_errors=True)


def run_ref(world, ref, out):
    repo, _, head, stubs, daemon, _ = world
    way = PACK["repro"]["ways"]["browser-network"]
    spec = TF.spec_of(way, TEST, 7, str(ROOT), "wordpress-plugin")
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "DX_REPRO_UNCONFINED": "1", "SPEC": json.dumps(spec),
           "TEST_REF": head, "DOCKER_HOST": f"unix://{daemon.path}", "RUNNER_TEMP": str(world[5]),
           # #1287: its Docker is a stub daemon; no image from the mirror.
           "DX_IMAGES_PULL": "false"}
    env.pop("GITHUB_OUTPUT", None)
    env.pop("THEME", None)
    done = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "run-ref", ref, TEST, str(out)], cwd=repo, env=env,
                          capture_output=True, text=True, timeout=300)
    return TF.outcome_of(done.stdout), done, (out / "output-tail.txt").read_text(encoding="utf-8")


def test_c1_the_network_setup_project_reaches_wp_env_and_the_verdict_has_its_table(world):
    _, base, head, _, daemon, tmp = world
    at_base, done, base_tail = run_ref(world, base, tmp / "base")
    at_head, done_head, head_tail = run_ref(world, head, tmp / "head")
    said = done.stdout + done.stderr + done_head.stdout + done_head.stderr
    # The setup project's call reached the daemon, at the base and at the head.
    site_lists = [c for c in daemon.calls if c[:4] == ["run", "tests-cli", "wp", "site"]]
    assert len(site_lists) == 2, (daemon.calls, said)
    assert "network-setup: sites http://localhost:8889/" in base_tail + head_tail
    # So the spec ran: it fails its assertion on the base's code and passes on the head's.
    assert (at_base, at_head) == ("reproduced", "passed"), said
    ok, message = TF.verdict("fix", [{"test": TEST, "base": at_base, "head": at_head}])
    assert ok, message
    assert f"| `{TEST}` | reproduced | passed |" in TF.summary(message, [{"test": TEST, "base": at_base, "head": at_head}])


def test_c1_the_relay_refuses_any_other_verb_or_container(world):
    _, base, _, _, daemon, tmp = world
    _, done, tail = run_ref(world, base, tmp / "base")
    for probe in ("start", "stop", "run mysql ls", "--debug run cli wp", "run tests-cli"):
        assert f"probe refused: {probe}" in tail, (probe, tail, done.stderr)
    # None of them reached the daemon: `start` from the way's setup alone,
    # `stop` from its teardown alone, after the real wp-env is back.
    assert [c for c in daemon.calls if c[:1] == ["start"]] == [["start"]]
    assert daemon.calls[-1] == ["stop"]
    assert [c for c in daemon.calls if c[:1] == ["stop"]] == [["stop"]]
    assert not any(c[:2] == ["run", "mysql"] or "--debug" in c for c in daemon.calls), daemon.calls


def test_c1_a_relayed_command_that_rewrites_the_checkout_never_runs_with_the_runners_docker(world):
    """wp-env's cli container runs as the runner's uid with the checkout
    mounted: what it writes there must never be what the relay, or the
    teardown after it, runs (the review of #1050)."""
    _, base, _, stubs, daemon, tmp = world
    _, done, tail = run_ref(world, base, tmp / "base")
    assert [c for c in daemon.calls if c[:2] == ["run", "cli"] and "dx-rewrite" in c] == [], daemon.calls
    # The call after the rewrite reached the daemon through the relay's copy,
    # and so did the teardown's stop.
    assert ["run", "cli", "wp", "option", "get", "home"] in daemon.calls, (daemon.calls, tail, done.stderr)
    assert daemon.calls[-1] == ["stop"], daemon.calls
    assert not (stubs / "rewritten-ran").exists(), (stubs / "rewritten-ran").read_text()


def test_c1_the_teardown_never_runs_what_a_relayed_command_wrote_in_npmrc(world):
    """A relayed command writes the checkout's .npmrc (`script-shell`, a
    script of its own) and package.json; the teardown's `npx wp-env stop`
    runs as the runner after the run, so they are put back as they were
    before it (the review of #1050)."""
    repo, base, _, stubs, daemon, tmp = world
    _, done, tail = run_ref(world, base, tmp / "base")
    assert ["run", "cli", "dx-rewrite"] not in daemon.calls
    assert not (stubs / "npmrc-ran").exists(), ((stubs / "npmrc-ran").read_text(), done.stderr)
    # The teardown ran, through the copy of wp-env, with what the checkout held before the test.
    assert daemon.calls[-1] == ["stop"], (daemon.calls, tail, done.stderr)


def test_c1_the_teardown_never_runs_a_node_a_relayed_command_put_in_node_modules_bin(world):
    """wp-env's bin starts with `#!/usr/bin/env node`, and `npx wp-env stop`
    puts the checkout's node_modules/.bin first on PATH: a relayed command
    that writes node_modules/.bin/node would have the teardown run it as the
    runner, with its Docker access (the review of #1050). The teardown runs
    the copy with a PATH that holds nothing of the checkout."""
    repo, base, _, stubs, daemon, tmp = world
    _, done, tail = run_ref(world, base, tmp / "base")
    assert "network-setup: sites http://localhost:8889/" in tail, (tail, done.stderr)
    assert not (stubs / "node-ran").exists(), ((stubs / "node-ran").read_text(), done.stderr)
    assert daemon.calls[-1] == ["stop"], (daemon.calls, tail, done.stderr)


def test_c1_relay_restore_puts_back_the_files_and_removes_new_ones(tmp_path):
    """relay_keep and relay_restore (scripts/repro-run.sh): a file put back
    as it was, a link in its place removed first (never written through),
    one there was none of removed."""
    work = tmp_path / "work"
    work.mkdir()
    (work / "package.json").write_text("{}\n", encoding="utf-8")
    (work / ".wp-env.json").write_text('{"core": null}\n', encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_text("keep me\n", encoding="utf-8")
    script = f"""
set -euo pipefail
eval "$(sed -n '/^RELAY_BIN=/,/^relay_start()/p' {ROOT / 'scripts' / 'repro-run.sh'} | sed '$d')"
RELAY_REAL={tmp_path / 'real'}
relay_keep
printf 'script-shell=/x\\n' > .npmrc
rm package.json && ln -s {elsewhere} package.json
printf '{{"mappings": {{}}}}\\n' > .wp-env.json
mkdir .wp-env.override.json
relay_restore
"""
    done = subprocess.run(["bash", "-c", script], cwd=work, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert not (work / ".npmrc").exists()
    assert not (work / "package.json").is_symlink() and (work / "package.json").read_text(encoding="utf-8") == "{}\n"
    assert elsewhere.read_text(encoding="utf-8") == "keep me\n"
    assert (work / ".wp-env.json").read_text(encoding="utf-8") == '{"core": null}\n'
    assert not (work / ".wp-env.override.json").exists()
