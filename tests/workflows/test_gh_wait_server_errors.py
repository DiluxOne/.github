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


def wrapped(tmp_path, fails, status="502", stdin="body", **extra):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "gh").write_text(FAKE)
    (bin_dir / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DX_RATE", "DX_SERVER", "GITHUB_"))}
    env.update({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "T": str(tmp_path), "FAILS": str(fails),
                "STATUS": status, "DX_SERVER_BACKOFF": "0", **extra})
    started = time.time()
    ran = subprocess.run(["bash", str(WRAPPER), "api", "repos/o/r/issues", "--input", "-"], input=stdin,
                         capture_output=True, text=True, env=env, timeout=60)
    calls = int((tmp_path / "n").read_text()) if (tmp_path / "n").exists() else 0
    return ran, calls, time.time() - started


def test_a_502_once_then_200_succeeds(tmp_path):
    ran, calls, _ = wrapped(tmp_path, 1)
    assert (ran.returncode, ran.stdout, calls) == (0, "ok\n", 2), ran.stderr
    assert (tmp_path / "stdin").read_text().split() == ["body", "body"], "its stdin, replayed"


def test_503_and_504_are_retried_too(tmp_path):
    for status in ("503", "504"):
        d = tmp_path / status
        d.mkdir()
        ran, calls, _ = wrapped(d, 1, status=status)
        assert (ran.returncode, calls) == (0, 2), ran.stderr
