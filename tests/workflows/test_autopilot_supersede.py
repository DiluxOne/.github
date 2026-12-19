"""#1324: the autopilot supersedes a Decisions line of its own.

A Decisions line a later round made false is struck through, with a
pointer to the new dated line that replaces it (`autopilot.py supersede N
TEXT`, built on `supersede_decision`): the log keeps its history and says
what holds now, and nothing else in the description changes."""
import importlib.util
import json
import os
import subprocess

from steps import ROOT

DAY = "2026-12-18"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_1324", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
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
    return body.split("## 🧭 Decisions", 1)[1].split("\n## ", 1)[0].strip().split("\n")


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
