#!/usr/bin/env python3
"""A new WordPress release is known ahead (#1068 C4): the day it ships,
every WordPress plugin repository whose readme's `Tested up to` is below it
gets one issue, opened by dilux-bot, to run its suites against that version
and raise the header.

.github/workflows/wordpress-release.yml runs it daily, on this repository's
main, never on a fork's code; the workflow only fetches WordPress's answer:

  wordpress-release.py run --api F   F: the JSON of
                        https://api.wordpress.org/core/version-check/1.7/;
                        for each repository of kind wordpress-plugin in
                        repos.yml, its readme.txt's `Tested up to` read on
                        its default branch, and one issue (Type Task, the
                        issue schema's sections, its mark first so G1 passes
                        it and it is opened once) when the header is below
                        the release's major.minor and no issue of the bot
                        carries that release's mark yet
  wordpress-release.py --test        self-test

Environment: GH_TOKEN (dilux-bot's, issues write and contents read in the
plugin repositories), GITHUB_REPOSITORY_OWNER (the organisation). The
version is matched against X.Y or X.Y.Z before it reaches a title or a body.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import policy  # noqa: E402  the YAML reader (scripts/policy.py)
import repos_conf  # noqa: E402  repos.yml's one entry per repository (#562)

KIND = "wordpress-plugin"
VERSION_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?$")
TESTED_RE = re.compile(r"^[ \t*]*Tested up to:[ \t]*(\d+(?:\.\d+){0,2})[ \t]*$", re.I | re.M)
MARK = "<!-- dx-wordpress-release: {version} -->"
AI_LINE = "🤖 AI-generated · Claude Opus 5.5 (Anthropic)"


def mark(version):
    """The mark first in the issue's body (issue-schema.py LEADING_MARKS):
    the release's major.minor. Pure."""
    return MARK.format(version=major_minor(version))


def major_minor(version):
    if not VERSION_RE.match(str(version or "")):
        raise ValueError(f"not a WordPress version: {str(version)[:40]!r}")
    return ".".join(str(version).split(".")[:2])


def latest(api):
    """The newest WordPress version in the version-check answer, or None. Pure."""
    offers = (api or {}).get("offers") if isinstance(api, dict) else None
    found = [str(o.get("version") or "") for o in offers or [] if isinstance(o, dict)]
    found = [v for v in found if VERSION_RE.match(v)]
    return max(found, key=lambda v: tuple(int(x) for x in v.split(".")), default=None)


def tested_up_to(readme):
    """The readme's `Tested up to`, or None. Pure."""
    m = TESTED_RE.search(readme or "")
    return m.group(1) if m else None


def below(tested, version):
    """Whether `Tested up to` (X.Y) is below the release's major.minor. A
    header that cannot be read is below. Pure."""
    want = tuple(int(x) for x in major_minor(version).split("."))
    if not tested or not re.fullmatch(r"\d+(?:\.\d+){0,2}", tested):
        return True
    have = tuple(int(x) for x in (tested.split(".") + ["0"])[:2])
    return have < want


def plugin_repos(conf):
    """The repositories repos.yml gives the wordpress-plugin kind. Pure."""
    repos = conf.get("repos") if isinstance(conf, dict) and isinstance(conf.get("repos"), dict) else {}
    return sorted(name for name in repos
                  if any(isinstance(k, dict) and k.get("kind") == KIND for k in (repos_conf.value(conf, name, "kinds") or [])))


def issue_text(version, tested):
    """(title, body) of the issue: its mark, then the PRD's sections, so G1
    passes it as it is. Pure."""
    v = major_minor(version)
    title = f"Run the suites on WordPress {v} and raise Tested up to"
    body = (f"{mark(version)}\n\n### Problem\n\nWordPress {version} shipped. This plugin's readme says `Tested up to: {tested or '(none)'}`, "
            f"so Plugin Check (strict) fails every branch, and nobody has run the suites against {v} yet.\n\n"
            f"### Scope\n\n- Run the integration and E2E suites against WordPress {v}, and fix what they find.\n"
            f"- Raise `Tested up to` in readme.txt to {v} once they pass.\n\n"
            f"### Out of scope\n\nRaising `Tested up to` without running the suites against WordPress {v}. "
            "Raising `Requires at least`.\n\n"
            f"### Acceptance criteria\n\nC1: Given WordPress {v}, when the plugin's suites run against it, then they pass.\n"
            f"C2: Given the readme, when Plugin Check reads it, then `Tested up to` is {v}.\n\n"
            f"### Criticality\n\nNormal\n\n{AI_LINE}")
    return title, body


def gh(*args):
    out = subprocess.run(["gh", *args], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:2])}: {out.stderr.strip()[:300]}")
    return out.stdout


def already(full, version, run=gh):
    """Whether a bot's issue in `full` already carries the release's mark."""
    want = mark(version)
    q = f'repo:{full} is:issue in:body "dx-wordpress-release: {major_minor(version)}"'
    found = json.loads(run("api", "-X", "GET", "search/issues", "-f", f"q={q}", "-f", "per_page=100") or "{}")
    return any((i.get("body") or "").startswith(want) and (i.get("user") or {}).get("type") == "Bot" for i in found.get("items") or [])


def readme_of(full, run=gh):
    try:
        return run("api", f"repos/{full}/contents/readme.txt", "-H", "Accept: application/vnd.github.raw")
    except RuntimeError:
        return None


def engine_post():
    import importlib.util
    spec = importlib.util.spec_from_file_location("engine_post_wr", os.path.join(HERE, "engine-post.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def open_issue(full, version, tested, run=gh):
    title, body = issue_text(version, tested)
    # Held to what a person's issue is (#694): G1, before it is posted.
    engine_post().refuse("issue", body)
    args = ("api", f"repos/{full}/issues", "-f", f"title={title}", "-f", f"body={body}", "-f", "labels[]=awaiting-acceptance")
    try:
        return run(*args, "-f", "type=Task", "--jq", ".html_url").strip()
    except RuntimeError as err:
        print(f"::warning::{full}: the issue could not be opened with the Type Task ({str(err)[:200]}); opening it without one.")
        return run(*args, "--jq", ".html_url").strip()


def run_all(owner, conf, api, run=gh):
    """One issue per plugin repository behind the release. Returns the
    links opened."""
    version = latest(api)
    if not version:
        print("::warning::The WordPress API gave no version; nothing to do.")
        return []
    opened = []
    for name in plugin_repos(conf):
        full = f"{owner}/{name}"
        readme = readme_of(full, run)
        if readme is None:
            print(f"::warning::{full}: no readme.txt could be read; skipped.")
            continue
        tested = tested_up_to(readme)
        if not below(tested, version):
            print(f"{full}: Tested up to {tested}, WordPress {version}: in step")
            continue
        if already(full, version, run):
            print(f"{full}: its issue for WordPress {major_minor(version)} is open already")
            continue
        url = open_issue(full, version, tested, run)
        print(f"{full}: {url}")
        opened.append(url)
    return opened


def self_test():
    fails = []

    def check(name, got, want):
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        if got != want:
            fails.append(name)

    api = {"offers": [{"version": "7.1.3"}, {"version": "7.2"}, {"version": "<b>"}]}
    check("the newest version of the answer, and none in a bad one", (latest(api), latest({}), latest({"offers": [{"version": "x"}]})), ("7.2", None, None))
    check("the readme's header", (tested_up_to("=== P ===\nTested up to: 7.1\n"), tested_up_to(" * Tested up to:   7.2.1 \n"), tested_up_to("x")), ("7.1", "7.2.1", None))
    check("below the release's major.minor, not at it nor past it",
          (below("7.1", "7.2"), below("7.2", "7.2.1"), below("7.3", "7.2"), below(None, "7.2"), below("6.9", "7.0")), (True, False, False, True, True))
    check("the mark is the major.minor", (mark("7.2.1"), mark("7.2")), ("<!-- dx-wordpress-release: 7.2 -->",) * 2)
    try:
        mark("7.2 -->")
        check("a version that is not one is refused", "accepted", "refused")
    except ValueError:
        check("a version that is not one is refused", "refused", "refused")
    import importlib.util
    spec = importlib.util.spec_from_file_location("issue_schema_wr", os.path.join(HERE, "issue-schema.py"))
    schema = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(schema)
    title, body = issue_text("7.2", "7.1")
    check("C4: its issue passes G1 as it is, mark first", (schema.g1(body)["ok"], schema.g1(body)["errors"], body.startswith(mark("7.2"))), (True, [], True))
    conf = {"repos": {"a-wordpress": {"kinds": [{"kind": KIND, "paths": ["**"]}]}, "b": {"kinds": []},
                      "c-wordpress": {"kinds": [{"kind": KIND, "paths": ["**"]}]}}}
    check("the plugin repositories of repos.yml", plugin_repos(conf), ["a-wordpress", "c-wordpress"])
    calls = []

    def stub(*args):
        calls.append(args)
        if args[1].endswith("/contents/readme.txt"):
            return "Tested up to: 7.2\n" if "c-wordpress" in args[1] else "Tested up to: 7.1\n"
        if args[:4] == ("api", "-X", "GET", "search/issues"):
            return json.dumps({"items": []})
        if args[1].endswith("/issues"):
            return "https://github.com/O/a-wordpress/issues/5\n"
        return ""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        opened = run_all("O", conf, api, run=stub)
    created = [a for a in calls if a[0] == "api" and a[1].endswith("/issues")]
    check("C4: one issue, in the repository behind the release, with the Type Task", (opened, [a[1] for a in created], "type=Task" in created[0]),
          (["https://github.com/O/a-wordpress/issues/5"], ["repos/O/a-wordpress/issues"], True))

    def seen(*args):
        if args[:4] == ("api", "-X", "GET", "search/issues"):
            return json.dumps({"items": [{"body": body, "user": {"type": "Bot"}}]})
        return stub(*args)
    calls.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        again = run_all("O", conf, api, run=seen)
    check("C4: opened once: a bot's issue with the mark opens none", (again, [a for a in calls if a[1].endswith("/issues")]), ([], []))
    print("all tests passed" if not fails else f"{len(fails)} failed")
    return 1 if fails else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    if argv[:1] == ["run"] and "--api" in argv[:-1]:
        with open(argv[argv.index("--api") + 1], encoding="utf-8") as fh:
            api = json.load(fh)
        conf = policy.load_yaml(os.path.join(HERE, "..", "repos.yml"))
        run_all(os.environ.get("GITHUB_REPOSITORY_OWNER") or "DiluxOne", conf, api)
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
