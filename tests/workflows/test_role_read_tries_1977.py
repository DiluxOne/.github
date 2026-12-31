"""#1977: a person's role is read up to 3 times, and a read GitHub did not
answer is never "has no access". Each test is one criterion: the real
deciders.py (and the real accept-guard.sh), with a fake `gh`."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# The fake gh: it writes each call to $GH_DIR/calls (a JSON line), and answers
# a permission read from $GH_DIR/answers.json, {login: [[exit, stdout,
# stderr], …]}: one for each read of that login, the last one again after it.
FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
here, args = os.environ["GH_DIR"], sys.argv[1:]
calls = os.path.join(here, "calls")
seen = [json.loads(l)["args"] for l in open(calls)] if os.path.exists(calls) else []
with open(calls, "a") as fh:
    fh.write(json.dumps({"args": args, "tries": os.environ.get("DX_SERVER_TRIES")}) + "\n")
if args[:2] == ["api", "-i"] and args[2].endswith("/permission"):
    answers = json.load(open(os.path.join(here, "answers.json")))[args[2].split("/")[-2]]
    code, out, err = answers[min(seen.count(args), len(answers) - 1)]
    sys.stdout.write(out)
    sys.stderr.write(err)
    sys.exit(code)
if args[:2] in (["issue", "edit"], ["issue", "comment"]):
    sys.exit(0)
sys.exit("unexpected gh call: " + " ".join(args))
"""


def ok(body):
    return [0, f"HTTP/2.0 200 OK\r\ncontent-type: application/json\r\n\r\n{body}", ""]


def role(name):
    return ok(json.dumps({"permission": "read", "role_name": name}))


def failed(line, headers=""):
    return [1, f"HTTP/2.0 {line}\r\n{headers}\r\n<html>{line}</html>", f"gh: HTTP {line[:3]}\n"]


BAD = failed("502 Bad Gateway")


def run(tmp_path, args, answers, stdin="", **env):
    """(the finished process, the permission reads, every other gh call) of
    ARGS with ANSWERS, {login: its reads' answers}."""
    where = tmp_path / f"run-{len(list(tmp_path.iterdir()))}"
    where.mkdir()
    (where / "gh").write_text(FAKE_GH)
    (where / "gh").chmod(0o755)
    (where / "answers.json").write_text(json.dumps(answers))
    (where / "org.yml").write_text("who-decides: writers\n")
    (where / "repos.yml").write_text("{}\n")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DX_", "DECIDERS_"))}
    clean.update(PATH=f"{where}:{os.environ['PATH']}", GH_DIR=str(where), GH_TOKEN="x", GITHUB_REPOSITORY="o/r", NUMBER="7",
                 DX_ORG_YML=str(where / "org.yml"), DX_REPOS_YML=str(where / "repos.yml"), DX_SERVER_BACKOFF="0", **env)
    ran = subprocess.run(args, input=stdin, capture_output=True, text=True, env=clean, cwd=ROOT, timeout=60)
    calls = [json.loads(l) for l in (where / "calls").read_text().splitlines()] if (where / "calls").exists() else []
    reads = [c for c in calls if c["args"][-1].endswith("/permission")]
    return ran, reads, [c["args"] for c in calls if c not in reads]


def deciders(tmp_path, args, answers, **more):
    return run(tmp_path, [sys.executable, str(ROOT / "scripts" / "deciders.py"), *args], answers, **more)


def may(tmp_path, *answers):
    """`deciders.py may accepted ana`, her reads answered by ANSWERS."""
    ran, reads, _ = deciders(tmp_path, ["may", "accepted", "ana"], {"ana": answers})
    return ran, len(reads)


def test_c1_a_read_that_answers_after_a_502_says_the_person_may(tmp_path):
    # tests/repro/test_issue_1977.py holds one 502; two leave a third try.
    for failures in (1, 2):
        ran, reads = may(tmp_path, *[BAD] * failures, role("admin"))
        assert ran.returncode == 0, (failures, ran.stdout, ran.stderr)
        assert "@ana may add `accepted` (admin" in ran.stdout
        assert reads == failures + 1
        assert ran.stderr.count("::warning::") == failures, ran.stderr
