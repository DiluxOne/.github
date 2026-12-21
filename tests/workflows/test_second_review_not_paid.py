"""#1391 C6: the second review, by another model, is paid for only when a
reason asks for it. When the first review answers `no` to every reason and
git shows none, no second review runs (claude-review.yml's second-review
job is skipped: autopilot.py second-asked says false) and G7 merges the
product's pull request without one."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1391_c6", "autonomy.py")
ap = load("autopilot_1391_c6", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
PRODUCT = "DiluxOne/diluxone-fm"
THERE = autonomy.merge(ORG, {}, PRODUCT)
HEAD = "f" * 40
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
ALL_NO = {"sha": HEAD, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}
FILES = ["src/player.php", "tests/unit/PlayerTest.php"]
SPEC = """### Problem

The player skips.

### Scope

- The player.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a track, when it ends, then the next one plays.

### Criticality

Normal

### Spec: approach

A queue.

### Spec: files

- src/player.php

### Spec: tests

- C1 → tests/unit/PlayerTest.php
"""


def test_c6_every_no_and_nothing_from_git_asks_no_second_review():
    assert autonomy.evidence_asked([], ALL_NO) == []
    assert ap.second_review_asked(THERE, FILES, [], [], ALL_NO, SPEC) is False


def test_c6_a_reason_asks_one():
    yes = {**ALL_NO, "reasons": {**ALL_NO["reasons"], "access": {"answer": "unsure", "file": "src/a.php", "line": 1, "why": "?"}}}
    assert ap.second_review_asked(THERE, FILES, [], [], yes, SPEC) is True
    assert ap.second_review_asked(THERE, FILES, ["security"], [], ALL_NO, SPEC) is True
    assert ap.second_review_asked(THERE, FILES, [], ["access: a permission check removed or loosened (src/a.php: x)"], ALL_NO, SPEC) is True
    assert ap.second_review_asked(THERE, FILES, [], [], None, SPEC) is True


def test_c6_not_in_the_organisations_own_repository():
    here = autonomy.merge(ORG, {}, autonomy.CENTRAL)
    assert ap.second_review_asked(here, FILES, ["security"], [], None, SPEC) is False


def test_c6_g7_merges_with_no_second_review():
    files = sorted(FILES)
    ok, why = ap.decide(THERE, SPEC, "medium", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                        issue_type="Bug", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                        review_reasons=autonomy.review_reasons(ALL_NO), second_review=None)
    assert ok, why
    assert "second review" not in why


def test_c6_the_cli_says_false(tmp_path):
    record = tmp_path / "record.json"
    record.write_text(json.dumps(ALL_NO), encoding="utf-8")
    files = tmp_path / "files"
    files.write_text("\n".join(FILES) + "\n", encoding="utf-8")
    body = tmp_path / "body.md"
    body.write_text(SPEC, encoding="utf-8")
    empty = tmp_path / "empty"
    empty.write_text("", encoding="utf-8")
    env = {"PATH": "/usr/bin:/bin", "GITHUB_REPOSITORY": PRODUCT, "CRITERIA_VERDICT": str(record), "FILES": str(files), "BODY": str(body),
           "PR_LABELS": str(empty), "ISSUE_LABELS": str(empty), "SENSITIVE": str(empty)}
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "second-asked"], capture_output=True, text=True, env=env)
    assert run.returncode == 0 and run.stdout.strip() == "false", (run.stdout, run.stderr[-500:])
    empty.write_text("security\n", encoding="utf-8")
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "second-asked"], capture_output=True, text=True, env=env)
    assert run.returncode == 0 and run.stdout.strip() == "true", (run.stdout, run.stderr[-500:])


def test_c6_the_second_review_job_runs_only_when_asked():
    wf = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))
    job = wf["jobs"].get("second-review")
    assert job, "no second-review job"
    assert "review" in (job["needs"] if isinstance(job["needs"], list) else [job["needs"]])
    assert "needs.review.outputs.second-review == 'true'" in " ".join(str(job.get("if", "")).split())
    assert "second-review" in wf["jobs"]["review"]["outputs"]


def test_c6_the_second_model_is_another():
    pol = yaml.safe_load((ROOT / "policy/review-policy.default.yml").read_text(encoding="utf-8"))
    second = pol.get("second-review") or {}
    assert second.get("model") and second.get("effort"), second
    assert second["model"] not in {v["model"] for v in pol["review"].values()}
