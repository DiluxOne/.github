"""#1529 C4: the engine's tags and releases are dilux-release's.

`v7`, `v7-next` and the version tags are pushed, and the engine's GitHub
Releases written, with dilux-release's token, minted from its key
(DILUX_RELEASE_PRIVATE_KEY) in the environment `release`, which only main
and the engine's release tags open. dilux-bot keeps what it writes (the
release pull request, issues, the test repository's callers), but its token
never pushes a tag: the central repository's tag rulesets refuse it
(scripts/sync-repos.py, tag_bypass_drift). Read with yaml.safe_load."""
import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KEY = "secrets.DILUX_RELEASE_PRIVATE_KEY"


def wf(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def release_token_step(job):
    found = [s for s in job.get("steps") or [] if KEY in yaml.safe_dump(s)]
    assert len(found) == 1, f"one step mints dilux-release's token, found {len(found)}"
    step = found[0]
    assert str(step.get("uses", "")).startswith("actions/create-github-app-token@")
    assert step["with"].get("client-id") == "${{ vars.DILUX_RELEASE_CLIENT_ID }}"
    assert step["with"].get("permission-contents") == "write"
    return step["id"]


def checkout_token(job):
    for s in job.get("steps") or []:
        if str(s.get("uses", "")).startswith("actions/checkout@"):
            return (s.get("with") or {}).get("token")
    return None


def test_the_lane_pushes_its_tags_with_dilux_releases_token_in_release():
    jobs = wf("release-lane.yml")["jobs"]
    for name in ("candidate", "act"):
        job = jobs[name]
        assert job.get("environment") == "release", name
        sid = release_token_step(job)
        # git pushes the tags with the checkout's credentials.
        assert checkout_token(job) == f"${{{{ steps.{sid}.outputs.token }}}}", name


def test_the_lane_writes_the_release_with_dilux_releases_token():
    act = wf("release-lane.yml")["jobs"]["act"]
    sid = release_token_step(act)
    envs = [s.get("env") or {} for s in act["steps"] if "release-lane.py act" in str(s.get("run", ""))]
    assert envs and envs[0].get("DX_RELEASE_TOKEN") == f"${{{{ steps.{sid}.outputs.token }}}}"


def test_the_watch_moves_v7_back_with_dilux_releases_token():
    """#1445: the watch's two stages (the canaries', then every
    repository's) each mint dilux-release's token, an App token lasting an
    hour; each stage moves the tags with the one minted last before it."""
    job = wf("release-watch.yml")["jobs"]["watch"]
    assert job.get("environment") == "release"
    steps = job["steps"]
    minted = [i for i, s in enumerate(steps) if KEY in yaml.safe_dump(s)]
    watches = [i for i, s in enumerate(steps) if "release-lane.py watch" in str(s.get("run", ""))]
    assert minted and watches
    for i in minted:
        assert str(steps[i].get("uses", "")).startswith("actions/create-github-app-token@")
        assert steps[i]["with"].get("client-id") == "${{ vars.DILUX_RELEASE_CLIENT_ID }}"
        assert steps[i]["with"].get("permission-contents") == "write"
    for w in watches:
        sid = steps[max(i for i in minted if i < w)]["id"]
        token = f"${{{{ steps.{sid}.outputs.token }}}}"
        checkout = [s for s in steps[:w] if str(s.get("uses", "")).startswith("actions/checkout@")][-1]
        assert (checkout.get("with") or {}).get("token") == token
        assert (steps[w].get("env") or {}).get("DX_RELEASE_TOKEN") == token


def test_the_engine_release_never_reaches_dilux_releases_key():
    """#1529 C4: a version tag's run takes its workflows from the tag's
    commit, and dilux-bot may still create version tags, so the tag's
    Release is written with the run's own GITHUB_TOKEN, outside `release`."""
    job = wf("engine-release.yml")["jobs"]["release"]
    assert "environment" not in job
    assert "DILUX_RELEASE" not in str(job)
    assert (job.get("permissions") or {}).get("contents") == "write"


def lane():
    spec = importlib.util.spec_from_file_location("release_lane_1529", ROOT / "scripts/release-lane.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_gh_release_runs_with_dilux_releases_token():
    mod = lane()
    seen = []

    def fake_sh(*argv, input=None, env=None):
        seen.append((argv[:2], (env or {}).get("GH_TOKEN")))
        return ""
    run = mod.as_release(fake_sh, {"DX_RELEASE_TOKEN": "rel", "GH_TOKEN": "bot", "PATH": "/bin"})
    run("gh", "release", "create", "v7.1.0")
    assert seen == [(("gh", "release"), "rel")]
    # With no DX_RELEASE_TOKEN, nothing changes: the run as it was given.
    assert mod.as_release(fake_sh, {"GH_TOKEN": "bot"}) is fake_sh
