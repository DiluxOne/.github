"""Fixtures of the split's tests (#1357): the draft job's step run as the
runner does, the real scripts/split.py and its readers, every other helper
and `gh` stood in. Not a test file: pytest collects only `test_*.py`."""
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
