"""#1391 C4: a product's pull request that deletes users' data (No way
back, from the review's record) does not merge without a test that runs
the change on data and shows what is kept, or that it can be restored:
the missing test goes back to the autopilot as a fix round, never to a
person. With that test, run green, and a second review that finds it
proves it, it merges."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1391_c4", "autonomy.py")
ap = load("autopilot_1391_c4", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
THERE = autonomy.merge(ORG, {}, "DiluxOne/diluxone-fm")
HEAD = "d" * 40

PRD = """### Problem

Old listeners fill the table.

### Scope

- The listeners table.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a listener idle for a year, when the cleanup runs, then they are deleted.

### Criticality

Normal

### Spec: approach

A cleanup that deletes idle listeners, keeping their play counts.

### Spec: files

- includes/cleanup.php

### Spec: tests

- C1 → tests/unit/CleanupTest.php
"""
WITH_LINE = PRD + "- No way back → tests/unit/CleanupKeepsTest.php\n"
CRIT, KEEPS = "tests/unit/CleanupTest.php", "tests/unit/CleanupKeepsTest.php"
CHECK = "Unit tests"
DECL = {"tests": [{"paths": ["tests/unit/**"], "check": CHECK}]}
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
FIRST = {"sha": HEAD, "reasons": {**{k: dict(NO) for k in ("security", "access", "rules")},
                                  "no-way-back": {"answer": "yes", "file": "includes/cleanup.php", "line": 9, "why": "it deletes users"}}}
SECOND = {"sha": HEAD, "blocking": False, "proves": {"no-way-back": True}}


def decide(body=PRD, files=("includes/cleanup.php", CRIT), second=SECOND, checks=None):
    files = sorted(files)
    return ap.decide(THERE, body, "high", "medium", "false", "true", files, files, "", ap.BOT, "human-issue",
                     issue_type="Bug", criteria_verdict={"C1": True}, sensitive=[], widening=[],
                     head_checks={CHECK: "success", ap.TEST_FIRST_CHECK: "success"} if checks is None else checks,
                     required_checks=[CHECK, ap.TEST_FIRST_CHECK], decl=DECL, pr_type="feat", head_sha=HEAD,
                     review_reasons=autonomy.review_reasons(FIRST), second_review=second)


def test_c4_the_review_says_no_way_back_and_it_asks_its_test():
    asks = autonomy.evidence_asked([], FIRST)
    assert [(a["reason"], a["test"], a["second"]) for a in asks] == [("No way back", "No way back", True)], asks


def test_c4_without_the_test_it_does_not_merge_and_goes_back_to_the_autopilot():
    ok, why = decide()
    assert not ok, why
    assert why.startswith(ap.EVIDENCE_MISSING) and "No way back (includes/cleanup.php:9)" in why, why
    assert "keeps what it must or can be restored" in why, why
    assert ap.fixable_refusal(why) == "evidence"
    assert "a person" not in why


def test_c4_its_test_named_but_not_in_the_pull_request_does_not_merge():
    ok, why = decide(body=WITH_LINE)
    assert not ok and "is not a test the pull request adds or changes" in why, why


def test_c4_its_test_red_does_not_merge():
    ok, why = decide(body=WITH_LINE, files=("includes/cleanup.php", CRIT, KEEPS), checks={CHECK: "failure", ap.TEST_FIRST_CHECK: "success"})
    assert not ok, why


def test_c4_with_its_test_green_and_the_second_review_it_merges():
    ok, why = decide(body=WITH_LINE, files=("includes/cleanup.php", CRIT, KEEPS))
    assert ok, why


def test_c4_a_second_review_that_finds_the_test_proves_nothing_does_not_merge():
    ok, why = decide(body=WITH_LINE, files=("includes/cleanup.php", CRIT, KEEPS), second={**SECOND, "proves": {"no-way-back": False}})
    assert not ok and "the second review does not find that its test shows" in why, why
