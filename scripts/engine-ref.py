#!/usr/bin/env python3
"""Which commit of DiluxOne/.github the engine's scripts come from (#1274).

  engine-ref.py latest   the latest release's commit: the commit the
                         highest moving major tag (`vN`) points at, read
                         with `git ls-remote` (no token); with TAG set,
                         that tag's. Prints `<commit>`; exit 1 with why
                         when it cannot be read.
  engine-ref.py resolve  the commit (or the explicit ref) a run's
                         scripts come from: with PINNED true, REF as is
                         (an explicit `central-ref`); a caller pinned to a
                         commit, a candidate or a version tag
                         (WORKFLOW_REF not @refs/tags/vN nor a branch),
                         RUN_SHA;
                         else the moving major tag's commit (the one
                         WORKFLOW_REF names, or the highest) when RUN_SHA
                         is an ancestor of it (a release came out since the
                         run was queued), RUN_SHA otherwise (newer than the
                         release, a candidate, a release rolled back, or a
                         read that fails: never backwards, never past what
                         was released). Prints one line.
  engine-ref.py --test   self-test, without the network

The moving major tag is `v<digits>` alone: never a candidate (`v7-next`)
or a version tag (`v7.34.5`). An annotated tag is read through to its
commit (`^{}`).

Environment: REF, PINNED, RUN_SHA (job.workflow_sha), WORKFLOW_REF
(job.workflow_ref), RUNNER_TEMP (where the ancestry is fetched), TAG (a
major tag, e.g. v7; empty, the highest), ENGINE_REPO (the engine's URL,
https://github.com/DiluxOne/.github by default).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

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


def which_tag(workflow_ref):
    """The moving major tag a caller named in `job.workflow_ref`
    (`...@refs/tags/v7`: "v7"), "" for a branch (the highest major then),
    None for a pin the run keeps (a commit, a candidate, a version tag).
    Pure."""
    at = str(workflow_ref or "").rpartition("@")[2]
    if at.startswith("refs/heads/"):
        return ""
    m = re.fullmatch(r"refs/tags/(v\d+)", at)
    return m.group(1) if m else None


def resolve(pinned, ref, run_sha, workflow_ref, tag_sha, is_ancestor):
    """The ref a run's scripts come from (#1274 C3): `ref` when `pinned`
    (an explicit central-ref); `run_sha` for a caller pinned to anything
    but a major tag or a branch; `tag_sha` (the moving major tag's commit)
    when `is_ancestor(run_sha, tag_sha)`; `run_sha` otherwise. Pure but
    for is_ancestor."""
    if pinned:
        return ref
    if which_tag(workflow_ref) is None or not tag_sha or tag_sha == run_sha:
        return run_sha
    try:
        return tag_sha if is_ancestor(run_sha, tag_sha) else run_sha
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return run_sha


def ancestor_in(repo, tmp):
    """is_ancestor(a, b) on the engine at `repo`: b's history fetched
    without its trees into `tmp` (no token, small), then git's own test; a
    commit missing from b's history is not its ancestor."""
    def is_ancestor(a, b):
        def g(*args):
            return subprocess.run(["git", "-C", tmp, *args], capture_output=True, text=True, timeout=300)
        if g("init", "-q").returncode != 0 or g("fetch", "-q", "--filter=tree:0", "--no-tags", repo, b).returncode != 0:
            raise RuntimeError("the release's history could not be fetched")
        if g("cat-file", "-e", f"{a}^{{commit}}").returncode != 0:
            return False
        return g("merge-base", "--is-ancestor", a, b).returncode == 0
    return is_ancestor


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
    yes, no = (lambda x, y: True), (lambda x, y: False)
    caller = "DiluxOne/.github/.github/workflows/autopilot.yml@refs/tags/v7"
    check("#1274 a release since the run was queued", resolve(False, a, a, caller, b, yes), b)
    check("#1274 the run newer than the release, or a rollback: its own", resolve(False, a, a, caller, b, no), a)
    check("#1274 an explicit central-ref as is", resolve(True, "v7.1.0", a, caller, b, yes), "v7.1.0")
    check("#1274 a caller pinned to a commit keeps it", resolve(False, a, a, f"x/.github/.github/workflows/autopilot.yml@{a}", b, yes), a)
    check("#1274 no release read: its own", resolve(False, a, a, caller, "", yes), a)
    check("#1274 the tag a caller named", [which_tag(caller), which_tag("x@refs/heads/main"), which_tag("x@refs/tags/v7-next")], ["v7", "", None])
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
    if mode == "resolve":
        e = os.environ
        run_sha, workflow_ref = e.get("RUN_SHA", "").strip(), e.get("WORKFLOW_REF", "").strip()
        pinned = e.get("PINNED", "").strip() == "true"
        tag_sha = ""
        wanted = which_tag(workflow_ref)
        if not pinned and wanted is not None and run_sha:
            try:
                tag_sha = latest(repo, wanted)[1]
            except (RuntimeError, OSError, subprocess.SubprocessError) as err:
                print(f"::warning::The engine's tags could not be read ({str(err)[:200]}): the run's own commit is used.", file=sys.stderr)
        tmp = tempfile.mkdtemp(prefix="dx-engine-", dir=e.get("RUNNER_TEMP") or None)
        try:
            got = resolve(pinned, e.get("REF", "").strip(), run_sha, workflow_ref, tag_sha, ancestor_in(repo, tmp))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if not got:
            print("no ref to resolve (RUN_SHA or REF is empty)", file=sys.stderr)
            return 1
        print(got)
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
