"""#1459 C3: on an `incomplete` issue that is not accepted, the shaping runs
as before: its author's answer reaches the rewrite, nothing is sealed, and
the fit check's enough verdict makes it `awaiting-acceptance` (a maintainer
still decides), with no start of the autopilot."""
import json

from steps import evaluate, run, step, workflow
from test_shape_accepted_incomplete import G1, PRD, event
from test_shape_accepted_reseal import fit, setup as reseal_setup

WF = "issue-accepted.yml"


def test_the_shape_job_runs_on_an_incomplete_issue_not_accepted():
    assert evaluate(workflow(WF)["jobs"]["shape"]["if"], event(["incomplete"], login="alice")) is True
    assert evaluate(workflow(WF)["jobs"]["answer"]["if"], event(["incomplete"], login="alice")) is False


def test_the_authors_answer_is_rewritten(tmp_path):
    (tmp_path / "body.md").write_text(PRD, encoding="utf-8")
    (tmp_path / "people.json").write_text(json.dumps([{"login": "alice", "body": "In CODEOWNERS.", "url": "u"}]), encoding="utf-8")
    (tmp_path / "g1.json").write_text(json.dumps([G1]), encoding="utf-8")
    fx, org = tmp_path / "deciders.json", tmp_path / "org.yml"
    fx.write_text(json.dumps({"roles": {"boss": "admin", "alice": "read"}, "codeowners": None, "files": []}), encoding="utf-8")
    org.write_text("{}\n", encoding="utf-8")
    gh = 'case "$*" in *dx-g1*) cat "$DX_G1" ;; *"/comments --paginate"*) cat "$DX_PEOPLE" ;; *"issues/5 --jq"*) cat "$DX_BODY" ;; esac'
    ran = run(step(WF, "who", job="shape"), tmp_path, stubs={"gh": gh}, env={
        "GH_TOKEN": "t", "NUMBER": "5", "LOGIN": "alice", "AUTHOR": "alice", "ACCEPTED": "false", "DX_BOT_APP": "dilux-bot",
        "DX_G1": str(tmp_path / "g1.json"), "DX_PEOPLE": str(tmp_path / "people.json"), "DX_BODY": str(tmp_path / "body.md"),
        "DECIDERS_FIXTURE": str(fx), "DX_ORG_YML": str(org), "DX_REPOS_YML": str(org)})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "In CODEOWNERS." in ran.output.get("rewrite", ""), ran.output


def test_nothing_is_sealed_and_the_body_is_edited(tmp_path):
    gh, env, fx, files = reseal_setup(tmp_path, accepted=False)
    ran = run(step(WF, "shaped", job="shape"), tmp_path, stubs={"gh": gh}, env=env, files=files)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert "first code owner" in (tmp_path / "edited.md").read_text(encoding="utf-8")
    assert not list((fx / "issues" / "5").glob("prd-*.json"))
    assert ran.output.get("fit") == "true"


def test_enough_makes_it_awaiting_acceptance(tmp_path):
    ran, calls, added, removed = fit(tmp_path, {"enough": True, "gaps": [], "dependencies": []}, accepted="false")
    assert "awaiting-acceptance" in added and "incomplete" in removed, calls
    assert "autopilot:continue" not in added, calls
    comment = [c[c.index("--body") + 1] for c in calls if c[:2] == ["issue", "comment"] and "--body" in c][0]
    assert "the decision is a maintainer's" in comment
