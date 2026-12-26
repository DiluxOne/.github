"""#1759: the second review of a later head reads the second review's own
earlier answers on the pull request (C3).

Runs the step "The second brief" of claude-review.yml's `second-review` job
(the one that builds second-brief.md) at a new head of a pull request that
already carries the bot's second review of an earlier head, and asserts that
the brief the second reviewer reads carries that earlier answer.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BOT = "dilux-bot"
EARLIER = "EARLIER-ANSWER-7731: the family job is asked by the issue"

GH = f"""#!{sys.executable}
import json, subprocess, sys
args = sys.argv[1:]
with open({{LOG!r}}, "a") as f:
    f.write(" ".join(args) + "\\n")
data = []
joined = " ".join(args)
if args[:2] == ["pr", "view"]:
    data = {{"closingIssuesReferences": [{{"number": 42}}]}}
elif args[:2] == ["issue", "view"]:
    data = {{"body": "### Problem\\n\\nThe issue's sealed text.\\n", "comments": []}}
elif args[:1] == ["api"] and "/issues/7/comments" in joined:
    data = json.load(open({{COMMENTS!r}}))
if "--jq" in args:
    q = args[args.index("--jq") + 1]
    sys.stdout.write(subprocess.run(["jq", "-r", q], input=json.dumps(data), capture_output=True, text=True).stdout)
else:
    print(json.dumps(data))
"""


def step(workflow, job, ident):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))
    return next(s for s in wf["jobs"][job]["steps"] if s.get("id") == ident)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def test_the_second_brief_of_a_new_head_carries_the_earlier_second_review(tmp_path):
    s = step("claude-review.yml", "second-review", "second-brief")

    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "commit.gpgsign", "false")
    (repo / "ci.yml").write_text("jobs: {}\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: base")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "ci.yml").write_text("jobs: {a: {}}\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "fix: change")
    head = git(repo, "rev-parse", "HEAD")

    # the central checkout the step reads its scripts and policy from
    central = repo / ".dx-central"
    central.mkdir()
    for name in ("scripts", "policy"):
        (central / name).symlink_to(ROOT / name, target_is_directory=True)

    record = {"sha": "a" * 40, "blocking": False, "proves": {"access": False, "no-way-back": False},
              "tests": {"access": [], "no-way-back": []}, "widens": [],
              "asked": {"Widens: ci.yml: a new family job": "yes"}, "summary": EARLIER}
    body = ("<!-- dx-second-review -->\n### Second review · does not block\n\n" + EARLIER
            + "\n<!-- dx-second-review-record " + json.dumps(record, separators=(",", ":")) + " -->\n")
    comments = tmp_path / "comments.json"
    comments.write_text(json.dumps([{"user": {"login": BOT}, "body": body, "created_at": "2026-12-26T15:58:00Z"}]),
                        encoding="utf-8")
    log = tmp_path / "gh.log"
    stubs = tmp_path / "bin"
    stubs.mkdir()
    gh = stubs / "gh"
    gh.write_text(GH.replace("{LOG!r}", repr(str(log))).replace("{COMMENTS!r}", repr(str(comments))),
                  encoding="utf-8")
    gh.chmod(0o755)

    runner_temp = tmp_path / "runner"
    runner_temp.mkdir()
    env = {**{k: v for k, v in os.environ.items() if k not in ("GITHUB_OUTPUT", "RUNNER_TEMP")},
           "PATH": f"{stubs}:{os.environ['PATH']}", "HOME": str(tmp_path),
           "GITHUB_REPOSITORY": "Acme/widget", "GITHUB_OUTPUT": str(tmp_path / "out"),
           "RUNNER_TEMP": str(runner_temp), "GH_TOKEN": "x", "PR": "7", "BASE": base, "HEAD": head,
           "DX_BOT_LOGIN": BOT}
    done = subprocess.run(["bash", "-c", s["run"]], env=env, cwd=repo, capture_output=True, text=True)

    assert done.returncode == 0, done.stdout + done.stderr
    brief = (central / "second-brief.md").read_text(encoding="utf-8")
    assert "The issue's sealed text." in brief  # the step ran and built the brief
    assert EARLIER in brief
