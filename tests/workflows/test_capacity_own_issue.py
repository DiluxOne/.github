"""#1796: an issue never waits for its own runs. The release scenario
`stop-answered` answers the Spec's stop while the issue's run that posted
it is still ending; the answer's start (a continue with no pull request,
turned into a start) ran #1439's capacity gate, which counted that run and
the issue's other runs as other work, wrote `capacity_wait` and ended with
no round, so the scenario's pull request never came. The gate now leaves
out every run of the issue itself (its `may it run` job names it); runs of
other issues count as before."""
import importlib.util
import inspect
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAP_LINE = "Waits for capacity: {} of 2 autopilot runs in use"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1796", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(rid, n, caller="autopilot-start / ", mode="start"):
    return {"id": rid, "status": "in_progress",
            "jobs": [{"name": f"{caller}Autopilot ({mode}) · may it run · #{n}", "status": "completed", "labels": []}]}


def fake_read(repo, runs):
    def read(path):
        if path.startswith(f"repos/{repo}/actions/runs?"):
            status = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)["status"][0]
            return {"workflow_runs": [{"id": r["id"], "status": r["status"]} for r in runs if r["status"] == status]}
        for r in runs:
            if path.startswith(f"repos/{repo}/actions/runs/{r['id']}/jobs"):
                return {"jobs": r["jobs"]}
        raise RuntimeError(f"unexpected read {path}")
    return read


def test_runs_in_use_leaves_out_the_issues_own_runs():
    mod = load()
    params = inspect.signature(mod.autopilot_runs_in_use).parameters
    assert "exclude_issue" in params, "autopilot_runs_in_use takes no exclude_issue"
    repo = "o/site"
    runs = [run(11, 9), run(12, 9, caller="", mode="continue"), run(13, 5), run(14, 90), run(15, 19),
            {"id": 16, "status": "in_progress", "jobs": [{"name": "Autopilot (start) · may it run · #9 extra", "status": "completed"}]}]
    read = fake_read(repo, runs)
    # Without it, every autopilot run counts, as before.
    assert mod.autopilot_runs_in_use(repo, read=read) == 5
    # Issue 9's own runs (11, 12) are left out; #90 and #19 are other issues,
    # and 16's job name does not match, so it never counts.
    assert mod.autopilot_runs_in_use(repo, read=read, exclude_issue="9") == 3
    assert mod.autopilot_runs_in_use(repo, read=read, exclude_issue=9, exclude="13") == 2
    # Not digits, or empty: nothing is left out.
    assert mod.autopilot_runs_in_use(repo, read=read, exclude_issue="") == 5
    assert mod.autopilot_runs_in_use(repo, read=read, exclude_issue="9 ") == 5


def gate(tmp_path, runs, number="9"):
    """`autopilot.py capacity-gate` as autopilot.yml's prep runs it, in a
    repository that is not the test repository, with a `gh` that serves
    RUNS."""
    stub = tmp_path / "bin"
    stub.mkdir()
    listing = {"workflow_runs": [{"id": r["id"], "status": "in_progress"} for r in runs]}
    jobs = {str(r["id"]): {"jobs": r["jobs"]} for r in runs}
    (stub / "gh").write_text(
        "#!/usr/bin/env python3\nimport json, re, sys\n"
        "args = ' '.join(sys.argv[1:])\n"
        f"if 'actions/runs?' in args:\n    print(json.dumps({listing!r} if 'in_progress' in args else {{'workflow_runs': []}}))\n"
        "elif '/jobs' in args:\n"
        f"    print(json.dumps({jobs!r}[re.search(r'runs/(\\d+)/jobs', args).group(1)]))\n"
        "else:\n    print('{}')\n", encoding="utf-8")
    (stub / "gh").chmod(0o755)
    env = dict(os.environ, GITHUB_REPOSITORY="o/site", NUMBER=number, OWN_RUN="99", GH_TOKEN="x",
               PATH=f"{stub}{os.pathsep}{os.environ.get('PATH', '')}")
    env.pop("ORG_AUTONOMY", None)
    env.pop("REPO_AUTONOMY", None)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "autopilot.py"), "capacity-gate"],
                       capture_output=True, text=True, env=env, timeout=120, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


# C1: the answer's start of `stop-answered`, with its own ending run and
# another of its label runs in progress beside one other scenario's run,
# starts instead of waiting.
def test_c1_an_answered_stop_starts_beside_its_own_runs(tmp_path):
    (tmp_path / "own").mkdir()
    assert gate(tmp_path / "own", [run(98, 9), run(97, 9, mode="continue"), run(13, 5)]) == ""
    # Other issues' runs still fill the cap.
    (tmp_path / "other").mkdir()
    assert gate(tmp_path / "other", [run(98, 9), run(13, 5), run(14, 6)]) == CAP_LINE.format(2)


def test_the_gate_and_docs_say_the_issues_own_runs_are_left_out():
    src = (ROOT / "scripts" / "autopilot.py").read_text(encoding="utf-8")
    assert "exclude_issue=number" in src
    docs = (ROOT / "docs" / "workflows.md").read_text(encoding="utf-8")
    assert "the issue's own runs left out" in docs
