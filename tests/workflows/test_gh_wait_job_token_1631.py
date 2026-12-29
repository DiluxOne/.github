"""#1631: scripts/gh-wait.sh made every call with dilux-bot's token, and on
2026-12-24 that budget ran out twice in two hours: every repository stopped
at once. A job's reads of its own repository now use the job's own token
(github.token, from the file `--install` wrote), and everything else stays
with dilux-bot's. Each test is one criterion."""
import os
import stat
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "scripts" / "gh-wait.sh"

OWN = "DiluxOne/Own"
JOB = "ghs_JOBTOKEN_1631_job_value"
BOT = "ghs_BOTTOKEN_1631_bot_value"
SHA = "0123456789abcdef0123456789abcdef01234567"

# A fake gh: each call's GH_TOKEN, one line in $T/tokens (its arguments in
# $T/calls). The
# job's token answers JOB_ERR (on stderr, exit 1) for its first JOB_FAILS
# calls when JOB_ERR is set; dilux-bot's answers BOT_ERR for its first
# BOT_FAILS calls the same way. `api rate_limit` (free) is not recorded.
FAKE = r"""#!/usr/bin/env bash
if [ "$1 $2" = "api rate_limit" ]; then
  echo "{\"resources\": {\"core\": {\"remaining\": 7, \"limit\": 9, \"reset\": ${RESET:-1}}}}"; exit 0
fi
printf '%s\n' "$GH_TOKEN" >> "$T/tokens"
printf '%s\n' "$*" >> "$T/calls"
if [ "$GH_TOKEN" = "$JOB" ] && [ -n "${JOB_ERR:-}" ]; then
  n=$(cat "$T/jn" 2>/dev/null || echo 0); echo $((n + 1)) > "$T/jn"
  if [ "$n" -lt "${JOB_FAILS:-99}" ]; then printf '%b\n' "$JOB_ERR" >&2; exit 1; fi
fi
if [ "$GH_TOKEN" = "$BOT" ] && [ -n "${BOT_ERR:-}" ]; then
  n=$(cat "$T/bn" 2>/dev/null || echo 0); echo $((n + 1)) > "$T/bn"
  if [ "$n" -lt "${BOT_FAILS:-99}" ]; then printf '%b\n' "$BOT_ERR" >&2; exit 1; fi
fi
echo ok
"""


def setup(tmp_path, job=True):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "gh").write_text(FAKE)
    (bin_dir / "gh").chmod(0o755)
    (tmp_path / "state").mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("DX_", "GITHUB_", "GH_", "JOB", "BOT"))}
    env.update({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "T": str(tmp_path),
                "JOB": JOB, "BOT": BOT, "GH_TOKEN": BOT, "GITHUB_REPOSITORY": OWN,
                "DX_RATE_STATE": str(tmp_path / "state"), "DX_RATE_SLACK": "0",
                "DX_SERVER_BACKOFF": "0", "DX_RATE_BACKOFF": "1"})
    if job:
        token = tmp_path / "job-token"
        token.write_text(JOB)
        token.chmod(0o600)
        env["DX_JOB_TOKEN_FILE"] = str(token)
    return env


def gh(tmp_path, *args, env, stdin=None, **extra):
    (tmp_path / "tokens").unlink(missing_ok=True)
    ran = subprocess.run(["bash", str(WRAPPER), *args], input=stdin, capture_output=True, text=True,
                         env={**env, **extra}, timeout=60)
    tokens = tmp_path / "tokens"
    return ran, tokens.read_text().splitlines() if tokens.exists() else []


def token_of(tmp_path, *args, env, **extra):
    ran, tokens = gh(tmp_path, *args, env=env, **extra)
    assert ran.returncode == 0, ran.stderr
    assert len(tokens) == 1, tokens
    return tokens[0]


def test_c1_a_read_of_its_own_repository_uses_the_jobs_token(tmp_path):
    env = setup(tmp_path)
    for args in (["api", f"repos/{OWN}/issues/1/comments"],
                 ["api", f"/repos/{OWN.lower()}/pulls/3/files?per_page=100", "--paginate"],
                 ["pr", "view", "2", "--repo", OWN, "--json", "title"],
                 ["issue", "view", "4", "-R", OWN],
                 ["issue", "list", "--repo", OWN, "--label", "accepted"],
                 ["pr", "diff", "2", "--repo", OWN],
                 ["api", f"repos/{OWN}/commits/{SHA}/check-runs"],
                 ["api", f"repos/{OWN}/commits/{SHA}/status"],
                 ["api", "-X", "GET", f"repos/{OWN}/check-suites/9"],
                 ["api", f"repos/{OWN}/actions/runs/9/jobs"],
                 ["run", "list", "-R", OWN, "--workflow", "ci.yml"]):
        assert token_of(tmp_path, *args, env=env) == JOB, args
    # GH_REPO names the repository as --repo does.
    assert token_of(tmp_path, "pr", "view", "2", env=env, GH_REPO=OWN) == JOB


BOT_CALLS = (["issue", "edit", "5", "--repo", OWN, "--add-label", "x"],
             ["issue", "comment", "5", "--repo", OWN, "--body", "x"],
             ["api", "-X", "PATCH", f"repos/{OWN}/issues/5", "-f", "state=closed"],
             ["api", f"repos/{OWN}/issues/5/labels", "-f", "labels[]=x"],
             ["api", "-X", "GET", "search/issues", "-f", f"q=repo:{OWN}"],
             ["api", "graphql", "-f", "query=query{viewer{login}}"],
             ["api", f"repos/Other/Repo/issues/1"],
             ["api", f"repos/{OWN}/contents/x"],
             ["api", f"repos/{OWN}/git/ref/heads/main"],
             ["api", f"repos/{OWN}/collaborators/x/permission"],
             ["api", f"repos/{OWN}"],
             ["pr", "view", "2"],
             ["pr", "view", "2", "--repo", "Other/Repo"],
             ["pr", "status", "--repo", OWN],
             ["search", "issues", "x"])


def test_c2_a_write_or_another_target_uses_dilux_bots_token(tmp_path):
    env = setup(tmp_path)
    for args in BOT_CALLS:
        assert token_of(tmp_path, *args, env=env) == BOT, args
    # A write the caller calls idempotent is still a write.
    assert token_of(tmp_path, *BOT_CALLS[0], env=env, DX_SERVER_RETRY_WRITES="1") == BOT
    # GH_REPO elsewhere: not its own repository.
    assert token_of(tmp_path, "pr", "view", "2", env=env, GH_REPO="Other/Repo") == BOT


def test_c2_with_no_job_token_every_call_runs_as_today(tmp_path):
    env = setup(tmp_path, job=False)
    for args in (*BOT_CALLS, ["api", f"repos/{OWN}/issues/1/comments"], ["pr", "view", "2", "--repo", OWN]):
        assert token_of(tmp_path, *args, env=env) == BOT, args
    assert not (tmp_path / "state" / "calls-job").exists()
    # A job token that is the step's own GH_TOKEN: one call, nothing changes.
    env = setup(tmp_path)
    (tmp_path / "job-token").write_text(BOT)
    assert token_of(tmp_path, "pr", "view", "2", "--repo", OWN, env=env) == BOT
    # A job with no state kept (no --install) cannot keep C4: dilux-bot's.
    env = setup(tmp_path)
    del env["DX_RATE_STATE"]
    assert token_of(tmp_path, "pr", "view", "2", "--repo", OWN, env=env) == BOT


PULLS = ["pr", "view", "2", "--repo", OWN]
CHECKS = ["api", f"repos/{OWN}/commits/{SHA}/check-runs"]


def test_c3_a_refused_read_is_made_again_with_dilux_bots_token(tmp_path):
    for i, (err, why, kind_only) in enumerate((
            ("gh: Bad credentials (HTTP 401)", "401", False),
            ("gh: Resource not accessible by integration (HTTP 403)", "403 not accessible", True),
            ("gh: API rate limit exceeded for installation ID 1 (HTTP 403)", "rate limit", False),
            ("gh: You have exceeded a secondary rate limit (HTTP 403)", "rate limit", False))):
        d = tmp_path / str(i)
        d.mkdir()
        env = setup(d)
        started = time.time()
        ran, tokens = gh(d, *PULLS, env=env, JOB_ERR=err)
        assert (ran.returncode, ran.stdout, tokens) == (0, "ok\n", [JOB, BOT]), (err, ran.stderr)
        assert time.time() - started < 5, "no wait: dilux-bot's token reads at once"
        assert (f"gh: the job's token could not read `gh pr view…` ({why}): "
                "read again with the step's token.") in ran.stderr
        assert err not in ran.stderr, "the job's refusal is not gh's answer"
        # Not used again: for that kind of resource after a 403, for every
        # read after a 401 or a rate limit.
        assert token_of(d, *PULLS, env=env, JOB_ERR=err) == BOT
        assert token_of(d, *CHECKS, env=env) == (JOB if kind_only else BOT), err


def test_c3_a_404_falls_back_and_a_5xx_is_retried_with_the_jobs_token(tmp_path):
    # #1862: a private repository answers the job's token a 404 where it
    # cannot see the resource: read again with the step's token, the job's
    # token off for that kind only. The step's own 404 is gh's answer.
    env = setup(tmp_path)
    ran, tokens = gh(tmp_path, *PULLS, env=env, JOB_ERR="gh: Not Found (HTTP 404)")
    assert (ran.returncode, ran.stdout, tokens) == (0, "ok\n", [JOB, BOT]), ran.stderr
    assert ("gh: the job's token could not read `gh pr view…` (404 not found): "
            "read again with the step's token.") in ran.stderr
    assert token_of(tmp_path, *CHECKS, env=env) == JOB
    ran, tokens = gh(tmp_path, *PULLS, env=env, BOT_ERR="gh: Not Found (HTTP 404)")
    assert (ran.returncode, tokens) == (1, [BOT]), ran.stderr
    assert "gh: Not Found (HTTP 404)" in ran.stderr
    # A fresh job: the job's token is on again for pull requests.
    tmp_path = tmp_path / "fresh"
    tmp_path.mkdir()
    env = setup(tmp_path)
    ran, tokens = gh(tmp_path, *PULLS, env=env, JOB_ERR="gh: Server Error (HTTP 502)", JOB_FAILS="1")
    assert (ran.returncode, tokens) == (0, [JOB, JOB]), ran.stderr
    assert "could not read" not in ran.stderr
    # A 403 that is no "not accessible" (a forbidden thing) is gh's own.
    (tmp_path / "jn").unlink()
    ran, tokens = gh(tmp_path, *PULLS, env=env, JOB_ERR="gh: Must have admin rights (HTTP 403)")
    assert (ran.returncode, tokens) == (1, [JOB]), ran.stderr


def test_c4_after_a_write_the_same_object_is_read_with_dilux_bots_token(tmp_path):
    env = setup(tmp_path)
    assert token_of(tmp_path, "issue", "comment", "5", "--repo", OWN, "--body", "x", env=env) == BOT
    for args in (["api", f"repos/{OWN}/issues/5"], ["api", f"repos/{OWN}/issues/5/comments"],
                 ["api", f"repos/{OWN}/pulls/5/reviews"], ["pr", "view", "5", "--repo", OWN],
                 ["issue", "view", f"https://github.com/{OWN}/issues/5"]):
        assert token_of(tmp_path, *args, env=env) == BOT, args
    assert token_of(tmp_path, "api", f"repos/{OWN}/issues/6", env=env) == JOB
    assert token_of(tmp_path, "pr", "view", "6", "--repo", OWN, env=env) == JOB
    # A list may hold the object written: dilux-bot's. Checks and runs are no
    # issue or pull request.
    assert token_of(tmp_path, "issue", "list", "--repo", OWN, env=env) == BOT
    assert token_of(tmp_path, *CHECKS, env=env) == JOB
    # A write through the API names its object the same way.
    assert token_of(tmp_path, "api", "-X", "POST", f"repos/{OWN}/pulls/6/requested_reviewers",
                    "-f", "reviewers[]=x", env=env) == BOT
    assert token_of(tmp_path, "api", f"repos/{OWN}/issues/6", env=env) == BOT
    assert token_of(tmp_path, "api", f"repos/{OWN}/issues/7", env=env) == JOB


def test_c4_a_write_whose_object_is_not_named_turns_every_issue_read_to_dilux_bot(tmp_path):
    for i, write in enumerate((["api", "-X", "PATCH", f"repos/{OWN}/issues/comments/99", "-f", "body=x"],
                               ["api", "graphql", "-f", "query=mutation{x}"],
                               ["issue", "create", "--repo", OWN, "--title", "x"],
                               ["issue", "comment", "--repo", OWN, "--body", "x"])):
        d = tmp_path / str(i)
        d.mkdir()
        env = setup(d)
        assert token_of(d, *write, env=env) == BOT
        for args in (["api", f"repos/{OWN}/issues/1"], ["pr", "view", "2", "--repo", OWN]):
            assert token_of(d, *args, env=env) == BOT, (write, args)
        assert token_of(d, *CHECKS, env=env) == JOB
    # A write elsewhere leaves the job's own objects to its token.
    d = tmp_path / "other"
    d.mkdir()
    env = setup(d)
    assert token_of(d, "issue", "comment", "5", "--repo", "Other/Repo", "--body", "x", env=env) == BOT
    assert token_of(d, "api", f"repos/{OWN}/issues/5", env=env) == JOB


def test_c6_no_token_in_the_log_and_the_job_token_in_its_own_file_alone(tmp_path):
    env = setup(tmp_path, job=False)
    for k in ("DX_RATE_STATE",):
        env.pop(k)
    temp = tmp_path / "temp"
    temp.mkdir()
    files = {n: tmp_path / n for n in ("path", "env", "summary")}
    env.update({"RUNNER_TEMP": str(temp), "GITHUB_PATH": str(files["path"]), "GITHUB_ENV": str(files["env"]),
                "GITHUB_STEP_SUMMARY": str(files["summary"])})
    ran = subprocess.run(["bash", str(WRAPPER), "--install", "15"], capture_output=True, text=True,
                         env={**env, "DX_JOB_TOKEN": JOB}, timeout=30)
    assert ran.returncode == 0, ran.stderr
    logs = [ran.stdout, ran.stderr]
    token = temp / "dx-gh" / "job-token"
    assert f"DX_JOB_TOKEN_FILE={token}" in files["env"].read_text().splitlines()
    assert token.read_text() == JOB and stat.S_IMODE(token.stat().st_mode) == 0o600
    for f in [*temp.rglob("*"), files["path"], files["env"]]:
        if f.is_file() and f != token:
            assert JOB not in f.read_text(errors="replace"), f
    # As the runner does: the later steps see what --install wrote.
    env.update(dict(l.split("=", 1) for l in files["env"].read_text().splitlines()))
    env["PATH"] = f"{files['path'].read_text().strip()}{os.pathsep}{env['PATH']}"
    steps = (
        # GitHub's 502 to the job's token: tried again with it.
        (PULLS, {"JOB_ERR": "gh: Server Error (HTTP 502)", "JOB_FAILS": "1"}, [JOB, JOB]),
        # A rate limit on dilux-bot's write: it waits and runs it again.
        (["issue", "comment", "8", "--repo", OWN, "--body", "x"],
         {"BOT_ERR": "gh: You have exceeded a secondary rate limit (HTTP 403)", "BOT_FAILS": "1"}, [BOT, BOT]),
        # The job's token refused: read again with dilux-bot's.
        (CHECKS, {"JOB_ERR": "gh: Bad credentials (HTTP 401)"}, [JOB, BOT]),
    )
    for args, extra, want in steps:
        for n in ("jn", "bn"):
            (tmp_path / n).unlink(missing_ok=True)
        ran, tokens = gh(tmp_path, *args, env=env, **extra)
        assert (ran.returncode, tokens) == (0, want), (args, ran.stderr)
        logs += [ran.stdout, ran.stderr]
    ran = subprocess.run(["gh", "--spent"], capture_output=True, text=True, env=env, timeout=30)
    assert ran.returncode == 0, ran.stderr
    summary = files["summary"].read_text()
    assert "this job ran 6 calls through gh" in summary and "3 of them with the job's own token" in summary, summary
    logs += [ran.stdout, ran.stderr, summary]
    for text in logs:
        assert JOB not in text and BOT not in text, text
        assert "JOBTOKEN" not in text and "BOTTOKEN" not in text, text


def test_c6_with_no_job_token_install_writes_no_token_file(tmp_path):
    temp = tmp_path / "temp"
    temp.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DX_", "GITHUB_"))}
    env.update({"RUNNER_TEMP": str(temp), "GITHUB_PATH": str(tmp_path / "path"), "GITHUB_ENV": str(tmp_path / "env")})
    ran = subprocess.run(["bash", str(WRAPPER), "--install", "15"], capture_output=True, text=True, env=env, timeout=30)
    assert ran.returncode == 0, ran.stderr
    assert "DX_JOB_TOKEN" not in (tmp_path / "env").read_text()
    assert not (temp / "dx-gh" / "job-token").exists()
