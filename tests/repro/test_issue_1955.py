"""#1955: the organisation's count of autopilot runs in use leaves out the test
repository's runs (the release scenarios), in `pool` and in `runs-in-use`."""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

OWNER = "DiluxOne"
REAL = ["DiluxOne/.github", "DiluxOne/diluxone-fm", "DiluxOne/dilux-agentic-workflow"]
TEST = "DiluxOne/diluxone-test"


def load():
    spec = importlib.util.spec_from_file_location("autopilot_1955", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_api(runs_by_repo, queued_in_test=0):
    """GitHub's API for the organisation: one autopilot run in progress per id."""
    def read(path):
        if path.startswith(f"orgs/{OWNER}/repos"):
            return [{"full_name": r} for r in list(runs_by_repo)] if "page=1" in path else []
        m = re.match(r"repos/([^/]+/[^/]+)/actions/runs\?status=(\w+)&per_page=100&page=(\d+)", path)
        if m:
            repo, status, page = m.group(1), m.group(2), m.group(3)
            if status != "in_progress" or page != "1":
                return {"workflow_runs": []}
            return {"workflow_runs": [{"id": i} for i in runs_by_repo[repo]]}
        m = re.match(r"repos/([^/]+/[^/]+)/actions/runs/(\d+)/jobs", path)
        if m and "page=1" in path:
            jobs = [{"name": "Autopilot (start) · may it run · #7", "status": "completed", "labels": []}]
            if m.group(1) == TEST and queued_in_test:
                jobs.append({"name": "x", "status": "queued", "labels": ["diluxone"]})
            return {"jobs": jobs}
        return {"jobs": []}
    return read


WORLD = {REAL[0]: [1], REAL[1]: [2], REAL[2]: [3], TEST: [4, 5, 6]}


def test_c1_pool_does_not_count_the_test_repositorys_runs(monkeypatch, capsys):
    ap = load()
    monkeypatch.setattr(ap, "_token_read", lambda token: fake_api(WORLD, queued_in_test=1))
    monkeypatch.setenv("GITHUB_REPOSITORY", f"{OWNER}/.github")
    monkeypatch.setenv("ORG_TOKEN", "t")
    assert ap.main(["pool"]) == 0
    lines = capsys.readouterr().out.split()
    assert "in-use=3" in lines, lines
    assert "queued=3" in lines, "the test repository's queued jobs still count (C4)"


def test_c2_runs_in_use_across_the_organisation_leaves_out_the_test_repository(monkeypatch, capsys):
    ap = load()
    monkeypatch.setattr(ap, "_token_read", lambda token: fake_api(WORLD))
    monkeypatch.setattr(ap, "_api_read", fake_api(WORLD))
    monkeypatch.setenv("GITHUB_REPOSITORY", f"{OWNER}/diluxone-fm")
    monkeypatch.setenv("ORG_TOKEN", "t")
    monkeypatch.delenv("ORG_IN_USE", raising=False)
    assert ap.main(["runs-in-use"]) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["org"] == 3, out
