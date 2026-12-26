"""Fixtures of the split's tests (#1357): the draft job's step run as the
runner does, the real scripts/split.py and its readers, every other helper
and `gh` stood in. Not a test file: pytest collects only `test_*.py`."""
import inspect
import json
import os

from steps import ROOT, run, step

FAKE_AUTOPILOT = """import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(["autopilot.py", *sys.argv[1:]]) + "\\n")
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "draft":
    print(json.dumps({"branch": "feat/7-x", "title": "feat: x", "body": "x"}))
    print("stood in: the draft is where the test stops", file=sys.stderr)
    sys.exit(1)
"""
FAKE_RECEIPTS = """import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(["receipts.py", *sys.argv[1:]]) + "\\n")
if sys.argv[1:3] == ["state", "get"]:
    print(os.environ.get("FAKE_BOARD") or "{}")
"""
GH = """case "$*" in
  *"--json comments"*) echo 0 ;;
  *"--json body"*) cat "$FAKE_BODY" ;;
  *"--json title"*) echo "feat: export" ;;
  *".type.name"*) echo "$FAKE_TYPE" ;;
esac
"""


def central(tmp_path):
    """A `.dx-central` whose scripts are the real ones, but autopilot.py,
    and receipts.py stood in."""
    scripts = tmp_path / "work" / ".dx-central" / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "scripts").iterdir():
        if f.name not in ("autopilot.py", "receipts.py", "gh-wait.sh"):
            (scripts / f.name).symlink_to(f)
    (scripts / "autopilot.py").write_text(FAKE_AUTOPILOT, encoding="utf-8")
    (scripts / "receipts.py").write_text(FAKE_RECEIPTS, encoding="utf-8")
    for f in ROOT.iterdir():
        if f.name not in ("scripts", ".git") and not (tmp_path / "work" / ".dx-central" / f.name).exists():
            (tmp_path / "work" / ".dx-central" / f.name).symlink_to(f)
    return scripts


def draft_step(tmp_path, body, board=None, type_="Feature", lane="human-issue"):
    """The draft job's step on issue #7 whose body (with its Spec) is BODY:
    (ran, the calls of the stood-in helpers)."""
    central(tmp_path)
    (tmp_path / "body.md").write_text(body, encoding="utf-8")
    log = tmp_path / "log.jsonl"
    log.write_text("")
    s = step("autopilot.yml", "draft", job="draft")
    ran = run(s, tmp_path, central=False, stubs={"gh": GH, "git": ""},
              env={"GH_TOKEN": "t", "NUMBER": "7", "LANE": lane, "STARTED": "2026-01-01T00:00:00Z",
                   "DX_BOT_APP": "dilux-bot", "FAKE_LOG": str(log), "FAKE_BODY": str(tmp_path / "body.md"),
                   "FAKE_TYPE": type_, "FAKE_BOARD": json.dumps(board or {}), "RUN_URL": "u"})
    calls = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    return ran, calls


__all__ = ["draft_step", "central", "os"]


# --- a family of repositories (#1369) -------------------------------------------

def family(*repos, private=()):
    """The family as `families.py members` writes it: each repository's
    name, whether it is private, and its `## Repo family` section."""
    return [{"repo": r, "private": r in private, "section": f"{r} offers what its name says."} for r in repos]


def family_prd(n=2):
    """A small PRD (fewer criteria than #1357's limits): in a family, it is
    split whatever its size."""
    crit = "\n".join(f"- C{i}: Given the date format, when step {i} runs, then it works." for i in range(1, n + 1))
    return (f"### Problem\n\nDates show in two formats.\n\n### Scope\n\n- One date format.\n\n### Out of scope\n\n- Time zones.\n\n"
            f"### Acceptance criteria\n\n{crit}\n\n### Criticality\n\nNormal\n\n🤖 AI-generated · Claude Opus 5.5 (Anthropic)\n")


def offer_and_use(lib="o/lib", app="o/app", others=()):
    """A proposal where LIB offers `fmt_date` and APP uses it; OTHERS are
    family repositories it does not affect."""
    return {
        "repositories": [{"repo": lib, "affected": True, "by": "fmt_date changes its format"},
                         {"repo": app, "affected": True, "by": "its pages call fmt_date"}]
        + [{"repo": r, "affected": False, "why": f"{r} shows no date"} for r in others],
        "parts": [
            {"id": "P1", "repo": lib, "title": "one date format in the library", "slice": "fmt_date gives ISO dates",
             "criteria": ["C1"], "depends_on": [], "offers": ["fmt_date"], "uses": []},
            {"id": "P2", "repo": app, "title": "the pages show the one format", "slice": "every page shows ISO dates",
             "criteria": ["C2"], "depends_on": ["P1"], "offers": [], "uses": ["fmt_date"]}],
        "contracts": [{"name": "fmt_date", "shape": "fmt_date(d) -> str, ISO 8601", "owner": "P1", "test": "tests/test_fmt_date.py"}],
        "carrier": "P2", "flow_test": "tests/test_dates_flow.py"}


def github(home="o/app", accepts=None):
    """open_parts' IO standing in for GitHub, the calls in CALLS: issues
    numbered from 21 in whatever repository they open."""
    calls, boards, made = [], [], {}

    def create(title, body):
        return create_in(home, title, body)

    def create_in(repo, title, body):
        n = 21 + len(made)
        made[f"{repo}#{n}"] = {"repo": repo, "title": title, "body": body, "labels": []}
        calls.append(("create", repo, n))
        return n

    io = {"board": lambda s: boards.append(json.loads(json.dumps(s))), "create": create, "create_in": create_in,
          "link": lambda n: calls.append(("link", home, n)), "link_in": lambda repo, n: calls.append(("link", repo, n)),
          "block": lambda n, by: calls.append(("block", f"{home}#{n}", f"{home}#{by}")),
          "block_in": lambda repo, n, by: calls.append(("block", f"{repo}#{n}", by))}
    if accepts is not None:
        io["accepts"] = accepts
        io["ask_accept"] = lambda repo, n: (made[f"{repo}#{n}"]["labels"].append("awaiting-acceptance"), calls.append(("ask", repo, n)))
    return io, calls, boards, made


__all__ += ["family", "family_prd", "offer_and_use", "github"]


def requires(mod, name, *params):
    """MOD's function NAME, asserted to exist and to take PARAMS (#1369): a
    test of what the change adds fails on this assertion where it is not
    there, never on a TypeError or an AttributeError."""
    fn = getattr(mod, name, None)
    assert callable(fn), f"#1369: {name} is missing"
    missing = [p for p in params if p not in inspect.signature(fn).parameters]
    assert not missing, f"#1369: {name} takes no {', '.join(missing)}"
    return fn


__all__ += ["requires"]
