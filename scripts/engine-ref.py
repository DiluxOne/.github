#!/usr/bin/env python3
"""Which commit of DiluxOne/.github the engine's scripts come from (#1274).

  engine-ref.py latest   the latest release's commit: the commit the
                         highest moving major tag (`vN`) points at, read
                         with `git ls-remote` (no token); with TAG set,
                         that tag's. Prints `<commit>`; exit 1 with why
                         when it cannot be read.
  engine-ref.py --test   self-test, without the network

The moving major tag is `v<digits>` alone: never a candidate (`v7-next`)
or a version tag (`v7.34.5`). An annotated tag is read through to its
commit (`^{}`).

Environment: TAG (a major tag, e.g. v7; empty, the highest), ENGINE_REPO
(the engine's URL, https://github.com/DiluxOne/.github by default).
"""
import os
import re
import subprocess
import sys

ENGINE = "https://github.com/DiluxOne/.github"
MAJOR = re.compile(r"refs/tags/(v(\d+))(\^\{\})?")
SHA = re.compile(r"[0-9a-f]{40}")


def pick_tag(ls_remote, wanted=""):
    """(tag, commit) of the moving major tag in `git ls-remote --tags`
    output: `wanted` (e.g. v7), or the highest major; the peeled commit of
    an annotated tag over the tag object. ("", "") when there is none.
    Pure."""
    found = {}
    for line in (ls_remote or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 2 or not SHA.fullmatch(parts[0].strip()):
            continue
        m = MAJOR.fullmatch(parts[1].strip())
        if not m:
            continue
        found.setdefault(m.group(1), {})["peeled" if m.group(3) else "tag"] = parts[0].strip()
    if wanted:
        tag = wanted if wanted in found else ""
    else:
        tag = max(found, key=lambda t: int(t[1:]), default="")
    if not tag:
        return "", ""
    return tag, found[tag].get("peeled") or found[tag].get("tag") or ""


def ls_remote(repo):
    """`git ls-remote --tags` of the engine; raised when it fails."""
    r = subprocess.run(["git", "ls-remote", "--tags", repo, "refs/tags/v*"], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "git ls-remote failed").strip()[:300])
    return r.stdout


def latest(repo, wanted=""):
    """(tag, commit) of the latest release, read from GitHub."""
    return pick_tag(ls_remote(repo), wanted)


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        if got == want:
            print(f"ok   {name}")
        else:
            print(f"FAIL {name}: got {got!r}, want {want!r}")
            failed = 1

    a, b, c, d = ("a" * 40, "b" * 40, "c" * 40, "d" * 40)
    ls = f"{a}\trefs/tags/v6\n{b}\trefs/tags/v7\n{c}\trefs/tags/v7^{{}}\n{d}\trefs/tags/v7-next\n{d}\trefs/tags/v7.1.0\n"
    check("the highest major, peeled", pick_tag(ls), ("v7", c))
    check("a named major", pick_tag(ls, "v6"), ("v6", a))
    check("a major that is not there", pick_tag(ls, "v9"), ("", ""))
    check("the peeled line first, then the tag's", pick_tag(f"{c}\trefs/tags/v7^{{}}\n{b}\trefs/tags/v7\n"), ("v7", c))
    check("v10 above v9", pick_tag(f"{a}\trefs/tags/v9\n{b}\trefs/tags/v10\n"), ("v10", b))
    check("nothing", pick_tag(""), ("", ""))
    return failed


def main(argv):
    mode = argv[0] if argv else ""
    if mode == "--test":
        return self_test()
    repo = os.environ.get("ENGINE_REPO") or ENGINE
    if mode == "latest":
        try:
            tag, sha = latest(repo, os.environ.get("TAG", "").strip())
        except (RuntimeError, OSError, subprocess.SubprocessError) as err:
            print(f"the engine's tags could not be read ({err})", file=sys.stderr)
            return 1
        if not sha:
            print("the engine has no moving major tag", file=sys.stderr)
            return 1
        print(sha)
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
