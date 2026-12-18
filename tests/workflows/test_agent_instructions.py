"""The instructions an agent reads in a repository agree with the
organisation's block (#1303): scripts/agent-instructions.py reads AGENTS.md,
CLAUDE.md, the rule files, `.claude/` skills, CONTRIBUTING.md and what they
link to, and fails naming the file and the rule a line contradicts."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/agent-instructions.py"
BAD = "When it is behind, merge `main` into the autopilot's branch and fix the conflict."
GOOD = "Never merge `main` into the autopilot's branch: the engine does it."


def block():
    return (ROOT / "agents-block.md").read_text(encoding="utf-8")


def repo(tmp_path, extra=None):
    """A repository that agrees: AGENTS.md with the block and a section of
    its own, a CLAUDE.md that points to it, and EXTRA files."""
    files = {
        "AGENTS.md": "# AGENTS.md\n\n" + block() + "\n## Our own rules\n\nRun `make test`.\n",
        "CLAUDE.md": "@AGENTS.md\n",
        "CONTRIBUTING.md": "# Contributing\n\nOpen an issue first.\n",
    }
    files.update(extra or {})
    for path, text in files.items():
        if text is None:
            continue
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return tmp_path


def named(stdout):
    """The files the script's finding lines name, in order."""
    return [m.group(1) for m in re.finditer(r"(?m)^([^:\n]+):\d+: tells an agent", stdout)]


def run(root, *args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(root), *args],
                          capture_output=True, text=True, cwd=str(root))


@pytest.mark.parametrize("path, text", [
    ("AGENTS.md", "# AGENTS.md\n\n" + "{block}" + "\n## Our own rules\n\n" + BAD + "\n"),
    ("CLAUDE.md", "@AGENTS.md\n\n" + BAD + "\n"),
    ("rules/x.instructions.md", "# Rule\n\n" + BAD + "\n"),
    (".claude/skills/s/SKILL.md", "---\nname: s\n---\n\n" + BAD + "\n"),
    ("CONTRIBUTING.md", "# Contributing\n\n" + BAD + "\n"),
])
def test_c3_a_file_that_says_merge_main_into_the_autopilots_branch_fails(tmp_path, path, text):
    root = repo(tmp_path, {path: text.replace("{block}", block())})
    got = run(root)
    assert got.returncode != 0, got.stdout
    lines = [line for line in got.stdout.splitlines() if line.startswith(f"{path}:")]
    assert len(lines) == 1, got.stdout
    assert "rule 13" in lines[0], lines
    # Only that file is named.
    assert named(got.stdout) == [path]


def test_c4_a_repository_whose_instructions_agree_passes(tmp_path):
    root = repo(tmp_path, {
        "AGENTS.md": "# AGENTS.md\n\n" + block() + "\n## Our own rules\n\n" + GOOD + "\nSee [the flow](docs/flow.md).\n",
        "CLAUDE.md": "@AGENTS.md\n\nDo not rebase the autopilot's branch.\n",
        "rules/x.instructions.md": "# Rule\n\nNobody pushes to the autopilot's branch while it works.\n",
        ".claude/skills/s/SKILL.md": "---\nname: s\n---\n\nMerge `main` into your own branch before the pull request.\n",
        "CONTRIBUTING.md": "# Contributing\n\nThe engine merges `main` into the autopilot's branch itself.\n",
        "docs/flow.md": "# Flow\n\nThe bot resolves conflicts on the autopilot's pull request in its next round.\n",
    })
    got = run(root)
    assert got.returncode == 0, got.stdout
    assert named(got.stdout) == []


def stale():
    """The block as it was before rule 13."""
    return re.sub(r"(?ms)^13\. .*?(?=^<!-- dx:org:end)", "", block())


@pytest.mark.parametrize("missing, files", [
    ("AGENTS.md", {"AGENTS.md": None}),
    ("AGENTS.md", {"AGENTS.md": "# AGENTS.md\n\nOur own rules alone.\n"}),
    ("AGENTS.md", {"AGENTS.md": "# AGENTS.md\n\n" + "{stale}" + "\n## Our own rules\n"}),
    ("CLAUDE.md", {"CLAUDE.md": None}),
    ("CLAUDE.md", {"CLAUDE.md": "# Claude\n\nRead the README.\n"}),
])
def test_c6_a_missing_agents_md_or_claude_md_fails_naming_it(tmp_path, missing, files):
    files = {k: (v.replace("{stale}", stale()) if v else v) for k, v in files.items()}
    root = repo(tmp_path)
    for path, text in files.items():
        if text is None:
            (root / path).unlink()
        else:
            (root / path).write_text(text, encoding="utf-8")
    got = run(root)
    assert got.returncode != 0, got.stdout
    lines = [line for line in got.stdout.splitlines() if line.startswith(f"{missing}:")]
    assert len(lines) == 1, got.stdout
    other = "CLAUDE.md" if missing == "AGENTS.md" else "AGENTS.md"
    assert not [line for line in got.stdout.splitlines() if line.startswith(f"{other}:")], got.stdout


def test_c6_a_repository_agents_do_not_work_in_is_not_asked_for_them(tmp_path):
    root = repo(tmp_path)
    (root / "AGENTS.md").unlink()
    (root / "CLAUDE.md").unlink()
    got = run(root, "--repos", str(write_repos(tmp_path)), "--repo", "quiet")
    assert got.returncode == 0, got.stdout
    # One that repos.yml does not mark is asked for them.
    got = run(root, "--repos", str(write_repos(tmp_path)), "--repo", "busy")
    assert got.returncode != 0, got.stdout


def write_repos(tmp_path):
    path = tmp_path.parent / f"{tmp_path.name}-repos.yml"
    path.write_text("repos:\n  quiet:\n    kinds: []\n    agents: false\n  busy:\n    kinds: []\n    instruction-coherence: required\n",
                    encoding="utf-8")
    return path


def test_c7_this_repository_passes_and_its_own_instructions_are_read():
    got = run(ROOT, "--repo", ".github")
    assert got.returncode == 0, got.stdout
    read = subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(ROOT), "--repo", ".github", "--list"],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert read.returncode == 0, read.stdout
    files = read.stdout.splitlines()
    for path in ("AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md", "docs/agents.md", "rules/test-first.md", "rules/front-no-credentials.md"):
        assert path in files, path


def test_c7_this_repository_fails_on_a_finding_where_others_only_warn(tmp_path):
    root = repo(tmp_path, {"CLAUDE.md": "@AGENTS.md\n\n" + BAD + "\n"})
    repos = tmp_path.parent / f"{tmp_path.name}-modes.yml"
    repos.write_text("repos:\n  strict:\n    kinds: []\n    instruction-coherence: required\n  other:\n    kinds: []\n", encoding="utf-8")
    strict = run(root, "--repos", str(repos), "--repo", "strict", "--annotate")
    assert strict.returncode == 1 and "::error file=CLAUDE.md,line=3::" in strict.stdout, strict.stdout
    # org.yml `instruction-coherence` is `warn`: a warning, the check green.
    other = run(root, "--repos", str(repos), "--repo", "other", "--annotate")
    assert other.returncode == 0 and "::warning file=CLAUDE.md,line=3::" in other.stdout, other.stdout
    # The engine's own repos.yml has DiluxOne/.github `required`.
    import yaml
    conf = yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))
    assert conf["repos"][".github"]["instruction-coherence"] == "required"


def test_c7_conventions_runs_it_in_the_job_pull_request_calls():
    import yaml
    caller = yaml.safe_load((ROOT / ".github/workflows/pull-request.yml").read_text(encoding="utf-8"))
    assert any(job.get("uses") == "./.github/workflows/conventions.yml" for job in caller["jobs"].values())
    org_caller = yaml.safe_load((ROOT / ".github/workflows/org-pull-request.yml").read_text(encoding="utf-8"))
    assert any(str(job.get("uses", "")).startswith("DiluxOne/.github/.github/workflows/conventions.yml@") for job in org_caller["jobs"].values())
    docs = yaml.safe_load((ROOT / ".github/workflows/conventions.yml").read_text(encoding="utf-8"))["jobs"]["docs"]
    assert docs["name"] == "Docs (links and names)"
    steps = docs["steps"]
    runs = [i for i, s in enumerate(steps) if "agent-instructions.py" in str(s.get("run", ""))]
    assert len(runs) == 1, "one step runs the check"
    step = steps[runs[0]]
    # Run from the engine's checkout, with -I, over the repository's files.
    assert "python3 -I .dx-central/scripts/agent-instructions.py" in step["run"]
    assert '--repo "$REPO"' in step["run"] and "--annotate" in step["run"]
    assert step["env"]["REPO"] == "${{ github.event.repository.name }}"
    central = [s for s in steps[:runs[0]] if s.get("with", {}).get("path") == ".dx-central"]
    assert len(central) == 1 and central[0]["with"]["repository"] == "DiluxOne/.github"
    assert central[0]["with"]["persist-credentials"] is False
    assert "secrets." not in str(docs)


class Out:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


def load_sync():
    import importlib.util
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("sync_repos_1303_c8", ROOT / "scripts/sync-repos.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_gh(name, files, calls):
    """A gh that serves FILES ({path: text}) of repository o/NAME at main."""
    import json

    def gh(*args, check=True, input_text=None):
        calls.append(args)
        if args[:2] == ("api", f"repos/o/{name}/git/trees/main?recursive=1"):
            return Out(json.dumps({"tree": [{"path": p, "type": "blob"} for p in files]}))
        for path, text in files.items():
            if args[:2] == ("api", f"repos/o/{name}/contents/{path}?ref=main"):
                return Out(text)
        out = Out("", 1, "gh: Not Found (HTTP 404)")
        if check:
            raise RuntimeError(out.stderr)
        return out
    return gh


def test_c8_the_drift_lists_a_repositorys_coherence_findings(monkeypatch):
    sync = load_sync()
    monkeypatch.setattr(sync, "ORG", "o")
    agents = "# AGENTS.md\n\n" + block() + "\n## Ours\n\nSee [the flow](https://github.com/o/mine/blob/main/docs/flow.md).\n"
    calls = []
    files = {"AGENTS.md": agents, "README.md": "# Mine\n", "docs/flow.md": "# Flow\n\n" + BAD + "\n"}
    monkeypatch.setattr(sync, "gh", fake_gh("mine", files, calls))
    found = sync.coherence_drift({"name": "mine", "defaultBranchRef": {"name": "main"}}, {}, block())
    # The contradiction in a doc its AGENTS.md links to, and the missing CLAUDE.md.
    assert len(found) == 2, found
    assert any("docs/flow.md:3" in line and "rule 13" in line for line in found), found
    assert any("CLAUDE.md" in line and "missing" in line for line in found), found
    # AGENTS.md is not said twice: the drift already says when it lacks the block.
    assert not any("AGENTS.md:" in line for line in found), found
    # Every call reads: the drift writes nothing.
    assert all(c[0] == "api" and "-X" not in c for c in calls), calls

    # In step: nothing listed.
    files.update({"CLAUDE.md": "@AGENTS.md\n", "docs/flow.md": "# Flow\n\n" + GOOD + "\n"})
    assert sync.coherence_drift({"name": "mine", "defaultBranchRef": {"name": "main"}}, {}, block()) == []
    # One that repos.yml marks `agents: false` is not read.
    calls.clear()
    assert sync.coherence_drift({"name": "mine"}, {"repos": {"mine": {"agents": False}}}, block()) == []
    assert calls == []


def test_c8_the_drift_runs_it_and_the_sync_writes_a_missing_agents_md_and_claude_md(monkeypatch):
    sync = load_sync()
    # The drift of a repository calls it.
    import inspect
    assert "coherence_drift(" in inspect.getsource(sync.drift)
    # The files sync: a repository with neither gets both.
    monkeypatch.setattr(sync, "ORG", "o")
    opened = {}
    monkeypatch.setattr(sync, "open_change", lambda repo, default, wanted, *a, **k: opened.update(wanted))
    monkeypatch.setattr(sync, "repo_kind", lambda full, default: None)

    def gh(*args, check=True, input_text=None):
        if args[:2] == ("pr", "list"):
            return Out("[]")
        return Out("", 1, "gh: Not Found (HTTP 404)")
    monkeypatch.setattr(sync, "gh", gh)
    sync.sync_files({"name": "bare", "defaultBranchRef": {"name": "main"}, "visibility": "PRIVATE"}, {}, block(), False)
    assert opened.get("CLAUDE.md") == "@AGENTS.md\n"
    assert opened.get("AGENTS.md") == sync.with_block("# AGENTS.md\n", block())
    # Both are paths the org-sync lane's files run may write.
    import yaml
    lane = yaml.safe_load((ROOT / "policy/autonomy.yml").read_text(encoding="utf-8"))["lanes"]["org-sync"]
    assert {"AGENTS.md", "CLAUDE.md"} <= set(lane["origin"]["runs"]["files"]["paths"])
    # One agents do not work in gets neither.
    opened.clear()
    sync.sync_files({"name": "bare", "defaultBranchRef": {"name": "main"}, "visibility": "PRIVATE"},
                    {"repos": {"bare": {"agents": False}}}, block(), False)
    assert "CLAUDE.md" not in opened and "AGENTS.md" not in opened
