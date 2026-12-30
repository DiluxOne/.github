"""#1968: a product's autopilot pull request whose only unmet criterion names a
required check with no run at the head yet (a job with `needs`, which GitHub
creates only once what it needs has ended), while another workflow run of the
`pull_request` event at that head is still in progress, was put on the
maintainer ("a person's merge: C1: `pipeline` did not run at ..."). It must wait
for that check, as it waits for one that is queued or in progress (#1623): the
board names it and no person is mentioned. With no other run of the head going,
the check will never come, and a person is asked, as today (C3)."""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SHA = "a" * 40
PIPELINE = "pipeline"
WAIT = "waits for a required check: "


def load(name, file):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1968", "autopilot.py")
PRODUCT = f"{ap.org.ORG}/plugin"
BODY = yaml.safe_load((ROOT / "tests/release/scenarios.yml").read_text(encoding="utf-8"))["bodies"]["bug-by-person-merges"] + (
    "\n### Spec: approach\n\nFix the word.\n\n### Spec: files\n\n- footer.md\n\n### Spec: tests\n\n- C1 → tests/test_footer.py\n")
FILES = ["footer.md", "tests/test_footer.py"]


def lines(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def decide(tmp_path, runs):
    """G7's decision for the pull request, from the files the decide step writes
    (HEAD_CHECKS, REQUIRED_CHECKS, HEAD_RUNS): `pipeline` has no check run at the
    head, "Test first" passed, and RUNS are the head's workflow runs."""
    env = {
        "HEAD_CHECKS": lines(tmp_path / "head-checks", [
            {"name": ap.TEST_FIRST_CHECK, "status": "completed", "conclusion": "success", "id": 1,
             "started_at": "2026-12-30T15:40:00Z", "check_suite": {"id": 7}}]),
        "REQUIRED_CHECKS": lines(tmp_path / "required", [
            {"type": "required_status_checks", "parameters": {"required_status_checks": [
                {"context": PIPELINE}, {"context": ap.TEST_FIRST_CHECK}]}}]),
        "HEAD_RUNS": lines(tmp_path / "head-runs", runs),
        "TITLE": "fix: the word", "HEAD": SHA,
    }
    checks = ap.check_evidence(env, PRODUCT)
    checks["decl"] = {"tests": [{"paths": ["tests/test_*.py"], "check": PIPELINE}]}
    policy = ap.autonomy.merge(ap.autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, PRODUCT)
    assert ap.autonomy.is_product(policy)
    return ap.decide(policy, BODY, "low", "low", "false", "true", FILES, FILES, "", ap.BOT, ap.LANE, issue_type="Bug",
                     criteria_verdict={"C1": True}, widening=[], **checks)


def a_run(status, event="pull_request"):
    """A workflow run of the head that is not the decision's own (the pipeline's)."""
    return {"id": 4242, "path": ".github/workflows/pipeline.yml", "check_suite_id": 8, "status": status, "event": event,
            "head_sha": SHA, "name": "pipeline"}


def test_c1_a_check_with_no_run_waits_while_another_run_of_the_head_is_in_progress(tmp_path):
    merges, why = decide(tmp_path, [a_run("in_progress")])
    assert merges is False
    assert why.startswith(WAIT), why
    assert f"`{PIPELINE}`" in why and SHA in why
    assert "person" not in why


def test_c3_a_check_with_no_run_and_no_run_going_is_a_person_s(tmp_path):
    merges, why = decide(tmp_path, [a_run("completed")])
    assert merges is False
    assert not why.startswith(WAIT), why
    assert f"`{PIPELINE}` did not run" in why
