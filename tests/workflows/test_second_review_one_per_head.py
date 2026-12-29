"""#1759 C1: a head whose second review already answered gets no other.

When the merge verdict of a head is decided and that head already carries
an answered second review (dilux-bot's comment, or dilux-gate's published
record), merge-verdict.yml uses that record and runs no second review of
its own: its step "The second review in force" reads it through
scripts/second-review.py, the brief and the model are skipped, and main's
G7 (engine-verdict) decides with that same record (RECORD).

The workflow is read with yaml.safe_load; its step runs with gh replaced by
a stub that answers from fixtures, never against GitHub."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "second-review.py"
HEAD = "b" * 40
RECORD = {"sha": HEAD, "blocking": False, "proves": {"access": False, "no-way-back": False},
          "tests": {"access": [], "no-way-back": []}, "widens": [],
          "asked": {"Widens: .github/workflows/x.yml: job a gets checks: read": "yes"},
          "summary": "ANSWER-OF-THIS-HEAD"}
COMMENT = {"user": {"login": "dilux-bot[bot]"}, "created_at": "2026-12-26T15:58:00Z",
           "body": "<!-- dx-second-review -->\n### Second review · does not block\n\n<!-- dx-second-review-record "
                   + json.dumps(RECORD, separators=(",", ":")) + " -->\n"}

GH = f"""#!{sys.executable}
import json, subprocess, sys
args = sys.argv[1:]
joined = " ".join(args)
data = []
if "/issues/" in joined and "/comments" in joined:
    data = json.load(open({{COMMENTS!r}}))
elif "/pulls/" in joined and "/commits" in joined:
    data = [{{"sha": {HEAD!r}}}]
elif "/check-runs" in joined:
    data = {{"check_runs": []}}
if "--jq" in args:
    q = args[args.index("--jq") + 1]
    sys.stdout.write(subprocess.run(["jq", "-r", q], input=json.dumps(data), capture_output=True, text=True).stdout)
else:
    print(json.dumps(data))
"""


def verdict_steps():
    wf = yaml.safe_load((ROOT / ".github/workflows/merge-verdict.yml").read_text(encoding="utf-8"))
    return wf["jobs"]["verdict"]["steps"]


def step(ident):
    return next((s for s in verdict_steps() if s.get("id") == ident), None)


def test_the_script_reads_the_record_in_force(tmp_path):
    assert SCRIPT.exists(), "scripts/second-review.py reads the second review's records in one place"
    comments = tmp_path / "comments.json"
    comments.write_text(json.dumps([COMMENT]), encoding="utf-8")
    done = subprocess.run([sys.executable, str(SCRIPT), "in-force"], capture_output=True, text=True,
                          env={**os.environ, "COMMENTS": str(comments), "HEAD": HEAD})
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == RECORD


def test_merge_verdict_reads_the_record_before_any_review_runs(tmp_path):
    s = step("inforce")
    assert s is not None, "merge-verdict.yml reads the second review in force before its own"
    ids = [x.get("id") for x in verdict_steps()]
    assert ids.index("first") < ids.index("inforce") < ids.index("brief") < ids.index("second") < ids.index("final")
    assert "steps.first.outputs.state == 'review'" in s["if"]

    comments = tmp_path / "comments.json"
    comments.write_text(json.dumps([COMMENT]), encoding="utf-8")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "gh").write_text(GH.replace("{COMMENTS!r}", repr(str(comments))), encoding="utf-8")
    (stubs / "gh").chmod(0o755)
    runner = tmp_path / "runner"
    runner.mkdir()
    out = tmp_path / "out"
    env = {**{k: v for k, v in os.environ.items() if k not in ("GITHUB_OUTPUT", "RUNNER_TEMP")},
           "PATH": f"{stubs}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "DiluxOne/.github",
           "GITHUB_OUTPUT": str(out), "RUNNER_TEMP": str(runner), "GH_TOKEN": "x",
           "PR": "7", "HEAD": HEAD, "DX_BOT_LOGIN": "dilux-bot[bot]"}
    done = subprocess.run(["bash", "-c", s["run"]], env=env, cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "found=true" in out.read_text(encoding="utf-8").splitlines()
    assert json.loads((runner / "second" / "record.json").read_text(encoding="utf-8")) == RECORD


def test_no_other_second_review_runs_and_g7_decides_with_that_record():
    brief, final = step("brief"), step("final")
    assert "steps.inforce.outputs.found != 'true'" in brief["if"]
    assert "steps.brief.outputs.model != ''" in step("second")["if"]
    assert "steps.inforce.outputs.found == 'true'" in final["if"]
    assert 'RECORD="$RUNNER_TEMP/second/record.json"' in final["run"]
    assert "engine-verdict" in final["run"]


def test_engine_verdict_takes_the_record_file(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("autopilot_1759_c1", ROOT / "scripts" / "autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "scripts"))
    spec.loader.exec_module(ap)
    seen = {}

    def verdict(policy, pr, head, default, files, widening, issue, sealed, required, checks, record, *rest, **kw):
        seen["record"] = record
        return "success", "x"

    monkeypatch.setattr(ap, "engine_verdict", verdict)
    monkeypatch.setattr(ap, "gh", lambda *a, **k: "[]" if "rules" in " ".join(a) or "check-runs" in " ".join(a) else "{}")
    record = tmp_path / "record.json"
    record.write_text(json.dumps(RECORD), encoding="utf-8")
    monkeypatch.setenv("HEAD_SHA", HEAD)
    monkeypatch.setenv("DEFAULT", "main")
    monkeypatch.setenv("PR", "7")
    monkeypatch.delenv("ANSWER", raising=False)
    monkeypatch.setenv("RECORD", str(record))
    ap.engine_cli("engine-verdict", "DiluxOne/.github", {})
    assert seen["record"] == RECORD
