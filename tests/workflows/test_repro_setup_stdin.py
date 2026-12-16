"""#1262: a way's setup step that reads its standard input (`npx wp-env run`
does, through docker compose) no longer swallows the steps after it, so
network-setup.sh runs after offline-setup.sh block (DiluxOne/diluxone-users-wordpress#313)."""
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PASS = '<testsuites><testsuite><testcase name="x" classname="issue-1.spec.ts"/></testsuite></testsuites>'


def test_c1_a_step_reading_stdin_leaves_the_next_steps(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "src.ts").write_text("test\n")
    spec = {"setup": ["cat > /dev/null", "touch second-step-ran"],
            "run": f"printf %s '{PASS}' > build/j.xml", "junit": "build/j.xml", "minutes": 1}
    env = dict(os.environ, DX_REPRO_UNCONFINED="1", SPEC=json.dumps(spec), TEST="tests/e2e/repro/issue-1.spec.ts",
               THEME="", GITHUB_OUTPUT="")
    got = subprocess.run(["bash", str(ROOT / "scripts" / "repro-run.sh"), "run", str(tmp_path / "src.ts"), str(tmp_path / "out")],
                         cwd=work, env=env, capture_output=True, text=True, timeout=60)
    assert (work / "second-step-ran").exists(), "the setup step after one that reads stdin never ran:\n" + got.stdout[-1500:]
