"""#1185 C1: a fix round that changed only the pull request's title makes
the checks run again on the new title, with no person. The organisation's
required workflow runs on a push to the pull request, never on an edit
(org-pull-request.yml's header), and the run whose Conventions failed is the
very run the fix round is part of, still in progress, so a re-run of it
cannot be asked from the round (GitHub re-runs only a finished run). So the
round's `apply` job ends a round that retitled and pushed nothing with one
empty commit through the API (`autopilot.py checks-again`, the same commit
as #269's ready push, its own subject), whose push runs the pipeline, and
Conventions with it, which reads the title as it is now (#832). Not in the
engine's own repository or the test repository, whose pipelines already run
on `edited`."""
import importlib.util
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONF = {"org": "DiluxOne", "test-repo": "diluxone-test"}


def load_autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_1185", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_github(head="h1", ref="chore/116-readme"):
    calls = []

    def call(*args, input_text=None):
        a = list(args)
        if a[:2] == ["api", "graphql"] and "isInMergeQueue" in " ".join(a):
            return '{"data": {"repository": {"pullRequest": {"id": "P", "headRefOid": "h", "isInMergeQueue": false}}}}'  # #1348: not in the merge queue
        calls.append(a)
        if a[:2] == ["api", "repos/DiluxOne/r/pulls/116"] or (a[:1] == ["api"] and a[1:2] and a[1].endswith("/pulls/116")):
            return json.dumps({"sha": head, "ref": ref})
        if a[:2] == ["api", f"repos/DiluxOne/r/git/commits/{head}"]:
            return "t1\n"
        if "-X" in a and "POST" in a:
            return "c2\n"
        return ""
    return call, calls


def test_c1_a_round_that_only_retitled_pushes_one_empty_commit():
    ap = load_autopilot()
    call, calls = fake_github()
    sha = ap.checks_again("DiluxOne/r", "116", "h1", CONF, call=call)
    assert sha == "c2"
    post = next(c for c in calls if "POST" in c)
    assert "tree=t1" in post and "parents[]=h1" in post
    assert f"message={ap.RETITLE_COMMIT}" in post
    assert ap.RETITLE_COMMIT.startswith("chore: ")
    patch = next(c for c in calls if "PATCH" in c)
    assert patch[3].endswith("refs/heads/chore/116-readme") and "sha=c2" in patch


def test_c1_a_round_whose_push_already_moved_the_head_pushes_nothing():
    ap = load_autopilot()
    call, calls = fake_github(head="h9")
    assert ap.checks_again("DiluxOne/r", "116", "h1", CONF, call=call) == ""
    assert not [c for c in calls if "POST" in c or "PATCH" in c]


def test_c1_no_head_before_pushes_nothing():
    ap = load_autopilot()
    call, calls = fake_github()
    assert ap.checks_again("DiluxOne/r", "116", "", CONF, call=call) == ""
    assert not [c for c in calls if "POST" in c or "PATCH" in c]


def test_c1_where_an_edit_runs_the_pipeline_nothing_is_pushed():
    ap = load_autopilot()
    for repo in ("DiluxOne/.github", "DiluxOne/diluxone-test"):
        call, calls = fake_github()
        assert ap.checks_again(repo, "116", "h1", CONF, call=call) == ""
        assert not [c for c in calls if "POST" in c or "PATCH" in c]


def test_c1_the_apply_job_runs_it_after_applied_on_a_retitle_only():
    wf = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text())
    steps = wf["jobs"]["apply"]["steps"]
    ids = [s.get("id") for s in steps]
    at = next(i for i, s in enumerate(steps) if "checks-again" in str(s.get("run", "")))
    assert at > ids.index("applied") and at < ids.index("end")
    step = steps[at]
    assert "steps.applied.outputs.retitled == 'true'" in str(step.get("if"))
    env = step.get("env") or {}
    assert "needs.prep.outputs.head" in str(env.get("HEAD_BEFORE"))
    assert "steps.bot.outputs.token" in str(env.get("GH_TOKEN"))
    # Untrusted text never interpolated into the script.
    assert "${{" not in step["run"]
