"""#1459 C1: an issue labelled `accepted` and `incomplete` (the fit check
found it incomplete after its acceptance) is completed by answering G1's
questions: a decider's comment reaches the `shape` job, whose `who` step
hands the body and that answer to the rewrite, and the `answer` job, which
only reads answers to the autopilot's question, leaves it alone.

On an accepted issue only those `who-decides` allows answer (the Spec's
option A): the author's comment, when they do not decide here, is data."""
import json

from steps import evaluate, run, step, workflow

WF = "issue-accepted.yml"
PRD = ("### Problem\n\nThe board does not say who owns a file.\n\n### Scope\n\n- Show each file's owner on the board.\n\n"
       "### Out of scope\n\nNothing.\n\n### Acceptance criteria\n\n"
       "C1: Given a file with an owner recorded, when the board is built, then it shows that owner.\n\n### Criticality\n\nNormal\n")
ANSWER = "1. The owner is the first code owner in CODEOWNERS."
G1 = ("<!-- dx-g1 -->\n<!-- dx-fit: " + "0" * 64 + " -->\n**Issue incomplete (G1):** ...\n\n"
      "1. **C1**: the owner of a file\n   - Question: Where is a file's owner recorded?\n   - Proposed answer: CODEOWNERS")


def event(labels, login="boss", body=ANSWER):
    return {"github.event_name": "issue_comment", "github.event.action": "created", "github.event.issue.pull_request": None,
            "github.event.comment.user.type": "User", "github.event.comment.body": body,
            "github.event.issue.labels.*.name": labels, "inputs.label": "accepted"}


def test_the_shape_job_runs_on_an_accepted_incomplete_issue():
    job = workflow(WF)["jobs"]["shape"]
    assert evaluate(job["if"], event(["accepted", "incomplete"])) is True
    # Still never a command, nor a release issue.
    assert evaluate(job["if"], event(["accepted", "incomplete"], body="/claim")) is False
    assert evaluate(job["if"], event(["accepted", "incomplete", "lane:release"])) is False


def test_the_answer_job_leaves_an_incomplete_issue_to_the_rewrite():
    job = workflow(WF)["jobs"]["answer"]
    assert evaluate(job["if"], event(["accepted", "incomplete"])) is False
    # An accepted issue that is complete: the answer job reads it, as today.
    assert evaluate(job["if"], event(["accepted"])) is True


def setup(tmp_path, commenter):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "body.md").write_text(PRD, encoding="utf-8")
    people = [{"user": {"login": commenter, "type": "User"}, "body": ANSWER, "html_url": "https://github.com/o/r/issues/5#issuecomment-30"}]
    bots = [{"user": {"login": "dilux-bot[bot]", "type": "Bot"}, "body": G1}]
    (tmp_path / "people.json").write_text(json.dumps([{"login": c["user"]["login"], "body": c["body"], "url": c["html_url"]} for c in people]), encoding="utf-8")
    (tmp_path / "g1.json").write_text(json.dumps([b["body"] for b in bots]), encoding="utf-8")
    gh = r"""
case "$*" in
  *dx-g1*) cat "$DX_G1" ;;
  *"/comments --paginate"*) cat "$DX_PEOPLE" ;;
  *"issues/5 --jq"*) cat "$DX_BODY" ;;
esac
"""
    fx, org = tmp_path / "deciders.json", tmp_path / "org.yml"
    fx.write_text(json.dumps({"roles": {"boss": "admin", "alice": "read"}, "codeowners": None, "files": []}), encoding="utf-8")
    org.write_text("{}\n", encoding="utf-8")
    env = {"GH_TOKEN": "t", "NUMBER": "5", "LOGIN": commenter, "AUTHOR": "alice", "ACCEPTED": "true", "DX_BOT_APP": "dilux-bot",
           "DX_G1": str(tmp_path / "g1.json"), "DX_PEOPLE": str(tmp_path / "people.json"), "DX_BODY": str(tmp_path / "body.md"),
           "DECIDERS_FIXTURE": str(fx), "DX_ORG_YML": str(org), "DX_REPOS_YML": str(org)}
    return gh, env


def test_a_deciders_answer_is_written_into_the_rewrite(tmp_path):
    gh, env = setup(tmp_path, "boss")
    ran = run(step(WF, "who", job="shape"), tmp_path, stubs={"gh": gh}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    prompt = ran.output.get("rewrite", "")
    assert prompt, ran.output
    assert "The board does not say who owns a file." in prompt
    assert "The owner is the first code owner in CODEOWNERS." in prompt
    assert "Where is a file's owner recorded?" in prompt
    assert "others" not in ran.output


def test_on_an_accepted_issue_an_author_who_does_not_decide_is_data(tmp_path):
    gh, env = setup(tmp_path, "alice")
    ran = run(step(WF, "who", job="shape"), tmp_path, stubs={"gh": gh}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "rewrite" not in ran.output and ran.output.get("others"), ran.output
