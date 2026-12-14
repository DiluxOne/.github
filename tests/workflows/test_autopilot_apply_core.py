"""#1177 C6: a diff that touches a core file its Spec does not list is
checked against the core lock before the pull request may go ready.

autopilot.yml's `apply`, step "The agent's commits and intents", run as the
runner runs it on a real git branch: the agent's commit changes
`.github/workflows/release-lane.yml`, which the issue's Spec does not list,
while an older open autopilot pull request (#12) already changes it. The
commits are pushed, the pull request stays a draft (the agent's `ready` is
not applied), the issue's board gets `core_files`, and the end rule then
writes `core_wait` naming #12 and a comment that names the file."""
import json
import os
import re
import subprocess
from pathlib import Path
from unittest import mock

try:
    import steps  # tests/workflows/steps.py: it runs a workflow's step with stubs
except ModuleNotFoundError:  # Test first's base has no steps.py (#845): there each call to it fails an assertion
    steps = mock.Mock(**{f"{n}.side_effect": AssertionError("tests/workflows/steps.py is missing") for n in ("evaluate", "run", "step", "workflow")})

ROOT = Path(__file__).resolve().parents[2]
REAL = str(ROOT / "scripts" / "autopilot.py")
BRANCH = "feat/9-the-change"
UNDECLARED = ".github/workflows/release-lane.yml"

# The central scripts stood in, but for core-diff, which is the real one
# (its board through scripts/receipts.py's fixture): each call is logged.
CENTRAL = """import json, os, runpy, sys
cmd = sys.argv[1:]
open(os.environ["DX_CALLS"], "a").write(json.dumps([os.path.basename(sys.argv[0])] + cmd) + "\\n")
if cmd[:1] == ["core-diff"]:
    sys.argv = [REAL] + cmd
    runpy.run_path(REAL, run_name="__main__")
elif cmd[:1] == ["workflows-patch"]:
    print("none")
elif cmd[:1] == ["ready-goes"]:
    sys.exit(0)
def describe_body():
    pass
"""

BODY = ("### Problem\n\nx\n\n### Spec: approach\n\ny\n\n### Spec: files\n\n- `scripts/autopilot.py`\n- `docs/workflows.md`\n\n"
        "### Spec: tests\n\n- C1 -> tests/workflows/test_x.py\n")


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@e", GIT_CONFIG_GLOBAL="/dev/null")).stdout.strip()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def world(tmp_path):
    """origin with main and BRANCH (its draft, #20, already changes
    scripts/autopilot.py, as its Spec says), and the agent's bundle: one
    commit on BRANCH that also changes UNDECLARED."""
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    git(work, "config", "commit.gpgsign", "false")
    write(work / "scripts/autopilot.py", "a\n")
    write(work / UNDECLARED, "b\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "main")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "-q", "origin", "main")
    git(work, "checkout", "-q", "-b", BRANCH)
    write(work / "scripts/autopilot.py", "a2\n")
    git(work, "commit", "-q", "-am", "the Spec's change")
    git(work, "push", "-q", "origin", BRANCH)
    start = git(work, "rev-parse", "HEAD")
    write(work / UNDECLARED, "b2\n")
    git(work, "commit", "-q", "-am", "the agent's change (C1)")
    (work / ".dx-out").mkdir()
    git(work, "bundle", "create", "-q", ".dx-out/work.bundle", "HEAD", BRANCH)
    git(work, "reset", "-q", "--hard", start)
    git(work, "fetch", "-q", "origin")
    write(work / ".dx-out/outbox.jsonl", json.dumps({"intent": "ready"}) + "\n")
    write(work / ".git/info/exclude", "/.dx-central/\n/.dx-out/\n")
    (tmp_path / "body.md").write_text(BODY)
    others = [{"number": 12, "author": {"login": "app/dilux-bot"}, "files": [{"path": UNDECLARED}], "closingIssuesReferences": [{"number": 4}]},
              {"number": 20, "author": {"login": "app/dilux-bot"}, "files": [{"path": "scripts/autopilot.py"}], "closingIssuesReferences": [{"number": 9}]}]
    (tmp_path / "prs.json").write_text(json.dumps(others))
    return start


def gh(tmp_path):
    return ('case "$*" in\n'
            """  "pr view 20 --repo o/r --json isDraft") echo '{"isDraft": true}' ;;\n"""
            f'  "issue view 9 --repo o/r --json body") jq -Rs "{{body: .}}" {tmp_path / "body.md"} ;;\n'
            f'  "pr list"*) cat {tmp_path / "prs.json"} ;;\n'
            "  *'--json comments'*) echo '{\"comments\": []}' ;;\n"
            "esac\n")


def board(fx, number):
    path = fx / "comments" / str(number) / "board.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = re.search(r"<!-- dx-state v1 (.*?) -->", text, re.S)
    data = json.loads(m.group(1)) if m else {}
    data.pop("sha256", None)
    return data


def applied(tmp_path):
    start = world(tmp_path)
    fx = tmp_path / "fx"
    fx.mkdir()
    s = steps.step("autopilot.yml", "applied", job="apply")
    ran = steps.run(s, tmp_path, central=False, files={".dx-central/scripts/autopilot.py": f"REAL = {REAL!r}\n" + CENTRAL},
                    stubs={"gh": gh(tmp_path), "sleep": ""},
                    env={"GH_TOKEN": "t", "NUMBER": "9", "PR": "20", "BRANCH": BRANCH, "ENGINE": "true", "REWORD_OK": "false",
                         "START": start, "DEFAULT": "main", "PREPR": "", "REPO_AUTONOMY": "", "RECEIPTS_FIXTURE": str(fx),
                         "DX_BOT_LOGIN": "dilux-bot[bot]", "DX_BOT_ID": "1", "DX_BOT_APP": "dilux-bot"})
    return ran, fx


def central(ran):
    return [c[1:] for c in ran.calls if c[0] == "autopilot.py"]


def test_c6_the_commits_are_pushed_and_the_pull_request_stays_a_draft(tmp_path):
    ran, fx = applied(tmp_path)
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = central(ran)
    assert ["push"] in calls, calls
    # Never held back for the ready commit, and the agent's `ready` is not applied.
    assert ["ready-goes", ".dx-out/outbox.jsonl"] not in calls
    assert ["apply", ".dx-out/outbox.jsonl", "-describe,ready"] in calls, calls
    assert "#20's diff touches the core #12 already changes: it stays a draft." in ran.stdout
    # The diff's files reach the check, the Spec's with them.
    assert any(c[:1] == ["core-diff"] for c in calls)
    assert ran.output.get("core") == "12" and ran.output.get("core_files") == UNDECLARED, ran.output
    assert board(fx, 9).get("core_files") == [UNDECLARED]


def test_c6_the_end_rule_writes_core_wait_naming_that_pull_request(tmp_path):
    end = steps.step("autopilot.yml", "end", job="apply")
    assert end["env"]["CORE"] == "${{ needs.draft.outputs.core || steps.applied.outputs.core }}"
    assert end["env"]["CORE_FILES"] == "${{ steps.applied.outputs.core_files }}"
    ran, fx = applied(tmp_path)
    assert ran.code == 0, ran.stdout + ran.stderr
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="9", PR="20", MODE="continue", CORE=ran.output["core"],
               CORE_FILES=ran.output["core_files"], RECEIPTS_FIXTURE=str(fx), PATH=f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
               DX_CALLS=str(tmp_path / "end-calls.jsonl"), GITHUB_OUTPUT=str(tmp_path / "end-output"))
    env.pop("DX_IO", None)
    done = subprocess.run(["python3", REAL, "end"], env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "verdict=core" in (tmp_path / "end-output").read_text()
    st = board(fx, 9)
    assert st.get("core_wait") == 12, st
    said = [json.loads(line) for line in (tmp_path / "end-calls.jsonl").read_text().splitlines()]
    bodies = [c[c.index("--body") + 1] for c in said if c[1:3] == ["issue", "comment"]]
    assert len(bodies) == 1 and f"`{UNDECLARED}`" in bodies[0] and "#12" in bodies[0], bodies


def test_c6_a_diff_within_its_spec_goes_on_as_before(tmp_path):
    world(tmp_path)
    (tmp_path / "body.md").write_text(BODY.replace("- `docs/workflows.md`", f"- `{UNDECLARED}`"))
    # #12 is newer than this draft: an open draft waits only on an older one.
    prs = json.loads((tmp_path / "prs.json").read_text())
    prs[0]["number"] = 30
    (tmp_path / "prs.json").write_text(json.dumps(prs))
    fx = tmp_path / "fx"
    fx.mkdir()
    s = steps.step("autopilot.yml", "applied", job="apply")
    start = subprocess.run(["git", "rev-parse", f"origin/{BRANCH}"], cwd=tmp_path / "work", capture_output=True, text=True).stdout.strip()
    ran = steps.run(s, tmp_path, central=False, files={".dx-central/scripts/autopilot.py": f"REAL = {REAL!r}\n" + CENTRAL},
                    stubs={"gh": gh(tmp_path), "sleep": ""},
                    env={"GH_TOKEN": "t", "NUMBER": "9", "PR": "20", "BRANCH": BRANCH, "ENGINE": "true", "REWORD_OK": "false",
                         "START": start, "DEFAULT": "main", "PREPR": "", "REPO_AUTONOMY": "", "RECEIPTS_FIXTURE": str(fx),
                         "DX_BOT_LOGIN": "dilux-bot[bot]", "DX_BOT_ID": "1", "DX_BOT_APP": "dilux-bot"})
    assert ran.code == 0, ran.stdout + ran.stderr
    calls = central(ran)
    assert ["ready-goes", ".dx-out/outbox.jsonl"] in calls and "core" not in ran.output, (calls, ran.output)
    assert ["apply", ".dx-out/outbox.jsonl", "-describe,ready"] not in calls


def end_with_core(tmp_path, comments, **extra):
    """autopilot.py end for #9 with CORE=#12 on its draft #20, whose
    conversation is COMMENTS: the board afterwards and the step's output."""
    fx = tmp_path / "fx"
    fx.mkdir(parents=True, exist_ok=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (tmp_path / "comments.json").write_text(json.dumps({"comments": comments}))
    (bin_dir / "gh").write_text(f"#!/bin/bash\ncase \"$*\" in\n  \"pr view 20 --repo o/r --json comments\") cat {tmp_path / 'comments.json'} ;;\n"
                                "  *'--json comments'*) echo '{\"comments\": []}' ;;\n  *) echo '{}' ;;\nesac\n")
    (bin_dir / "gh").chmod(0o755)
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="9", PR="20", MODE="continue", CORE="#12", STARTED="2026-12-14T10:00:00Z",
               RECEIPTS_FIXTURE=str(fx), PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", GITHUB_OUTPUT=str(tmp_path / "out"), **extra)
    env.pop("DX_IO", None)
    (tmp_path / "out").write_text("")
    subprocess.run(["python3", REAL, "end"], env=env, capture_output=True, text=True, timeout=120)
    return board(fx, 9), (tmp_path / "out").read_text()


def test_c6_a_question_the_agent_asked_is_never_hidden_behind_the_core_wait(tmp_path):
    ask = json.loads(subprocess.run(["python3", "-c", f"import runpy; m = runpy.run_path({REAL!r}); print(__import__('json').dumps(m['ASK']))"],
                                    capture_output=True, text=True).stdout)
    asked = [{"body": ask + " 1. this, 2. that", "author": {"login": "app/dilux-bot"}, "createdAt": "2026-12-14T10:05:00Z"}]
    st, out = end_with_core(tmp_path / "asked", asked)
    assert "core_wait" not in st and "verdict=core" not in out, (st, out)
    # A `make pre-pr` that failed is the run's to report too.
    st, out = end_with_core(tmp_path / "prepr", [], CORE_PREPR="fail")
    assert "core_wait" not in st and "verdict=core" not in out, (st, out)
    # With neither, it waits on the core.
    st, out = end_with_core(tmp_path / "plain", [])
    assert st.get("core_wait") == 12 and "verdict=core" in out, (st, out)


def test_c6_an_unread_check_never_lets_the_end_mark_it_ready(tmp_path):
    start = world(tmp_path)
    s = steps.step("autopilot.yml", "applied", job="apply")
    broken = CENTRAL.replace('if cmd[:1] == ["core-diff"]:', 'if cmd[:1] == ["core-diff"]:\n    sys.exit(1)')
    ran = steps.run(s, tmp_path, central=False, files={".dx-central/scripts/autopilot.py": f"REAL = {REAL!r}\n" + broken},
                    stubs={"gh": gh(tmp_path), "sleep": ""},
                    env={"GH_TOKEN": "t", "NUMBER": "9", "PR": "20", "BRANCH": BRANCH, "ENGINE": "true", "REWORD_OK": "false",
                         "START": start, "DEFAULT": "main", "PREPR": "", "REPO_AUTONOMY": "", "DX_BOT_LOGIN": "dilux-bot[bot]", "DX_BOT_ID": "1"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output.get("core_unread") == "true" and "core" not in ran.output, ran.output
    assert ["apply", ".dx-out/outbox.jsonl", "-describe,ready"] in central(ran)
    end = steps.step("autopilot.yml", "end", job="apply")
    assert end["env"]["CORE_PREPR"] == "${{ needs.verify.result != 'skipped' && (needs.verify.outputs.verdict || 'lost') || '' }}"
    assert end["env"]["PREPR_PASSED"].startswith("${{ steps.applied.outputs.core_unread != 'true' && ")


def test_c6_the_sweep_never_counts_the_issues_own_draft_as_another(tmp_path):
    """A waiter whose draft's undeclared files are none (`core_files` empty)
    still finds its own pull request, the one that closes it, and waits only
    on an older one."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prs = [{"number": 20, "author": {"login": "app/dilux-bot"}, "files": [{"path": "scripts/autopilot.py"}], "closingIssuesReferences": [{"number": 9}]},
           {"number": 30, "author": {"login": "app/dilux-bot"}, "files": [{"path": "scripts/autopilot.py"}], "closingIssuesReferences": [{"number": 4}]}]
    (tmp_path / "prs.json").write_text(json.dumps(prs))
    (bin_dir / "gh").write_text(f"#!/bin/bash\ncat {tmp_path / 'prs.json'}\n")
    (bin_dir / "gh").chmod(0o755)
    (tmp_path / "body.md").write_text(BODY)
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="9", BODY=str(tmp_path / "body.md"), FILES="",
               PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    env.pop("PR", None)
    done = subprocess.run(["python3", REAL, "core-wait"], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.strip() == "", done.stdout + done.stderr


def test_c6_a_failed_make_pre_pr_on_a_draft_held_on_the_core_still_gets_its_fix_round(tmp_path):
    """The `ready` held back for the core still says that `make pre-pr`
    failed after the agent's step (`prepr`), so the end rule runs its free
    fix round instead of a silent end."""
    out = tmp_path / "out"
    out.write_text("")
    box = tmp_path / "outbox.jsonl"
    box.write_text(json.dumps({"kind": "ready", "text": "How I tested it: make pre-pr.", "deferred": True}) + "\n")
    env = dict(os.environ, GITHUB_REPOSITORY="o/r", NUMBER="9", PR="20", PREPR="fail", CORE_HELD="true", GITHUB_OUTPUT=str(out))
    done = subprocess.run(["python3", REAL, "apply", str(box), "-describe,ready"], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "prepr=fail" in out.read_text()
    # Not held for the core (a workflow patch waits), it says nothing, as before.
    out.write_text("")
    env["CORE_HELD"] = "false"
    subprocess.run(["python3", REAL, "apply", str(box), "-describe,ready"], env=env, capture_output=True, text=True, timeout=60)
    assert "prepr=" not in out.read_text()
    run = steps.step("autopilot.yml", "applied", job="apply")["run"]
    assert 'CORE_HELD=$held python3 .dx-central/scripts/autopilot.py apply .dx-out/outbox.jsonl -describe,ready' in run
