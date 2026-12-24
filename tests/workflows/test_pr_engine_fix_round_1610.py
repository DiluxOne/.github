"""The autopilot's fix round, from the pull request engine (#1610 C5).

An autopilot pull request whose review blocks gets its fix round with no
person's step, as before #1610: pull-request-engine.yml's `autopilot-fix`
runs when the review it ran blocks, on `read`'s outputs, and the round reads
the gates of the pull request's run (`gates-run`), which the engine's own run
has not.
"""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from steps import evaluate  # noqa: E402

ROOT = HERE.parents[1]
ENGINE = ROOT / ".github/workflows/pull-request-engine.yml"
BOT = "dilux-bot[bot]"


def engine_job(name):
    assert ENGINE.is_file(), "no pull-request-engine.yml"
    return yaml.safe_load(ENGINE.read_text(encoding="utf-8"))["jobs"][name]


def ctx(**more):
    from engine import engine_ctx
    base = {"github.event_name": "pull_request", "github.repository": "DiluxOne/.github", "github.event.action": "synchronize",
            "github.event.pull_request.labels.*.name": ["autopilot"], "github.event.pull_request.user.login": BOT,
            "github.event.pull_request.head.ref": "feat/1610-x", "vars.DX_BOT_LOGIN": BOT,
            "needs.review.result": "failure", "needs.review.outputs.blocking": "true", "needs.review.outputs.current": "true",
            "needs.review.outputs.rate-limited": "", "needs.review.outputs.fresh": "true", "needs.review.outputs.description-mismatch": "false",
            **{f"needs.{g}.result": "success" for g in ("conventions", "actionlint", "scripts", "security-gate", "test-first")}}
    base.update(more)
    return engine_ctx(base)


def starts(**more):
    return bool(evaluate(" ".join(str(engine_job("autopilot-fix")["if"]).split()), ctx(**more)))


def test_c5_a_blocking_review_starts_the_round_with_no_persons_step():
    job = engine_job("autopilot-fix")
    assert starts() is True
    assert job["uses"] == "./.github/workflows/autopilot.yml" and job["with"]["mode"] == "fix"
    assert job["with"]["pr"] == "${{ needs.read.outputs.number }}"
    assert job["with"]["round-of"] == "${{ needs.read.outputs.round-of }}"
    assert job["with"]["head-sha"] == "${{ needs.read.outputs.head-sha }}"
    assert job["with"]["gates-run"] == "${{ format('{0}', github.event.workflow_run.id) }}"
    assert job["with"]["central-ref"] == "main" and job["secrets"] == "inherit"
    # No label, no approval, no environment: nothing waits on a person.
    assert "environment" not in job and "label" not in str(job["if"]).replace("labels", "")


def test_c5_only_where_it_starts_today():
    assert starts(**{"needs.review.outputs.blocking": "false", "needs.review.result": "success"}) is False
    assert starts(**{"github.event.pull_request.user.login": "alice"}) is False
    assert starts(**{"github.event.pull_request.labels.*.name": []}) is False
    assert starts(**{"github.event.pull_request.draft": True}) is False
    assert starts(**{"needs.review.outputs.current": "false"}) is False
    assert starts(**{"needs.review.outputs.rate-limited": "1700000000"}) is False
    assert starts(**{"github.repository": "DiluxOne/other"}) is False
    # A gate of the push's run that failed starts it too (#741).
    assert starts(**{"needs.review.result": "skipped", "needs.review.outputs.blocking": "", "needs.review.outputs.current": "",
                     "needs.scripts.result": "failure"}) is True


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_1610", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c5_the_round_reads_the_gates_of_the_pull_requests_run(monkeypatch):
    ap = autopilot()
    assert hasattr(ap, "pipeline_jobs"), "autopilot.py reads the calling run's jobs alone"
    runs = {"10": [{"id": 1, "name": "review / Claude review", "conclusion": "success"}],
            "20": [{"id": 2, "name": "Scripts (self-tests)", "conclusion": "failure"}]}
    monkeypatch.setattr(ap, "run_jobs", lambda repo, run: list(runs[run]))
    monkeypatch.setenv("DX_GATES_RUN", "20")
    assert [j["id"] for j in ap.pipeline_jobs("o/r", "10")] == [1, 2]
    monkeypatch.setenv("DX_GATES_RUN", "")
    assert [j["id"] for j in ap.pipeline_jobs("o/r", "10")] == [1]
    # And the fix round's step hands it on.
    doc = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))
    inputs = doc[True]["workflow_call"]["inputs"]
    assert inputs["gates-run"]["default"] == "" and inputs["head-sha"]["default"] == ""
    text = json.dumps(doc["jobs"])
    assert text.count("${{ inputs.gates-run }}") >= 2
"""The autopilot's fix round, from the pull request engine (#1610 C5).

An autopilot pull request whose review blocks gets its fix round with no
person's step, as before #1610: pull-request-engine.yml's `autopilot-fix`
runs when the review it ran blocks, on `read`'s outputs, and the round reads
the gates of the pull request's run (`gates-run`), which the engine's own run
has not.
"""
import importlib.util
import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from steps import evaluate  # noqa: E402

ROOT = HERE.parents[1]
ENGINE = ROOT / ".github/workflows/pull-request-engine.yml"
BOT = "dilux-bot[bot]"


def engine_job(name):
    assert ENGINE.is_file(), "no pull-request-engine.yml"
    return yaml.safe_load(ENGINE.read_text(encoding="utf-8"))["jobs"][name]


def ctx(**more):
    from engine import engine_ctx
    base = {"github.event_name": "pull_request", "github.repository": "DiluxOne/.github", "github.event.action": "synchronize",
            "github.event.pull_request.labels.*.name": ["autopilot"], "github.event.pull_request.user.login": BOT,
            "github.event.pull_request.head.ref": "feat/1610-x", "vars.DX_BOT_LOGIN": BOT,
            "needs.review.result": "failure", "needs.review.outputs.blocking": "true", "needs.review.outputs.current": "true",
            "needs.review.outputs.rate-limited": "", "needs.review.outputs.fresh": "true", "needs.review.outputs.description-mismatch": "false",
            **{f"needs.{g}.result": "success" for g in ("conventions", "actionlint", "scripts", "security-gate", "test-first")}}
    base.update(more)
    return engine_ctx(base)


def starts(**more):
    return bool(evaluate(" ".join(str(engine_job("autopilot-fix")["if"]).split()), ctx(**more)))


def test_c5_a_blocking_review_starts_the_round_with_no_persons_step():
    job = engine_job("autopilot-fix")
    assert starts() is True
    assert job["uses"] == "./.github/workflows/autopilot.yml" and job["with"]["mode"] == "fix"
    assert job["with"]["pr"] == "${{ needs.read.outputs.number }}"
    assert job["with"]["round-of"] == "${{ needs.read.outputs.round-of }}"
    assert job["with"]["head-sha"] == "${{ needs.read.outputs.head-sha }}"
    assert job["with"]["gates-run"] == "${{ format('{0}', github.event.workflow_run.id) }}"
    assert job["with"]["central-ref"] == "main" and job["secrets"]["DILUX_BOT_PRIVATE_KEY"]
    # No label, no approval, no environment: nothing waits on a person.
    assert "environment" not in job and "label" not in str(job["if"]).replace("labels", "")


def test_c5_only_where_it_starts_today():
    assert starts(**{"needs.review.outputs.blocking": "false", "needs.review.result": "success"}) is False
    assert starts(**{"github.event.pull_request.user.login": "alice"}) is False
    assert starts(**{"github.event.pull_request.labels.*.name": []}) is False
    assert starts(**{"github.event.pull_request.draft": True}) is False
    assert starts(**{"needs.review.outputs.current": "false"}) is False
    assert starts(**{"needs.review.outputs.rate-limited": "1700000000"}) is False
    assert starts(**{"github.repository": "DiluxOne/other"}) is False
    # A gate of the push's run that failed starts it too (#741).
    assert starts(**{"needs.review.result": "skipped", "needs.review.outputs.blocking": "", "needs.review.outputs.current": "",
                     "needs.scripts.result": "failure"}) is True


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_1610", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c5_the_round_reads_the_gates_of_the_pull_requests_run(monkeypatch):
    ap = autopilot()
    assert hasattr(ap, "pipeline_jobs"), "autopilot.py reads the calling run's jobs alone"
    runs = {"10": [{"id": 1, "name": "review / Claude review", "conclusion": "success"}],
            "20": [{"id": 2, "name": "Scripts (self-tests)", "conclusion": "failure"}]}
    monkeypatch.setattr(ap, "run_jobs", lambda repo, run: list(runs[run]))
    monkeypatch.setenv("DX_GATES_RUN", "20")
    assert [j["id"] for j in ap.pipeline_jobs("o/r", "10")] == [1, 2]
    monkeypatch.setenv("DX_GATES_RUN", "")
    assert [j["id"] for j in ap.pipeline_jobs("o/r", "10")] == [1]
    # And the fix round's step hands it on.
    doc = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))
    inputs = doc[True]["workflow_call"]["inputs"]
    assert inputs["gates-run"]["default"] == "" and inputs["head-sha"]["default"] == ""
    text = json.dumps(doc["jobs"])
    assert text.count("${{ inputs.gates-run }}") >= 2
