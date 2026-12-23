#!/usr/bin/env python3
"""A commit outside its issue's Spec on another pull request's file (#1462 C2).

Rounds that each meet the same inherited red check fix it each their own
way, in files outside their issue's Spec, and the fixes conflict with each
other and with the accepted fix. This finds such a commit from git alone,
for the review, with no model: for each commit of the pull request
(BASE..HEAD, merges of the base branch left out), each file it changes that
the closing issue's `Spec: files` does not list and that another open
autopilot pull request of the repository changes is one finding of severity
`blocker`, naming the commit, the file and that pull request (#P). The
review's Verdict step (claude-review.yml) adds them to the review's
findings before the findings decide whether it blocks (review-count.py
blocking).

A finding an open thread of the bot already raises (the same file and
title, `--open`, the review's open-threads.json) is marked `earlier`, so
the review does not post it again (review-verify.py inline); an open
overlap thread no finding raises any more is listed (`--stale-out`), for the
Verdict to resolve, as no model ever raises it (#1541's review).

A pull request with no single closing issue (an empty issue body), or an
issue with no Spec: files, gets none: there is nothing to compare with. A
list of pull requests that cannot be read, or a history that cannot be,
is a warning and no finding. The issue's body and the pull requests'
paths are untrusted text: compared as strings, never run.

Usage:
  scope-overlap.py findings --spec ISSUE.md --base SHA --head SHA --others PRS.json [--pr N] [--bot LOGIN]
                           [--open OPEN.json] [--stale-out FILE]
      the findings as a JSON list on stdout; with --open, those an open
      thread raises marked `earlier`, and with --stale-out the ids of the
      open overlap threads none raises written to FILE, one per line, only
      when the comparison was made (never on a list that cannot be read). PRS.json: `gh pr list --label
      autopilot --json number,files,author`; the pull request N is left
      out, and with --bot (the App's `<slug>[bot]`) any whose author is
      not that App.
  scope-overlap.py --test            self-test
"""
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAX = 50
# The title findings_of gives, which only this script raises.
TITLE = re.compile(r"^Commit [0-9a-f]{7} changes .*, outside the issue's Spec, which open autopilot pull request ")


def _impact():
    spec = importlib.util.spec_from_file_location("impact_overlap", os.path.join(HERE, "impact.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def spec_files(body):
    """The paths the issue's `Spec: files` lists; None when it has no such
    section (nothing to compare with). Pure but for loading impact.py."""
    impact = _impact()
    if not impact.spec_section(body or "", "files").strip():
        return None
    return {str(p).strip("/") for p in impact.spec_files(body)}


def bot_logins(bot):
    """The logins the App's pull requests carry in `gh pr list` ("app/<slug>")
    and in the REST API ("<slug>[bot]"). Pure."""
    bot = str(bot or "").strip()
    if not bot:
        return None
    slug = bot[:-len("[bot]")] if bot.endswith("[bot]") else bot.removeprefix("app/")
    return {slug, f"{slug}[bot]", f"app/{slug}"}


def others_files(others, pr="", bot=""):
    """{file: [pull request numbers]} of the other open autopilot pull
    requests (OTHERS, gh's list), pull request PR left out, and with BOT
    those it did not open. Pure."""
    logins = bot_logins(bot)
    out = {}
    for p in others if isinstance(others, list) else []:
        if not isinstance(p, dict) or not str(p.get("number") or "").isdigit() or str(p.get("number")) == str(pr or ""):
            continue
        if logins is not None and str((p.get("author") or {}).get("login") or "") not in logins:
            continue
        for f in p.get("files") or []:
            path = f.get("path") if isinstance(f, dict) else None
            if path:
                out.setdefault(str(path), []).append(int(p["number"]))
    return {k: sorted(set(v)) for k, v in out.items()}


def findings_of(commits, listed, theirs):
    """The findings: COMMITS is [(sha, subject, [files])], LISTED the Spec's
    paths (None: no finding), THEIRS {file: [pull requests]}. Pure."""
    if listed is None:
        return []
    out = []
    for sha, subject, files in commits:
        for f in files:
            if f.strip("/") in listed or f not in theirs:
                continue
            prs = ", ".join(f"#{n}" for n in theirs[f])
            out.append({"severity": "blocker", "file": f,
                        "title": f"Commit {sha[:7]} changes {f}, outside the issue's Spec, which open autopilot pull request {prs} changes"[:200],
                        "detail": (f"Commit {sha[:7]} (\"{' '.join(str(subject).split())[:120]}\") changes `{f}`, which the closing issue's "
                                   f"`Spec: files` does not list and which the open autopilot pull request {prs} of this repository also "
                                   "changes. Two pull requests fixing one file their own ways conflict, and what ships is whichever "
                                   f"merges first (#1462): take the change to `{f}` out of this pull request, and leave it to {prs}.")})
            if len(out) >= MAX:
                return out
    return out


def thread_title(body):
    """The title of a bot thread's first comment, `**<severity>**: <title>`
    (claude-review.yml, "inline"), or None. Pure."""
    m = re.match(r"^\*\*[a-z_]+\*\*: (.*)$", str(body or "").split("\n", 1)[0].strip())
    return m.group(1).strip() if m else None


def raised(threads):
    """{(path, title): id} of the open threads THREADS (open-threads.json). Pure."""
    out = {}
    for t in threads if isinstance(threads, list) else []:
        if isinstance(t, dict) and isinstance(t.get("id"), str) and t["id"]:
            title = thread_title(t.get("finding"))
            if title is not None:
                out[(str(t.get("path") or ""), title)] = t["id"]
    return out


def mark_earlier(found, threads):
    """FOUND with `earlier` set on each finding an open thread already
    raises (its file and title), so it is not posted again. Pure."""
    have = raised(threads)
    return [{**f, "earlier": True} if (f["file"], f["title"].strip()) in have else f for f in found]


def stale(threads, found):
    """The ids of the open overlap threads (TITLE) that no finding of FOUND
    raises any more: the overlap is gone, and no model raises them. Pure."""
    now = {(str(f.get("file") or ""), str(f.get("title") or "").strip()) for f in found if isinstance(f, dict)}
    return [i for (path, title), i in raised(threads).items() if TITLE.match(title) and (path, title) not in now]


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.loads(fh.read() or "[]")


def commits(base, head, cwd=None):
    """[(sha, subject, [files])] of BASE..HEAD, oldest first, merges of the
    base left out: the first-parent line only, so the commits a merge of
    the base brings in are not the pull request's."""
    out = subprocess.run(["git", "log", "--reverse", "--first-parent", "--no-merges", "--name-only", "--format=%x00%H %s", f"{base}..{head}"],
                         cwd=cwd, capture_output=True, text=True, check=True).stdout
    got = []
    for chunk in out.split("\x00")[1:]:
        lines = chunk.splitlines()
        sha, _, subject = (lines[0] if lines else "").partition(" ")
        got.append((sha, subject, [l.strip() for l in lines[1:] if l.strip()]))
    return got


def arg(argv, name, default=""):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else default


def main(argv):
    if argv[:1] == ["--test"]:
        return self_test()
    if argv[:1] != ["findings"]:
        print(__doc__, file=sys.stderr)
        return 64
    try:
        body = open(arg(argv, "--spec"), encoding="utf-8").read() if arg(argv, "--spec") else ""
    except OSError:
        body = ""
    listed = spec_files(body) if body.strip() else None
    try:
        threads = read_json(arg(argv, "--open")) if arg(argv, "--open") else []
    except (OSError, ValueError):
        threads = []

    def done(found):
        print(json.dumps(mark_earlier(found, threads)))
        if arg(argv, "--stale-out"):
            with open(arg(argv, "--stale-out"), "w", encoding="utf-8") as fh:
                fh.write("".join(f"{i}\n" for i in stale(threads, found)))
        return 0

    if listed is None:
        return done([])
    try:
        others = json.loads(open(arg(argv, "--others"), encoding="utf-8").read() or "[]")
        if not isinstance(others, list):
            raise ValueError("not a list")
        found = findings_of(commits(arg(argv, "--base"), arg(argv, "--head")), listed, others_files(others, arg(argv, "--pr"), arg(argv, "--bot")))
    except (OSError, ValueError, subprocess.CalledProcessError) as err:
        print(f"::warning::The other open autopilot pull requests or this one's commits could not be read ({str(err)[:200]}): "
              "no finding of a commit outside the Spec on another pull request's file.", file=sys.stderr)
        print("[]")
        return 0
    return done(found)


def self_test():
    fails = []

    def check(name, got, want):
        print(f"{'ok  ' if got == want else 'FAIL'} {name}")
        if got != want:
            print(f"     got  {got!r}\n     want {want!r}")
            fails.append(name)

    spec = "### Problem\n\nx\n\n### Spec: files\n\n- src/a.php\n- `tests/a.py`\n\n### Spec: tests\n\n- C1 → tests/a.py\n"
    check("spec_files: the Spec's files", spec_files(spec), {"src/a.php", "tests/a.py"})
    check("spec_files: no Spec, nothing to compare with", spec_files("### Problem\n\nscripts/b.py\n"), None)
    others = [{"number": 9, "author": {"login": "app/dilux-bot"}, "files": [{"path": "scripts/b.py"}]},
              {"number": 7, "author": {"login": "app/dilux-bot"}, "files": [{"path": "scripts/b.py"}]},
              {"number": 5, "author": {"login": "someone"}, "files": [{"path": "README.md"}]}]
    check("others_files: the bot's others, this one left out", others_files(others, "7", "dilux-bot[bot]"), {"scripts/b.py": [9]})
    check("others_files: with no bot named, every one", others_files(others, "", ""), {"scripts/b.py": [7, 9], "README.md": [5]})
    check("others_files: not a list, none", others_files({"x": 1}), {})
    got = findings_of([("abcdef1234", "fix: b", ["src/a.php", "scripts/b.py", "README.md"])], {"src/a.php"}, {"scripts/b.py": [9], "src/a.php": [9]})
    check("findings_of: one blocker on the other's file outside the Spec", [(f["severity"], f["file"]) for f in got], [("blocker", "scripts/b.py")])
    check("findings_of: it names the commit and the pull request", "abcdef1" in got[0]["title"] and "#9" in got[0]["title"], True)
    check("findings_of: no Spec, none", findings_of([("a", "s", ["scripts/b.py"])], None, {"scripts/b.py": [9]}), [])
    t = {"id": "T1", "path": "scripts/b.py", "finding": f"**blocker**: {got[0]['title']}\n\ndetail"}
    old = {"id": "T2", "path": "scripts/c.py", "finding": "**blocker**: Commit 1234567 changes scripts/c.py, outside the issue's Spec, which open autopilot pull request #9 changes"}
    model = {"id": "T3", "path": "scripts/d.py", "finding": "**major**: something the model raised"}
    check("mark_earlier: a finding an open thread raises is earlier", [f.get("earlier") for f in mark_earlier(got, [t])], [True])
    check("mark_earlier: none open, not earlier", [f.get("earlier") for f in mark_earlier(got, [])], [None])
    check("stale: only the overlap thread no finding raises", stale([t, old, model], got), ["T2"])
    check("stale: no finding, every overlap thread", sorted(stale([t, old, model], [])), ["T1", "T2"])
    check("bot_logins: both forms", bot_logins("dilux-bot[bot]"), {"dilux-bot", "dilux-bot[bot]", "app/dilux-bot"})
    print("all tests passed" if not fails else f"{len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
