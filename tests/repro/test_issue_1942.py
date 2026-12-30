"""#1942: Dependabot's commit for a Composer bump names `dependency-version`
and no `update-type`. `autopilot.dependabot_update` reads only `update-type`,
so it answers "no known type" and a person merges a green minor bump. The
type must be worked out from the block's `dependency-version` and the
requirement the manifest at the base commit allowed (`^7.53.0` -> 7.54.0 is a
minor); what cannot be compared stays unknown, a major stays a major.
"""
import importlib.util
import inspect
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEAD = "d" * 40
MAJOR, MINOR = "version-update:semver-major", "version-update:semver-minor"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1942", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(cwd, *args):
    out = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                         cwd=cwd, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def commit_of(deps):
    """Dependabot's signed commit: each dependency has a version and a type, no `update-type`."""
    rows = "".join(f"- dependency-name: {n}\n  dependency-version: {v}\n  dependency-type: direct:development\n"
                   for n, v in deps)
    message = "Bump the composer group\n\n---\nupdated-dependencies:\n" + rows + "...\n"
    return {"sha": HEAD, "author": {"login": "dependabot[bot]"}, "committer": {"login": "web-flow"},
            "commit": {"message": message, "verification": {"verified": True}}}


def update_type(mod, repo, base, before, deps):
    """The update type of a Composer bump whose manifest at BASE required BEFORE."""
    (repo / "composer.json").write_text('{"require-dev": {%s}}\n' % ", ".join(f'"{n}": "{before[n]}"' for n, _ in deps))
    git(repo, "add", "composer.json")
    git(repo, "commit", "-m", "base")
    sha = git(repo, "rev-parse", "HEAD")
    pushes = [{"after": HEAD, "actor": {"login": "dependabot[bot]"}}]
    extra = {}
    # What the reader of the base manifest is called is the fix's choice: give each
    # parameter beyond the three it takes today what its name asks for.
    for name in list(inspect.signature(mod.dependabot_update).parameters)[3:]:
        if "base" in name or "ref" in name or "sha" in name:
            extra[name] = sha
        elif "repo" in name:
            extra[name] = "o/plugin"
        else:
            extra[name] = lambda path, *a, **k: git(repo, "show", f"{sha}:{path}")
    old = os.getcwd()
    os.chdir(repo)
    try:
        return mod.dependabot_update([commit_of(deps)], HEAD, pushes, **extra)
    finally:
        os.chdir(old)


def test_a_composer_minor_bump_with_no_update_type_is_read_as_a_minor_from_the_base_manifest(tmp_path):
    mod = load()
    git(tmp_path, "init", "-q")
    got, why = update_type(mod, tmp_path, None, {"vimeo/psalm": "^7.53.0"}, [("vimeo/psalm", "7.54.0")])
    assert (got, why) == (MINOR, "")


def test_a_composer_bump_to_a_higher_major_is_still_read_as_a_major(tmp_path):
    mod = load()
    git(tmp_path, "init", "-q")
    got, why = update_type(mod, tmp_path, None, {"a/one": "^6.20", "vimeo/psalm": "^7.53.0"},
                           [("a/one", "7.4.0"), ("vimeo/psalm", "7.54.0")])
    assert (got, why) == (MAJOR, "")
