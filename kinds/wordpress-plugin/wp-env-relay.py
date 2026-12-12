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

  wp-env-relay.py serve SOCKET REAL_BIN UID DEADLINE
        listens on the unix socket SOCKET (its folder made by the caller,
        open to the runner and dxrepro only) and serves one request at a
        time, from a peer whose uid is UID (SO_PEERCRED) only: a JSON list,
        the argv of `wp-env`, on one line of at most MAX_REQUEST bytes. It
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
import json
import os
import selectors
import shlex
import socket
import struct
import subprocess
import sys
import tempfile
import time

CONTAINERS = ("cli", "tests-cli")
MAX_REQUEST = 64 * 1024
KEEP_ENV = ("PATH", "HOME", "DOCKER_HOST", "RUNNER_TEMP")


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


def handle(conn, real_bin, uid, deadline):
    if peer_uid(conn) != uid:
        log("refused a caller of another user")
        # Read its request (bounded, never run): closing with it unread resets the
        # connection, and the caller would see "relay gone" (1) instead of the refusal (2).
        read_request(conn)
        send(conn, {"e": "wp-env relay: refused: not the test's user\n"})
        send(conn, {"rc": 2})
        return
    argv = read_request(conn)
    why = refusal(argv) if argv is not None else f"not one JSON line of at most {MAX_REQUEST} bytes"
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


def serve(path, real_bin, uid, deadline):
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
                handle(conn, real_bin, uid, deadline)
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
        env = {**os.environ, "GH_TOKEN": "secret", "DOCKER_HOST": "unix:///docker", "WP_ENV_TESTS_PORT": "8893"}
        srv = subprocess.Popen([sys.executable, __file__, "serve", sock, real, str(os.getuid()), str(int(time.time()) + 4)],
                               env=env, stderr=subprocess.PIPE, text=True)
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
    print("all tests passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


def main(args):
    if args == ["--test"]:
        return self_test()
    if len(args) == 5 and args[0] == "serve":
        serve(args[1], args[2], int(args[3]), float(args[4]))
        return 0
    if len(args) >= 2 and args[0] == "call":
        return call(args[1], args[2:])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
