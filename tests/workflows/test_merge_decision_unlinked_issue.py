"""#1605: the merge decision, the review and the reply to a review read the
issue of the autopilot's own pull request when GitHub did not link them:
the one its `Closes #n` and its branch both name (closing_refs, #1580).
The steps run as written, with the real `closing-issue` and gh stood in."""
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from steps import run, step

ROOT = Path(__file__).resolve().parents[2]
AUTOPILOT_PY = ROOT / "scripts" / "autopilot.py"
BOT = "dilux-bot[bot]"
OWN = {"closingIssuesReferences": [], "author": {"login": "app/dilux-bot"}, "labels": [{"name": "autopilot"}],
       "body": "## What changes\n\nCloses #7. The autopilot works it.\n", "headRefName": "feat/7-the-records-move", "isCrossRepository": False}
LINKED = dict(OWN, closingIssuesReferences=[{"number": 3}])
TWO = dict(OWN, closingIssuesReferences=[{"number": 3}, {"number": 4}])
OTHER_BRANCH = dict(OWN, headRefName="feat/8-another")
PERSONS = dict(OWN, author={"login": "someone"})
FORKS = dict(OWN, isCrossRepository=True)

# The organisation's scripts the steps call, stood in; `closing-issue` is
# the real one, by its path.
FAKE = f"""import json, os, subprocess, sys
name = os.path.basename(__file__)
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([name, *sys.argv[1:], "WHY=" + os.environ.get("WHY", ""), "NUMBER=" + os.environ.get("NUMBER", "")]) + "\\n")
sub = sys.argv[1] if len(sys.argv) > 1 else ""
if name == "autopilot.py" and sub == "closing-issue":
    sys.exit(subprocess.run([sys.executable, {str(AUTOPILOT_PY)!r}, *sys.argv[1:]]).returncode)
if name == "autopilot.py" and sub == "decide":
    print("the review is blocking")
    sys.exit(1)
if name == "autopilot.py" and sub == "refusal-fix":
    sys.exit(1)
if sub == "lane":
    print("x")
"""


def gh(pr, unread=False):
    """gh for the pull request PR: jq answers what --jq asks of it. UNREAD:
    every read of it but the first, GitHub's link alone, fails."""
    full = 'exit 1' if unread else f"printf '%s' {shlex.quote(json.dumps(pr))}"
    return ('q=""; prev=""; for a in "$@"; do [ "$prev" = --jq ] && q=$a; prev=$a; done\n'
            'case "$*" in\n'
            f"  'pr view '*'--json closingIssuesReferences --jq'*) printf '%s' {shlex.quote(json.dumps(pr))} | jq -r \"$q\" ;;\n"
            f"  'pr view '*'--json state'*) echo OPEN ;;\n"
            f"  'pr view '*closingIssuesReferences*) {full} ;;\n"
            "esac")


def decide(tmp_path, pr, unread=False):
    """auto-merge.yml's decision for PR: the recorded calls."""
    scripts = tmp_path / "temp" / "central" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("autopilot.py", "receipts.py", "merge-method.py", "credits.py", "repro-lane.py"):
        (scripts / name).write_text(FAKE, encoding="utf-8")
    ran = run(step("auto-merge.yml", "autopilot", job="decide"), tmp_path, central=False,
              stubs={"gh": gh(pr, unread), "git": ":", "sleep": ":"},
              env={"LABELS": "autopilot", "AUTHOR": BOT, "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot", "PR": "9", "HEAD": "a" * 40, "BASE": "b" * 40,
                   "BASE_REF": "main", "TITLE": "feat: x", "GH_TOKEN": "t", "CHECKS_TOKEN": "t", "ROUND_TOKEN": "",
                   "DESCRIPTION_MISMATCH": "false", "REPRO_RUN": "", "REPRO_RUN_ISSUE": ""})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def person_for(ran):
    return [c[1][len("WHY="):] for c in ran.of("merge-method.py") if c[0] == "person"]


def decided_with(ran):
    return [a for c in ran.of("autopilot.py") if c[0] == "decide" for a in c if a.startswith("NUMBER=")]


def test_c1_the_decision_takes_the_issue_its_body_and_branch_name(tmp_path):
    ran = decide(tmp_path, OWN)
    assert decided_with(ran) == ["NUMBER=7"], ran.stdout + ran.stderr
    assert person_for(ran) == ["the review is blocking"]


@pytest.mark.parametrize("pr", [OTHER_BRANCH, PERSONS, FORKS], ids=["another branch", "a person's", "a fork's"])
def test_c2_c5_no_agreement_or_not_its_own_goes_to_a_person(tmp_path, pr):
    ran = decide(tmp_path, pr)
    assert decided_with(ran) == []
    assert person_for(ran) == ["it closes no issue, not exactly one"], ran.stdout + ran.stderr


def test_c3_what_github_linked_is_used(tmp_path):
    assert decided_with(decide(tmp_path / "one", LINKED)) == ["NUMBER=3"]
    ran = decide(tmp_path / "two", TWO)
    assert decided_with(ran) == []
    assert person_for(ran) == ["it closes 3 4, not exactly one"]


def test_c6_an_issue_that_cannot_be_read_merges_nothing(tmp_path):
    ran = decide(tmp_path, OWN, unread=True)
    assert decided_with(ran) == []
    assert person_for(ran) == ["the issue it closes could not be read"], ran.stdout + ran.stderr
    assert not [c for c in ran.of("merge-method.py") if c[0] == "merge"]


def test_c1_the_reproduction_job_reads_it_too(tmp_path):
    ran = run(step("auto-merge.yml", "issue", job="repro"), tmp_path, stubs={"gh": gh(OWN)},
              env={"GH_TOKEN": "t", "PR": "9", "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot"})
    assert ran.code == 0, ran.stderr
    assert ran.output.get("issue") == "7", ran.stdout


@pytest.mark.parametrize("pr,asked", [(OWN, "7"), (LINKED, "3"), (TWO, ""), (OTHER_BRANCH, ""), (PERSONS, "")],
                         ids=["unlinked", "linked", "two", "another branch", "a person's"])
def test_c4_the_second_review_reads_the_issue(tmp_path, pr, asked):
    s = step("claude-review.yml", "second-brief")
    ran = run(s, tmp_path, central=False, stubs={"gh": gh(pr)},
              files={".dx-central/scripts/autopilot.py": FAKE, ".dx-central/scripts/second-review-brief.sh": "",
                     ".dx-central/policy/review-policy.default.yml": "second-review: {model: m}\n"},
              env={"GH_TOKEN": "t", "PR": "9", "BASE": "b", "HEAD": "a", "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot"})
    assert ran.code == 0, ran.stderr
    assert [c[2] for c in ran.of("gh") if c[:2] == ["issue", "view"]] == ([asked] if asked else []), ran.stdout + ran.stderr


@pytest.mark.parametrize("pr,unread,number,decides", [(OWN, False, "7", "true"), (LINKED, False, "3", "true"), (PERSONS, False, "9", "true"), (OWN, True, None, "false")],
                         ids=["unlinked", "linked", "a person's", "unread"])
def test_c4_the_reply_asks_who_decides_of_the_issue(tmp_path, pr, unread, number, decides):
    ran = run(step("review-reply.yml", "decides"), tmp_path, central=False, stubs={"gh": gh(pr, unread)},
              files={".dx-central/scripts/autopilot.py": FAKE, ".dx-central/scripts/deciders.py": FAKE},
              env={"GH_TOKEN": "t", "PR": "9", "LOGIN": "someone", "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot"})
    assert ran.code == 0, ran.stderr
    assert ran.output.get("decides") == decides, ran.stdout + ran.stderr
    assert ran.output.get("number") == number


def test_c4_only_says_nothing_when_it_closes_more_than_one(tmp_path):
    stub = tmp_path / "gh"
    stub.write_text(f"#!/bin/sh\nprintf '%s' {shlex.quote(json.dumps(TWO))}\n", encoding="utf-8")
    stub.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "PR": "9", "GITHUB_REPOSITORY": "o/r", "DX_BOT_LOGIN": BOT, "DX_BOT_APP": "dilux-bot"}
    said = [subprocess.run([sys.executable, str(AUTOPILOT_PY), "closing-issue", *a], env=env, capture_output=True, text=True).stdout.strip() for a in ([], ["--only"])]
    assert said == ["3", ""]
