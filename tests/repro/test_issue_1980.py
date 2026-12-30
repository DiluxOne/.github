"""#1980: a review cut by GitHub's API rate limit, with no verdict, is noted as
the limit (`rate-limited` output, #1533), not taken for a failed review.

Runs the review job's `Verdict` step with the model's action having failed on
"API rate limit exceeded" and left no structured output, then the `rate` step
that turns the note into the job's `rate-limited` output.
"""
import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def step(job, name):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "claude-review.yml").read_text(encoding="utf-8"))
    return next(s for s in wf["jobs"][job]["steps"] if s.get("name") == name or s.get("id") == name)


def test_a_review_cut_by_the_api_rate_limit_is_noted_as_rate_limited(tmp_path):
    verdict = step("review", "verdict")
    rate = step("review", "rate")

    # The organisation's scripts, where the step reads them.
    (tmp_path / ".dx-central").symlink_to(ROOT, target_is_directory=True)
    runner_temp = tmp_path / "runner"
    runner_temp.mkdir()
    (runner_temp / "previous.json").write_text("{}", encoding="utf-8")

    # The action's log: it failed on the limit and gave no verdict.
    execution = tmp_path / "execution.json"
    execution.write_text(
        json.dumps([{"type": "result", "is_error": True, "result": "API rate limit exceeded for installation ID 164273842"}]),
        encoding="utf-8",
    )

    # A fake gh: logs its calls; the limit has already reset when it is asked.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(
        '#!/bin/sh\n'
        f'echo "$@" >> "{tmp_path}/gh.log"\n'
        'case "$*" in\n'
        '  *rate_limit*) echo \'{"resources":{"core":{"limit":5000,"remaining":5000,"reset":1}},"rate":{"limit":5000,"remaining":5000,"reset":1}}\' ;;\n'
        'esac\n'
        'exit 0\n',
        encoding="utf-8",
    )
    gh.chmod(0o755)

    note = tmp_path / "rate-limited"
    env = {k: "" for k in (verdict.get("env") or {})}
    env.update(
        {
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(tmp_path),
            "RUNNER_TEMP": str(runner_temp),
            "GITHUB_REPOSITORY": "Acme/widget",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "1",
            "GITHUB_OUTPUT": str(tmp_path / "verdict-out"),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            "GH_TOKEN": "x",
            "BOT": "bot[bot]",
            "PR": "1975",
            "SHA": "a" * 40,
            "BASE": "b" * 40,
            "MODE": "full",
            "OWN": "true",
            "OUT": "",
            "EXECUTION_FILE": str(execution),
            "FLOOR": "low",
            "COUNT": "0",
            "DX_RATE_NOTE": str(note),
            "DX_SERVER_NOTE": "1",
        }
    )
    done = subprocess.run(["bash", "-c", verdict["run"]], env=env, cwd=tmp_path, capture_output=True, text=True)

    out = tmp_path / "rate-out"
    env_rate = dict(env, GITHUB_OUTPUT=str(out))
    subprocess.run(["bash", "-c", rate["run"]], env=env_rate, cwd=tmp_path, capture_output=True, text=True)
    lines = out.read_text(encoding="utf-8").splitlines() if out.exists() else []
    reset = next((line.split("=", 1)[1] for line in lines if line.startswith("reset=")), "")

    # What the reporter expected: the limit is noted (the callers then start no
    # fix round and add no needs-human), whether or not it has reset already.
    assert reset.isdigit(), f"the review's rate-limited output is {reset!r}: the limit was not noted\n{done.stdout}{done.stderr}"
    gh_log = (tmp_path / "gh.log").read_text(encoding="utf-8") if (tmp_path / "gh.log").exists() else ""
    assert "needs-human" not in gh_log
