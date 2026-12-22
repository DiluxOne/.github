#!/usr/bin/env python3
"""GitHub's 502, 503 and 504, retried for the engine's urllib calls (#1437).

The engine's `gh` calls go through scripts/gh-wait.sh, which retries a 5xx
with a bounded backoff. The scripts that call GitHub with urllib
(production-version.py, security-gate.py, tool-bumps.py) do the same here:

    import http_retry
    with http_retry.urlopen(url_or_request, timeout=30) as resp: ...

An HTTP 502, 503 or 504 is tried again after DX_SERVER_BACKOFF seconds (5),
doubled at each try, at most DX_SERVER_TRIES tries (4), never past
DX_RATE_DEADLINE (epoch seconds, the job's end, written by gh-wait.sh
--install); then the last HTTPError is raised, as without the retry. Any
other answer or error is the caller's, at once. Only a GET or HEAD is tried
again: a 502 or 504 on a write may come after GitHub did it.

    http_retry.py --test
"""
import os
import sys
import time
import urllib.error
import urllib.request

SERVER = (502, 503, 504)


def _int(env, key, default):
    try:
        return int(env.get(key, ""))
    except ValueError:
        return default


def urlopen(url, timeout=30, opener=None, sleep=time.sleep, clock=time.time, env=None):
    """OPENER(url, timeout=TIMEOUT) (urllib's urlopen by default), GitHub's
    5xx retried within the bounds above. Its result, or the last error."""
    opener = opener or urllib.request.urlopen
    env = os.environ if env is None else env
    backoff, tries = _int(env, "DX_SERVER_BACKOFF", 5), max(1, _int(env, "DX_SERVER_TRIES", 4))
    deadline = _int(env, "DX_RATE_DEADLINE", 0)
    attempt = 0
    while True:
        attempt += 1
        try:
            return opener(url, timeout=timeout)
        except urllib.error.HTTPError as exc:
            method = url.get_method() if isinstance(url, urllib.request.Request) else "GET"
            if exc.code not in SERVER or method not in ("GET", "HEAD"):
                raise
            wait = backoff << (attempt - 1)
            if attempt >= tries or (deadline and clock() + wait > deadline):
                where = url.full_url if isinstance(url, urllib.request.Request) else url
                print(f"::warning::{where} answered HTTP {exc.code} for {attempt} tries: given up", file=sys.stderr)
                raise
            print(f"HTTP {exc.code} (try {attempt} of {tries}): it waits {wait} s and tries again.", file=sys.stderr)
            sleep(wait)


def self_test():
    failed = 0

    def ok(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    def answers(*codes):
        calls = []

        def opener(url, timeout):
            calls.append(url)
            code = codes[len(calls) - 1] if len(calls) <= len(codes) else 200
            if code != 200:
                raise urllib.error.HTTPError(url, code, "x", {}, None)
            return "ok"
        return opener, calls

    slept = []
    opener, calls = answers(502)
    ok("a 502 once, then 200: ok, two calls", (urlopen("u", opener=opener, sleep=slept.append, env={}), len(calls), slept), ("ok", 2, [5]))
    slept = []
    opener, calls = answers(503, 504, 502)
    ok("the backoff doubles", (urlopen("u", opener=opener, sleep=slept.append, env={}), slept), ("ok", [5, 10, 20]))
    opener, calls = answers(*[502] * 9)
    try:
        urlopen("u", opener=opener, sleep=lambda s: None, env={"DX_SERVER_TRIES": "3"})
        ok("a 502 that lasts: raised", "no error", "HTTPError")
    except urllib.error.HTTPError as exc:
        ok("a 502 that lasts: raised after DX_SERVER_TRIES, with its status", (exc.code, len(calls)), (502, 3))
    opener, calls = answers(*[502] * 9)
    try:
        urlopen("u", opener=opener, sleep=lambda s: None, clock=lambda: 100, env={"DX_SERVER_BACKOFF": "10", "DX_RATE_DEADLINE": "115"})
        ok("never past the deadline", "no error", "HTTPError")
    except urllib.error.HTTPError:
        ok("never past the deadline: 10 s fits, 20 s does not", len(calls), 2)
    opener, calls = answers(404)
    try:
        urlopen("u", opener=opener, sleep=lambda s: None, env={})
        ok("a 404 is the caller's", "no error", "HTTPError")
    except urllib.error.HTTPError as exc:
        ok("a 404 is the caller's, at once", (exc.code, len(calls)), (404, 1))
    opener, calls = answers(502, 502)
    try:
        urlopen(urllib.request.Request("https://x/y", data=b"{}"), opener=opener, sleep=lambda s: None, env={})
        ok("a 502 on a POST", "no error", "HTTPError")
    except urllib.error.HTTPError as exc:
        ok("a 502 on a POST is not tried again: it may have been done", (exc.code, len(calls)), (502, 1))
    if failed:
        sys.exit(1)
    print("http_retry.py: all passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        self_test()
        sys.exit(0)
    print(__doc__, file=sys.stderr)
    sys.exit(64)
