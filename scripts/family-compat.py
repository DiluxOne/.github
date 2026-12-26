#!/usr/bin/env python3
"""A part of a family works with the released version of the others (#1370).

A family's contract is what each repository declares in its AGENTS.md,
under `## Repo family` (#1367): what it offers and what it needs, each name
in backticks on its `Offers` or `Needs` line (or under a `### Offers` or
`### Needs` heading). A part may remove a name it offers only once no other
member needs it, in its newest published vX.Y.Z release or on its `main`:
what would break goes in two steps, the new added, then the old removed.
No model: the check is pure, and its reader is the draft job's
(`families.py members --at release`), passed as a file the part under check
cannot change.

  family-compat.py check --base AGENTS_MD --head AGENTS_MD --family VIEW
                     exit 1 naming each name the head removes from the
                     base's offers and a member uses, and where (its release
                     vX.Y.Z or `main`); a private member is "a private
                     repository of the family" from a public repository.
                     With no VIEW (missing or unreadable): exit 1 when the
                     head has a `## Repo family` section (it fails closed),
                     else 0 (no family, nothing to check)
  family-compat.py view --main FILE --release FILE --repo OWNER/NAME --out FILE
                     the VIEW from the two `families.py members` files
  family-compat.py --test

VIEW: {"repo", "private", "members": [{"repo", "private", "main": SECTION,
"release": {"tag", "section"} or null}]}: the part's own repository and the
others; a member with no published release is read on `main` alone.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("dx_families", Path(__file__).resolve().parent / "families.py")
families = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(families)

PRIVATE = "a private repository of the family"
KINDS = ("offers", "needs")
# A kind's line: a heading (`### Offers`), its label alone on the line, or
# with a colon (`- **Offers**: ...`, `**Needs:** ...`), never a line of
# prose that only starts with the word (review of #1754).
HEAD = re.compile(r"^\s*(?:[-*+]\s+)?(?:#{1,6}\s+)?[*_]*(offers?|needs?)[*_]*\s*(?::|$)", re.I)


def names(section, kind):
    """The backticked names of SECTION's KIND (`offers` or `needs`): on a
    label's line (`- **Offers**: ...`, never prose that starts with the word) and the lines after it,
    up to the other kind's line, or under a `### Offers` heading. Pure."""
    out, current = [], ""
    for line in (section or "").splitlines():
        m = HEAD.match(line)
        head = next((k for k in KINDS if k.startswith(m.group(1).lower())), "") if m else ""
        if head:
            current = head
        elif re.match(r"^\s*#{1,6}\s", line) or re.match(r"^\s*-\s+\*\*", line):
            current = ""
        if current == kind:
            for n in re.findall(r"`([^`\n]+)`", line):
                if n not in out:
                    out.append(n)
    return out


def shown(member, own_private):
    """How a refusal names MEMBER: by `owner/name`, unless it is private and
    the run's own repository is public (its log is public). Pure."""
    if member.get("private") is not False and not own_private:
        return PRIVATE
    return member.get("repo") or PRIVATE


def check(base, head, view):
    """One line for each name BASE (the part's section at its base) offers
    and HEAD no longer does, that a member of VIEW needs in its release or
    on its `main`, naming the name, the member and the ref; none when the
    part breaks nobody. Pure."""
    removed = [n for n in names(base, "offers") if n not in names(head, "offers")]
    if not removed:
        return []
    own = str((view or {}).get("repo") or "").lower()
    own_private = (view or {}).get("private") is True
    out = []
    for m in (view or {}).get("members") or []:
        if not isinstance(m, dict) or str(m.get("repo") or "").lower() == own:
            continue
        who = shown(m, own_private)
        rel = m.get("release") if isinstance(m.get("release"), dict) else None
        refs = []
        if rel:
            tag = rel.get("tag") or ""
            refs.append((f"in its release {tag}" if who != PRIVATE else "in its release", rel.get("section") or ""))
        refs.append(("on main", m.get("main") or ""))
        for name in removed:
            for where, sec in refs:
                if name in names(sec, "needs"):
                    out.append(f"`{name}` is removed here and {who} uses it {where}: keep it, add the new beside it, "
                               f"and remove it once no release of the family needs it")
    return out


def build_view(main_doc, release_doc, repo):
    """VIEW from what `families.py members` wrote on `main` and `--at
    release` (each member's section, the release's with its `tag`). It goes
    through a job output into a step's environment, which a log prints:
    from a public REPO, a private member is "a private repository of the
    family", with no tag (its sections are not read there anyway). Pure."""
    rel = {str(m.get("repo", "")).lower(): m for m in (release_doc or {}).get("members") or [] if isinstance(m, dict)}
    docs = [m for m in (main_doc or {}).get("members") or [] if isinstance(m, dict) and m.get("repo")]
    mine = next((m for m in docs if m["repo"].lower() == repo.lower()), None)
    private = mine is None or mine.get("private") is not False
    rows = []
    for m in docs:
        hidden = m.get("private") is not False
        r = rel.get(m["repo"].lower()) or {}
        release = {"tag": r["tag"], "section": r.get("section") or ""} if r.get("tag") else None
        if hidden and not private:
            rows.append({"repo": PRIVATE, "private": True, "main": m.get("section") or "",
                         "release": {"tag": "", "section": release["section"]} if release else None})
            continue
        rows.append({"repo": m["repo"], "private": hidden, "main": m.get("section") or "", "release": release})
    return {"repo": repo, "private": private, "members": rows}


def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _json(path):
    text = _read(path) if path else None
    try:
        return json.loads(text) if text is not None else None
    except ValueError:
        return None


def _arg(argv, flag):
    return argv[argv.index(flag) + 1] if flag in argv[:-1] else ""


def run_check(base_md, head_md, view):
    """(code, lines) of the command: 1 and what breaks, 0 and nothing."""
    has = families.section(head_md or "") or families.section(base_md or "")
    if not isinstance(view, dict) or not isinstance(view.get("members"), list):
        if has:
            return 1, ["the family could not be read: a repository with a `## Repo family` section is not checked "
                       "as if it had no family; it is asked again on the next round"]
        return 0, ["this repository declares no family: nothing to check"]
    lines = check(families.section_text(base_md or ""), families.section_text(head_md or ""), view)
    return (1, lines) if lines else (0, ["no name another repository of the family uses is removed"])


def _test():
    fails = []

    def eq(name, got, want):
        if got != want:
            fails.append(f"{name}: got {got!r}, want {want!r}")

    sec = "Intro `nope`.\n\n- **Offers**: The functions `a`, `b`.\n  And `c`.\n- **Needs**: The hook `h`.\n"
    eq("offers", names(sec, "offers"), ["a", "b", "c"])
    eq("needs", names(sec, "needs"), ["h"])
    eq("headings", names("### Offers\n- `x`\n### Needs\n- `y`\n", "needs"), ["y"])
    eq("a prose line that starts with the word switches nothing", names("- **Offers**: `a`,\n  Needs care: no.\n  Needs `b` too.\n", "offers"), ["a", "b"])
    eq("labels with the colon inside or none", (names("**Needs:** `n`\n", "needs"), names("Need: `m`\n", "needs")), (["n"], ["m"]))
    base, head = "- **Offers**: `a`, `b`\n", "- **Offers**: `b`\n"
    m = {"repo": "o/u", "private": False, "main": "- **Needs**: `a`\n", "release": {"tag": "v1.0.0", "section": "- **Needs**: `a`\n"}}
    got = check(base, head, {"repo": "o/r", "private": False, "members": [m]})
    eq("C1 both refs named", [("o/u" in l, "v1.0.0" in l or "on main" in l) for l in got], [(True, True), (True, True)])
    eq("C2 kept passes", check(base, "- **Offers**: `a`, `b`, `a2`\n", {"repo": "o/r", "members": [m]}), [])
    eq("its own section is not a member", check(base, head, {"repo": "o/u", "members": [m]}), [])
    eq("private hidden", "o/u" in check(base, head, {"repo": "o/r", "private": False, "members": [dict(m, private=True)]})[0], False)
    v = build_view({"members": [{"repo": "o/r", "private": False, "section": ""}, {"repo": "o/u", "private": True, "section": "s"}]},
                   {"members": [{"repo": "o/u", "tag": "v2.0.0", "section": "r"}]}, "o/r")
    eq("view: a private member aliased from a public repository", v, {"repo": "o/r", "private": False, "members": [
        {"repo": "o/r", "private": False, "main": "", "release": None},
        {"repo": PRIVATE, "private": True, "main": "s", "release": {"tag": "", "section": "r"}}]})
    eq("view: named from a private one", build_view({"members": [{"repo": "o/r", "private": True}, {"repo": "o/u", "private": True}]},
                                                    {"members": [{"repo": "o/u", "tag": "v2.0.0"}]}, "o/r")["members"][1]["repo"], "o/u")
    eq("fail closed", run_check("## Repo family\n", "## Repo family\n", None)[0], 1)
    eq("no section skips", run_check("# A\n", "# A\n", None)[0], 0)
    for f in fails:
        print("FAIL", f)
    print(f"family-compat.py: {'all checks pass' if not fails else str(len(fails)) + ' failed'}")
    return 1 if fails else 0


def main(argv):
    if argv[:1] == ["--test"]:
        return _test()
    if argv[:1] == ["check"]:
        base_md, head_md = _read(_arg(argv, "--base")) or "", _read(_arg(argv, "--head")) or ""
        code, lines = run_check(base_md, head_md, _json(_arg(argv, "--family")))
        for line in lines:
            print(f"::error::{line}" if code else line)
        return code
    if argv[:1] == ["view"]:
        out, repo = _arg(argv, "--out"), _arg(argv, "--repo")
        main_doc, rel_doc = _json(_arg(argv, "--main")), _json(_arg(argv, "--release"))
        if not out or not repo or not isinstance(main_doc, dict) or not isinstance(rel_doc, dict):
            print("view needs --main, --release (both read), --repo and --out", file=sys.stderr)
            return 64 if not out or not repo else 1
        Path(out).write_text(json.dumps(build_view(main_doc, rel_doc, repo)), encoding="utf-8")
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
