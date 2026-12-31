"""#1977: a failed read of a person's permission is no role (`none`): the
script says "GitHub did not answer" (exit 2), never "has no access" (exit 1)."""
import os
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# A `gh` that answers `api -i .../permission` from a script: the first answers
# of a sequence are 502s, then (if any) an admin's.
FAKE_GH = """#!/bin/bash
n=$(cat "$GH_COUNT" 2>/dev/null || echo 0)
echo $((n + 1)) > "$GH_COUNT"
if [ "$1 $2" = "api -i" ] && [[ "$3" == */permission ]]; then
  if [ "$n" -lt "$GH_FAILS" ]; then
    printf 'HTTP/2.0 502 Bad Gateway\\r\\ncontent-type: text/html\\r\\n\\r\\n<html>Bad Gateway</html>'
    echo "gh: HTTP 502" >&2
    exit 1
  fi
  printf 'HTTP/2.0 200 OK\\r\\ncontent-type: application/json\\r\\n\\r\\n{"role_name": "admin"}'
  exit 0
fi
echo "unexpected gh call: $*" >&2
exit 1
"""


def run_may(tmp_path, fails):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "org.yml").write_text("who-decides: writers\n")
    (tmp_path / "repos.yml").write_text("{}\n")
    env = {k: v for k, v in os.environ.items() if k not in ("DX_TEST_LOGIN", "DECIDERS_FIXTURE")}
    env.update(PATH=f"{bin_dir}:{env['PATH']}", GH_COUNT=str(tmp_path / "count"), GH_FAILS=str(fails),
               DX_ORG_YML=str(tmp_path / "org.yml"), DX_REPOS_YML=str(tmp_path / "repos.yml"),
               GITHUB_REPOSITORY="o/r", NUMBER="7", GH_TOKEN="x")
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "deciders.py"), "may", "accepted", "ana"],
                          capture_output=True, text=True, env=env, cwd=ROOT, timeout=120)


def test_a_permission_read_that_fails_every_time_exits_2_and_is_not_no_access(tmp_path):
    out = run_may(tmp_path, fails=99)
    assert "has no access" not in out.stdout
    assert out.returncode == 2, (out.returncode, out.stdout, out.stderr)


def test_a_permission_read_that_fails_once_is_tried_again_and_the_admin_may(tmp_path):
    out = run_may(tmp_path, fails=1)
    assert (out.returncode, "may add `accepted`" in out.stdout) == (0, True), (out.returncode, out.stdout, out.stderr)
