"""#1759 C7: a verdict that refuses because the second review blocks carries
its whole reason on the pull request.

The refusal's line (engine_refusal) is cut at 300 characters; the `Merge
verdict` check run dilux-gate publishes on the head also carries the
record G7 decided with, whole (scripts/second-review.py publish, SECOND of
merge-verdict.py engine), whether that record was this job's own review or
the head's record in force. The scripts run on fixtures."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
SCRIPT = ROOT / "scripts" / "second-review.py"
HEAD = "d" * 40
REASON = "START-OF-REASON " + "the family job runs a fork's code with the gate's token; " * 24 + "END-OF-REASON"
ASK = "Widens: .github/workflows/x.yml: job family gets checks: write"
GREEN = {"status": "completed", "conclusion": "success", "title": "Every required check passed", "summary": "- passed: x"}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_refusal_carries_the_whole_reason(tmp_path):
    assert SCRIPT.exists(), "scripts/second-review.py publishes the record whole"
    ap = load("autopilot_1759_c7", ROOT / "scripts" / "autopilot.py")
    record = {"sha": HEAD, "blocking": True, "proves": {"access": False, "no-way-back": False},
              "tests": {"access": [], "no-way-back": []}, "widens": ["the family job writes checks"],
              "asked": {ASK: "unsure"}, "summary": REASON[:1500]}
    assert len(REASON) > 1000 and REASON[:1500].endswith("END-OF-REASON")
    why = ap.engine_refusal([ASK], record, HEAD)
    assert "the second review blocks" in why and "END-OF-REASON" not in why  # the line alone is cut

    rec = tmp_path / "record.json"
    rec.write_text(json.dumps(record), encoding="utf-8")
    second = tmp_path / "publish.md"
    second.write_text(subprocess.run([sys.executable, str(SCRIPT), "publish"], capture_output=True, text=True,
                                     env={**os.environ, "RECORD": str(rec)}).stdout, encoding="utf-8")
    verdict = tmp_path / "verdict.json"
    verdict.write_text(json.dumps(GREEN), encoding="utf-8")
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "merge-verdict.py"), "engine", str(verdict)],
                         capture_output=True, text=True,
                         env={**os.environ, "STATE": "failure", "WHY": why, "ENGINE_RUN": "false", "SECOND": str(second)})
    published = json.loads(out.stdout)
    assert published["conclusion"] == "failure"
    assert REASON[:1500] in published["summary"]
    assert ASK in published["summary"] and "the family job writes checks" in published["summary"]
    assert len(published["summary"]) < 65535  # the check run's limit


def test_the_record_in_force_is_published_too():
    wf = yaml.safe_load((ROOT / ".github/workflows/merge-verdict.yml").read_text(encoding="utf-8"))
    final = next(s for s in wf["jobs"]["verdict"]["steps"] if s.get("id") == "final")["run"]
    own, _, rest = final.partition("\nfi\n")
    # publish runs for any record G7 decides with, not only this job's own
    assert "second-review.py publish" in rest, "the record in force goes out whole too"
