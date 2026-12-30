#!/usr/bin/env python3
"""What a Spec says of today's code, checked against its commit (#1880).

dilux-agentic-workflow owns the checker, its report's schema and its shared
examples; this repository carries a copy under scripts/spec-facts/, pinned by
version and hash in scripts/spec-facts/PIN.yml, and never edits it: a change
goes upstream first, then the copy, the pin and the examples change together.
This script holds only what the checker does not: the lines of the section
beside its facts, which the checker skips (extra_errors, #1881). How a fact is
written is in scripts/spec-facts/examples/README.md; the section G3 reads is
`Spec: facts` (policy/issue-schema.yml).

  spec-facts.py verify [--root DIR]
                     every copied file against its pin (DIR: the copy,
                     scripts/spec-facts/ by default): exit 1, naming each
                     file that differs, is missing or is not pinned
  spec-facts.py check --checkout DIR --commit SHA
                     the facts of the Spec on stdin against the files of
                     SHA, which must be the HEAD of DIR: the checker's
                     report as JSON (scripts/spec-facts/check-facts.schema.json),
                     its errors with extra_errors' own after them;
                     exit 0 when every fact holds, 1 when one does not, 2
                     when it could not check, which is never a pass
  spec-facts.py --test
                     self-test: the pinned examples, one by one

The Spec's text is data: it goes to the checker as a file, which compares it
as literal text with the commit's blobs. Nothing of it reaches a shell, a
regular expression or a path on disk.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE / "spec-facts"
CHECKER = HOME / "check_facts.py"
SECTION = "Spec: facts"
# The most seconds the checker may take; past it, the facts are refused.
TIMEOUT = 180
# The most places a refusal line names, the rest counted, and its most
# characters.
PLACES = 10
LINE = 1000
# The codes whose places are not what was found instead: a control that
# matched nothing, and a list of files, where the checker's words name the
# files it misses and those that do not match.
IN_WORDS = ("E-CONTROL", "E-WRITERS", "writer-missing")
# #1881: a line of the section that is no fact's, `key: value`. The checker
# skips it; one indented under a fact it refuses as a key it does not know.
EXTRA_LINE = re.compile(r"^[ \t]*(writes|revert|stays|put right):[ \t]*(.*?)[ \t]*$", re.I)
# What `stays:` or `put right:` holds when it says nothing.
SAYS_NOTHING = ("", "none", "nothing", "n/a", "-")
# The codes of extra_errors: no code of the checker's, none in its schema.
EXTRA_CODES = ("writer-missing", "revert-missing", "revert-incomplete")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def unchecked(why, commit=None):
    """The report of a check that could not run: the pinned shape, no fact,
    and an E-PATH that names no item. Never a pass."""
    return {"format": 1, "commit": commit, "ok": False, "facts": [], "assumptions": [],
            "errors": [{"code": "E-PATH", "id": None, "line": None, "message": why}]}


def head_of(checkout):
    """The commit CHECKOUT is at, or "" when git cannot say."""
    try:
        got = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(checkout), "rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
                             capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return got.stdout.strip() if got.returncode == 0 else ""


def run_checker(text, checkout, section):
    """The pinned checker's report on TEXT's SECTION, or the report of a
    check that could not run."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "text.md")
        with open(path, "w", encoding="utf-8", errors="replace") as fh:
            fh.write(text or "")
        try:
            got = subprocess.run([sys.executable, "-I", str(CHECKER), "--text", path, "--checkout", str(checkout), "--section", section, "--json"],
                                 capture_output=True, text=True, timeout=TIMEOUT)
            report = json.loads(got.stdout)
        except subprocess.TimeoutExpired:
            return unchecked(f"the check did not end in {TIMEOUT} seconds")
        except (OSError, ValueError):
            return unchecked("the checker gave no report")
    # Its exit code and its verdict say the same, or neither is taken.
    if not isinstance(report, dict) or (report.get("ok") is True) != (got.returncode == 0):
        return unchecked("the checker's report and its exit code disagree")
    return report


def writer_errors(named, facts, refused, checkout, commit, checker):
    """#1881: what the `writes:` lines miss. NAMED is what they name, each the
    ID of one of FACTS (the checker's parse) of the kind `writers`: its
    search runs again over every regular file of COMMIT, whatever its `in:`,
    and each file that matches is in its `files:`. A fact the checker REFUSED
    for its form is left to it. OSError when the files cannot be read."""
    errors, wanted = [], []
    by_id = {f["id"]: f for f in facts}
    for name in dict.fromkeys(named):
        fact = by_id.get(name)
        if name in refused:
            continue
        if fact and fact["kind"] == "writers":
            wanted.append(fact)
            continue
        # What the line says is repeated only when it is an ID.
        is_id = bool(checker.FACT_ID.match(name))
        errors.append({"code": "writer-missing", "id": name if is_id else None,
                       "why": f"`writes:` names {'it, and it is' if is_id else 'something that is'} not a `writers` fact of the section"})
    if not wanted:
        return errors
    head, entries = checker.read_head(str(checkout))
    if head != commit:
        raise OSError("the files of the commit could not be listed")
    files = sorted(p for p, (mode, _) in entries.items() if mode in checker.REGULAR)
    blobs = checker.read_blobs(str(checkout), [entries[p][1] for p in files])
    for fact in wanted:
        found = {h["file"] for h in checker.hits(fact["values"]["search"], files, entries, blobs, {})}
        missing = sorted(found - set(fact["values"]["files"]))
        if missing:
            errors.append({"code": "writer-missing", "id": fact["id"],
                           "why": f"its search is also in files its list misses (each goes in its `in:` and its `files:`): {', '.join(missing)}"})
    return errors


def revert_errors(said):
    """#1881: what SAID ({key: its values}, the section's lines beside the
    facts) lacks about a revert: `revert:` once, `yes` when a revert does not
    undo the change whole, with what `stays:` and how it is `put right:`, or
    `no`, with neither. Pure."""
    def value(text):
        return text.strip("` \t.").lower()
    answers = [value(v) for v in said.get("revert", [])]
    if answers not in (["yes"], ["no"]):
        return [{"code": "revert-missing", "id": None,
                 "why": "the section says once, on a line of its own, `revert: yes` (a revert does not undo the change whole) "
                        "or `revert: no` (a revert undoes all of it)"}]
    meant = {"stays": "what stays behind", "put right": "how it is put right"}
    told = [k for k in meant if any(value(v) not in SAYS_NOTHING for v in said.get(k, []))]
    if answers == ["no"]:
        why = f"`revert: no` says a revert undoes all of the change, and {' and '.join(f'`{k}:`' for k in told)} says it does not: one of them is wrong"
        return [{"code": "revert-incomplete", "id": None, "why": why}] if told else []
    lacks = [f"`{k}:` ({meant[k]})" for k in meant if k not in told]
    why = f"`revert: yes` says a revert does not undo the change whole, and the section does not say {' nor '.join(lacks)}"
    return [{"code": "revert-incomplete", "id": None, "why": why}] if lacks else []


def extra_errors(spec_text, checkout, commit):
    """#1881: what SPEC_TEXT's `Spec: facts` section says beside its facts,
    checked against COMMIT, the HEAD of CHECKOUT: [{code, id, why}], with
    `writer-missing` for a file that writes what a `writes:` line names and is
    not in its fact's list, and `revert-missing` or `revert-incomplete` for
    what it does not say of a revert, with no ID. The section and its facts
    are read with the pinned checker's own functions, and a problem of theirs
    is the checker's to refuse. OSError, ValueError or SubprocessError when
    the commit's files cannot be read: the caller refuses, never passes."""
    checker = _load("dx_check_facts", CHECKER)
    # The line ends as the checker's own reading of the file takes them.
    body, _ = checker.find_section(re.sub(r"\r\n?", "\n", spec_text or "").split("\n"), SECTION)
    if body is None:
        return []
    said = {}
    for _, line in body:
        m = EXTRA_LINE.match(line)
        if m:
            said.setdefault(m.group(1).lower(), []).append(m.group(2))
    form = checker.Report()
    facts, _ = checker.parse(body, form)
    named = [name for value in said.get("writes", []) for name in checker.parse_list(value)]
    return writer_errors(named, facts, {e["id"] for e in form.errors if e["id"]}, checkout, commit, checker) + revert_errors(said)


def check(spec_text, checkout, commit):
    """The facts of SPEC_TEXT's `Spec: facts` section against COMMIT, which
    must be the HEAD of CHECKOUT: the pinned checker's report, with the errors
    of extra_errors after its own once it read the section at the commit.
    Their codes are this repository's, not in the pinned schema's list."""
    if not commit or head_of(checkout) != commit:
        return unchecked("the checkout is not at the commit the facts are checked against")
    report = run_checker(spec_text, checkout, SECTION)
    if report["commit"] != commit:
        return unchecked("the checkout moved to another commit during the check") if report["ok"] else report
    try:
        extra = extra_errors(spec_text, checkout, commit)
    except (OSError, ValueError, subprocess.SubprocessError):
        return unchecked("the files of the commit could not all be read", commit)
    report["errors"] += [{"code": e["code"], "id": e["id"], "line": None, "message": e["why"]} for e in extra]
    report["ok"] = report["ok"] and not extra
    return report


def exit_code(report):
    """0: every fact holds; 1: one does not; 2: something was not checked."""
    if report["ok"]:
        return 0
    not_checked = _load("dx_check_facts", CHECKER).UNCHECKED
    return 2 if any(e["code"] in not_checked for e in report["errors"]) else 1


def one_line(text):
    """TEXT on one line that any output can carry: a file's name may hold a
    line break or bytes that are not UTF-8."""
    return re.sub(r"[\x00-\x1f\x7f\ud800-\udfff]", "?", str(text))


def lines(report):
    """The refusal lines G3 returns, `<fact id>: <code>: <found>`, one per
    error that refuses (a false assumption, A-FALSE, never does): where the
    text is instead (file:line), or the checker's words when it is nowhere.
    An error of the section itself has `Spec: facts` as its id. Pure."""
    found = {f["id"]: f["found"] for f in report["facts"]}
    out = []
    for e in report["errors"]:
        if e["code"] == "A-FALSE":
            continue
        places = [f"{p['file']}:{p['line']}" for p in found.get(e["id"], [])] if e["code"] not in IN_WORDS else []
        said = ", ".join(places[:PLACES]) + (f" and {len(places) - PLACES} more" if len(places) > PLACES else "")
        said = said or e["message"].removeprefix(f"{e['id']}: ")
        line = one_line(f"{e['id'] or SECTION}: {e['code']}: {said}")
        out.append(line if len(line) <= LINE else line[:LINE] + "…")
    return out


def verify(root):
    """What differs from the pin, one line each (families.py's reader)."""
    sys.path.insert(0, str(HERE))
    return _load("dx_families", HERE / "families.py").verify(root)


def make_repo(case, dest):
    """The example CASE's repository in DEST: its tree and its links
    committed, then the files it never commits. Its HEAD."""
    import shutil
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

    def git(*args):
        return subprocess.run(["git", "-C", str(dest), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()
    shutil.copytree(case / "repo", dest)
    links = (case / "links").read_text(encoding="utf-8").splitlines() if (case / "links").is_file() else []
    for name, target in (line.split(" -> ") for line in links if line.strip()):
        (dest / name).symlink_to(target)
    git("init", "-q", "-b", "main")
    git("add", "-A", "-f")
    git("commit", "-qm", "chore: the example")
    if (case / "uncommitted").is_dir():
        shutil.copytree(case / "uncommitted", dest, dirs_exist_ok=True)
    return git("rev-parse", "HEAD")


def _test():
    import shutil
    fails = []

    def same(name, got, want):
        if got != want:
            fails.append(f"{name}: got {got!r}, want {want!r}")

    same("the copy here is the pinned one", verify(HOME), [])
    cases = sorted(p.parent for p in (HOME / "examples").glob("*/expected.json"))
    same("the examples are there", len(cases) > 0, True)
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            dest = Path(tmp) / case.name
            head = make_repo(case, dest)
            args = (case / "args").read_text(encoding="utf-8").strip()
            section = args.removeprefix("--section ") if args else "Facts about the code"
            got = run_checker((case / "text.md").read_text(encoding="utf-8"), dest, section)
            same(f"example {case.name}", got, json.loads((case / "expected.json").read_text(encoding="utf-8").replace("<HEAD>", head)))
        fact = "### Spec: facts\n\n- FACT-01 quote supports: C1\n  file: app/main.py\n  line: 6\n  text: `def main(argv=None):`\n\nrevert: no\n"
        got = check(fact, dest, head)
        same("a fact that holds", (got["ok"], exit_code(got), lines(got)), (True, 0, []))
        got = check(fact.replace("def main", "def other"), dest, head)
        same("a fact that does not", (exit_code(got), lines(got)), (1, ["FACT-01: E-NO-TEXT: the text is not in app/main.py"]))
        more = Path(tmp) / "more"
        for name in ("app/main.py", "tool.py"):
            (more / "repo" / name).parent.mkdir(parents=True, exist_ok=True)
            (more / "repo" / name).write_text("save(1)\n", encoding="utf-8")
        at = Path(tmp) / "more-repo"
        sha = make_repo(more, at)
        writes = "### Spec: facts\n\n- FACT-01 writers supports: C1\n  search: `save(`\n  in: {}\n  files: {}\n\nwrites: FACT-01\nrevert: no\n"
        got = check(writes.format("app/", "app/main.py"), at, sha)
        same("a file its search does not reach is named (#1881)", (exit_code(got), [(e["code"], e["id"]) for e in got["errors"]], lines(got)[0].endswith(": tool.py")),
             (1, [("writer-missing", "FACT-01")], True))
        got = check(writes.format("app/, tool.py", "app/main.py, tool.py"), at, sha)
        same("with every file listed, it holds", (got["ok"], lines(got)), (True, []))
        got = check(fact.replace("revert: no\n", ""), dest, head)
        same("a section that says nothing of a revert is refused", (exit_code(got), [e["code"] for e in got["errors"]]), (1, ["revert-missing"]))
        got = check(fact, dest, "0" * 40)
        same("another commit is not checked", (got["ok"], exit_code(got), lines(got)),
             (False, 2, ["Spec: facts: E-PATH: the checkout is not at the commit the facts are checked against"]))
        same("nor is a directory with no commit", exit_code(check(fact, tmp, "")), 2)
        copy = Path(tmp) / "copy"
        shutil.copytree(HOME, copy)
        with open(copy / "check_facts.py", "a", encoding="utf-8") as fh:
            fh.write("\n")
        (copy / "extra.py").write_text("", encoding="utf-8")
        same("a tampered copy is named", [line.split(":")[0] for line in verify(copy)], ["check_facts.py", "extra.py"])
    said = {"revert": ["yes"], "stays": ["the files"], "put right": ["None."]}
    same("a revert that does not undo it says what stays and how it is put right",
         [[e["code"] for e in revert_errors(s)] for s in (said, {**said, "put right": ["by hand"]}, {**said, "revert": ["no"]}, {"revert": ["no"]}, {"revert": ["yes", "no"]})],
         [["revert-incomplete"], [], ["revert-incomplete"], [], ["revert-missing"]])
    many = {"facts": [{"id": "FACT-01", "found": [{"file": "a\nb.py", "line": n} for n in range(1, PLACES + 3)]}],
            "errors": [{"code": "E-FOUND", "id": "FACT-01", "message": "FACT-01: x"}, {"code": "E-CONTROL", "id": "FACT-01", "message": "FACT-01: nothing"},
                       {"code": "A-FALSE", "id": "ASSUME-01", "message": "ASSUME-01: written as false"}]}
    got = lines(many)
    same("the places are cut and counted, on one line", (got[0].startswith("FACT-01: E-FOUND: a?b.py:1, "), got[0].endswith(" and 2 more")), (True, True))
    same("a control says it found nothing, and a false assumption refuses nothing", got[1:], ["FACT-01: E-CONTROL: nothing"])
    for line in fails:
        print(f"FAIL {line}")
    print("spec-facts.py: " + (f"{len(fails)} failed" if fails else "all tests passed"))
    return 1 if fails else 0


def option(argv, name):
    return argv[argv.index(name) + 1] if name in argv[:-1] else ""


def main(argv):
    if argv[:1] == ["--test"]:
        return _test()
    if argv[:1] == ["verify"]:
        bad = verify(option(argv, "--root") or HOME)
        for line in bad:
            print(f"::error::The fact checker's copy: {line}")
        if bad:
            print("The copy changes only with upstream: copy it again with its pin (scripts/spec-facts/PIN.yml).")
            return 1
        print("The fact checker's copy is the pinned one.")
        return 0
    if argv[:1] == ["check"] and option(argv, "--checkout") and option(argv, "--commit"):
        report = check(sys.stdin.buffer.read().decode("utf-8", "replace"), option(argv, "--checkout"), option(argv, "--commit"))
        print(json.dumps(report, indent=2))
        return exit_code(report)
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
