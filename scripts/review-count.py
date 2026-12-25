#!/usr/bin/env python3
"""The first line of a review: how many findings, or nothing to fix (#234).

A review's comment, and the local review's findings file, open with the
count of what is left to fix, by severity, before any prose, and say it
plainly when nothing needs fixing. A finding about code the pull request
did not introduce (`pre_existing`, the review says so) is counted apart and
never counts as something this pull request must fix: it is not the
author's, and it never blocks.

  review-count.py line     findings (a JSON list) on stdin: the line
  review-count.py serious  findings on stdin: how many blockers and majors
                           the pull request introduced
  review-count.py blocking the review's verdict (a JSON object with
                           `blocking` and `findings`) on stdin: true when
                           the pull request introduced a blocker or major,
                           whatever the model said; the model's `blocking`
                           only when the findings cannot be counted
  review-count.py mode     the scope's facts (a JSON object) on stdin: the
                           review's mode, full, incremental, reuse,
                           capped or over-budget (#1062); an empty
                           range since the last review (`empty_range`) is
                           full (#1532)
  review-count.py clean-merges LAST HEAD BASE
                           reads git: true when every commit since LAST is a
                           clean merge of the default branch (BASE), the tree
                           git's own merge writes; false otherwise (#1457)
  review-count.py kept LAST HEAD BASE
                           reads git: `merges` when clean-merges is true,
                           `empty` when commits that change no file came
                           too, or alone; nothing otherwise (#1559)
  review-count.py carry HEAD
                           the previous review record (JSON) on stdin: the
                           same record stamped with HEAD, `reused_from` its
                           old sha (#1457)
  review-count.py restamp RECORD LINE
                           the bot's dx-review comment on stdin: the same
                           comment with RECORD as its record and LINE as its
                           first line under the marker (#1457)
  review-count.py answered the previous review record (JSON) on stdin: true
                           when it answers all four reasons yes or no (#1457)
  review-count.py spent COST
                           the previous review record (JSON) on stdin: the
                           pull request's review cost so far, its `spent`
                           plus COST (#1062 C3)
  review-count.py circles PREVIOUS CURRENT
                           two review records (JSON files): the repeated
                           finding when the current review's blocking
                           findings are the previous one's, none fixed and
                           none new (#1062 C2); nothing otherwise
  review-count.py --test   self-test
"""
import json
import re
import subprocess
import sys

ORDER = ("blocker", "major", "minor")


def mine(findings):
    return [f for f in findings if isinstance(f, dict) and not f.get("pre_existing")]


def serious(findings):
    return sum(1 for f in mine(findings) if f.get("severity") in ("blocker", "major"))


def blocking(verdict):
    # The findings decide (#506): a blocker or major the pull request
    # introduced blocks even when the model said it does not, and
    # pre-existing findings and minors never block (#234). Findings that
    # cannot be counted keep the model's verdict, and a verdict that is not
    # a boolean then blocks.
    findings = verdict.get("findings")
    if isinstance(findings, list):
        return serious(findings) > 0
    return verdict.get("blocking") is not False


def mode(s):
    """The review's mode from the scope's facts (#1062), pure: `full` (the
    review:full label), `reuse` (the head already has a verdict and nothing
    was settled since), `capped` (the automatic reviews are spent), else
    `incremental` when the range since the last review can be read, or
    `full`. The cap holds for every pull request but the autopilot's own
    (`own`, autopilot.py's autopilots_own) whose last review blocked: its fix
    round's push is what that review asked for, so it is reviewed (C1).
    A review that would run a model once the pull request's reviews cost
    `ceiling` (`spent`, policy/autonomy.yml budgets-usd.review-per-pr) is
    `over-budget`, whatever the label says: a person decides (C3).
    A head that moved since the verdict only by clean merges of the default
    branch (`clean_merge`, clean_merges) is `reuse` too when the verdict
    answers every reason (`answered`, #1457): git proved its content is the
    reviewed head's plus main's, so neither the cap nor the ceiling holds.
    One moved by commits that change no file too, or alone (`kept_empty`,
    kept), is `reuse` the same way when that verdict is not blocking and
    found that the description matches (`described`, #1559).
    A range since the last review that changes no file (`empty_range`, an
    empty commit such as a sync pull request's refresh, #1523) is `full`,
    never `incremental`: an empty diff would leave the description nothing
    to match, so the whole pull request from its base is reviewed (#1532)."""
    last = s.get("last") or ""
    verdict = s.get("has_verdict") is True
    if s.get("full") is not True:
        if last and last == s.get("head") and verdict and not s.get("settled"):
            return "reuse"
        if (last and s.get("head") and last != s.get("head") and verdict and not s.get("settled")
                and s.get("answered") is True
                and (s.get("clean_merge") is True
                     or (s.get("kept_empty") is True and s.get("blocking") is not True and s.get("described") is True))):
            return "reuse"
        if last and verdict and int(s.get("count") or 0) >= int(s.get("max") or 5):
            if not (s.get("own") is True and s.get("blocking") is True):
                return "capped"
    ceiling, spent_so_far = _amount(s.get("ceiling")), _amount(s.get("spent"))
    if ceiling > 0 and spent_so_far >= ceiling:
        return "over-budget"
    if s.get("full") is True:
        return "full"
    if s.get("empty_range") is True:
        return "full"
    return "incremental" if last and s.get("incremental") is True else "full"


REASON_KEYS = ("security", "access", "rules", "no-way-back")


def answered(record):
    """True when RECORD's `reasons` answers all four reasons `yes` or `no`
    (#1457): one missing or `unsure` is not answered. Pure."""
    given = record.get("reasons") if isinstance(record, dict) else None
    if not isinstance(given, dict):
        return False
    return all(isinstance(given.get(k), dict) and given[k].get("answer") in ("yes", "no") for k in REASON_KEYS)


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def clean_merges(last, head, base):
    """True only when every commit of LAST..HEAD is a clean merge of the
    default branch (#1457, kept)."""
    return kept(last, head, base) == "merges"


def kept(last, head, base):
    """How HEAD keeps what was reviewed at LAST: `merges` when every commit
    of LAST..HEAD (#1457) is on HEAD's first-parent chain, has exactly two
    parents, its second parent is an ancestor of BASE, and its tree is the
    one `git merge-tree --write-tree` writes for its two parents, with no
    conflict; `empty` when some of them, or all, have one parent and its
    very tree instead (#1559: an empty commit). "" for the rest: a merge
    whose conflicts were resolved, by a person or a round, an amended merge
    or a commit that changes a file, undone later or not, and what git
    cannot answer: it fails closed. Reads git in the current directory."""
    sha = re.compile(r"^[0-9a-f]{7,64}$")
    if not all(isinstance(x, str) and sha.match(x) for x in (last, head, base)):
        return ""
    resolved = []
    for x in (last, head, base):
        r = _git("rev-parse", "--verify", "--quiet", x + "^{commit}")
        if r.returncode != 0:
            return ""
        resolved.append(r.stdout.strip())
    last, head, base = resolved
    if last == head or _git("merge-base", "--is-ancestor", last, head).returncode != 0:
        return ""
    every = _git("rev-list", f"{last}..{head}")
    chain = _git("rev-list", "--first-parent", f"{last}..{head}")
    if every.returncode != 0 or chain.returncode != 0:
        return ""
    commits = every.stdout.split()
    first_parent = chain.stdout.split()
    # A commit off the first-parent chain is main's, brought by a merge;
    # the chain itself must be clean merges and empty commits, and end on LAST.
    if not first_parent:
        return ""
    how = "merges"
    for c in first_parent:
        r = _git("rev-list", "--parents", "-n", "1", c)
        if r.returncode != 0:
            return ""
        parts = r.stdout.split()
        if len(parts) == 2:
            trees = [_git("rev-parse", "--verify", "--quiet", x + "^{tree}") for x in parts]
            if any(t.returncode != 0 for t in trees) or trees[0].stdout != trees[1].stdout:
                return ""
            how = "empty"
            continue
        if len(parts) != 3:
            return ""
        _, ours, theirs = parts
        if _git("merge-base", "--is-ancestor", theirs, base).returncode != 0:
            return ""
        tree = _git("rev-parse", "--verify", "--quiet", c + "^{tree}")
        merged = _git("merge-tree", "--write-tree", ours, theirs)
        if tree.returncode != 0 or merged.returncode != 0:
            return ""
        if merged.stdout.split()[:1] != [tree.stdout.strip()]:
            return ""
    # Every commit off the chain is on the base: nothing of its own hides
    # on a merge's second side.
    for c in commits:
        if c not in first_parent and _git("merge-base", "--is-ancestor", c, base).returncode != 0:
            return ""
    # The chain ends on LAST: its oldest commit's first parent is LAST.
    oldest = _git("rev-parse", "--verify", "--quiet", first_parent[-1] + "^1")
    return how if oldest.returncode == 0 and oldest.stdout.strip() == last else ""


def carry(record, head):
    """RECORD stamped with HEAD (#1457): `sha` set to HEAD and
    `reused_from` to its old sha, everything else as reviewed. None when
    RECORD is not a record with a sha. Pure."""
    if not isinstance(record, dict) or not record.get("sha") or not head:
        return None
    return {**record, "sha": head, "reused_from": record["sha"]}


CARRIED_LINE = "> 🔁 The verdict of "


def restamp(body, record, line):
    """The bot's dx-review comment BODY with its record marker holding
    RECORD (carry's JSON) and LINE right under its `<!-- dx-review -->`
    marker, a line of an earlier carry dropped (#1457). Pure."""
    kept = "\n".join(l for l in str(body).split("\n") if not l.startswith(CARRIED_LINE))
    kept = re.sub(r"<!-- dx-review-record .*? -->", lambda _m: f"<!-- dx-review-record {record} -->", kept)
    head, sep, rest = kept.partition("<!-- dx-review -->")
    return head + sep + ("\n" + line if sep else "") + rest


def _amount(value):
    """A number of dollars, never negative: what cannot be read is 0."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        return 0.0
    return n if n > 0 and n == n and n != float("inf") else 0.0


def spent(previous, cost):
    """The pull request's review cost so far (#1062 C3): the previous
    record's `spent` plus this run's cost. A record without it (written
    before #1062), missing or broken reads as 0; nothing negative counts.
    Pure."""
    before = _amount(previous.get("spent")) if isinstance(previous, dict) else 0.0
    return round(before + _amount(cost), 6)


def _norm(text):
    return " ".join(re.sub(r"[^\w/.-]+", " ", str(text or "").lower()).split()).strip(" .")


def _blockers(record):
    findings = record.get("findings") if isinstance(record, dict) else None
    keys = {}
    for f in mine(findings if isinstance(findings, list) else []):
        if f.get("severity") in ("blocker", "major"):
            keys.setdefault((_norm(f.get("file")), _norm(f.get("rule") or f.get("title"))), f)
    return keys


def circles(previous, current):
    """The repeated finding, as one line, when the current review's blocking
    findings are exactly the previous review's (#1062 C2): the same file and
    the same rule, or title when there is none, compared normalised; none of
    them fixed and none new. None otherwise: progress, a new finding, or
    nothing blocking. Pure."""
    before, now = _blockers(previous), _blockers(current)
    if not now or before.keys() != now.keys():
        return None
    f = now[sorted(now)[0]]
    where = f.get("file") or "?"
    if f.get("line"):
        where = f"{where}:{f['line']}"
    return f"`{where}`: {' '.join(str(f.get('title') or f.get('rule') or '').split())[:300]}"


def line(findings):
    findings = [f for f in findings if isinstance(f, dict)]
    by = {s: sum(1 for f in mine(findings) if f.get("severity") == s) for s in ORDER}
    old = len(findings) - len(mine(findings))
    tail = f" · {old} pre-existing, not this pull request's" if old else ""
    fix = by["blocker"] + by["major"]
    if not fix and not by["minor"]:
        return "**Nothing to fix.**" + tail
    parts = ", ".join(f"{by[s]} {s}" for s in ("blocker", "major") if by[s])
    head = f"**{fix} to fix** ({parts})" if fix else "**Nothing that must be fixed**"
    return head + (f" · {by['minor']} minor" if by["minor"] else "") + tail


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    f = lambda sev, pre=False: {"severity": sev, "file": "a", "title": "t", **({"pre_existing": True} if pre else {})}
    check("none: says so plainly", line([]), "**Nothing to fix.**")
    check("blockers and majors first, minors apart", line([f("major"), f("blocker"), f("minor"), f("major")]), "**3 to fix** (1 blocker, 2 major) · 1 minor")
    check("only minors: nothing must be fixed", line([f("minor"), f("minor")]), "**Nothing that must be fixed** · 2 minor")
    check("pre-existing: counted apart, never to fix", line([f("blocker", True), f("minor")]), "**Nothing that must be fixed** · 1 minor · 1 pre-existing, not this pull request's")
    check("only pre-existing: nothing to fix", line([f("major", True)]), "**Nothing to fix.** · 1 pre-existing, not this pull request's")
    check("serious: the pull request's own blockers and majors", serious([f("blocker"), f("major", True), f("minor"), f("major")]), 2)
    check("not a finding is skipped", (line(["x", None]), serious(["x"])), ("**Nothing to fix.**", 0))
    v = lambda b, fs: {"blocking": b, "findings": fs}
    check("blocking: a major the model called non-blocking blocks", blocking(v(False, [f("major")])), True)
    check("blocking: only pre-existing or minor findings do not", blocking(v(True, [f("blocker", True), f("minor")])), False)
    check("blocking: no findings do not", blocking(v(True, [])), False)
    check("blocking: uncountable findings keep the model's verdict", (blocking(v(True, None)), blocking(v(False, "x")), blocking({"findings": {}})), (True, False, True))
    import subprocess as _sp
    import os as _os
    cli = lambda text: _sp.run([sys.executable, _os.path.abspath(__file__), "serious"], input=text, capture_output=True, text=True)
    check("cli: a cut or empty input is an error, never zero", (cli('[{"severity":"bl').returncode, cli("").returncode, cli("{}").returncode, cli('[{"severity":"major"}]').stdout.strip()), (1, 1, 1, "1"))
    bcli = lambda text: _sp.run([sys.executable, _os.path.abspath(__file__), "blocking"], input=text, capture_output=True, text=True)
    check("cli blocking: not an object is an error", (bcli("[]").returncode, bcli("").returncode, bcli('{"blocking":fal').returncode), (1, 1, 1))
    check("cli blocking: prints true or false", (bcli('{"blocking":false,"findings":[{"severity":"major"}]}').stdout.strip(), bcli('{"blocking":true,"findings":[]}').stdout.strip()), ("true", "false"))
    st = {"full": False, "last": "a", "head": "b", "has_verdict": True, "settled": 0, "count": 5, "max": 5, "incremental": True}
    check("mode: the label asks for a full review", mode({**st, "full": True}), "full")
    check("mode: a verdict of the head is reused", mode({**st, "head": "a"}), "reuse")
    check("mode: a settled finding is read again", mode({**st, "head": "a", "settled": 1, "count": 1}), "incremental")
    check("mode: a person's pull request past the cap is capped", mode({**st, "own": False, "blocking": True}), "capped")
    check("#1062 C1 mode: the autopilot's blocked pull request is reviewed past the cap", mode({**st, "own": True, "blocking": True}), "incremental")
    check("#1062 C1 mode: the autopilot's passed pull request is capped", mode({**st, "own": True, "blocking": False}), "capped")
    check("mode: no range is a full review", mode({**st, "count": 1, "incremental": False}), "full")
    check("mode: no previous review is a full review", mode({"last": "", "count": 0}), "full")
    check("#1062 C3 mode: past the ceiling no model runs, review:full too",
          (mode({**st, "count": 1, "spent": 20, "ceiling": 20}), mode({**st, "full": True, "spent": 21, "ceiling": 20}), mode({**st, "count": 1, "spent": 19, "ceiling": 20})),
          ("over-budget", "over-budget", "incremental"))
    check("#1062 C3 mode: reuse and the cap spend nothing", (mode({**st, "head": "a", "spent": 50, "ceiling": 20}), mode({**st, "spent": 50, "ceiling": 20})), ("reuse", "capped"))
    check("#1062 C3 mode: no ceiling, no stop", mode({**st, "count": 1, "spent": 50}), "incremental")
    check("#1062 C3 spent: the running total, never negative",
          (spent({"spent": 1.5}, "2"), spent({"cost": "4"}, 3), spent(None, "x"), spent({"spent": -9}, "-1")), (3.5, 3.0, 0.0, 0.0))
    cm = {**st, "clean_merge": True, "answered": True}
    check("#1457 mode: a clean merge of main since a capped verdict is reused", mode(cm), "reuse")
    check("#1457 mode: not answered, not clean, settled or no fact: as today",
          (mode({**cm, "answered": False}), mode({**cm, "clean_merge": False}), mode({**cm, "settled": 1}), mode(st)),
          ("capped", "capped", "capped", "capped"))
    check("#1457 mode: the label still asks for a full review", mode({**cm, "full": True}), "full")
    ke = {**st, "kept_empty": True, "answered": True, "described": True, "own": True}
    check("#1559 mode: empty commits since a capped verdict keep it", mode(ke), "reuse")
    check("#1559 mode: blocking, a description that did not match, or not answered: as today",
          (mode({**ke, "blocking": True}), mode({**ke, "described": False}), mode({**ke, "answered": False}), mode({**ke, "settled": 1})),
          ("incremental", "capped", "capped", "capped"))
    yes_no = {k: {"answer": "no"} for k in REASON_KEYS}
    check("#1457 answered: all four yes or no",
          (answered({"reasons": yes_no}), answered({"reasons": {**yes_no, "rules": {"answer": "yes"}}}),
           answered({"reasons": {**yes_no, "access": {"answer": "unsure"}}}), answered({"reasons": {"security": {"answer": "no"}}}), answered(None)),
          (True, True, False, False, False))
    check("#1457 carry: the same record at the new head",
          (carry({"sha": "a", "blocking": False, "count": 5}, "b"), carry(None, "b"), carry({"count": 1}, "b")),
          ({"sha": "b", "blocking": False, "count": 5, "reused_from": "a"}, None, None))
    check("#1457 restamp: the new record and one carried line",
          restamp('<!-- dx-review -->\n> 🔁 The verdict of old\nSummary\n<!-- dx-review-record {"sha":"a"} -->', '{"sha":"b"}', "> 🔁 The verdict of new"),
          '<!-- dx-review -->\n> 🔁 The verdict of new\nSummary\n<!-- dx-review-record {"sha":"b"} -->')
    check("#1457 clean_merges: what is not a sha is false", (clean_merges("x", "y", "z"), clean_merges("a" * 40, "--all", "b" * 40)), (False, False))
    fd = lambda t, file="a.py", sev="major", **m: {"severity": sev, "file": file, "title": t, **m}
    check("#1062 C2 circles: the same findings again", circles({"findings": [fd("The X.")]}, {"findings": [fd("the  x"), fd("m", sev="minor")]}), "`a.py`: the x")
    check("#1062 C2 circles: one fixed is progress", circles({"findings": [fd("X"), fd("Y")]}, {"findings": [fd("X")]}), None)
    check("#1062 C2 circles: one new is not circles", circles({"findings": [fd("X")]}, {"findings": [fd("X"), fd("Z")]}), None)
    check("#1062 C2 circles: the rule names it", circles({"findings": [fd("A", rule="r")]}, {"findings": [fd("B", rule="r")]}), "`a.py`: B")
    check("#1062 C2 circles: nothing blocking, or no record", (circles({"findings": []}, {"findings": []}), circles(None, {"findings": [fd("X")]})), (None, None))
    print("all tests passed" if not failed else "some tests failed")
    return 1 if failed else 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv in (["line"], ["serious"]):
        # Fails closed: what is not a list of findings is an error, never
        # "nothing to fix".
        try:
            findings = json.loads(sys.stdin.read())
        except ValueError:
            findings = None
        if not isinstance(findings, list):
            print("review-count.py: the findings are not a JSON list", file=sys.stderr)
            return 1
        print(line(findings) if argv == ["line"] else serious(findings))
        return 0
    if argv == ["blocking"]:
        try:
            verdict = json.loads(sys.stdin.read())
        except ValueError:
            verdict = None
        if not isinstance(verdict, dict):
            print("review-count.py: the verdict is not a JSON object", file=sys.stderr)
            return 1
        print("true" if blocking(verdict) else "false")
        return 0
    if argv == ["mode"]:
        try:
            state = json.loads(sys.stdin.read())
        except ValueError:
            state = None
        if not isinstance(state, dict):
            print("review-count.py: the scope is not a JSON object", file=sys.stderr)
            return 1
        print(mode(state))
        return 0
    if argv[:1] == ["clean-merges"] and len(argv) == 4:
        try:
            print("true" if clean_merges(*argv[1:]) else "false")
        except (OSError, ValueError):
            print("false")
        return 0
    if argv[:1] == ["kept"] and len(argv) == 4:
        try:
            print(kept(*argv[1:]))
        except (OSError, ValueError):
            print("")
        return 0
    if argv[:1] == ["carry"] and len(argv) == 2:
        try:
            carried = carry(json.loads(sys.stdin.read() or "null"), argv[1])
        except ValueError:
            carried = None
        if carried is None:
            print("review-count.py: the previous record could not be read; nothing to carry", file=sys.stderr)
            return 1
        print(json.dumps(carried, separators=(",", ":")))
        return 0
    if argv[:1] == ["restamp"] and len(argv) == 3:
        try:
            record = json.loads(argv[1])
        except ValueError:
            record = None
        if not isinstance(record, dict) or not record.get("sha"):
            print("review-count.py: the record to stamp is not a record", file=sys.stderr)
            return 1
        print(restamp(sys.stdin.read(), json.dumps(record, separators=(",", ":")), argv[2]))
        return 0
    if argv == ["answered"]:
        try:
            record = json.loads(sys.stdin.read() or "null")
        except ValueError:
            record = None
        print("true" if answered(record) else "false")
        return 0
    if argv[:1] == ["spent"] and len(argv) == 2:
        try:
            previous = json.loads(sys.stdin.read() or "null")
        except ValueError:
            print("review-count.py: the previous record could not be read; its total counts as 0", file=sys.stderr)
            previous = None
        print(spent(previous, argv[1]))
        return 0
    if argv[:1] == ["circles"] and len(argv) == 3:
        records = []
        for path in argv[1:]:
            try:
                with open(path, encoding="utf-8") as fh:
                    records.append(json.load(fh))
            except (OSError, ValueError):
                records.append(None)
        found = circles(*records)
        if found:
            print(found)
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
