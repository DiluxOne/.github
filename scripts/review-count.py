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
                           capped or over-budget (#1062)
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
    `over-budget`, whatever the label says: a person decides (C3)."""
    last = s.get("last") or ""
    verdict = s.get("has_verdict") is True
    if s.get("full") is not True:
        if last and last == s.get("head") and verdict and not s.get("settled"):
            return "reuse"
        if last and verdict and int(s.get("count") or 0) >= int(s.get("max") or 5):
            if not (s.get("own") is True and s.get("blocking") is True):
                return "capped"
    ceiling, spent_so_far = _amount(s.get("ceiling")), _amount(s.get("spent"))
    if ceiling > 0 and spent_so_far >= ceiling:
        return "over-budget"
    if s.get("full") is True:
        return "full"
    return "incremental" if last and s.get("incremental") is True else "full"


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
