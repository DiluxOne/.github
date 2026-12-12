"""#1071: the agent's `autopilot.py describe FILE` is accepted, not refused as
"Not available to the agent" (exit 64), and the description is queued."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_agent_can_run_describe_and_the_description_is_queued(tmp_path):
    io = tmp_path / "io"
    io.mkdir()
    (io / "pr.md").write_text("## What changes\n\nOld text.\n\n## Why\n\nBecause.\n", encoding="utf-8")
    new = tmp_path / "describe.md"
    new.write_text("## What changes\n\nThe rewritten text.\n", encoding="utf-8")
    env = {**os.environ, "DX_IO": str(io)}
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "describe", str(new)],
                         capture_output=True, text=True, cwd=tmp_path, env=env)
    assert "Not available to the agent" not in out.stderr, out.stderr
    assert out.returncode == 0, (out.stdout, out.stderr)
    queued = [json.loads(l) for l in (io / "outbox.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [q["kind"] for q in queued] == ["describe"]
