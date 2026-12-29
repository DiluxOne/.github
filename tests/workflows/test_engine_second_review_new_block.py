"""#1759 C5: a defect that blocks, found by a later second review that an
earlier one of the same pull request did not find, still refuses.

What an earlier head answered is kept only for an ask's `yes` (C4): a
record in force that blocks refuses first, whatever was kept, and the
merge verdict fails with it. The scripts run on fixtures, never against
GitHub."""
import importlib.util
import inspect
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
ASK = "Widens: .github/workflows/x.yml: job family gets checks: read"
HEAD, THEN = "b" * 40, "a" * 40


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1759_c5", ROOT / "scripts" / "autopilot.py")


def record(sha, blocking, answer, summary):
    return {"sha": sha, "blocking": blocking, "proves": {"access": False, "no-way-back": False},
            "tests": {"access": [], "no-way-back": []}, "widens": [], "asked": {ASK: answer}, "summary": summary,
            "prd": "P" * 64}


def test_a_new_block_refuses_whatever_an_earlier_head_answered(monkeypatch):
    assert "kept" in inspect.signature(ap.engine_verdict).parameters, "engine_verdict takes the kept asks"
    kept = [{"ask": ASK, "head": THEN}]
    blocks = record(HEAD, True, "yes", "NEW-DEFECT: the job writes checks for any fork")
    refused = ap.engine_refusal([ASK], blocks, HEAD, kept=kept)
    assert refused.startswith(ap.EVIDENCE_MISSING) and "NEW-DEFECT" in refused
    # and when it also answers `no`, the block is what refuses
    refused = ap.engine_refusal([ASK], dict(blocks, asked={ASK: "no"}), HEAD, kept=kept)
    assert refused.startswith(ap.EVIDENCE_MISSING)

    pr = {"number": 7, "state": "open", "base": {"ref": "main"}, "head": {"sha": HEAD},
          "user": {"login": "dilux-bot[bot]"}, "labels": [{"name": "autopilot"}]}
    monkeypatch.setattr(ap, "person_accepted", lambda issue: True)
    monkeypatch.setattr(ap.autonomy, "engine_asks", lambda policy, files, widening, *a, **k: [ASK])
    state, why = ap.engine_verdict({}, pr, HEAD, "main", [".github/workflows/x.yml"], [ASK[len("Widens: "):]], {},
                                   True, [], [], blocks, kept=kept)
    assert state == "failure" and "the second review blocks" in why


def test_the_verdict_that_publishes_it_fails(tmp_path):
    assert "kept" in inspect.signature(ap.engine_refusal).parameters, "engine_refusal takes the kept asks"
    green = {"status": "completed", "conclusion": "success", "title": "Every required check passed", "summary": "- passed: x"}
    verdict = tmp_path / "verdict.json"
    verdict.write_text(json.dumps(green), encoding="utf-8")
    why = ap.engine_refusal([ASK], record(HEAD, True, "yes", "NEW-DEFECT"), HEAD, [{"ask": ASK, "head": THEN}])
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "merge-verdict.py"), "engine", str(verdict)],
                         capture_output=True, text=True, env={"STATE": "failure", "WHY": why, "ENGINE_RUN": "false", "PATH": ""})
    assert json.loads(out.stdout)["conclusion"] == "failure"


def test_kept_never_covers_a_block():
    sr_path = ROOT / "scripts" / "second-review.py"
    assert sr_path.exists()
    sr = load("second_review_1759_c5", sr_path)
    earlier = [{"sha": THEN, "at": "1", "source": "comment", "record": record(THEN, False, "yes", "fine")}]
    now = record(HEAD, True, "yes", "NEW-DEFECT")
    # a `yes` now needs nothing kept; the block stays the record's own
    assert sr.kept(now, earlier, HEAD, "P" * 64, True, lambda a, b, p: True) == []
