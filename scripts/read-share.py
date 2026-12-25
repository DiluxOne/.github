#!/usr/bin/env python3
"""Whether a loop of the engine read enough of its items (#1437).

A broken engine release made every `gh pr view` of the sweep fail while
every run stayed green: each loop warned about the item it could not read
and went on, and work stopped in silence. A loop that iterates over pull
requests or issues writes the items it tried and those it could not read,
one `repo#n` a line, and its job's last step, "The items it could not read
(#1437)", runs this check: it always names the unread ones (`::warning::`),
and fails the job when more than the set share of them went unread.

    read-share.py check SEEN UNREAD [--what "pull requests"]
        SEEN, UNREAD: the files (a missing one is empty). Prints how many
        and which could not be read; exits 1 with `::error::<k> of <n>
        <what> could not be read: <list>` when k/n is more than the share.
    read-share.py --test

When GitHub's API rate limit stopped a call of the job (the reset
scripts/gh-wait.sh notes in DX_RATE_NOTE, #1676), the unread items say
nothing of the engine: the check names them and the reset, and never fails,
since the release watch rolls a release back on that step.

The share is READ_SHARE_MAX (more than half fails). DX_READ_SHARE may set
it lower, never higher: a caller cannot make the check looser. With none
tried, nothing fails; one tried and unread is all of them, and fails.

A line that is not `owner/repo#n` (or `owner/repo`, for a loop over
repositories) is counted as unread, never echoed: the files hold only what
a search gave, and nothing else is printed."""
import datetime
import os
import re
import sys

READ_SHARE_MAX = 0.5
ITEM = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+(#[0-9]+)?$")


def share(env=None):
    """The share above which the check fails: READ_SHARE_MAX, or a lower
    DX_READ_SHARE (a number from 0 to 1). Pure."""
    raw = (env if env is not None else os.environ).get("DX_READ_SHARE", "").strip()
    try:
        value = float(raw)
    except ValueError:
        return READ_SHARE_MAX
    if not 0 <= value <= 1:
        return READ_SHARE_MAX
    return min(READ_SHARE_MAX, value)


def items(lines):
    """(names, others): the distinct valid `repo#n` lines, in order, and how
    many other non-empty lines there were. Pure."""
    names, others = [], 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if ITEM.match(line):
            if line not in names:
                names.append(line)
        else:
            others += 1
    return names, others


def rate_reset(env=None):
    """The reset (epoch seconds) scripts/gh-wait.sh noted in DX_RATE_NOTE
    when the rate limit stopped a call of this job; 0 when there is none,
    or what it holds is no time."""
    path = (env if env is not None else os.environ).get("DX_RATE_NOTE", "")
    text = "".join(read(path)).strip() if path else ""
    return int(text) if re.fullmatch(r"[0-9]{1,11}", text) else 0


def verdict(seen, unread, what="items", limit=READ_SHARE_MAX, reset=0):
    """(failed, lines): the lines to print. SEEN and UNREAD are lists of
    lines; RESET, the rate limit's that stopped the job (rate_reset), or 0.
    Pure."""
    tried, tried_others = items(seen)
    missed, missed_others = items(unread)
    n = len(set(tried) | set(missed)) + max(tried_others, missed_others)
    k = len(missed) + missed_others
    if not k:
        return False, [f"Every one of the {n} {what} tried was read."] if n else [f"No {what} were tried."]
    named = ", ".join(missed) + (f" and {missed_others} unnamed" if missed_others else "")
    out = [f"::warning::{k} of {n} {what} could not be read: {named}."]
    failed = n > 0 and k / n > limit
    if failed and reset:
        when = datetime.datetime.fromtimestamp(reset, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.append(f"::warning::GitHub's API rate limit stopped calls of this job (it resets at {when}): what went unread is left "
                   "to the next run, and says nothing of the engine.")
        return False, out
    if failed:
        out.append(f"::error::{k} of {n} {what} could not be read: {named}. More than {limit:.0%} of them "
                   "went unread: the engine may be broken (#1437), and the job fails so the release watch sees it.")
    return failed, out


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def check(argv):
    what = "items"
    if "--what" in argv:
        i = argv.index("--what")
        if i + 1 >= len(argv):
            print("read-share.py check: --what needs a value.", file=sys.stderr)
            return 64
        what, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    if len(argv) != 2:
        print("usage: read-share.py check SEEN UNREAD [--what WHAT]", file=sys.stderr)
        return 64
    failed, lines = verdict(read(argv[0]), read(argv[1]), what, share(), rate_reset())
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write("\n" + "\n".join(re.sub(r"^::\w+::", "", x) for x in lines) + "\n")
        except OSError:
            pass
    return 1 if failed else 0


def self_test():
    failed = 0

    def ok(name, got, want):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    five = [f"o/r#{n}" for n in range(1, 6)]
    ok("none unread: passes", verdict(five, [])[0], False)
    ok("one of five unread: passes, and warns", verdict(five, ["o/r#3"]),
       (False, ["::warning::1 of 5 items could not be read: o/r#3."]))
    ok("half unread: passes", verdict(five[:4], five[:2])[0], False)
    ok("more than half unread: fails", verdict(five, five[:3])[0], True)
    ok("every one unread: fails and names them", verdict(five, five)[1][-1].startswith(
        "::error::5 of 5 items could not be read: o/r#1, o/r#2, o/r#3, o/r#4, o/r#5."), True)
    ok("one tried and unread: fails", verdict(["o/r#1"], ["o/r#1"])[0], True)
    ok("none tried: passes", verdict([], []), (False, ["No items were tried."]))
    ok("an unread one never in SEEN counts as tried", verdict([], ["o/r#1"])[0], True)
    odd = verdict(five, ["::error::boom", "o/r#1", "x"])
    ok("a line that is no item counts as unread", (odd[0], odd[1][0]),
       (False, "::warning::3 of 7 items could not be read: o/r#1 and 2 unnamed."))
    ok("a repository is an item", verdict(["o/r", "o/s"], ["o/s"])[1], ["::warning::1 of 2 items could not be read: o/s."])
    ok("…and its text is not printed", "boom" in " ".join(verdict(five, ["::error::boom"])[1]), False)
    ok("duplicates count once", verdict(["o/r#1", "o/r#1", "o/r#2"], ["o/r#1", "o/r#1"])[0], False)
    ok("DX_READ_SHARE tightens", share({"DX_READ_SHARE": "0.1"}), 0.1)
    ok("DX_READ_SHARE never loosens", share({"DX_READ_SHARE": "0.9"}), READ_SHARE_MAX)
    ok("DX_READ_SHARE unreadable or out of range: the constant",
       (share({"DX_READ_SHARE": "lots"}), share({"DX_READ_SHARE": "-1"}), share({})), (0.5, 0.5, 0.5))
    ok("a tighter share fails one of five", verdict(five, ["o/r#3"], limit=0.1)[0], True)
    held = verdict(five, five, reset=1798152800)
    ok("the rate limit stopped the job: every one unread warns, and passes", (held[0], [x.split("::")[1] for x in held[1]]), (False, ["warning", "warning"]))
    ok("…and names them and the reset", ("o/r#5" in held[1][0], "2026-12-24T22:53:20Z" in held[1][1]), (True, True))
    ok("what it names", verdict(five, five, "pull requests")[1][0].startswith("::warning::5 of 5 pull requests"), True)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        seen, unread = os.path.join(d, "s"), os.path.join(d, "u")
        with open(seen, "w") as fh:
            fh.write("o/r#1\no/r#2\n")
        with open(unread, "w") as fh:
            fh.write("o/r#1\no/r#2\n")
        os.environ.pop("GITHUB_STEP_SUMMARY", None)
        os.environ.pop("DX_RATE_NOTE", None)
        ok("check: every one unread exits 1", check([seen, unread, "--what", "pull requests"]), 1)
        note = os.path.join(d, "note")
        os.environ["DX_RATE_NOTE"] = note
        for text, want in (("1798152800\n", 0), ("", 1), ("soon", 1), ("0", 1)):
            with open(note, "w") as fh:
                fh.write(text)
            ok(f"check: the limit's note holds {text.strip()!r}", check([seen, unread]), want)
        os.remove(note)
        ok("check: no note of the limit", check([seen, unread]), 1)
        os.environ.pop("DX_RATE_NOTE")
        ok("check: missing files pass", check([os.path.join(d, "none"), os.path.join(d, "nope")]), 0)
        ok("check: a bad call is 64", check([seen]), 64)
    if failed:
        sys.exit(1)
    print("read-share.py: all passed")


def main(argv):
    if argv == ["--test"]:
        self_test()
        return 0
    if argv[:1] == ["check"]:
        return check(argv[1:])
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
