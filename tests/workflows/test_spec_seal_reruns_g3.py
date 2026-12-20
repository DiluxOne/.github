"""#1391 C8: a Spec that no longer matches its seal does not ask a person
for a merge: auto-merge.yml calls `autopilot.py respec`, which writes
`respec_head` on the pull request's board and adds `autopilot:continue`;
the run's next-step answers `spec` (as `respec`), and the engine checks the
Spec against G3 again, with the PRD as sealed, and seals it again. The
board waits on the autopilot, never on a person's merge."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1391_c8", "autopilot.py")
H = "a" * 40
SPEC = """### Problem

The player skips.

### Scope

- The player.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a track, when it ends, then the next one plays.

### Criticality

Normal

### Spec: approach

A queue.

### Spec: files

- src/player.php

### Spec: tests

- C1 → tests/unit/PlayerTest.php
"""


def state(**pr):
    return {"issue": {"state": "OPEN", "labels": []}, "lane": "human-issue", "round": 1, "rounds": 3,
            "pr": {"author_is_bot": True, "draft": False, "head": H, "merge": "clean", "labels": ["autopilot"], **pr}}


def test_c8_next_step_runs_g3_again():
    step = ap.next_step(state(respec_head=H))
    assert step["action"] == "spec" and step["as"] == "respec", step
    assert "merge" not in step["why"].lower() and "person" not in step["why"].lower(), step


def test_c8_only_at_its_head():
    assert ap.next_step(state(respec_head="b" * 40))["action"] != "spec"


def test_c8_respec_writes_the_board_and_the_continue_once(monkeypatch):
    calls, boards = [], []
    monkeypatch.setattr(ap, "gh", lambda *a, **k: calls.append(a) or "")
    monkeypatch.setattr(ap, "set_board", lambda repo, n, kind, **kw: boards.append(kw))
    assert ap.respec_apply("o/r", 7, H, {}, 3, []) is True
    assert any("autopilot:continue" in c for c in calls) and boards == [{"respec_head": H}]
    assert ap.respec_apply("o/r", 7, H, {"respec_head": H}, 3, []) is False


def test_c8_g3_again_with_the_sealed_prd():
    assert ap.respec_problems(SPEC, "Bug") == []
    broken = SPEC.replace("- C1 → tests/unit/PlayerTest.php\n", "").replace("### Spec: tests\n", "")
    assert ap.respec_problems(broken, "Bug"), "a Spec with no tests passes G3"


def test_c8_auto_merge_asks_g3_again_instead_of_a_merge():
    import yaml
    am = yaml.safe_load((ROOT / ".github/workflows/auto-merge.yml").read_text(encoding="utf-8"))
    run = next(s for s in am["jobs"]["decide"]["steps"] if s.get("id") == "autopilot")["run"]
    respec = run.index('autopilot.py" respec')
    assert run.index("verify-spec") < respec < run.index('person "the Spec is not the one sealed at G3'), "respec is not asked before a person"


def test_c8_the_run_reseals_it():
    wf = (ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8")
    assert "respec_head" in wf and "respec-run" in wf


def test_c8_respec_run_reads_the_issue_spec_from_body(monkeypatch, tmp_path):
    spec = tmp_path / "spec.md"
    spec.write_text(SPEC, encoding="utf-8")
    boards, bodies, runs = [], [], []
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("PR", "7")
    monkeypatch.setenv("NUMBER", "3")
    monkeypatch.setenv("BODY", str(spec))
    monkeypatch.setenv("ISSUE_TYPE", "Bug")
    monkeypatch.setattr(ap, "pr_json", lambda *a, **k: {"headRefOid": H, "isDraft": False, "author": {"login": ap.BOT},
                                                       "labels": [{"name": "autopilot"}], "body": "the description"})
    monkeypatch.setattr(ap, "board_state", lambda *a, **k: ({"respec_head": H}, True))
    monkeypatch.setattr(ap, "set_board", lambda repo, n, kind, **kw: boards.append(kw))
    monkeypatch.setattr(ap, "set_body", lambda repo, n, text: bodies.append(text))

    class Done:
        returncode, stdout, stderr = 0, "", ""
    real = ap.subprocess.run

    def run(cmd, *a, **k):
        if any(str(c).endswith("receipts.py") for c in cmd):
            runs.append(cmd)
            return Done()
        return real(cmd, *a, **k)
    monkeypatch.setattr(ap.subprocess, "run", run)
    assert ap.main(["respec-run"]) == 0
    assert boards == [{"respec_head": None}] and bodies and runs
