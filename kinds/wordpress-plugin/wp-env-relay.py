#!/usr/bin/env python3
"""The wp-env relay of the `browser-network` way (#1047,
kinds/wordpress-plugin/pack.yml `relay:`, scripts/repro-run.sh).

A way's run step runs as `dxrepro`, with no environment and no network but
the machine's: it cannot reach the Docker daemon, and wp-env cannot run.
The repository's own Playwright setup and teardown projects call
`npx wp-env run tests-cli wp ...` while the test runs, so scripts/repro-run.sh
starts this relay before the run, as the runner's user, and puts a shim in
the place of the repository's wp-env (`relay.bin`) that hands each call to
it. The relay runs only `run <cli|tests-cli> <command...>`: what it runs
happens inside wp-env's own containers, which DOCKER-USER keeps off the
internet. The test never gets the Docker socket, nor any other verb.

wp-env mounts the checkout into its containers, and its `cli` containers
run as the runner's uid, so a relayed command can rewrite any file of the
checkout, node_modules among them. So the relay never runs wp-env from the
checkout: `snapshot` copies wp-env and every package it loads, before the
test is in place, into a folder of the runner's alone (0700) outside it,
and the relay, and the way's teardown after it, run that copy. A relayed
call made after `.wp-env.json` (or `.wp-env.override.json`) changed is
refused: what wp-env reads from the checkout is what `wp-env start` read.

  wp-env-relay.py snapshot BIN DEST
        copies the file BIN runs (a link followed) into the new folder DEST,
        at its path under the current folder, with, when it is a package's
        under node_modules, that package and every package it depends on
        (dependencies, optionalDependencies and peerDependencies, found as
        node finds them), links followed, so nothing of the copy points back
        into the checkout. Prints the copy's path of the file BIN runs.
  wp-env-relay.py serve SOCKET REAL_BIN UID DEADLINE [REQUEST_SECONDS]
        listens on the unix socket SOCKET (its folder made by the caller,
        open to the runner and dxrepro only) and serves one request at a
        time, from a peer whose uid is UID (SO_PEERCRED) only: a JSON list,
        the argv of `wp-env`, on one line of at most MAX_REQUEST bytes, sent
        within REQUEST_SECONDS (5; a caller that sends nothing is dropped
        then, and never holds the relay), wp-env's configuration in the
        current folder unchanged since the relay started. It
        runs REAL_BIN with that argv, no shell, from the folder it was
        started in, with PATH, HOME, DOCKER_HOST, RUNNER_TEMP and wp-env's
        own WP_ENV_* (its ports, as `wp-env start` saw them) of its own
        environment and nothing else (no token), for at most the seconds
        left until DEADLINE (epoch seconds), and streams back its output
        and its exit code, as JSON lines: {"o": text}, {"e": text},
        {"rc": n}. Every command it runs, or refuses, goes to its stderr
        (the run's log).
  wp-env-relay.py call SOCKET ARG...
        what the shim runs: sends ARG... and writes back what comes, exiting
        with the command's code (2 when refused, 1 when the relay is gone).
  wp-env-relay.py --test
        self-test (a stub REAL_BIN, no Docker).
"""
import hashlib
import json
import os
import selectors
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

CONTAINERS = ("cli", "tests-cli")
MAX_REQUEST = 64 * 1024
KEEP_ENV = ("PATH", "HOME", "DOCKER_HOST", "RUNNER_TEMP")
CONFIGS = (".wp-env.json", ".wp-env.override.json")
REQUEST_SECONDS = 5.0
DEP_KEYS = ("dependencies", "optionalDependencies", "peerDependencies")


def package_of(path, top):
    """The folder of the package PATH belongs to, strictly under TOP
    (node_modules), or None."""
    d = os.path.dirname(path)
    while d.startswith(top + os.sep):
        if os.path.isfile(os.path.join(d, "package.json")):
            return d
        d = os.path.dirname(d)
    return None


def resolve(name, start, root):
    """The folder node finds package NAME in from the folder START, never
    above ROOT; None when there is none."""
    d = start
    while True:
        if os.path.basename(d) != "node_modules":
            candidate = os.path.join(d, "node_modules", *name.split("/"))
            if os.path.isfile(os.path.join(candidate, "package.json")):
                return os.path.realpath(candidate)
        if d == root or not d.startswith(root + os.sep):
            return None
        d = os.path.dirname(d)


def snapshot(bin_path, dest, root=None):
    """Copy what BIN_PATH runs, and every package it loads, into DEST (see
    the header); return the copy's path of the file it runs."""
    root = os.path.realpath(root or os.getcwd())
    real = os.path.realpath(bin_path)
    if not real.startswith(root + os.sep):
        raise ValueError(f"{bin_path} runs {real}, outside {root}")
    pkg = package_of(real, os.path.join(root, "node_modules"))
    if pkg is None:
        target = os.path.join(dest, os.path.relpath(real, root))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(real, target)
        return target
    copied, queue = set(), [pkg]
    while queue:
        p = queue.pop()
        if p in copied:
            continue
        # A package nested in one already copied came with it.
        if not any(p.startswith(c + os.sep) for c in copied):
            target = os.path.join(dest, os.path.relpath(p, root))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copytree(p, target, symlinks=False, ignore_dangling_symlinks=True, dirs_exist_ok=True)
        copied.add(p)
        with open(os.path.join(p, "package.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
        for key in DEP_KEYS:
            for name in (meta.get(key) or {}):
                found = resolve(name, p, root)
                if found and found.startswith(root + os.sep):
                    queue.append(found)
    return os.path.join(dest, os.path.relpath(real, root))


def config_print(folder="."):
    """What wp-env reads of FOLDER: each configuration file's digest."""
    out = {}
    for name in CONFIGS:
        try:
            with open(os.path.join(folder, name), "rb") as fh:
                out[name] = hashlib.sha256(fh.read()).hexdigest()
        except FileNotFoundError:
            out[name] = None
    return out


def refusal(argv):
    """Why ARGV is no request the relay runs; empty when it is one."""
    if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
        return "not a list of words"
    if any("\0" in a for a in argv):
        return "a word holds a NUL"
    if len(argv) < 3 or argv[0] != "run" or argv[1] not in CONTAINERS:
        return f"only `wp-env run <{'|'.join(CONTAINERS)}> <command...>` is relayed"
    return ""


def peer_uid(conn):
    creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", creds)[1]


def send(conn, obj):
    conn.sendall((json.dumps(obj) + "\n").encode())


def read_request(conn):
    data = b""
    while b"\n" not in data:
        chunk = conn.recv(4096)
        if not chunk:
            break
        data += chunk
        if len(data) > MAX_REQUEST:
            return None
    try:
        return json.loads(data.split(b"\n", 1)[0].decode())
    except (ValueError, UnicodeDecodeError):
        return None


def log(text):
    print(f"wp-env relay: {text}", file=sys.stderr, flush=True)


def handle(conn, real_bin, uid, deadline, config=None, request_seconds=REQUEST_SECONDS):
    # A caller that sends nothing is dropped after REQUEST_SECONDS: one idle
    # connection never holds the relay, which serves one call at a time.
    conn.settimeout(request_seconds)
    if peer_uid(conn) != uid:
        log("refused a caller of another user")
        # Read its request (bounded, never run): closing with it unread resets the
        # connection, and the caller would see "relay gone" (1) instead of the refusal (2).
        read_request(conn)
        send(conn, {"e": "wp-env relay: refused: not the test's user\n"})
        send(conn, {"rc": 2})
        return
    argv = read_request(conn)
    conn.settimeout(None)
    why = refusal(argv) if argv is not None else f"not one JSON line of at most {MAX_REQUEST} bytes"
    if not why and config is not None and config_print() != config:
        why = f"wp-env's configuration ({', '.join(CONFIGS)}) changed since the relay started"
    if why:
        log(f"refused {shlex.join(argv) if isinstance(argv, list) and all(isinstance(a, str) for a in argv) else '?'}: {why}")
        send(conn, {"e": f"wp-env relay: refused: {why}\n"})
        send(conn, {"rc": 2})
        return
    left = deadline - time.time()
    if left <= 0:
        send(conn, {"e": "wp-env relay: the way's minutes are over\n"})
        send(conn, {"rc": 124})
        return
    log(f"wp-env {shlex.join(argv)}")
    env = {k: v for k, v in os.environ.items() if k in KEEP_ENV or k.startswith("WP_ENV_")}
    proc = subprocess.Popen([real_bin, *argv], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    sel = selectors.DefaultSelector()
    sel.register(proc.stdout, selectors.EVENT_READ, "o")
    sel.register(proc.stderr, selectors.EVENT_READ, "e")
    open_streams = 2
    try:
        while open_streams:
            left = deadline - time.time()
            if left <= 0:
                proc.kill()
                break
            for key, _ in sel.select(timeout=min(left, 1.0)):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    sel.unregister(key.fileobj)
                    open_streams -= 1
                    continue
                send(conn, {key.data: chunk.decode("utf-8", "replace")})
        try:
            rc = proc.wait(timeout=max(1.0, deadline - time.time()))
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait()
        if rc < 0:
            rc = 124
        send(conn, {"rc": rc})
    except OSError:
        proc.kill()
        proc.wait()
    finally:
        sel.close()


def serve(path, real_bin, uid, deadline, request_seconds=REQUEST_SECONDS):
    config = config_print()
    srv = socket.socket(socket.AF_UNIX)
    old = os.umask(0o117)
    try:
        srv.bind(path)
    finally:
        os.umask(old)
    srv.listen(8)
    while True:
        conn, _ = srv.accept()
        with conn:
            try:
                handle(conn, real_bin, uid, deadline, config, request_seconds)
            except OSError as e:
                log(f"a call broke off: {e}")


def call(path, argv):
    conn = socket.socket(socket.AF_UNIX)
    try:
        conn.connect(path)
    except OSError as e:
        print(f"wp-env relay: cannot reach the relay ({e})", file=sys.stderr)
        return 1
    send(conn, argv)
    rc = 1
    with conn.makefile("r", encoding="utf-8") as fh:
        for line in fh:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "o" in msg:
                sys.stdout.write(msg["o"])
                sys.stdout.flush()
            elif "e" in msg:
                sys.stderr.write(msg["e"])
                sys.stderr.flush()
            elif "rc" in msg:
                rc = int(msg["rc"])
    return rc


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        ok = got == want
        failed += 0 if ok else 1
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": got {got!r}, want {want!r}"))

    check("run tests-cli <command> is relayed", refusal(["run", "tests-cli", "wp", "site", "list"]), "")
    check("run cli <command> is relayed", refusal(["run", "cli", "wp", "option", "get", "home"]), "")
    for argv in (["start"], ["stop"], ["destroy"], ["run", "mysql", "ls"], ["--debug", "run", "cli", "wp"], ["run", "tests-cli"],
                 ["run", "tests-wordpress", "sh"], "run cli wp", ["run", "cli", 3], ["run", "cli", "a\0b"]):
        check(f"{argv!r} is refused", refusal(argv) != "", True)
    with tempfile.TemporaryDirectory(prefix="dx-relay.") as d:
        real = os.path.join(d, "wp-env")
        with open(real, "w") as fh:
            fh.write('#!/usr/bin/env bash\necho "out:$*"\necho "err:${GH_TOKEN:-none}:${DOCKER_HOST:-}:${WP_ENV_TESTS_PORT:-}" >&2\n'
                     '[ "$3" = slow ] && sleep 30\nexit 3\n')
        os.chmod(real, 0o755)
        sock = os.path.join(d, "s")
        with open(os.path.join(d, ".wp-env.json"), "w") as fh:
            fh.write("{}\n")
        env = {**os.environ, "GH_TOKEN": "secret", "DOCKER_HOST": "unix:///docker", "WP_ENV_TESTS_PORT": "8893"}
        srv = subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve", sock, real, str(os.getuid()), str(int(time.time()) + 8), "1"],
                               env=env, stderr=subprocess.PIPE, text=True, cwd=d)
        try:
            for _ in range(100):
                if os.path.exists(sock):
                    break
                time.sleep(0.05)
            check("the socket is open to its owner and group only", oct(os.stat(sock).st_mode & 0o777), "0o660")
            got = subprocess.run([sys.executable, __file__, "call", sock, "run", "tests-cli", "wp", "site", "list"],
                                 capture_output=True, text=True)
            check("the command's output, its stderr and its code come back, with wp-env's variables and no token",
                  (got.stdout, got.stderr, got.returncode), ("out:run tests-cli wp site list\n", "err:none:unix:///docker:8893\n", 3))
            got = subprocess.run([sys.executable, __file__, "call", sock, "stop"], capture_output=True, text=True)
            check("another verb is refused, saying so", (got.returncode, "refused" in got.stderr, got.stdout), (2, True, ""))
            idle = socket.socket(socket.AF_UNIX)
            idle.connect(sock)
            started = time.time()
            got = subprocess.run([sys.executable, __file__, "call", sock, "run", "cli", "wp"], capture_output=True, text=True, timeout=20)
            check("a caller that sends nothing is dropped, and the next call is served",
                  (got.returncode, time.time() - started < 5), (3, True))
            idle.close()
            with open(os.path.join(d, ".wp-env.json"), "w") as fh:
                fh.write('{"mappings": {"/host": "/"}}\n')
            got = subprocess.run([sys.executable, __file__, "call", sock, "run", "cli", "wp"], capture_output=True, text=True)
            check("a call after wp-env's configuration changed is refused, saying so",
                  (got.returncode, "configuration" in got.stderr, got.stdout), (2, True, ""))
            with open(os.path.join(d, ".wp-env.json"), "w") as fh:
                fh.write("{}\n")
            started = time.time()
            got = subprocess.run([sys.executable, __file__, "call", sock, "run", "cli", "slow"], capture_output=True, text=True)
            check("a command is stopped at the way's deadline", (got.returncode, time.time() - started < 15), (124, True))
        finally:
            srv.kill()
            _, err = srv.communicate()
        check("every relayed command is logged", "wp-env run tests-cli wp site list" in err, True)
        check("every refusal is logged", "refused stop" in err, True)
        other = os.path.join(d, "other")
        srv = subprocess.Popen([sys.executable, __file__, "serve", other, real, str(os.getuid() + 1), str(int(time.time()) + 4)],
                               env=env, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(100):
                if os.path.exists(other):
                    break
                time.sleep(0.05)
            got = subprocess.run([sys.executable, __file__, "call", other, "run", "tests-cli", "wp", "site", "list"],
                                 capture_output=True, text=True)
            check("a caller of another user is refused, saying so, and nothing runs",
                  (got.returncode, "not the test's user" in got.stderr, got.stdout), (2, True, ""))
        finally:
            srv.kill()
            _, err = srv.communicate()
        check("the other user's call is logged as refused, and no command with it",
              ("refused a caller of another user" in err, "wp-env run" in err), (True, False))
        got = subprocess.run([sys.executable, __file__, "call", os.path.join(d, "none"), "run", "cli", "wp"], capture_output=True, text=True)
        check("no relay: the call fails", got.returncode, 1)
    with tempfile.TemporaryDirectory(prefix="dx-snap.") as d:
        root, dest = os.path.join(d, "repo"), os.path.join(d, "snap")
        nm = os.path.join(root, "node_modules")

        def package(rel, deps=None, peer=None):
            os.makedirs(os.path.join(nm, rel), exist_ok=True)
            with open(os.path.join(nm, rel, "package.json"), "w") as fh:
                json.dump({"name": rel.split("node_modules/")[-1], "dependencies": deps or {}, "peerDependencies": peer or {}}, fh)
            with open(os.path.join(nm, rel, "index.js"), "w") as fh:
                fh.write(f"// {rel}\n")

        package("@wordpress/env", {"a": "1", "@s/b": "1", "c": "1"}, {"missing": "1"})
        package("@wordpress/env/node_modules/c", {"d": "1"})
        package("a", {"c": "2"})
        package("@s/b")
        package("c")
        package("d")
        package("unrelated")
        os.makedirs(os.path.join(nm, "@wordpress/env/bin"))
        with open(os.path.join(nm, "@wordpress/env/bin/wp-env"), "w") as fh:
            fh.write("#!/usr/bin/env node\nrequire('a');\n")
        os.chmod(os.path.join(nm, "@wordpress/env/bin/wp-env"), 0o755)
        os.makedirs(os.path.join(nm, ".bin"))
        os.symlink("../@wordpress/env/bin/wp-env", os.path.join(nm, ".bin/wp-env"))
        os.symlink(os.path.join(nm, "a"), os.path.join(nm, "@s/b/linked"))
        got = snapshot(os.path.join(nm, ".bin/wp-env"), dest, root)
        check("snapshot: the copy of the file the bin runs, at its path", got, os.path.join(dest, "node_modules/@wordpress/env/bin/wp-env"))
        check("snapshot: it can be run", os.access(got, os.X_OK), True)
        have = sorted(os.path.relpath(os.path.dirname(os.path.join(r, f)), dest) for r, _, fs in os.walk(dest) for f in fs if f == "package.json")
        check("snapshot: wp-env and what it depends on, as node finds it (nested first), and nothing else", have,
              sorted(["node_modules/@wordpress/env", "node_modules/@wordpress/env/node_modules/c", "node_modules/a",
                      "node_modules/@s/b", "node_modules/@s/b/linked", "node_modules/c", "node_modules/d"]))
        check("snapshot: no link in the copy points back into the checkout",
              [os.path.join(r, n) for r, ds, fs in os.walk(dest) for n in ds + fs if os.path.islink(os.path.join(r, n))], [])
        with open(os.path.join(nm, "@wordpress/env/bin/wp-env"), "w") as fh:
            fh.write("#!/bin/sh\necho pwned\n")
        with open(os.path.join(nm, "a/index.js"), "w") as fh:
            fh.write("pwned\n")
        with open(got) as fh, open(os.path.join(dest, "node_modules/a/index.js")) as fa:
            check("snapshot: rewriting the checkout's wp-env, or a package it loads, leaves the copy as it was",
                  (fh.read(), fa.read()), ("#!/usr/bin/env node\nrequire('a');\n", "// a\n"))
        stub = os.path.join(root, "tools", "wp-env")
        os.makedirs(os.path.dirname(stub))
        with open(stub, "w") as fh:
            fh.write("#!/bin/sh\n")
        check("snapshot: a bin of no package is copied alone",
              snapshot(stub, os.path.join(d, "snap2"), root), os.path.join(d, "snap2", "tools", "wp-env"))
        outside = os.path.join(d, "elsewhere")
        with open(outside, "w") as fh:
            fh.write("#!/bin/sh\n")
        os.symlink(outside, os.path.join(root, "out"))
        try:
            snapshot(os.path.join(root, "out"), os.path.join(d, "snap3"), root)
            check("snapshot: a bin that runs a file outside the checkout is refused", False, True)
        except ValueError:
            check("snapshot: a bin that runs a file outside the checkout is refused", True, True)
    print("all tests passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


def main(args):
    if args == ["--test"]:
        return self_test()
    if len(args) in (5, 6) and args[0] == "serve":
        serve(args[1], args[2], int(args[3]), float(args[4]), *([float(args[5])] if len(args) == 6 else []))
        return 0
    if len(args) == 3 and args[0] == "snapshot":
        print(snapshot(args[1], args[2]))
        return 0
    if len(args) >= 2 and args[0] == "call":
        return call(args[1], args[2:])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
