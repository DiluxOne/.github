"""#1344: G7 decides a pull request of an issue a person accepted (lanes
human-issue and delegated) by four reasons, not by risk and paths: it
waits for a person only for Security, Access, Rules or No way back, read
from git (autonomy.person_reasons, scripts/no-widening.py) and from the
review's record (autonomy.review_reasons). Everything else merges on its
own, up to high risk."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1344", "autonomy.py")
ap = load("autopilot_1344", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-fm"
THERE = autonomy.merge(ORG, {}, PRODUCT)
HERE = autonomy.merge(ORG, {}, autonomy.CENTRAL)

PRD = """### Problem

The player skips.

### Scope

- The player.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a track, when it ends, then the next one plays.

### Criticality

Normal
"""
SPEC = PRD + """
### Spec: approach

A queue.

### Spec: files

- src/player.php

### Spec: tests

- C1 → tests/test_player.py
"""
TEST = "tests/test_player.py"
NO = {"answer": "no", "file": "", "line": 0, "why": "nothing of it"}
ALL_NO = {"sha": "a" * 40, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def decide(policy=THERE, files=("AGENTS.md", "src/player.php", TEST), risk="high", lane="human-issue", widening=(),
           sensitive=(), labels=(), pr_labels=(), record=ALL_NO, body=SPEC):
    files = sorted(files)
    return ap.decide(policy, body, risk, "medium", "false", "true", files, files, "", ap.BOT, lane,
                     issue_type="Bug", criteria_verdict={"C1": True}, issue_labels=list(labels), sensitive=list(sensitive),
                     widening=list(widening), pr_labels=list(pr_labels), review_reasons=autonomy.review_reasons(record))


# --- a clone with two commits, for no-widening.py --------------------------

def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def repo(tmp_path, base, head):
    """A repository whose first commit holds BASE ({path: text}) and its
    second HEAD; (base sha, head sha)."""
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    for files in (base, head):
        for path, text in files.items():
            p = tmp_path / path
            if text is None:
                if p.exists():
                    p.unlink()
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-q", "--allow-empty", "-m", "x")
    shas = subprocess.run(["git", "rev-list", "--reverse", "HEAD"], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.split()
    return shas[0], shas[1]


def no_widening(tmp_path, base, head, lane="human-issue", where=PRODUCT):
    b, h = repo(tmp_path, base, head)
    env = {k: v for k, v in os.environ.items() if k not in ("REPO_AUTONOMY", "ORG_AUTONOMY")}
    env["GITHUB_REPOSITORY"] = where
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "no-widening.py"), "check", b, h, lane],
                         cwd=tmp_path, capture_output=True, text=True, env=env)
    return run.returncode, [l for l in run.stdout.splitlines() if l.strip()]


AGENTS = """# AGENTS.md

<!-- dx:org:start -->
Never push to main.
<!-- dx:org:end -->

The player lives in src/player.php; `make test` runs its tests.
"""


# --- C1 ----------------------------------------------------------------------

def test_c1_the_two_lanes_merge_up_to_high_risk():
    for lane in ("human-issue", "delegated"):
        assert ORG["lanes"][lane]["merge"]["max-risk"] == "high", lane
        assert THERE["lanes"][lane]["merge"]["max-risk"] == "high", lane


def test_c1_agents_md_describing_the_product_widens_nothing(tmp_path):
    rc, lines = no_widening(tmp_path, {"AGENTS.md": AGENTS, "src/player.php": "<?php\n"},
                            {"AGENTS.md": AGENTS + "\nThe queue lives in src/queue.php.\n", "src/player.php": "<?php\n// queue\n"})
    assert (rc, lines) == (0, []), lines


def test_c1_a_green_high_risk_pull_request_with_no_reason_merges():
    for lane in ("human-issue", "delegated"):
        ok, why = decide(lane=lane)
        assert ok, why
        assert autonomy.person_reasons(THERE, ["AGENTS.md", "src/player.php", TEST], [], [], []) == []


def test_c1_a_repository_can_still_be_stricter():
    strict = autonomy.merge(ORG, {"lanes": {"human-issue": {"merge": {"max-risk": "medium", "max-complexity": "high"}}}}, PRODUCT)
    ok, why = decide(policy=strict)
    assert not ok and "risk high" in why, why
