"""#1445 C3, C4, C5: the canaries get a release first.

C3: given a new release, when it moves `v7`, then only the canaries get it
first, and the rest only after the watch time passes green. The canaries
(repos.yml `canary: true`, one or two) call the engine at `@v7-canary` all
the time (sync-repos.py writes their callers so). A release tags its
version, moves `v7-canary` to its canary commit (the planned commit with
the inner calls at `@v7-canary`) and not `v7`; the watch then reads, for
org.yml `release.canary-watch-minutes`, every run in the canaries that
calls the engine at `@v7-canary`, and only once that time passed green
moves `v7`.

C4: given a canary run that fails within the watch time, when the watch
runs, then `v7-canary` goes back to the commit it pointed at before, `v7`
does not move, a bug opens and the release says it stopped at the canaries.

C5: given no canary is named, when a release moves `v7`, then it says so
and moves every repository as today.

`gh` and `git` are release-lane.py's Fake: no call reaches GitHub."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lane = load("release_lane_1445", "scripts/release-lane.py")
sync = load("sync_repos_1445", "scripts/sync-repos.py")
import org  # noqa: E402
import repos_conf  # noqa: E402

CENTRAL = "O/.github"
CANARY_SHA, LEASE, OLD_CANARY, VERSION_SHA = "c" * 40, "a" * 40, "d" * 40, "e" * 40
NXT = {"last": "7.10.0", "next": "7.10.1", "bump": "patch", "pending": True}
PLAN = dict(lane.plan(NXT, ["fix(autopilot): a stuck draft goes on (#600)"]), sha="p1")

def need(mod, name):
    """`mod.name`, asserted there: before the change it is not."""
    fn = getattr(mod, name, None)
    assert fn is not None, f"{name} is missing"
    return fn


def takes(fn, *names):
    """Asserts `fn` takes each of `names`: before the change it does not."""
    import inspect
    params = inspect.signature(fn).parameters
    assert all(n in params for n in names), f"{fn.__name__} takes no {names}"



# The canaries: repos.yml and org.yml -----------------------------------


def test_the_canaries_are_named_in_repos_yml_one_or_two_and_never_the_test_or_central_repository():
    conf = {"repos": {"a": {"kinds": [], "canary": True}, "b": {"kinds": []}, "c": {"kinds": [], "canary": False}}}
    assert need(repos_conf, "canaries")(conf) == ["a"]
    assert need(repos_conf, "canaries")({"repos": {}}) == []
    three = {"repos": {n: {"kinds": [], "canary": True} for n in "xyz"}}
    assert any("two" in p for p in need(repos_conf, "canary_problems")(three, "t"))
    assert any("t" in p for p in need(repos_conf, "canary_problems")({"repos": {"t": {"kinds": [], "canary": True}}}, "t"))
    assert need(repos_conf, "canary_problems")({"repos": {".github": {"kinds": [], "canary": True}}}, "t")
    assert need(repos_conf, "canary_problems")({"repos": {"n": {"kinds": [], "canary": True}}, "no-workflows": ["n"]}, "t")
    assert need(repos_conf, "canary_problems")({"repos": {"a": {"kinds": [], "canary": "yes"}}}, "t")
    assert need(repos_conf, "canary_problems")(conf, "t") == []
    real = yaml.safe_load((ROOT / "repos.yml").read_text())
    assert need(repos_conf, "canary_problems")(real, org.test_repo(org.load(str(ROOT / "org.yml")))) == []
    assert len(need(repos_conf, "canaries")(real)) <= 2


def test_the_watch_time_is_policy_data_in_org_yml():
    conf = org.load(str(ROOT / "org.yml"))
    assert (conf.get("release") or {}).get("canary-watch-minutes") == 30
    assert need(org, "canary_watch_minutes")(conf) == 30
    assert need(org, "canary_watch_minutes")({}) == 30
    assert need(org, "canary_watch_minutes")({"release": {"canary-watch-minutes": 40}}) == 40


def test_a_canarys_callers_call_the_engine_at_v7_canary_through_the_sync():
    text = "jobs:\n  t:\n    uses: DiluxOne/.github/.github/workflows/issue-triage.yml@v7\n  o:\n    uses: actions/checkout@v7\n"
    canary = need(sync, "to_canary")(text)
    assert "issue-triage.yml@v7-canary" in canary and "actions/checkout@v7\n" in canary
    assert need(sync, "from_canary")(canary) == text
    files = {".github/workflows/issues.yml": text}
    assert need(sync, "canary_lines")(files, True)
    assert need(sync, "canary_lines")({".github/workflows/issues.yml": canary}, True) == []
    assert need(sync, "canary_lines")({".github/workflows/issues.yml": canary}, False)
    assert need(sync, "canary_lines")(files, False) == []
    # A canary's call at @v7-canary is no pin.
    assert sync.pinned_calls([canary]) == []


# C3: the canaries first, the rest after the watch ----------------------


def test_the_canary_candidate_has_its_inner_calls_at_v7_canary_and_no_tag():
    text = "jobs:\n  a:\n    uses: O/.github/.github/workflows/autopilot.yml@v7\n"
    takes(lane.rewrite_inner, "suffix")
    takes(lane.only_refs_differ, "suffix")
    takes(lane.candidate, "suffix", "base")
    moved = lane.rewrite_inner(text, CENTRAL, "v7", "canary")
    assert moved == text.replace("@v7", "@v7-canary")
    assert lane.only_refs_differ({"a.yml": text}, {"a.yml": moved}, "v7", "canary") == []
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, ".github", "workflows"))
        Path(root, ".github", "workflows", "a.yml").write_text("on:\n  workflow_call:\n" + text)
        fake = lane.Fake({"rev-parse HEAD": CANARY_SHA + "\n"})
        got = lane.candidate(CENTRAL, "v7", root=root, run=fake, suffix="canary", base="p1")
        assert got == CANARY_SHA
        assert "@v7-canary" in Path(root, ".github", "workflows", "a.yml").read_text()
        assert fake.has("git", "-C", root, "checkout", "-f", "-B", need(lane, "CANARY_BRANCH"), "p1")
        assert [list(c[2:]) for c in fake.calls if c[1:2] and str(c[1]).endswith("api-commit.py")] == [["push", need(lane, "CANARY_BRANCH"), "--onto", "HEAD~1", "--force"]]
        # Not tagged: the release moves v7-canary, never the candidate job.
        assert not [c for c in fake.calls if "tag" in c or any("refs/tags/" in str(a) for a in c)]


def shipped(canaries, canary_commit=CANARY_SHA, v7_canary_at=OLD_CANARY):
    fake = lane.Fake({"refs/tags/v7^{commit}": LEASE + "\n", "--points-at": "v7.10.0\n",
                      "refs/tags/v7-canary^{commit}": (v7_canary_at + "\n") if v7_canary_at else "",
                      "changelog.py notes": "notes\n", "gh release view": lambda a: (_ for _ in ()).throw(RuntimeError("release not found"))})
    out = need(lane, "ship")(PLAN, "O/.github", VERSION_SHA, fake, ".", canaries, canary_commit)
    return out, fake


def pushed(fake, tag):
    return [c for c in fake.calls if c[:1] == ("git",) and "push" in c and f"refs/tags/{tag}" in c]


def test_a_release_moves_v7_canary_first_and_never_v7():
    out, fake = shipped(["diluxone-fm"])
    assert out["stage"] == "canary"
    assert out["canaries"] == ["diluxone-fm"]
    assert out["canary_previous"] == OLD_CANARY and out["canary_commit"] == CANARY_SHA and out["lease"] == LEASE
    assert out["version"] == "v7.10.1" and out["previous"] == "v7.10.0" and out.get("moved_at")
    assert pushed(fake, "v7.10.1")
    assert pushed(fake, "v7-canary") == [("git", "-C", ".", "push", f"--force-with-lease=refs/tags/v7-canary:{OLD_CANARY}", "origin", "refs/tags/v7-canary")]
    assert fake.has("git", "-C", ".", "tag", "-f", "v7-canary", f"{CANARY_SHA}^{{commit}}")
    assert pushed(fake, "v7") == []
    # The summary says who gets it first, and that the required workflow
    # reaches the canaries with everyone else.
    assert "diluxone-fm" in out["canary_note"] and "org-pull-request.yml" in out["canary_note"]


def test_a_canary_tag_that_never_existed_goes_back_to_v7s_release():
    out, fake = shipped(["diluxone-fm"], v7_canary_at="")
    assert out["canary_previous"] == LEASE
    assert pushed(fake, "v7-canary") == [("git", "-C", ".", "push", "--force-with-lease=refs/tags/v7-canary:", "origin", "refs/tags/v7-canary")]


def test_a_release_with_canaries_and_no_canary_commit_tags_nothing():
    try:
        shipped(["diluxone-fm"], canary_commit="")
    except RuntimeError as err:
        assert "canary" in str(err)
    else:
        raise AssertionError("no canary commit, yet it released")


def canary_run(conclusion="success", status="completed", tag="v7-canary", created="2026-12-20T10:05:00Z", **more):
    return {"id": 9, "html_url": "https://github.com/O/diluxone-fm/actions/runs/9", "status": status, "conclusion": conclusion,
            "created_at": created, "event": "push", "head_repository": {"full_name": "O/diluxone-fm"},
            "referenced_workflows": [{"path": f"{CENTRAL}/.github/workflows/issue-triage.yml@{tag}", "ref": f"refs/tags/{tag}", "sha": CANARY_SHA}], **more}


def test_what_counts_as_a_canary_failure():
    f = need(lane, "canary_failure")
    assert not f(canary_run(), CENTRAL, "v7")
    assert f(canary_run("failure"), CENTRAL, "v7")
    assert f(canary_run("cancelled"), CENTRAL, "v7")
    assert f(canary_run("startup_failure"), CENTRAL, "v7")
    # Not started when the watch ends; one in progress has started.
    assert not f(canary_run("", "queued"), CENTRAL, "v7")
    assert f(canary_run("", "queued"), CENTRAL, "v7", ended=True)
    assert not f(canary_run("", "in_progress"), CENTRAL, "v7", ended=True)
    # #1437: a job failed in the step that counts the items it could not read.
    assert f(canary_run("success", failed_jobs=[{"name": "x / y", "steps": list(lane.READ_STEPS)}]), CENTRAL, "v7")
    # A run that does not call the engine at @v7-canary is not watched.
    assert not f(canary_run("failure", tag="v7"), CENTRAL, "v7")


class Clock:
    def __init__(self):
        self.slept = 0

    def __call__(self, s):
        self.slept += s


def watching(runs_by_poll):
    """A reader whose runs of the canary change poll by poll."""
    polls = iter(runs_by_poll)
    last = [[]]

    def read(*argv, input=None):
        words = " ".join(argv)
        if "actions/runs?" in words and "diluxone-fm" in words:
            last[0] = next(polls, last[0])
            return json.dumps(last[0])
        if "/jobs" in words:
            return json.dumps([])
        return "[]"
    return read


def canary_release():
    return {**{k: PLAN[k] for k in ("version", "previous", "major")}, "moved_at": "2026-12-20T10:00:00Z", "stage": "canary",
            "canaries": ["diluxone-fm"], "canary_previous": OLD_CANARY, "canary_commit": CANARY_SHA, "lease": LEASE}


def test_the_rest_get_it_only_after_the_watch_time_passes_green():
    fake = lane.Fake({"refs/tags/v7.10.1^{commit}": VERSION_SHA + "\n"})
    clock = Clock()
    bad = need(lane, "canary_watch")(canary_release(), "O/.github", CENTRAL, "O", run=fake, sleep=clock, minutes=30, every=120, root=".",
                            read=watching([[canary_run()], [canary_run()]]))
    assert bad is None
    assert clock.slept >= 30 * 60
    assert pushed(fake, "v7") == [("git", "-C", ".", "push", f"--force-with-lease=refs/tags/v7:{LEASE}", "origin", "refs/tags/v7")]
    assert fake.has("git", "-C", ".", "tag", "-f", "v7", f"{VERSION_SHA}^{{commit}}")
    assert pushed(fake, "v7-canary") == []


def test_v7_does_not_move_before_the_watch_time():
    moved_at = []
    fake = lane.Fake({"refs/tags/v7.10.1^{commit}": VERSION_SHA + "\n", "push": lambda a: moved_at.append(clock.slept) or ""})
    clock = Clock()
    need(lane, "canary_watch")(canary_release(), "O/.github", CENTRAL, "O", run=fake, sleep=clock, minutes=30, every=120, root=".", read=watching([[]]))
    assert moved_at and min(moved_at) >= 30 * 60


def test_the_watch_reads_the_canary_stage_from_the_lane_artifact_checked():
    d = canary_release()
    takes(lane.watched_release, "canaries")
    got = lane.watched_release(d, canaries=["diluxone-fm"])
    assert got["stage"] == "canary" and got["canaries"] == ["diluxone-fm"] and got["canary_previous"] == OLD_CANARY
    for bad in ({"canaries": ["not-a-canary"]}, {"canary_previous": "main"}, {"canary_commit": ""}, {"canaries": []}):
        try:
            lane.watched_release({**d, **bad}, canaries=["diluxone-fm"])
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad}")
    # An artifact of an older lane (no stage) is watched as today.
    old = {k: d[k] for k in ("version", "previous", "major", "moved_at")}
    assert lane.watched_release(old, canaries=["diluxone-fm"]).get("stage", "") in ("", None)


# C4: a canary that fails ----------------------------------------------


def test_a_canary_run_that_fails_puts_v7_canary_back_and_stops_the_release():
    fake = lane.Fake({"refs/tags/v7.10.1^{commit}": VERSION_SHA + "\n", "gh release view": json.dumps({"body": "notes"})})
    clock = Clock()
    bad = need(lane, "canary_watch")(canary_release(), "O/.github", CENTRAL, "O", run=fake, sleep=clock, minutes=30, every=120, root=".",
                            read=watching([[canary_run()], [canary_run("failure")]]))
    assert bad and bad.get("stopped") is True
    assert clock.slept < 30 * 60
    assert pushed(fake, "v7-canary") == [("git", "-C", ".", "push", f"--force-with-lease=refs/tags/v7-canary:{CANARY_SHA}", "origin", "refs/tags/v7-canary")]
    assert fake.has("git", "-C", ".", "tag", "-f", "v7-canary", f"{OLD_CANARY}^{{commit}}")
    assert pushed(fake, "v7") == []
    issue = [c for c in fake.calls if c[:3] == ("gh", "api", "repos/O/.github/issues")]
    assert issue and any("actions/runs/9" in str(a) for a in issue[0]) and "type=Bug" in issue[0]
    edits = [c for c in fake.calls if c[:3] == ("gh", "release", "edit")]
    assert edits and any("stopped at the canaries" in str(a) for a in edits[0])


def test_when_v7_goes_back_after_the_canaries_v7_canary_goes_back_too():
    fake = lane.Fake()
    assert need(lane, "canary_back")(canary_release(), fake) is True
    assert pushed(fake, "v7-canary") == [("git", "-C", ".", "push", f"--force-with-lease=refs/tags/v7-canary:{CANARY_SHA}", "origin", "refs/tags/v7-canary")]


def test_a_canary_run_never_started_when_the_watch_ends_stops_it_too():
    fake = lane.Fake({"refs/tags/v7.10.1^{commit}": VERSION_SHA + "\n", "gh release view": json.dumps({"body": "notes"})})
    bad = need(lane, "canary_watch")(canary_release(), "O/.github", CENTRAL, "O", run=fake, sleep=Clock(), minutes=30, every=120, root=".",
                            read=watching([[canary_run("", "queued")]]))
    assert bad and bad.get("stopped") is True
    assert pushed(fake, "v7") == []


def test_a_forks_run_in_a_canary_never_stops_a_release():
    fork = canary_run("failure", event="pull_request", head_repository={"full_name": "someone/diluxone-fm"})
    fake = lane.Fake({"refs/tags/v7.10.1^{commit}": VERSION_SHA + "\n"})
    assert need(lane, "canary_watch")(canary_release(), "O/.github", CENTRAL, "O", run=fake, sleep=Clock(), minutes=30, every=120, root=".",
                             read=watching([[fork]])) is None
    assert pushed(fake, "v7")


# C5: no canary ---------------------------------------------------------


def test_with_no_canary_a_release_moves_v7_as_today_and_says_so():
    out, fake = shipped([])
    assert out.get("stage", "") in ("", None)
    assert pushed(fake, "v7") == [("git", "-C", ".", "push", f"--force-with-lease=refs/tags/v7:{LEASE}", "origin", "refs/tags/v7")]
    assert pushed(fake, "v7-canary") == []
    assert out["canary_note"] == "no canary is named in repos.yml: every repository gets it at once"




def test_with_no_canary_named_the_lane_builds_no_canary_commit_and_its_summary_says_so(tmp_path):
    # The candidate job's step prints no commit when repos.yml names none.
    (tmp_path / "repos.yml").write_text("repos:\n  a: {kinds: []}\n")
    got = subprocess.run([sys.executable, str(ROOT / "scripts/release-lane.py"), "candidate", "--suffix", "canary", "--config", str(tmp_path)],
                         capture_output=True, text=True, timeout=60)
    assert got.returncode == 0 and got.stdout.strip() == ""
    assert need(lane, "canary_note")("v7", []) == "no canary is named in repos.yml: every repository gets it at once"


# The wiring ------------------------------------------------------------


def test_the_workflows_wire_it():
    lw = yaml.safe_load((ROOT / ".github/workflows/release-lane.yml").read_text())
    cand = lw["jobs"]["candidate"]
    assert "canary" in cand["outputs"]
    assert any("--suffix canary" in str(s.get("run") or "") for s in cand["steps"])
    act = lw["jobs"]["act"]
    step = next(s for s in act["steps"] if s.get("id") == "act")
    assert "needs.candidate.outputs.canary" in str(step.get("env"))
    assert "--canary-commit" in step["run"]
    ww = yaml.safe_load((ROOT / ".github/workflows/release-watch.yml").read_text())
    watch = ww["jobs"]["watch"]
    # The canaries' watch and then the usual 30 minutes fit in the job.
    assert watch["timeout-minutes"] >= 30 + 30 + 10
    assert watch["concurrency"]["group"] == "release-lane-move"
    got = subprocess.run([sys.executable, str(ROOT / "scripts/release-lane.py"), "--test"], capture_output=True, text=True, timeout=600)
    assert got.returncode == 0, got.stdout[-3000:]


# The review of #1603 ---------------------------------------------------


def failed_push(remote_canary):
    """A Fake whose tag pushes fail and whose remote `v7-canary`, once
    fetched, is at `remote_canary`: the local tag `move` set never counts."""
    state = {"fetched": False}

    def rev_parse(argv):
        if not state["fetched"]:
            return OLD_CANARY + "\n"  # the local tag move() just set
        return remote_canary + "\n"

    def fetch(argv):
        state["fetched"] = True
        return ""

    def push(argv):
        raise RuntimeError("push refused: HTTP 502")
    return lane.Fake({"fetch": fetch, "push": push, "refs/tags/v7-canary^{commit}": rev_parse,
                      "gh release view": json.dumps({"body": "notes"})})


def test_a_failed_push_while_the_remote_v7_canary_is_still_the_release_raises():
    fake = failed_push(CANARY_SHA)
    try:
        lane.canary_stop(canary_release(), canary_run("failure"), "O/.github", fake, ".")
    except RuntimeError:
        pass
    else:
        raise AssertionError("a failed push left the canaries on the release and was reported as moved by something else")
    assert not [c for c in fake.calls if c[:3] == ("gh", "release", "edit")]
    fake = failed_push(CANARY_SHA)
    try:
        lane.canary_back(canary_release(), fake, ".")
    except RuntimeError:
        pass
    else:
        raise AssertionError("canary_back took a failed push for a tag moved by something else")


def test_a_v7_canary_another_release_moved_stays_and_is_said():
    fake = failed_push("f" * 40)
    assert lane.canary_stop(canary_release(), canary_run("failure"), "O/.github", fake, ".") is False
    edits = [c for c in fake.calls if c[:3] == ("gh", "release", "edit")]
    assert edits and any("stays where something else moved it" in str(a) for a in edits[0])
    assert lane.canary_back(canary_release(), failed_push("f" * 40), ".") is False


class Got:
    def __init__(self, returncode, stderr=""):
        self.returncode, self.stderr, self.stdout = returncode, stderr, ""


def test_only_a_404_means_the_canary_tag_is_not_there_yet():
    ready = need(sync, "canary_tag_ready")
    assert ready(7, run=lambda *a, **k: Got(0)) is True
    assert ready(7, run=lambda *a, **k: Got(1, "gh: Not Found (HTTP 404)")) is False
    for err in ("gh: Bad Gateway (HTTP 502)", "gh: API rate limit exceeded (HTTP 403)", "gh: Bad credentials (HTTP 401)"):
        try:
            ready(7, run=lambda *a, **k: Got(1, err))
        except RuntimeError:
            continue
        raise AssertionError(f"{err} was taken for a tag that is not there")


def test_the_watch_stages_each_fit_in_their_tokens_hour_and_the_jobs_limit():
    ww = yaml.safe_load((ROOT / ".github/workflows/release-watch.yml").read_text())
    watch = ww["jobs"]["watch"]
    assert watch["timeout-minutes"] == lane.WATCH_TIMEOUT
    assert lane.watch_stages_fit(org.CANARY_WATCH_MAX)
    assert not lane.watch_stages_fit(org.CANARY_WATCH_MAX + 10)
    assert org.canary_watch_minutes({"release": {"canary-watch-minutes": org.CANARY_WATCH_MAX}}) == org.CANARY_WATCH_MAX
    try:
        org.canary_watch_minutes({"release": {"canary-watch-minutes": org.CANARY_WATCH_MAX + 1}})
    except ValueError:
        pass
    else:
        raise AssertionError("a canaries' watch longer than its tokens' hour was taken")
    runs = [str(s.get("run") or "") for s in watch["steps"] if "release-lane.py watch" in str(s.get("run") or "")]
    assert ["--stage canaries" in runs[0], "--stage repositories" in runs[1]] == [True, True]
    seen = []
    lane.check_workflow(lambda name, got, want=True: seen.append((name, got == want)))
    mine = [ok for name, ok in seen if name.startswith("#1445 workflow: the watch")]
    assert mine and all(mine)


def run_stage(tmp_path, monkeypatch, release, *argv):
    rel = tmp_path / "release.json"
    rel.write_text(json.dumps(release))
    fake = lane.Fake()
    monkeypatch.setattr(lane, "sh", lambda *a, input=None, env=None: fake(*a, input=input))
    monkeypatch.setattr(lane, "canaries_named", lambda config: ["diluxone-fm"])
    monkeypatch.setattr(lane, "watch", lambda *a, **k: fake("WATCHED") and None)
    code = lane.main(["watch", "--repo", "O/.github", "--release", str(rel), *argv])
    return code, fake


def test_the_repositories_stage_watches_nothing_once_the_canaries_stopped_it(tmp_path, monkeypatch):
    state = tmp_path / "stage.json"
    state.write_text(json.dumps({"go": False}))
    code, fake = run_stage(tmp_path, monkeypatch, canary_release(), "--stage", "repositories", "--state", str(state))
    assert code == 0 and not fake.has("WATCHED")
    state.write_text(json.dumps({"go": True, "moved_at": "2026-12-20T10:40:00Z"}))
    code, fake = run_stage(tmp_path, monkeypatch, canary_release(), "--stage", "repositories", "--state", str(state))
    assert code == 0 and fake.has("WATCHED")
    state.write_text("{}")
    code, _ = run_stage(tmp_path, monkeypatch, canary_release(), "--stage", "repositories", "--state", str(state))
    assert code == 1


def test_a_release_with_no_canary_passes_the_canaries_stage_on(tmp_path, monkeypatch):
    state = tmp_path / "stage.json"
    plain = {k: canary_release()[k] for k in ("version", "previous", "major", "moved_at")}
    code, fake = run_stage(tmp_path, monkeypatch, plain, "--stage", "canaries", "--state", str(state))
    assert code == 0 and not fake.has("WATCHED")
    assert json.loads(state.read_text()) == {"go": True, "moved_at": plain["moved_at"]}
