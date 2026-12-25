"""#1437 C4, C5: gh-wait.sh retries GitHub's 502, 503 and 504 with a bounded
backoff (DX_SERVER_BACKOFF seconds, doubled at each try, at most
DX_SERVER_TRIES tries, never past DX_RATE_DEADLINE), its stdin replayed as
for a rate limit; when the tries or the time run out, it fails with gh's
status and names GitHub's answer. A broken moment of GitHub's no longer
drops an item the engine was reading."""
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "scripts" / "gh-wait.sh"

# A fake gh: its first FAILS calls answer `HTTP <STATUS>`, the next `ok`;
# each call counted in $T/n, and its stdin (for an argument `-`) kept.
FAKE = r"""#!/usr/bin/env bash
n=$(cat "$T/n" 2>/dev/null || echo 0); echo $((n + 1)) > "$T/n"
in=""; for a in "$@"; do [ "$a" != - ] || in=$(cat); done
echo "$in" >> "$T/stdin"
if [ "$n" -lt "$FAILS" ]; then echo "gh: Server Error (HTTP $STATUS)" >&2; exit 1; fi
echo ok
"""


QUERY = '{"query":"query{viewer{login}}"}'
READ = ["api", "graphql", "--input", "-"]


def wrapped(tmp_path, fails, status="502", stdin=QUERY, args=READ, **extra):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "gh").write_text(FAKE)
    (bin_dir / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DX_RATE", "DX_SERVER", "GITHUB_"))}
    env.update({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "T": str(tmp_path), "FAILS": str(fails),
                "STATUS": status, "DX_SERVER_BACKOFF": "0", **extra})
    started = time.time()
    ran = subprocess.run(["bash", str(WRAPPER), *args], input=stdin,
                         capture_output=True, text=True, env=env, timeout=60)
    calls = int((tmp_path / "n").read_text()) if (tmp_path / "n").exists() else 0
    return ran, calls, time.time() - started


def test_a_502_once_then_200_succeeds(tmp_path):
    ran, calls, _ = wrapped(tmp_path, 1)
    assert (ran.returncode, ran.stdout, calls) == (0, "ok\n", 2), ran.stderr
    assert (tmp_path / "stdin").read_text().split() == [QUERY, QUERY], "its stdin, replayed"


def test_503_and_504_are_retried_too(tmp_path):
    for status in ("503", "504"):
        d = tmp_path / status
        d.mkdir()
        ran, calls, _ = wrapped(d, 1, status=status)
        assert (ran.returncode, calls) == (0, 2), ran.stderr


def test_a_502_that_outlasts_the_backoff_fails_with_the_status_within_the_deadline(tmp_path):
    # 1 s, then 2 s, then 4 s would pass the deadline 5 s ahead: given up
    # after the third call, before the deadline.
    deadline = int(time.time()) + 5
    ran, calls, took = wrapped(tmp_path, 99, DX_SERVER_BACKOFF="1", DX_SERVER_TRIES="10", DX_RATE_DEADLINE=str(deadline))
    assert ran.returncode != 0 and ran.stdout == ""
    assert calls == 3, ran.stderr
    assert time.time() <= deadline + 1 and took < 8
    assert "::error::GitHub answered HTTP 502 to `gh api graphql…` for 3 tries over " in ran.stderr
    assert "gh: Server Error (HTTP 502)" in ran.stderr, "gh's own stderr"
    assert not (tmp_path / "note").exists()


def test_at_most_dx_server_tries(tmp_path):
    ran, calls, _ = wrapped(tmp_path, 99, status="504", DX_SERVER_TRIES="4", DX_RATE_NOTE=str(tmp_path / "note"))
    assert (ran.returncode, calls) == (1, 4), ran.stderr
    assert "HTTP 504" in ran.stderr and "for 4 tries" in ran.stderr
    assert not (tmp_path / "note").exists(), "a 5xx is no rate limit: no DX_RATE_NOTE"


def test_a_502_on_a_write_is_not_tried_again(tmp_path):
    # A 502 or 504 on a POST may come after GitHub did it: a retry would
    # write it twice (a duplicate issue, comment or dispatch).
    ran, calls, _ = wrapped(tmp_path, 99, stdin="body", args=["api", "repos/o/r/issues", "--input", "-"])
    assert (ran.returncode, calls) == (1, 1), ran.stderr
    assert "a write it may have done already: not tried again" in ran.stderr
    for i, args in enumerate((["issue", "comment", "1", "--body", "x"], ["api", "graphql", "-f", "query=mutation{x}"],
                              ["api", "-X", "PATCH", "repos/o/r/issues/1"], ["workflow", "run", "x.yml"])):
        d = tmp_path / str(i)
        d.mkdir()
        ran, calls, _ = wrapped(d, 99, stdin="", args=args)
        assert (ran.returncode, calls) == (1, 1), (args, ran.stderr)


def test_a_write_its_caller_says_is_idempotent_is_tried_again(tmp_path):
    ran, calls, _ = wrapped(tmp_path, 1, stdin="body", args=["api", "repos/o/r/issues", "--input", "-"],
                            DX_SERVER_RETRY_WRITES="1")
    assert (ran.returncode, calls) == (0, 2), ran.stderr
