"""#1759 C4: a widening an earlier second review answered as asked by the
issue, whose code and sealed issue did not change, is not refused because
a later second review answers it is not asked, and nobody is asked.

scripts/second-review.py `kept` finds such an ask (the file it names has
no diff between the two heads, read from git; the earlier record's `prd`
is the issue's current PRD hash and the issue is sealed); main's G7
(autopilot.py engine_refusal, engine_verdict) treats it as `yes` and says
why; merge-verdict.yml passes it (KEPT). The scripts run on fixtures and a
scratch git repository, never against GitHub."""
import importlib.util
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
SCRIPT = ROOT / "scripts" / "second-review.py"
ASK = "Widens: .github/workflows/x.yml: job family gets checks: read"
ISSUE_BODY = "### Problem\n\nThe family check must run.\n\n### Scope\n\n- a family job\n"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1759_c4", ROOT / "scripts" / "autopilot.py")


def record(sha, answer, **kw):
    return {"sha": sha, "blocking": False, "proves": {"access": False, "no-way-back": False},
            "tests": {"access": [], "no-way-back": []}, "widens": [], "asked": {ASK: answer},
            "summary": f"answered {answer}", **kw}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def test_g7_takes_a_kept_ask_as_asked_and_says_why():
    assert "kept" in inspect.signature(ap.engine_refusal).parameters, "engine_refusal takes the kept asks"
    assert "kept" in inspect.signature(ap.engine_verdict).parameters, "engine_verdict takes the kept asks"
    head, then = "b" * 40, "a" * 40
    now = record(head, "no")
    assert ap.engine_refusal([ASK], now, head).startswith(ap.WIDENING_NOT_ASKED)
    assert ap.engine_refusal([ASK], now, head, kept=[{"ask": ASK, "head": then}]) == ""
    # another ask is not kept by it
    other = "Widens: policy/autonomy.yml: lanes.platform.merge.max-risk raised"
    both = dict(now, asked={ASK: "no", other: "no"})
    assert other in ap.engine_refusal([ASK, other], both, head, kept=[{"ask": ASK, "head": then}])


def test_engine_verdict_succeeds_and_names_the_head_that_answered_yes(monkeypatch):
    assert "kept" in inspect.signature(ap.engine_verdict).parameters, "engine_verdict takes the kept asks"
    head, then = "b" * 40, "a" * 40
    pr = {"number": 7, "state": "open", "base": {"ref": "main"}, "head": {"sha": head},
          "user": {"login": "dilux-bot[bot]"}, "labels": [{"name": "autopilot"}]}
    monkeypatch.setattr(ap, "person_accepted", lambda issue: True)
    monkeypatch.setattr(ap.autonomy, "engine_asks", lambda policy, files, widening, *a, **k: [ASK])
    state, why = ap.engine_verdict({}, pr, head, "main", [".github/workflows/x.yml"], [ASK[len("Widens: "):]], {},
                                   True, [], [], record(head, "no"), kept=[{"ask": ASK, "head": then}])
    assert state == "success", why
    assert then[:7] in why and "did not change" in why
    state, _ = ap.engine_verdict({}, pr, head, "main", [".github/workflows/x.yml"], [ASK[len("Widens: "):]], {},
                                 True, [], [], record(head, "no"))
    assert state == "failure"


def test_kept_reads_git_and_the_seal(tmp_path):
    assert SCRIPT.exists()
    repo = tmp_path / "repo"
    (repo / ".github/workflows").mkdir(parents=True)
    for args in (("init", "-q"), ("config", "user.email", "t@t"), ("config", "user.name", "t"), ("config", "commit.gpgsign", "false")):
        git(repo, *args)
    (repo / ".github/workflows/x.yml").write_text("jobs: {family: {}}\n", encoding="utf-8")
    (repo / "other.md").write_text("1\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "earlier head")
    then = git(repo, "rev-parse", "HEAD")
    (repo / "other.md").write_text("2\n", encoding="utf-8")
    git(repo, "commit", "-qam", "new head")
    head = git(repo, "rev-parse", "HEAD")
    receipts = load("receipts_1759_c4", ROOT / "scripts" / "receipts.py")
    prd = receipts.prd_hash(ISSUE_BODY)
    issue = tmp_path / "issue.md"
    issue.write_text(ISSUE_BODY, encoding="utf-8")
    earlier = record(then, "yes", prd=prd)
    comments = tmp_path / "comments.json"
    comments.write_text(json.dumps([{"user": {"login": "dilux-bot[bot]"}, "created_at": "2026-12-26T15:00:00Z",
                                     "body": "<!-- dx-second-review -->\n<!-- dx-second-review-record "
                                             + json.dumps(earlier) + " -->"}]), encoding="utf-8")
    now = tmp_path / "record.json"
    now.write_text(json.dumps(record(head, "no", prd=prd)), encoding="utf-8")

    def kept(**env):
        base = {**os.environ, "COMMENTS": str(comments), "HEAD": head, "RECORD": str(now), "ISSUE_BODY": str(issue),
                "SEALED": "match", "DX_BOT_LOGIN": "dilux-bot[bot]"}
        done = subprocess.run([sys.executable, str(SCRIPT), "kept"], cwd=repo, capture_output=True, text=True, env={**base, **env})
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)

    assert kept() == [{"ask": ASK, "head": then}]
    assert kept(SEALED="changed") == []
    other = tmp_path / "other-issue.md"
    other.write_text(ISSUE_BODY.replace("must run", "may run"), encoding="utf-8")
    assert kept(ISSUE_BODY=str(other)) == []
    (repo / ".github/workflows/x.yml").write_text("jobs: {family: {permissions: {checks: write}}}\n", encoding="utf-8")
    git(repo, "commit", "-qam", "the job changed")
    changed = git(repo, "rev-parse", "HEAD")
    now.write_text(json.dumps(record(changed, "no", prd=prd)), encoding="utf-8")
    assert kept(HEAD=changed) == []


def test_the_workflows_pass_kept_and_the_prd():
    wf = yaml.safe_load((ROOT / ".github/workflows/merge-verdict.yml").read_text(encoding="utf-8"))
    final = next(s for s in wf["jobs"]["verdict"]["steps"] if s.get("id") == "final")["run"]
    assert "second-review.py kept" in final and 'KEPT="$RUNNER_TEMP/second/kept.json"' in final
    cr = yaml.safe_load((ROOT / ".github/workflows/claude-review.yml").read_text(encoding="utf-8"))
    rec = next(s for s in cr["jobs"]["second-review"]["steps"] if s.get("name") == "Its record")["run"]
    assert "second-review.py prd" in rec and "PRD=" in rec


def test_engine_cli_reads_kept(tmp_path, monkeypatch):
    seen = {}

    def verdict(*args, **kw):
        seen["kept"] = kw.get("kept")
        return "success", "x"

    monkeypatch.setattr(ap, "engine_verdict", verdict)
    monkeypatch.setattr(ap, "gh", lambda *a, **k: "[]" if "rules" in " ".join(a) or "check-runs" in " ".join(a) else "{}")
    kept = tmp_path / "kept.json"
    kept.write_text(json.dumps([{"ask": ASK, "head": "a" * 40}]), encoding="utf-8")
    for k, v in (("HEAD_SHA", "b" * 40), ("DEFAULT", "main"), ("PR", "7"), ("KEPT", str(kept))):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("ANSWER", raising=False)
    monkeypatch.delenv("RECORD", raising=False)
    ap.engine_cli("engine-verdict", "DiluxOne/.github", {})
    assert seen["kept"] == [{"ask": ASK, "head": "a" * 40}]
