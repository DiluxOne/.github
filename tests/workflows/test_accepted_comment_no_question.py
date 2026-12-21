"""#1459 C4: on an accepted issue that is not `incomplete`, a comment that
answers no question (no G1 question, since the `shape` job does not run
there, and no `dx-autopilot-stop` of the engine's) changes nothing: no
body edit, no seal, no label."""
import json

from steps import evaluate, run, step, workflow
from test_shape_accepted_incomplete import event
from test_answer_reseals_prd import seals, setup

WF = "issue-accepted.yml"


def test_the_shape_job_does_not_run_on_an_accepted_complete_issue():
    assert evaluate(workflow(WF)["jobs"]["shape"]["if"], event(["accepted"])) is False
    assert evaluate(workflow(WF)["jobs"]["answer"]["if"], event(["accepted"])) is True


def test_a_comment_with_no_question_changes_nothing(tmp_path):
    gh, env, fx = setup(tmp_path)
    comments = json.loads((tmp_path / "comments.json").read_text(encoding="utf-8"))
    (tmp_path / "comments.json").write_text(json.dumps([c for c in comments if c["type"] != "Bot"]), encoding="utf-8")
    ran = run(step(WF, "answer", job="answer"), tmp_path, stubs={"gh": gh}, env=env)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "The engine asked nothing" in ran.stdout
    assert not (tmp_path / "edited.md").exists()
    assert len(seals(fx)) == 1
    calls = ran.of("gh")
    assert not any(c[:2] in (["issue", "edit"], ["issue", "comment"]) for c in calls), calls
    assert not any("--add-label" in c or "--remove-label" in c for c in calls), calls
