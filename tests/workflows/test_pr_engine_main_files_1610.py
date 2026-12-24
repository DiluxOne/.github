"""The pull request engine runs from main's files (#1610).

C2: a pull request whose own workflow files change the review, the merge
decision or the fix round runs main's: those jobs are in
pull-request-engine.yml, which starts on `workflow_run` (GitHub runs it from
the default branch, with the reusables it calls by `./`), and with
`central-ref: main` for the scripts; no `pull_request` workflow of this
repository calls them.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github/workflows"
ENGINE = WF / "pull-request-engine.yml"
MOVED = {"review": "claude-review.yml", "auto-merge": "auto-merge.yml", "autopilot-fix": "autopilot.yml",
         "assignee": "pull-request-assignee.yml", "waiting": "waiting-update.yml", "screenshots": "pr-screenshots.yml"}


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def on_of(doc):
    on = doc.get(True, doc.get("on"))
    return {on: None} if isinstance(on, str) else ({e: None for e in on} if isinstance(on, list) else on or {})


def test_c2_the_review_the_decision_and_the_round_run_on_workflow_run():
    assert ENGINE.is_file(), "no pull-request-engine.yml"
    doc = load(ENGINE)
    # workflow_run alone: GitHub runs it from the default branch's copy.
    assert set(on_of(doc)) == {"workflow_run"}
    assert on_of(doc)["workflow_run"]["workflows"] == ["Pull request", "Pull request edited"]
    for job, reusable in MOVED.items():
        j = doc["jobs"][job]
        # `./` on workflow_run is main's commit, never the pull request's.
        assert j["uses"] == f"./.github/workflows/{reusable}", job
        assert j["with"]["central-ref"] == "main", job


def test_c2_no_pull_request_workflow_calls_them():
    for path in (WF / "pull-request.yml", WF / "pull-request-edited.yml"):
        for name, job in load(path)["jobs"].items():
            uses = str(job.get("uses") or "")
            assert not any(uses.endswith(r) for r in MOVED.values()), (path.name, name, uses)


def test_c2_the_engine_never_checks_out_the_pull_request_for_its_own_scripts():
    doc = load(ENGINE)
    for name in ("read", "checks", "mirror"):
        for s in doc["jobs"][name]["steps"]:
            if str(s.get("uses", "")).startswith("actions/checkout@"):
                # The event's commit, main's: no ref, no repository of the pull request.
                assert "ref" not in s["with"] and "repository" not in s["with"], name
                assert s["with"]["persist-credentials"] is False, name
