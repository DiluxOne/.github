"""#1949: a test whose set-up gave no verdict (`limit`) runs once more in the
same run, through the `again` job, and its second result is the one the
check reads. `left` (scripts/test-first.py again) decides what `again` runs."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

LIMITED = "tests/e2e/specs/summary.spec.ts"
RAN = "tests/e2e/specs/other.spec.ts"


def test_a_test_whose_setup_gave_limit_runs_again_in_the_same_run(tmp_path):
    plan = [{"test": LIMITED, "way": "browser"}, {"test": RAN, "way": "browser"}]
    results = tmp_path / "results"
    results.mkdir()
    (results / "results-0.json").write_text(json.dumps({
        "ok": False,
        "message": "could not run",
        "results": [
            {"test": LIMITED, "base": "limit", "head": "passed"},
            {"test": RAN, "base": "reproduced", "head": "passed"},
        ],
        "unreached": [],
    }), encoding="utf-8")
    out = tmp_path / "out"
    env = {
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "TESTS": json.dumps(plan),
        "JOBS": "2",
        "RESULTS_DIR": str(results),
        "GITHUB_OUTPUT": str(out),
    }
    done = subprocess.run(["python3", str(ROOT / "scripts" / "test-first.py"), "again"],
                          env=env, cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    lines = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines() if "=" in line)
    again = [t["test"] for shard in json.loads(lines["shards"]) for t in shard["tests"]]
    assert again == [LIMITED], f"the test whose set-up ended in `limit` must run again, and only it; again runs {again}"
    assert lines["count"] == "1"
