#!/usr/bin/env python3
"""A change outside its issue's Spec on another pull request's file (#1462 C2, #1582).

Rounds that each meet the same inherited red check fix it each their own
way, in files outside their issue's Spec, and the fixes conflict with each
other and with the accepted fix. This finds such a change from git alone,
for the review, with no model: each file the pull request changes against
its merge base that the closing issue's `Spec: files` does not list and that
another open autopilot pull request of the repository changes.

It blocks only in that case (#1582): when `--elsewhere`, the
`red_checks_elsewhere` of the issue's board (the red checks another accepted
issue fixes, written by the round, autopilot.py), names that file among a
fixing pull request's, each commit that changes it is one finding of severity
`blocker`, naming the commit, the file and that pull request (#P). Any other
shared file is one `minor` finding, which never blocks: git merges it, or the
engine resolves the conflict. With no board to read, every one is a blocker.
The review's Verdict step (claude-review.yml) adds them to the review's
findings before the findings decide whether it blocks (review-count.py
blocking).

The Spec's paths may be globs (`*`, `**`, `?`, `{a,b}`) and folders (with
their last `/`); one with no literal part allows nothing. A file that a later
commit put back raises nothing.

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
                           [--elsewhere ELSEWHERE.json] [--open OPEN.json] [--stale-out FILE]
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
import itertools
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAX, MAX_MINOR = 50, 10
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


# A glob with more wildcards, or more that go through folders (`**`, each
# one a `.*` that backtracks), or a brace with more forms, allows nothing.
MAX_WILD, MAX_DEEP, MAX_FORMS = 6, 2, 50


def _forms(token):
    """The paths TOKEN's braces stand for, `{a,b}` with no nesting. Pure."""
    parts = [p[1:-1].split(",") if p.startswith("{") else [p] for p in re.findall(r"\{[^{}]*\}|[^{}]+", token)]
    return ["".join(f) for f in itertools.islice(itertools.product(*parts), MAX_FORMS + 1)]


def spec_patterns(body):
    """The globs and folders the issue's `Spec: files` lists, as compiled
    patterns: `*` and `?` stay in one folder, `**` goes through any, a path
    that ends in `/` allows what is under it. One with only wildcards, with
    `..` or past the bounds above allows nothing. Pure but for loading
    impact.py."""
    section = _impact().spec_section(body or "", "files")
    ticked = re.findall(r"`([^`\n]+)`", section)
    out = []
    for raw in ticked + re.sub(r"`[^`\n]*`", " ", section).split():
        token = raw.strip().rstrip(".,;:").removeprefix("./")
        if not (re.search(r"[*?{]", token) or token.endswith("/")) or len(token) > 300:
            continue
        forms = _forms(token)
        if len(forms) > MAX_FORMS:
            continue
        for form in forms:
            wild = re.findall(r"\*\*/|\*+|\?", form)
            if not re.search(r"[A-Za-z0-9]", form) or ".." in form.split("/") or len(wild) > MAX_WILD or sum("**" in w for w in wild) > MAX_DEEP:
                continue
            regex = "".join({"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(p, re.escape(p))
                            for p in re.split(r"(\*\*/|\*\*|\*|\?)", form))
            out.append(re.compile(regex + (".+" if form.endswith("/") else "")))
    return out


def fixed_elsewhere(text):
    """The files of the pull requests that fix a red check elsewhere, as
    {file: [pull request numbers]}, from TEXT, the JSON of the board's
    `red_checks_elsewhere`; None when it is not a list: not read. Pure."""
    try:
        found = json.loads(text or "")
    except ValueError:
        return None
    if not isinstance(found, list):
        return None
    out = {}
    for m in found:
        if isinstance(m, dict) and str(m.get("pr") or "").isdigit():
            for f in m.get("files") or []:
                out.setdefault(str(f), set()).add(int(m["pr"]))
    return {f: sorted(prs) for f, prs in out.items()}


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


def findings_of(commits, listed, theirs, patterns=(), changed=None, elsewhere=None):
    """The findings: COMMITS is [(sha, subject, [files])], LISTED the Spec's
    paths (None: no finding) and PATTERNS its globs, THEIRS {file: [pull
    requests]}, CHANGED the files the pull request changes against its merge
    base (None: every one of its commits'), ELSEWHERE fixed_elsewhere's
    answer (None, not read: every finding blocks). Pure."""
    if listed is None:
        return []
    out, minor = [], set()
    for sha, subject, files in commits:
        for f in files:
            if f.strip("/") in listed or f not in theirs or (changed is not None and f not in changed) or any(p.fullmatch(f) for p in patterns):
                continue
            if elsewhere is not None and f not in elsewhere:
                if f not in minor and len(minor) < MAX_MINOR:
                    minor.add(f)
                    prs = ", ".join(f"#{n}" for n in theirs[f])
                    out.append({"severity": "minor", "file": f, "title": f"{f} is outside the issue's Spec, and open autopilot pull request {prs} changes it too"[:200],
                                "detail": (f"The closing issue's `Spec: files` does not list `{f}`, which the open autopilot pull request {prs} also changes. "
                                           "It is no red check another issue fixes, so it does not block: the one that merges last takes the other's change with main.")})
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


def changed_files(base, head, cwd=None):
    """The files HEAD changes against its merge base with BASE."""
    out = subprocess.run(["git", "diff", "--no-renames", "--name-only", "-z", f"{base}...{head}"], cwd=cwd, capture_output=True, text=True, check=True).stdout
    return {f for f in out.split("\x00") if f}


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

    try:
        elsewhere = fixed_elsewhere(open(arg(argv, "--elsewhere"), encoding="utf-8").read()) if arg(argv, "--elsewhere") else None
    except OSError:
        elsewhere = None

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
        base, head = arg(argv, "--base"), arg(argv, "--head")
        found = findings_of(commits(base, head), listed, others_files(others, arg(argv, "--pr"), arg(argv, "--bot")), spec_patterns(body),
                            changed_files(base, head), elsewhere)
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
    commit = [("abcdef1234", "fix: b", ["scripts/b.py"])]
    kinds = lambda **k: [(f["severity"], f["file"]) for f in findings_of(commit, set(), {"scripts/b.py": [9]}, **k)]
    check("findings_of: no red check elsewhere, a minor", kinds(elsewhere={}), [("minor", "scripts/b.py")])
    check("findings_of: a red check's file, a blocker", kinds(elsewhere={"scripts/b.py": [9]}), [("blocker", "scripts/b.py")])
    check("findings_of: put back, none", kinds(changed=set()), [])
    check("fixed_elsewhere: the files of the pull requests", fixed_elsewhere('[{"check": "c", "issue": 1, "pr": 9, "files": ["x"]}, {"pr": null, "files": []}]'), {"x": [9]})
    check("fixed_elsewhere: not a list, not read", (fixed_elsewhere(""), fixed_elsewhere("null"), fixed_elsewhere("{}")), (None, None, None))
    allows = lambda path, f: any(p.fullmatch(f) for p in spec_patterns(f"### Spec: files\n\n- `{path}`\n"))
    check("spec_patterns: a star stays in its folder", (allows("a/*.png", "a/x.png"), allows("a/*.png", "a/b/x.png")), (True, False))
    check("spec_patterns: two stars, braces, a folder", (allows("a/**/*.md", "a/b/c/x.md"), allows("{a,b}.md", "b.md"), allows("a/", "a/b/c")), (True, True, True))
    check("spec_patterns: only wildcards, or too many, allow nothing", (allows("**", "a"), allows("*a" * 9, "a" * 9), allows("**a" * 3, "aaa")), (False, False, False))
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
