"""#1533 C1: a merge decision that hits GitHub's API rate limit is no
decision. The decide job of auto-merge.yml puts scripts/gh-wait.sh first on
its PATH, so a reset past the job's time is noted in DX_RATE_NOTE; then
merge-method.py `person` and `failed` write nothing on the board (no
`person_merges`, no `merge_failed`, so the view asks nobody to merge it nor
for `accepted`) and exit 1. A `rate-limited` job sleeps until the reset,
takes a fresh App token and writes `rate_limited=<reset>`,
`rate_limited_head` and `rate_limited_job=decision` on the pull request's
board, and nothing else: no `needs-human`, no label."""
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "auto-merge.yml"
SCRIPT = ROOT / "scripts" / "merge-method.py"
CALLS_GH = re.compile(r"(^|[\s(|;&`$])gh\s|scripts/(?!config-overlay\.sh|gh-wait\.sh|engine-ref\.py)[\w.-]+\.(py|sh)")


def load():
    spec = importlib.util.spec_from_file_location("merge_method_1533", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # The change's functions are there: at the base, an assertion that says
    # which is missing, never an AttributeError.
    missing = [n for n in ("rate_reset", "rate_held", "rate_limited", "RATE_KEYS") if not hasattr(mod, n)]
    assert not missing, f"missing: {', '.join(missing)}"
    return mod


def offline(mod, said):
    mod.board = lambda repo, pr, *pairs: (said.append(pairs), (True, ""))[1]
    mod.read_board = lambda repo, pr: ({}, True)
    mod.policy_digest = lambda: "d"


def test_a_person_s_merge_under_the_rate_limit_writes_nothing_and_fails(tmp_path, monkeypatch):
    mod = load()
    said = []
    offline(mod, said)
    note = tmp_path / "rate-limited"
    note.write_text("1900000000\n")
    monkeypatch.setenv("DX_RATE_NOTE", str(note))
    assert mod.person("o/r", 8, "abc", "the issue it closes is not accepted") == 1
    assert mod.failed("o/r", 8, "abc", "the merge failed: API rate limit exceeded") == 1
    assert said == [], "no person_merges, no merge_failed: the limit is no decision"


def test_without_a_note_a_person_s_merge_is_written_as_before(tmp_path, monkeypatch):
    mod = load()
    said = []
    offline(mod, said)
    monkeypatch.setenv("DX_RATE_NOTE", str(tmp_path / "none"))
    assert mod.person("o/r", 8, "abc", "risk is high") == 0
    assert said and said[0][0] == 'person_merges="risk is high"'
    (tmp_path / "empty").write_text("")
    monkeypatch.setenv("DX_RATE_NOTE", str(tmp_path / "empty"))
    said.clear()
    assert mod.person("o/r", 8, "abc", "risk is high") == 0
    assert said


def test_the_note_is_kept_to_its_digits(tmp_path):
    mod = load()
    note = tmp_path / "n"
    note.write_text("19000x00000" + "9" * 30)
    assert mod.rate_reset(str(note)) == int("1900000000" + "99")
    note.write_text("nothing")
    assert mod.rate_reset(str(note)) == 0
    assert mod.rate_reset("") == 0


def test_rate_limited_writes_the_reset_the_head_and_the_job_alone(monkeypatch):
    mod = load()
    said = []
    offline(mod, said)
    assert mod.rate_limited("o/r", 8, "abc", "1900000000", "decision") == 0
    assert said == [("rate_limited=1900000000", 'rate_limited_head="abc"', 'rate_limited_job="decision"')]
    said.clear()
    assert mod.rate_limited("o/r", 8, "abc", "soon", "decision") == 1
    assert mod.rate_limited("o/r", 8, "abc", "1900000000", "anything") == 1
    assert said == []


def test_a_decision_clears_the_rate_limit_keys(monkeypatch):
    mod = load()
    said = []
    offline(mod, said)
    monkeypatch.delenv("DX_RATE_NOTE", raising=False)
    mod.person("o/r", 8, "abc", "risk is high")
    for key in ("rate_limited=", "rate_limited_head=", "rate_limited_job=", "rate_limited_rerun="):
        assert key in said[0], key


def test_the_cli_names_rate_limited():
    ran = subprocess.run([sys.executable, str(SCRIPT), "rate-limited"], capture_output=True, text=True, timeout=30,
                         env={k: v for k, v in os.environ.items() if k not in ("PR", "HEAD", "RESET", "JOB")})
    assert ran.returncode != 0 and ran.returncode != 64, ran.stderr
    ran = subprocess.run([sys.executable, str(SCRIPT), "--test"], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stdout + ran.stderr


def install_step(s):
    return bool(re.search(r'gh-wait\.sh"? --install', str(s.get("run") or "")))


def test_the_decision_waits_on_the_limit_and_notes_its_reset():
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    steps = jobs["decide"]["steps"]
    first = next((i for i, s in enumerate(steps) if CALLS_GH.search(str(s.get("run") or "")) and not install_step(s)), None)
    assert first is not None
    installs = [i for i, s in enumerate(steps) if install_step(s)]
    assert installs and installs[0] < first, "the waiting gh is on PATH before the decision's first gh"
    assert str(steps[installs[0]]["env"]["TIMEOUT"]) == str(jobs["decide"]["timeout-minutes"])
    rate = steps[-1]
    assert rate.get("id") == "rate" and "rate-limited" in (jobs["decide"].get("outputs") or {})
    assert rate.get("id") == "rate" and rate.get("if") == "always()" and "DX_RATE_NOTE" in rate["run"]
    assert "tr -dc 0-9" in rate["run"] and "cut -c1-12" in rate["run"]
    assert jobs["decide"]["outputs"]["rate-limited"] == "${{ steps.rate.outputs.reset }}"


def test_the_board_gets_the_reset_from_its_own_job_and_nobody_is_asked():
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    rl = jobs.get("rate-limited")
    assert rl, "auto-merge.yml has a rate-limited job"
    assert "decide" in (rl["needs"] if isinstance(rl["needs"], list) else [rl["needs"]])
    assert rl["if"].startswith("${{ always()") and "needs.decide.outputs.rate-limited" in rl["if"]
    assert "head.repo.full_name == github.repository" in rl["if"]
    assert rl["runs-on"] == "ubuntu-latest" and rl["permissions"] == {}
    steps = rl["steps"]
    until = next(i for i, s in enumerate(steps) if "gh-wait.sh --until" in str(s.get("run")))
    token = next(i for i, s in enumerate(steps) if "create-github-app-token" in str(s.get("uses")))
    write = next(i for i, s in enumerate(steps) if "merge-method.py\" rate-limited" in str(s.get("run")) or "merge-method.py rate-limited" in str(s.get("run")))
    assert until < token < write
    assert not any(CALLS_GH.search(str(s.get("run") or "")) for s in steps[:until + 1]), "no API call before the reset"
    assert "needs.decide.outputs.rate-limited" in steps[until]["env"]["RESETS"]
    assert steps[write]["env"]["JOB"] == "decision"
    perms = steps[token]["with"]
    assert perms.get("permission-contents") == "read" and perms.get("permission-pull-requests") == "write"
    text = yaml.safe_dump(rl)
    assert "needs-human" not in text and "--add-label" not in text


def test_the_decision_s_log_says_no_person_merges_it_under_the_limit():
    """Under the limit `person` exits 1 and writes nothing; the step's
    fallback line "A human merges this one" is for a `person` that failed
    otherwise, never printed while DX_RATE_NOTE holds a reset (#1535's
    review)."""
    text = WORKFLOW.read_text()
    calls = re.findall(r'merge-method\.py" person[^\n]*', text)
    assert calls, "the decision calls merge-method.py person"
    for call in calls:
        assert '|| [ -s "${DX_RATE_NOTE:-}" ] || echo "A human merges this one' in call, call


def test_the_fallback_line_is_kept_without_a_note_and_dropped_with_one(tmp_path):
    for note, want in (("", "A human merges this one: x."), ("1900000000\n", "")):
        path = tmp_path / "note"
        path.write_text(note)
        out = subprocess.run(["bash", "-c", 'false || [ -s "${DX_RATE_NOTE:-}" ] || echo "A human merges this one: x."'],
                             env={**os.environ, "DX_RATE_NOTE": str(path)}, capture_output=True, text=True)
        assert out.returncode == 0 and out.stdout.strip() == want, (note, out)
