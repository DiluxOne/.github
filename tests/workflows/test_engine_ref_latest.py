"""#1274 C3, C4: an autopilot run uses the latest released engine at the time
it starts. scripts/engine-ref.py resolve answers which commit of
DiluxOne/.github the run's scripts come from: the moving major tag's commit
when the run's own commit (job.workflow_sha) is an ancestor of it (a release
came out since the run was queued), the run's own commit otherwise (never
backwards, never past what was released), and an explicit `central-ref`
as is. autopilot.yml resolves it once, in `prep`, and every later job's
clone uses it; auto-merge.yml's decision resolves it the same way. Pure
`resolve` and `which_tag`; the command runs here on real git repositories;
the wiring is read from the workflows."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import step, steps_of, workflow  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RUN, TAG = "a" * 40, "b" * 40
CALLER = "DiluxOne/.github/.github/workflows/autopilot.yml@refs/tags/v7"


def engine_ref():
    path = ROOT / "scripts/engine-ref.py"
    assert path.is_file(), "scripts/engine-ref.py does not exist"
    spec = importlib.util.spec_from_file_location("engine_ref_c3", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(getattr(mod, "resolve", None)) and callable(getattr(mod, "which_tag", None)), "engine-ref.py does not resolve"
    return mod


def test_a_release_out_since_the_run_was_queued_is_used():
    er = engine_ref()
    assert er.resolve(False, RUN, RUN, CALLER, TAG, lambda a, b: (a, b) == (RUN, TAG)) == TAG


def test_never_backwards_never_past_the_release():
    er = engine_ref()
    no = lambda a, b: False  # noqa: E731
    # The run is newer than the release (this repository's own pull request,
    # a v7-next candidate) or the release was rolled back: its own commit.
    assert er.resolve(False, RUN, RUN, CALLER, TAG, no) == RUN
    assert er.resolve(False, RUN, RUN, CALLER, RUN, no) == RUN
    # No release could be read: its own commit.
    assert er.resolve(False, RUN, RUN, CALLER, "", lambda a, b: True) == RUN


def test_an_explicit_ref_or_a_pinned_caller_is_kept():
    er = engine_ref()
    yes = lambda a, b: True  # noqa: E731
    assert er.resolve(True, "v7.30.0", RUN, CALLER, TAG, yes) == "v7.30.0"
    assert er.resolve(False, RUN, RUN, f"DiluxOne/.github/.github/workflows/autopilot.yml@{RUN}", TAG, yes) == RUN


def test_the_tag_its_caller_named():
    er = engine_ref()
    assert er.which_tag(CALLER) == "v7"
    assert er.which_tag("DiluxOne/.github/.github/workflows/autopilot.yml@refs/heads/main") == ""
    assert er.which_tag("DiluxOne/.github/.github/workflows/autopilot.yml@refs/tags/v7-next") is None
    assert er.which_tag(f"DiluxOne/.github/.github/workflows/autopilot.yml@{RUN}") is None


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@e")).stdout.strip()


def resolve_cmd(tmp_path, engine, run_sha, **env):
    e = dict(os.environ, ENGINE_REPO=str(engine), RUN_SHA=run_sha, REF=run_sha, PINNED="false", WORKFLOW_REF=CALLER,
             RUNNER_TEMP=str(tmp_path))
    e.update(env)
    r = subprocess.run(["python3", str(ROOT / "scripts/engine-ref.py"), "resolve"], env=e, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_the_command_reads_the_release_and_its_ancestry(tmp_path):
    engine_ref()
    eng = tmp_path / "engine"
    eng.mkdir()
    git(eng, "init", "-q", "-b", "main")
    (eng / "f").write_text("1")
    git(eng, "add", "f")
    git(eng, "commit", "-q", "-m", "one")
    queued = git(eng, "rev-parse", "HEAD")
    (eng / "f").write_text("2")
    git(eng, "commit", "-q", "-am", "two")
    released = git(eng, "rev-parse", "HEAD")
    git(eng, "tag", "-a", "-m", "v7", "v7")
    # C3: the run was queued at `queued`, the release `released` came out since.
    assert resolve_cmd(tmp_path, eng, queued) == released
    # Newer than the release: its own.
    (eng / "f").write_text("3")
    git(eng, "commit", "-q", "-am", "three")
    newer = git(eng, "rev-parse", "HEAD")
    assert resolve_cmd(tmp_path, eng, newer) == newer
    # An explicit central-ref: as is.
    assert resolve_cmd(tmp_path, eng, queued, PINNED="true", REF="v7.1.0") == "v7.1.0"


ENGINE_REF = "${{ needs.prep.outputs.engine || inputs.central-ref || job.workflow_sha }}"


def test_autopilot_resolves_once_and_every_clone_uses_it():
    wf = workflow("autopilot.yml")
    prep = wf["jobs"]["prep"]
    assert prep["outputs"].get("engine") == "${{ steps.engine.outputs.ref }}"
    names = [s.get("id") for s in prep["steps"]]
    assert "engine" in names and names.index("engine") < names.index("central"), names
    assert "scripts/engine-ref.py\" resolve" in step(wf, "engine", "prep")["run"]
    assert step(wf, "central", "prep")["env"]["REF"] == "${{ steps.engine.outputs.ref || inputs.central-ref || job.workflow_sha }}"
    # Every later job needs prep and clones the engine it resolved.
    for name in ("spec", "draft", "work", "verify", "apply", "rate-limited"):
        assert "prep" in wf["jobs"][name]["needs"], name
        refs = [s["env"]["REF"] for _, s in steps_of(wf, name) if "REF" in (s.get("env") or {})]
        assert refs and all(r == ENGINE_REF for r in refs), (name, refs)


def test_the_auto_merge_decision_resolves_the_same_way():
    wf = workflow("auto-merge.yml")
    names = [s.get("id") for _, s in steps_of(wf, "decide")]
    assert "engine" in names, names
    assert "engine-ref.py" in step(wf, "engine", "decide")["run"]
    refs = [s["env"]["CENTRAL_REF"] for _, s in steps_of(wf, "decide") if "CENTRAL_REF" in (s.get("env") or {})]
    assert refs and all(r == "${{ steps.engine.outputs.ref || inputs.central-ref || job.workflow_sha }}" for r in refs), refs
