"""#1421: run auto-merge.yml's decide step (the `autopilot` step of its
`decide` job) for the bot's autopilot pull request whose G7 refuses with a
given reason, the organisation's scripts it calls being fakes that record
their call and exit as the test says. What the engine does after a refusal
is told by the calls, never by the workflow's wording.

Not a test file: pytest collects only `test_*.py`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import run, step  # noqa: E402

BOT = "dilux-bot[bot]"
HEAD = "h" * 40
# Each fake records [script, args..., WHY=…, GH_TOKEN=…]; `decide` prints
# FAKE_WHY and exits 1; any other subcommand exits FAKE_EXIT_<SUB> (its
# dashes as underscores, upper case), 1 when unset, and prints
# FAKE_OUT_<SUB> when it is set.
FAKE = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([os.path.basename(__file__), *sys.argv[1:], "WHY=" + os.environ.get("WHY", ""),
                        "GH_TOKEN=" + os.environ.get("GH_TOKEN", "")]) + "\\n")
sub = sys.argv[1] if len(sys.argv) > 1 else ""
if os.path.basename(__file__) == "autopilot.py":
    if sub == "decide":
        print(os.environ["FAKE_WHY"])
        sys.exit(1)
    if sub == "lane":
        print(os.environ.get("FAKE_LANE", "x"))
        sys.exit(0)
    if "FAKE_OUT_" + sub.replace("-", "_").upper() in os.environ:
        print(os.environ["FAKE_OUT_" + sub.replace("-", "_").upper()])
    sys.exit(int(os.environ.get("FAKE_EXIT_" + sub.replace("-", "_").upper(), "1")))
"""


def decide_step(tmp_path, why, exits=None, round_token="round-token", env=None):
    """[(script, sub, args…)] of the calls the decide step makes when G7
    refuses with WHY; EXITS {subcommand: exit code} of autopilot.py's."""
    scripts = Path(tmp_path) / "temp" / "central" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("autopilot.py", "receipts.py", "merge-method.py", "credits.py", "repro-lane.py"):
        (scripts / name).write_text(FAKE, encoding="utf-8")
    s = step("auto-merge.yml", "autopilot", job="decide")
    full = {"LABELS": "autopilot", "AUTHOR": BOT, "DX_BOT_LOGIN": BOT, "PR": "9", "HEAD": HEAD, "BASE": "b" * 40,
            "BASE_REF": "main", "TITLE": "feat: x", "GH_TOKEN": "bot-token", "CHECKS_TOKEN": "checks-token",
            "ROUND_TOKEN": round_token, "DESCRIPTION_MISMATCH": "false", "REPRO_RUN": "", "REPRO_RUN_ISSUE": "", "FAKE_WHY": why}
    full.update({"FAKE_EXIT_" + k.replace("-", "_").upper(): str(v) for k, v in (exits or {}).items()})
    full.update(env or {})
    ran = run(s, tmp_path, central=False,
              stubs={"gh": 'case "$*" in *closingIssuesReferences*) echo 7 ;; esac', "git": ":", "yq": ":", "sleep": ":"}, env=full)
    assert ran.code == 0, ran.stderr
    return [c for c in ran.calls if c[0] in ("autopilot.py", "merge-method.py") and c[1] not in ("lane",)]
