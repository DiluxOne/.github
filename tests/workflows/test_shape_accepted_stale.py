"""#1459, the review's finding: on an accepted issue, the `shape` job seals
a rewrite in a decider's name only when the body it rewrote is still the
sealed PRD (receipts.py verify-prd reads `match`, as the `answer` job's
step (a) asks) and the issue still carries `accepted` when it is read
again: the event's labels are a snapshot, and an `unseal` run queued
before it may have taken the label off. Else nothing is sealed, edited or
labelled. The fit check, too, reads the live labels before it starts the
autopilot with `autopilot:continue`."""
import json
from pathlib import Path

from steps import run, step
from test_shape_accepted_reseal import PRD, WF, fit, seals, setup


def test_a_body_that_is_not_the_sealed_prd_is_not_sealed(tmp_path):
    gh, env, fx, files = setup(tmp_path)
    files = {**files, "../temp/body.md": PRD.replace("Nothing.", "Everything the author wrote after the seal.")}
    ran = run(step(WF, "shaped", job="shape"), tmp_path, stubs={"gh": gh}, env=env, files=files)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert len(seals(fx)) == 1, seals(fx)
    assert not (tmp_path / "edited.md").exists()
    calls = ran.of("gh")
    assert not any("--add-label" in c or "--remove-label" in c for c in calls), calls
    assert "not the sealed one" in ran.stdout + ran.stderr


def test_an_issue_no_longer_accepted_is_not_sealed(tmp_path):
    gh, env, fx, files = setup(tmp_path, labels="incomplete")
    ran = run(step(WF, "shaped", job="shape"), tmp_path, stubs={"gh": gh}, env=env, files=files)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert len(seals(fx)) == 1, seals(fx)
    assert not (tmp_path / "edited.md").exists()
    assert not any("--add-label" in c for c in ran.of("gh")), ran.of("gh")


def test_the_fit_check_starts_nothing_once_accepted_is_gone(tmp_path):
    ran, calls, added, removed = fit(tmp_path, {"enough": True, "gaps": [], "dependencies": []}, labels="incomplete")
    assert "autopilot:continue" not in added, calls
