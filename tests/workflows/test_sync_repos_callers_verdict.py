"""#1175: `sync_callers` returns its verdict, and `sync-repos.py callers
--dry-run --json` prints them, so the release lane asks the same question
the daily drift check asks before `v7` moves. Driven as the lane runs it:
sync_callers with a stand-in for gh, and the command with a fake `gh` on
PATH."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "sync-repos.py"
# A repository repos.yml lists, with no kind's battery to read the root for.
LISTED = "dilux-agentic-workflow"


def load():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("sync_repos_1175", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


@pytest.fixture
def sync(monkeypatch):
    mod = load()
    conf = mod.load_yaml(str(ROOT / "repos.yml"))
    current = max(int(v) for t in mod.templates().values() for v in mod.USES_RE.findall(t[0]))

    def run(name, files, open_prs=(), cfg=None, dry=True):
        calls = []

        def fake(*args, check=True, input_text=None):
            joined = " ".join(args)
            calls.append(args)
            if joined == f"api repos/o/{name}/contents/.github/workflows":
                return Out(json.dumps([{"name": os.path.basename(p), "path": p} for p in files]))
            for p in files:
                if args[:2] == ("api", f"repos/o/{name}/contents/{p}"):
                    return Out(files[p])
            if "matching-refs/tags/v" in joined:
                return Out(json.dumps([[{"ref": f"refs/tags/v{current}"}]]))
            if args[:2] == ("pr", "list"):
                return Out(json.dumps([{"headRefName": b} for b in open_prs]))
            return Out("", 1, "HTTP 404")
        monkeypatch.setattr(mod, "gh", fake)
        monkeypatch.setattr(mod, "ORG", "o")
        monkeypatch.setattr(mod, "listed", lambda n: {} if n == "mine" else None)
        got = mod.sync_callers({"name": name, "defaultBranchRef": {"name": "main"}}, cfg or conf, dry)
        return got, calls
    in_step = mod.new_callers({}, conf, None, "main", name="mine")
    # A caller every repository has, missing: the run would write it.
    behind = {p: t for p, t in in_step.items() if p != ".github/workflows/issues.yml"}
    return run, conf, in_step, behind


def writes(calls):
    return [a for a in calls if a[:2] in (("issue", "create"), ("pr", "create")) or a[:2] == ("api", "-X")]


def test_a_repository_in_step_is_in_step(sync):
    run, _, in_step, _ = sync
    got, calls = run("mine", in_step)
    assert got == {"repo": "mine", "verdict": "in-step", "why": "callers in step"}
    assert writes(calls) == []


def test_a_repository_behind_its_templates_is_behind_and_the_dry_run_writes_nothing(sync):
    run, _, _, behind = sync
    got, calls = run("mine", behind)
    assert got["repo"] == "mine" and got["verdict"] == "behind"
    assert got["why"].startswith("would open an issue and a pull request for: .github/workflows/issues.yml")
    assert writes(calls) == []


def test_c4_an_open_callers_pull_request_is_behind(sync):
    run, _, in_step, _ = sync
    got, calls = run("mine", in_step, open_prs=["ci/x-org-workflow-callers"])
    assert got["verdict"] == "behind"
    assert "already open" in got["why"]
    assert writes(calls) == []


def test_c5_no_workflows_github_and_unlisted_are_skipped_with_no_call(sync):
    run, conf, in_step, _ = sync
    cfg = {**conf, "no-workflows": ["mine"]}
    assert run("mine", in_step, cfg=cfg)[0]["verdict"] == "skipped"
    for name in (".github", "other"):
        got, calls = run(name, in_step)
        assert got["verdict"] == "skipped", name
        assert calls == [], name


def fake_gh(tmp_path, listing_status=403):
    """A `gh` on PATH: the organisation's one repository LISTED, whose
    workflows' listing fails with LISTING_STATUS; every call recorded."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    calls = tmp_path / "calls"
    gh = bin_ / "gh"
    gh.write_text(f"""#!/usr/bin/env python3
import json, sys
open({str(calls)!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
if args[:2] == ["repo", "list"]:
    print(json.dumps([{{"name": {LISTED!r}, "visibility": "PUBLIC", "isFork": False, "defaultBranchRef": {{"name": "main"}}}}]))
    sys.exit(0)
if args[:1] == ["api"] and args[1].endswith("/contents/.github/workflows"):
    sys.stderr.write("gh: Resource not accessible by integration (HTTP {listing_status})\\n")
    sys.exit(1)
sys.stderr.write("HTTP 404\\n")
sys.exit(1)
""")
    gh.chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}")
    env.pop("DX_ORG", None)
    return env, calls


def test_c3_a_listing_that_fails_is_unknown_with_the_reason_and_stdout_is_the_json(tmp_path):
    env, _ = fake_gh(tmp_path)
    out = subprocess.run([sys.executable, str(SCRIPT), "callers", "--dry-run", "--json", "--repo", LISTED],
                         capture_output=True, text=True, env=env, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert [v["repo"] for v in got] == [LISTED]
    assert got[0]["verdict"] == "unknown"
    assert "403" in got[0]["why"]


def test_json_without_dry_run_is_refused_before_any_call(tmp_path):
    env, calls = fake_gh(tmp_path)
    out = subprocess.run([sys.executable, str(SCRIPT), "callers", "--json", "--repo", LISTED],
                         capture_output=True, text=True, env=env, cwd=ROOT)
    assert out.returncode == 64
    assert not calls.exists()
