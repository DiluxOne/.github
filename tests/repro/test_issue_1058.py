"""#1058: a Task, Feature or Docs issue never goes to the reproduction, whatever
the triage's category: the triage's `bug` output (repro-trigger.sh bug) is false
for them, and still true for a Bug or an issue with no Type."""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERDICT = '{"category":"bug_unconfirmed","layer":"workflow","exists_in_pro":false,"duplicate_of":null}'


def bug_output(issue_type):
    env = {**os.environ, "VERDICT": VERDICT, "ISSUE_TYPE": issue_type}
    out = subprocess.run(["bash", str(ROOT / "scripts" / "repro-trigger.sh"), "bug"],
                         capture_output=True, text=True, cwd=ROOT, env=env)
    return out.stdout.strip()


def test_a_task_feature_or_docs_classed_bug_unconfirmed_is_not_sent_to_the_reproduction():
    assert {t: bug_output(t) for t in ("Task", "Feature", "Docs")} == {
        "Task": "false", "Feature": "false", "Docs": "false"}


def test_a_bug_or_an_issue_with_no_type_classed_bug_unconfirmed_still_goes_to_the_reproduction():
    assert {t: bug_output(t) for t in ("Bug", "")} == {"Bug": "true", "": "true"}
