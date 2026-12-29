"""#1759 C2: a head with no answered second review gets one, published, and
the verdict uses that same answer.

merge-verdict.yml runs its own second review when the head has none in
force; its record (second_record, with the issue's PRD hash) is the one
main's G7 decides with (RECORD), and goes out whole in the `Merge verdict`
check run dilux-gate publishes on the head (merge-verdict.py engine,
SECOND), where scripts/second-review.py reads it back as the head's record
in force: what is published and what decided are one answer.

The workflow is read with yaml.safe_load; the scripts run on fixtures."""
import importlib.util
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "second-review.py"
HEAD = "c" * 40
GATE = 6345823
ANSWER = {"blocking": False, "proves": {"access": False, "no-way-back": False},
          "tests": {"access": [], "no-way-back": []}, "widens": [],
          "asked": [{"ask": "Widens: .github/workflows/x.yml: job a gets checks: read", "answer": "yes"}],
          "summary": "OWN-ANSWER-AT-THIS-HEAD"}
GREEN = {"status": "completed", "conclusion": "success", "title": "Every required check passed",
         "summary": "- passed: Scripts (self-tests)"}


def verdict_steps():
    wf = yaml.safe_load((ROOT / ".github/workflows/merge-verdict.yml").read_text(encoding="utf-8"))
    return wf["jobs"]["verdict"]["steps"]


def step(name=None, ident=None):
    return next(s for s in verdict_steps() if (ident and s.get("id") == ident) or (name and s.get("name") == name))


def load(name):
    spec = importlib.util.spec_from_file_location(f"{name.replace('-', '_')}_1759_c2", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "scripts"))
    spec.loader.exec_module(mod)
    return mod


def run(args, **env):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, cwd=ROOT,
                          env={**os.environ, **{k: str(v) for k, v in env.items()}})


def test_the_own_review_is_recorded_with_the_issues_prd_and_published(tmp_path):
    assert SCRIPT.exists(), "scripts/second-review.py builds and publishes the record"
    answer = tmp_path / "answer.json"
    answer.write_text(json.dumps(ANSWER), encoding="utf-8")
    made = run([str(SCRIPT), "record"], ANSWER=answer, HEAD=HEAD, PRD="P" * 64)
    assert made.returncode == 0, made.stderr
    record = json.loads(made.stdout)
    assert record["sha"] == HEAD and record["prd"] == "P" * 64 and record["summary"] == "OWN-ANSWER-AT-THIS-HEAD"

    rec_file = tmp_path / "record.json"
    rec_file.write_text(json.dumps(record), encoding="utf-8")
    text = run([str(SCRIPT), "publish"], RECORD=rec_file).stdout
    second = tmp_path / "publish.md"
    second.write_text(text, encoding="utf-8")
    verdict = tmp_path / "verdict.json"
    verdict.write_text(json.dumps(GREEN), encoding="utf-8")
    out = run([str(ROOT / "scripts" / "merge-verdict.py"), "engine", str(verdict)],
              STATE="success", WHY="merges by main's rule", ENGINE_RUN="true", SECOND=second)
    assert out.returncode == 0, out.stderr
    published = json.loads(out.stdout)
    assert published["conclusion"] == "success"
    assert "OWN-ANSWER-AT-THIS-HEAD" in published["summary"]

    # what dilux-gate published is the record in force at that head
    sr = load("second-review")
    checks = [{"name": "Merge verdict", "app": {"id": GATE}, "head_sha": HEAD, "started_at": "2026-12-26T16:13:00Z",
               "output": {"title": published["title"], "summary": published["summary"]}}]
    assert sr.in_force(sr.records([], checks, ("dilux-bot[bot]",), GATE), HEAD) == record


def test_no_answer_is_no_record(tmp_path):
    answer = tmp_path / "answer.json"
    answer.write_text("null", encoding="utf-8")
    assert run([str(SCRIPT), "record"], ANSWER=answer, HEAD=HEAD).returncode == 1


def test_merge_verdict_publishes_the_record_it_decided_with():
    final = step(ident="final")["run"]
    assert "second-review.py record" in final
    assert "PRD=" in final and "second-review.py prd" in final
    assert "second-review.py publish" in final and '"$t/publish.md"' in final
    # the one record G7 reads is the one published
    assert 'RECORD="$RUNNER_TEMP/second/record.json"' in final
    engine = step(name="The engine's rule, on the verdict")
    assert engine["env"].get("SECOND") == "${{ runner.temp }}/second/publish.md"
    post = step(name="The verdict, on the head")["run"]
    assert "summary: .summary" in post


def test_with_engine_keeps_the_record_whole_on_any_conclusion():
    mv = load("merge-verdict")
    assert "second" in inspect.signature(mv.with_engine).parameters, "with_engine carries the second review's record"
    text = "### Second review at ccccccc · blocks\n\n" + "x" * 3000 + "\n<!-- dx-second-review-record {} -->"
    for state in ("success", "failure"):
        got = mv.with_engine(GREEN, state, "why", True, text)
        assert text in got["summary"], state
    assert mv.with_engine(GREEN, "review", "why", False, text)["status"] == "in_progress"
