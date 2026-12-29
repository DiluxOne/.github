"""#1862: in a private repository the job's own token is answered "Could not
resolve to an issue or pull request" (or a 404) instead of a 403; gh-wait.sh
must read again with the step's token, as it does after a refusal."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

FAKE_GH = """#!/usr/bin/env bash
if [ "$1 $2" = "api rate_limit" ]; then echo '{"resources": {}}'; exit 0; fi
if [ "${GH_TOKEN:-}" = jobtok ]; then
  printf '%s\\n' "$JOB_ANSWER" >&2
  exit 1
fi
echo '{"body": "the issue"}'
"""

NOT_FOUND = [
    "GraphQL: Could not resolve to an issue or pull request with the number of 103. (repository.issue)",
    "gh: Not Found (HTTP 404)",
]


@pytest.mark.parametrize("answer", NOT_FOUND)
def test_a_read_the_jobs_token_cannot_find_is_read_again_with_the_steps_token(tmp_path, answer):
    wrap, real, state = tmp_path / "wrap", tmp_path / "real", tmp_path / "state"
    for d in (wrap, real, state):
        d.mkdir()
    shutil.copy(ROOT / "scripts" / "gh-wait.sh", wrap / "gh")
    (wrap / "gh").chmod(0o755)
    (real / "gh").write_text(FAKE_GH)
    (real / "gh").chmod(0o755)
    token_file = tmp_path / "job-token"
    token_file.write_text("jobtok")

    env = {k: v for k, v in os.environ.items()
           if k not in ("GH_REPO", "GITHUB_TOKEN", "GH_DEBUG", "DX_SERVER_RETRY_WRITES",
                        "DX_RATE_NOTE", "DX_RATE_DEADLINE", "DX_SERVER_NOTE")}
    env.update({
        "PATH": f"{wrap}:{real}:{os.environ['PATH']}",
        "GH_TOKEN": "steptok",
        "GITHUB_REPOSITORY": "o/private",
        "DX_RATE_STATE": str(state),
        "DX_JOB_TOKEN_FILE": str(token_file),
        "JOB_ANSWER": answer,
    })
    out = subprocess.run(["gh", "issue", "view", "103", "--repo", "o/private", "--json", "body"],
                         capture_output=True, text=True, env=env, cwd=tmp_path, timeout=60)
    assert (out.returncode, out.stdout.strip()) == (0, '{"body": "the issue"}'), out.stderr
