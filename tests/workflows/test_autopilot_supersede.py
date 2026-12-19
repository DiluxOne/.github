"""#1324: the autopilot supersedes a Decisions line of its own.

A Decisions line a later round made false is struck through, with a
pointer to the new dated line that replaces it (`autopilot.py supersede N
TEXT`, built on `supersede_decision`): the log keeps its history and says
what holds now, and nothing else in the description changes."""
import importlib.util
import json
import os
import re
import subprocess

from steps import ROOT

DAY = "2026-12-18"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_1324", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(getattr(mod, "supersede_decision", None)), "autopilot.py has no supersede_decision"
    return mod


BODY = """## 📝 What changes

The change.

## 💡 Why

Closes #7. The autopilot works it here.

## 🎯 Acceptance criteria

<!-- dx-checklist -->
- [x] **C1** Given a, when b, then c.
  Test: tests/one.py
- [ ] **C2** Given d, when e, then f.
  Test: tests/two.py
<!-- /dx-checklist -->

## 🧭 Decisions

- 2026-12-10: The cache is kept per repository, because each one has its own token.
- 2026-12-11: The proposal is copied to the pull request, so the review reads it.
- 2026-12-12: Names are kebab-case, as the other helpers.

## 🙌 Credits

<!-- dx-credits -->
- @alice: reported (https://github.com/o/r/issues/7)
<!-- /dx-credits -->

## 🧪 How I tested it

<!-- dx-tested -->
The test note.

🤖 AI-generated · Claude Opus 5.5 (Anthropic)
"""


def log(body):
    """The Decisions log's lines, read independently of autopilot.py."""
    section = re.search(r"^## 🧭 Decisions\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    return [l for l in section.group(1).splitlines() if l.strip()]


# C1


def test_c1_the_line_is_struck_with_a_pointer_to_a_new_dated_line():
    ap = autopilot()
    new, why = ap.supersede_decision(BODY, 2, "The proposal is no longer copied: the review reads the issue.", DAY)
    assert why == ""
    lines = log(new)
    assert lines[1] == f"- ~~2026-12-11: The proposal is copied to the pull request, so the review reads it.~~ (superseded by line 4, {DAY})"
    assert lines[3] == f"- {DAY}: Supersedes line 2: The proposal is no longer copied: the review reads the issue."
    # Line numbers stay stable: nothing is removed, the others are as they were.
    assert len(lines) == 4 and lines[0] == log(BODY)[0] and lines[2] == log(BODY)[2]
    # Everything else in the description is unchanged, byte for byte.
    old_log, new_log = "\n".join(log(BODY)), "\n".join(lines)
    assert new.replace(new_log, "") == BODY.replace(old_log, "")


def test_c1_the_new_text_is_escaped_as_a_decision_is():
    ap = autopilot()
    new, why = ap.supersede_decision(BODY, 1, "Closes #9 for @bob", DAY)
    assert why == ""
    added = log(new)[-1]
    assert "@bob" not in added and "#9" not in added
    assert ap.CLOSES.findall(new) == ap.CLOSES.findall(BODY)


def helper(tmp_path, *args, body=BODY):
    io = tmp_path / "io"
    io.mkdir(exist_ok=True)
    (io / "pr.md").write_text(body, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update({"DX_IO": str(io), "PR": "8", "NUMBER": "7"})
    ran = subprocess.run(["python3", str(ROOT / "scripts" / "autopilot.py"), "supersede", *args], capture_output=True, text=True, env=env)
    outbox = io / "outbox.jsonl"
    queued = [json.loads(l) for l in outbox.read_text().splitlines()] if outbox.exists() else []
    return ran, queued, (io / "pr.md").read_text(encoding="utf-8")


def test_c1_the_agent_helper_queues_it_and_updates_its_copy(tmp_path):
    ran, queued, copy = helper(tmp_path, "2", "The proposal is no longer copied.")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert queued == [{"kind": "supersede", "n": 2, "text": "The proposal is no longer copied.",
                       "was": "- 2026-12-11: The proposal is copied to the pull request, so the review reads it."}]
    assert "~~2026-12-11: The proposal is copied" in copy and "Supersedes line 2: The proposal is no longer copied." in copy


def apply(tmp_path, intent, no_commit="false", body=BODY):
    """`autopilot.py apply` of one intent, with gh stubbed: it serves body
    and records each call and the body it is given."""
    bin_dir, out = tmp_path / "bin", tmp_path / "out"
    bin_dir.mkdir(exist_ok=True)
    out.mkdir(exist_ok=True)
    (tmp_path / "body.md").write_text(body, encoding="utf-8")
    gh = bin_dir / "gh"
    gh.write_text(f"""#!/usr/bin/env bash
python3 -c 'import json, sys; print(json.dumps(sys.argv[1:]))' "$@" >> {out}/calls.jsonl
case "$*" in
  "pr view"*"--json body"*) python3 -c 'import json; print(json.dumps({{"body": open("{tmp_path}/body.md").read()}}))' ;;
  "pr edit"*"--body-file -"*) cat > {out}/new-body.md ;;
  *) : ;;
esac
""", encoding="utf-8")
    gh.chmod(0o755)
    outbox = tmp_path / "outbox.jsonl"
    outbox.write_text(json.dumps(intent) + "\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_") and k != "DX_IO"}
    env.update({"GITHUB_REPOSITORY": "o/r", "NUMBER": "7", "PR": "8", "NO_COMMIT": no_commit, "RUNNER_TEMP": str(tmp_path),
                "GITHUB_OUTPUT": str(out / "output"), "PATH": f"{bin_dir}{os.pathsep}{env['PATH']}"})
    # Applied with describe, before the round's commits are pushed.
    ran = subprocess.run(["python3", str(ROOT / "scripts" / "autopilot.py"), "apply", str(outbox), "+describe"], capture_output=True, text=True, env=env)
    calls = [json.loads(l) for l in (out / "calls.jsonl").read_text().splitlines()] if (out / "calls.jsonl").exists() else []
    new = (out / "new-body.md").read_text(encoding="utf-8") if (out / "new-body.md").exists() else None
    return ran, calls, new


SUPERSEDE = {"kind": "supersede", "n": 2, "text": "The proposal is no longer copied.",
             "was": "- 2026-12-11: The proposal is copied to the pull request, so the review reads it."}


def test_c1_applied_with_the_key_it_sets_the_body_and_a_round_with_no_commit_asks_for_a_full_review(tmp_path):
    ran, calls, new = apply(tmp_path, SUPERSEDE, no_commit="true")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert new is not None and log(new)[1].startswith("- ~~2026-12-11: The proposal is copied") and "(superseded by line 4, " in log(new)[1]
    label = [i for i, c in enumerate(calls) if c[:2] == ["pr", "edit"] and "--add-label" in c and "review:full" in c]
    edit = [i for i, c in enumerate(calls) if c[:2] == ["pr", "edit"] and "--body-file" in c]
    assert label and edit and label[0] < edit[0], calls


def test_c1_the_fix_round_for_a_mismatch_names_supersede(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update({"GITHUB_REPOSITORY": "o/r", "PR": "8", "ROUND": "1", "DESCRIPTION_OK": "false", "DX_IO": str(tmp_path)})
    out = subprocess.run(["python3", str(ROOT / "scripts" / "autopilot.py"), "prompt", "fix"], capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stderr
    assert "PR=8 python3 .dx-central/scripts/autopilot.py supersede N" in out.stdout


# C2

PERSON = BODY.replace("- 2026-12-12: Names are kebab-case, as the other helpers.",
                      "- 2026-12-12: Names are kebab-case, as the other helpers.\n"
                      "- Kept the old name, as @alice asked.\n"
                      "  - a nested note\n"
                      "* 2026-12-13: a star bullet\n"
                      "- 2026-12-14 the date without its colon")


def test_c2_a_persons_line_or_a_missing_one_is_refused_with_why_and_nothing_changes():
    ap = autopilot()
    for n in (4, 5, 6, 7):
        new, why = ap.supersede_decision(PERSON, n, "x", DAY)
        assert new == PERSON and "not one the autopilot wrote" in why, (n, why)
    for n in (0, 8, -1, "2"):
        new, why = ap.supersede_decision(PERSON, n, "x", DAY)
        assert new == PERSON and "has no line" in why, (n, why)
    new, why = ap.supersede_decision(BODY.replace("## 🧭 Decisions", "## Notes"), 1, "x", DAY)
    assert "no Decisions section" in why and new == BODY.replace("## 🧭 Decisions", "## Notes")
    new, why = ap.supersede_decision(BODY, 1, "  ", DAY)
    assert new == BODY and "new text" in why
    # An empty log (the draft's placeholder) has no line 1.
    empty = BODY.replace("\n".join(log(BODY)), ap.NO_DECISIONS)
    assert ap.NO_DECISIONS in empty and not any(l.startswith("- 2026") for l in log(empty))
    new, why = ap.supersede_decision(empty, 1, "x", DAY)
    assert new == empty and "has no line 1" in why


def test_c2_a_superseded_line_is_refused_and_names_its_replacement():
    ap = autopilot()
    once, _ = ap.supersede_decision(BODY, 2, "y", DAY)
    new, why = ap.supersede_decision(once, 2, "z", DAY)
    assert new == once and "already superseded" in why and "line 4" in why


def test_c2_the_helper_refuses_with_why_and_queues_nothing(tmp_path):
    for args in (("4", "x"), ("9", "x"), ("two", "x"), ("1",)):
        ran, queued, copy = helper(tmp_path, *args, body=PERSON)
        assert ran.returncode == 1 and ran.stdout.startswith("No: "), (args, ran.stdout)
        assert queued == [] and copy == PERSON


def test_c2_applied_with_the_key_a_line_a_person_changed_meanwhile_is_refused(tmp_path):
    edited = BODY.replace("so the review reads it.", "so the review reads it (edited).")
    ran, calls, new = apply(tmp_path, SUPERSEDE, body=edited)
    assert ran.returncode != 0 and new is None
    assert "changed since it was asked" in ran.stdout
    assert not any(c[:2] == ["pr", "edit"] for c in calls), calls


# C3

def rule(text):
    """The review's description-match rule (re-read What changes and
    Decisions against the final diff)."""
    return next(l for l in text.splitlines() if "re-read the description's What changes, Decisions" in l)


def test_c3_the_review_reads_a_superseded_line_as_history():
    line = rule((ROOT / "review-profiles" / "general.md").read_text(encoding="utf-8"))
    assert "struck through" in line and "superseded by line" in line
    assert "history, not a claim about the code" in line
    assert "line that supersedes it" in line


def test_c3_the_review_brief_built_from_the_profile_carries_it(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (repo / "a.txt").write_text("a\n")
    git("add", "-A")
    git("commit", "-q", "-m", "chore: base")
    base = git("rev-parse", "HEAD")
    (repo / "a.txt").write_text("b\n")
    git("commit", "-q", "-am", "fix(a): b")
    head = git("rev-parse", "HEAD")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update({"REPO": "o/r", "TITLE": "fix(a): b", "BODY": BODY, "BASE": base, "HEAD": head, "FLOOR": "low", "REASONS": "why", "PR": "",
                "PROFILE": "general", "CENTRAL": str(ROOT), "WORK": str(tmp_path / "work"), "OUT": str(tmp_path / "brief.md")})
    ran = subprocess.run(["bash", str(ROOT / "scripts" / "review-brief.sh")], cwd=repo, capture_output=True, text=True, env=env)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    brief = (tmp_path / "brief.md").read_text(encoding="utf-8")
    assert "history, not a claim about the code" in rule(brief)


# C4

def test_c4_pr135_bullets_2_and_5_superseded_pass_c1():
    ap = autopilot()
    body = (ROOT / "tests" / "workflows" / "fixtures" / "supersede" / "pr135.md").read_text(encoding="utf-8")
    before = log(body)
    assert len(before) == 6 and "copied" in before[1] and "copied" in before[4]
    once, why = ap.supersede_decision(body, 2, "The go-back proposal is no longer copied: the earlier stage reads it where it was written.", DAY)
    assert why == ""
    twice, why = ap.supersede_decision(once, 5, "The approval is no longer copied: the stage run again reads it on the proposal.", DAY)
    assert why == ""
    after = log(twice)
    assert after[1] == f"- ~~{before[1][2:]}~~ (superseded by line 7, {DAY})"
    assert after[4] == f"- ~~{before[4][2:]}~~ (superseded by line 8, {DAY})"
    assert after[6] == f"- {DAY}: Supersedes line 2: The go-back proposal is no longer copied: the earlier stage reads it where it was written."
    assert after[7] == f"- {DAY}: Supersedes line 5: The approval is no longer copied: the stage run again reads it on the proposal."
    assert [after[i] for i in (0, 2, 3, 5)] == [before[i] for i in (0, 2, 3, 5)] and len(after) == 8
    # Everything else in the description is unchanged, byte for byte.
    assert twice.replace("\n".join(after), "") == body.replace("\n".join(before), "")
    assert ap.boxes(twice) == ap.boxes(body) and "Closes #128." in twice
