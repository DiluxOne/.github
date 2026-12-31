"""#1995: a write of the release that fails with GitHub's own error is tried
again, 4 times in all, and what it leaves is read before each new try, so a
version that passed every scenario is not thrown away and nothing is made
twice. `World` is a fake gh and git that keeps GitHub's state (the branch,
the pull request, its merge, the tags, the Release) apart from the
checkout's own tags, and fails each write as a test asks: before GitHub did
it, or after."""
import importlib.util
import json
import subprocess
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release_lane_1995", ROOT / "scripts/release-lane.py")
lane = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lane)

REPO = "O/.github"
PLAN = {"version": "v7.10.1", "major": "v7", "previous": "v7.10.0", "sha": "p1"}
BRANCH = "chore/release-v7.10.1"
# What GitHub answers when the failure is its own.
HTTP = "gh: Server Error (HTTP 502)"
GIT = "fatal: unable to access 'https://github.com/O/.github/': The requested URL returned error: 502"
CUT = "send-pack: unexpected disconnect while reading sideband packet\nfatal: the remote end hung up unexpectedly"
GRAPHQL = "GraphQL: Something went wrong while executing your query on 2026-12-31T00:05:58Z."
OWN = {"http": HTTP, "git": GIT, "cut": CUT, "graphql": GRAPHQL}


class World:
    """GitHub and a checkout. `faults`: per write, what its tries do in
    order, (whether GitHub does it all the same, the error it answers); past
    the list it works. `tries` counts the writes asked for, `landed` those
    GitHub did. `unread`: the error of every read of the remote's tags."""

    def __init__(self, faults=None, stale=False, behind=False, queue=False, released=False, pending="", unread=""):
        self.faults = {key: list(value) for key, value in (faults or {}).items()}
        self.behind, self.queue, self.pending, self.unread = behind, queue, pending, unread
        self.tries, self.landed, self.waits, self.merges = Counter(), Counter(), [], []
        self.remote = {"v7": "c0", "v7.10.0": "c0", "v7-canary": "k0"}
        self.local = dict(self.remote)
        self.branch, self.commits = "old" if stale else "", {"old": ("t0", "p0")}
        self.pulls = [{"number": 690, "title": "old", "body": lane.MARK + "\nold", "author": {"login": min(lane.lane_logins())}}] if stale else []
        self.merged = self.queued = False
        self.releases = [{"name": "v7.10.1", "body": "engine-release.yml's"}] if released else []

    def write(self, key, land):
        self.tries[key] += 1
        lands, error = self.faults[key].pop(0) if self.faults.get(key) else (True, "")
        out = ""
        if lands:
            out = land() or ""
            self.landed[key] += 1
        if error:
            raise RuntimeError(error)
        return out

    def sleep(self, seconds):
        self.waits.append(seconds)

    def tries_waits(self):
        """The waits between tries, without the merge's own polls."""
        return [s for s in self.waits if s != 30]

    def commit(self, parent="p1"):
        self.branch = f"h{len(self.commits)}"
        self.commits[self.branch] = ("t1", parent)
        return f"{BRANCH} is at {self.branch} on GitHub, signed by GitHub.\n"

    def __call__(self, *argv, input=None, env=None):
        if argv[0] == "gh":
            return self.gh(argv[1:])
        if argv[0] == "git":
            assert argv[1] == "-C"
            return self.git(argv[3:])
        if argv[1].endswith("api-commit.py"):
            return self.write("branch", self.commit)
        return "# Changelog\n" if argv[2] == "build" else "notes\n"

    def gh(self, argv):
        kind = argv[:2]
        value = {flag: argv[argv.index(flag) + 1] for flag in ("--title", "--body", "--notes", "--match-head-commit") if flag in argv}
        if kind == ("run", "list"):
            return "[]"
        if kind == ("api", "graphql"):
            return self.pending or json.dumps({"data": {"repository": {"pullRequest": {"isInMergeQueue": self.queued, "autoMergeRequest": None}}}})
        if kind == ("pr", "list"):
            return json.dumps(self.pulls)
        if kind == ("pr", "create"):
            def create():
                if self.pulls:
                    raise RuntimeError("a pull request already exists")
                self.pulls.append({"number": 700, "title": value["--title"], "body": value["--body"], "author": {"login": min(lane.lane_logins())}})
                return f"https://github.com/{REPO}/pull/700\n"
            return self.write("create", create)
        if kind == ("pr", "edit"):
            return self.write("edit", lambda: self.pulls[0].update(title=value["--title"], body=value["--body"]))
        if kind == ("pr", "update-branch"):
            def update():
                self.behind = False
                self.commit(self.branch)
            return self.write("update", update)
        if kind == ("pr", "merge"):
            self.merges.append(value["--match-head-commit"])

            def merge():
                assert value["--match-head-commit"] == self.branch and not self.merged
                self.queued, self.merged = self.queue, not self.queue
            return self.write("merge", merge)
        if kind == ("pr", "view"):
            if self.queued and "statusCheckRollup" in argv[-1]:
                self.queued, self.merged = False, True  # the queue merges it by the next look
                shown = False
            else:
                shown = self.merged
            return json.dumps({"title": self.pulls[0]["title"], "body": self.pulls[0]["body"].rstrip("\n").replace("\n", "\r\n"),
                               "mergedAt": "2026-12-31T00:10:00Z" if shown else None, "mergeCommit": {"oid": "m1"} if shown else None,
                               "state": "MERGED" if shown else "OPEN", "headRefOid": self.branch, "mergeStateStatus": "BEHIND" if self.behind else "CLEAN",
                               "statusCheckRollup": [{"name": "ci", "status": "COMPLETED"}]})
        if kind == ("pr", "checks"):
            return json.dumps([{"name": "ci", "bucket": "pass"}])
        if kind == ("release", "view"):
            if self.faults.get("look"):
                raise RuntimeError(self.faults["look"].pop(0)[1])
            if not self.releases:
                raise RuntimeError("release not found")
            return json.dumps(dict(self.releases[0], tagName="v7.10.1"))
        if kind == ("release", "create"):
            def publish():
                if self.releases:
                    raise RuntimeError("a release with the same tag name already exists: v7.10.1")
                self.releases.append({"name": value["--title"], "body": value["--notes"]})
            return self.write("release", publish)
        if kind == ("release", "edit"):
            def edit():
                if not self.releases:
                    raise RuntimeError("release not found")
                self.releases[0].update(name=value["--title"], body=value["--notes"])
            return self.write("release-edit", edit)
        raise AssertionError(f"gh {argv}")

    def git(self, argv):
        if argv[0] == "fetch":
            if "--tags" in argv:
                self.local.update(self.remote)  # a local tag the remote lacks stays, as git keeps it
            return ""
        if argv[0] == "ls-remote":
            if self.unread:
                raise RuntimeError(self.unread)
            refs = {f"refs/tags/{name}": at for name, at in self.remote.items()}
            if self.branch:
                refs[f"refs/heads/{BRANCH}"] = self.branch
            return "".join(f"{refs[r]}\t{r}\n" for r in argv if r in refs)
        if argv[0] == "rev-parse":
            name = argv[-1]
            if name.startswith("refs/tags/"):
                tag = name.removeprefix("refs/tags/").removesuffix("^{commit}")
                if tag not in self.local:
                    raise RuntimeError("exit 1")
                return self.local[tag] + "\n"
            if name.endswith("^{tree}"):
                at = name[:-len("^{tree}")]
                return ("t1" if at == "HEAD" else self.commits[at][0]) + "\n"
            if name.endswith("^"):
                return ("p1" if name == "m1^" else self.commits[name[:-1]][1]) + "\n"
            return {"origin/main": "p1"}[name] + "\n"
        if argv[0] == "tag":
            if "--points-at" in argv:
                return "".join(f"{name}\n" for name, at in self.local.items() if at == argv[argv.index("--points-at") + 1])
            if argv[1] == "-f":
                self.local[argv[2]] = argv[3].removesuffix("^{commit}")
            else:
                assert argv[1] not in self.local, "the local tag is made once"
                self.local[argv[1]] = argv[2]
            return ""
        if argv[0] == "push":
            tag = argv[-1].removeprefix("refs/tags/")
            leased = f"--force-with-lease=refs/tags/{tag}:"  # a lease on another ref is no lease on this one
            lease = next((a.removeprefix(leased) for a in argv if a.startswith(leased)), None)

            def push():
                there = self.remote.get(tag, "")
                if there == self.local[tag]:
                    return
                if lease is None and there:
                    raise RuntimeError(f" ! [rejected] {tag} -> {tag} (already exists)")
                if lease is not None and there != lease:
                    raise RuntimeError(f" ! [rejected] {tag} -> {tag} (stale info)")
                self.remote[tag] = self.local[tag]
            return self.write({"v7": "move", "v7-canary": "canary"}.get(tag, "tag"), push)
        assert argv[0] in ("checkout", "commit", "diff", "merge-base"), argv
        return ""


# Each write of a release: what its world needs, and how its error names it.
WRITES = {
    "branch": ({}, "pushing the branch chore/release-v7.10.1"),
    "create": ({}, "opening the release pull request"),
    "edit": ({"stale": True}, "editing the release pull request #690"),
    "update": ({"behind": True}, "updating the release pull request #700 with main"),
    "merge": ({}, "merging the release pull request #700"),
    "tag": ({}, "pushing the tag v7.10.1"),
    "move": ({}, "moving v7"),
    "canary": ({}, "moving v7-canary"),
    "release": ({}, "publishing the Release v7.10.1"),
    "release-edit": ({"released": True}, "publishing the Release v7.10.1"),
}
each_write = pytest.mark.parametrize("key", list(WRITES))


def play(tmp_path, monkeypatch, key, faults, **more):
    """A release whose write KEY meets FAULTS (or each write its own, a
    dict): (what release() returned, or
    {"raised": its error}, the World)."""
    monkeypatch.delenv("DX_RELEASE_TOKEN", raising=False)
    world = World(**{"faults": faults if isinstance(faults, dict) else {key: faults}, **WRITES.get(key, ({}, ""))[0], **more})
    canaries = {"canaries": ("O/a",), "canary_commit": "k1"} if key == "canary" else {}
    try:
        out = lane.release(PLAN, REPO, run=world, sleep=world.sleep, minutes=5, root=str(tmp_path), **canaries)
    except RuntimeError as err:
        out = {"raised": str(err)}
    return out, world


def released(out, world, key):
    """The version is out, in full, and nothing of it was made twice."""
    assert out.get("moved_at") and "error" not in out, out
    assert world.remote["v7.10.1"] == "m1"
    assert (world.remote["v7"], world.remote["v7-canary"]) == (("c0", "k1") if key == "canary" else ("m1", "k0"))
    assert len(world.pulls) == 1 and world.merged and world.pulls[0]["title"] == "chore: release v7.10.1"
    assert len(world.releases) == 1 and world.releases[0]["body"].endswith("notes\n")
    assert all(n == 1 for n in world.landed.values()), world.landed


# C2

@pytest.mark.parametrize("error", list(OWN))
@each_write
def test_c2_a_write_github_did_before_it_failed_is_found_and_never_done_twice(tmp_path, monkeypatch, key, error):
    out, world = play(tmp_path, monkeypatch, key, [(True, OWN[error])])
    released(out, world, key)
    assert world.tries[key] == 1
    assert world.tries_waits() == [5]


@each_write
def test_c2_a_write_github_did_not_do_is_done_by_the_next_try(tmp_path, monkeypatch, key):
    # For a tag: the local one, made before the push, never passes for it.
    out, world = play(tmp_path, monkeypatch, key, [(False, GIT), (False, HTTP)])
    released(out, world, key)
    assert world.tries[key] == 3
    assert world.tries_waits() == [5, 10]


@each_write
def test_c2_a_write_whose_last_try_landed_is_found_by_a_last_read(tmp_path, monkeypatch, key):
    out, world = play(tmp_path, monkeypatch, key, [(False, HTTP)] * 3 + [(True, HTTP)])
    released(out, world, key)
    assert world.tries[key] == 4
    assert world.tries_waits() == [5, 10, 20]


def test_c2_the_merge_that_failed_but_joined_the_queue_is_not_asked_for_again(tmp_path, monkeypatch):
    out, world = play(tmp_path, monkeypatch, "merge", [(True, HTTP)], queue=True)
    released(out, world, "merge")
    assert world.tries["merge"] == 1


def test_c2_a_merge_nobody_can_say_was_done_is_never_asked_for_again(tmp_path, monkeypatch):
    out, world = play(tmp_path, monkeypatch, "merge", [(False, HTTP)], pending="not JSON")
    assert world.tries["merge"] == 1
    assert "merging the release pull request #700 failed 4 times" in out.get("raised", ""), out
    assert "v7.10.1" not in world.remote and world.remote["v7"] == "c0"


def test_c2_the_merge_follows_the_head_of_a_branch_found_pushed(tmp_path, monkeypatch):
    _, world = play(tmp_path, monkeypatch, "branch", [(True, CUT)])
    assert world.merges == [world.branch] == ["h1"]


def test_c2_an_earlier_lanes_branch_is_never_taken_for_the_push_that_failed(tmp_path, monkeypatch):
    out, world = play(tmp_path, monkeypatch, "branch", [(False, HTTP)], stale=True)
    released(out, world, "branch")
    assert (world.tries["branch"], world.branch) == (2, "h1")


def test_c2_the_remote_is_read_and_never_the_checkouts_own_tags(tmp_path):
    # On a real git: a local tag the remote lacks stays after a fetch.
    assert hasattr(lane, "remote_tag"), "the lane has no read of the remote's own tags"
    def git(*argv, at="work"):
        return lane.sh("git", "-C", str(tmp_path / at), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *argv).strip()
    work = str(tmp_path / "work")
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "origin.git")], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", work], check=True)
    git("remote", "add", "origin", str(tmp_path / "origin.git"))
    git("commit", "-q", "--allow-empty", "-m", "main")
    base = git("rev-parse", "HEAD")
    (tmp_path / "work" / "CHANGELOG.md").write_text("new\n")
    git("add", "-A")
    git("commit", "-q", "-m", "release")
    head = git("rev-parse", "HEAD")
    git("tag", "v7.10.1", head)
    assert lane.at_tag("v7.10.1", root=work) == head
    assert lane.remote_tag("v7.10.1", root=work) == ""
    git("push", "-q", "origin", "v7.10.1", f"{head}:refs/heads/{BRANCH}", f"{base}:refs/heads/old")
    assert lane.remote_tag("v7.10.1", root=work) == head
    # An annotated tag is read as the commit it is at.
    git("tag", "-a", "-m", "x", "v7", base)
    git("push", "-q", "origin", "v7")
    assert lane.remote_tag("v7", root=work) == base
    # The branch is the lane's only with its tree and its parent.
    assert lane.pushed_release(BRANCH, base, root=work) == head
    assert lane.pushed_release(BRANCH, head, root=work) == ""
    assert lane.pushed_release("gone", base, root=work) == ""
    git("commit", "-q", "--allow-empty", "-m", "other")
    git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    assert lane.pushed_release(BRANCH, base, root=work) == ""


# C3

@each_write
def test_c3_a_write_that_fails_its_four_tries_ends_the_job_naming_it_and_the_last_error(tmp_path, monkeypatch, key):
    last = "gh: the last answer (HTTP 503)"
    out, world = play(tmp_path, monkeypatch, key, [(False, HTTP), (False, GIT), (False, GRAPHQL), (False, last)])
    assert world.tries[key] == 4
    assert world.tries_waits() == [5, 10, 20]
    said = out.get("raised") or out.get("error") or ""
    assert f"{WRITES[key][1]} failed 4 times; GitHub's last answer: {last}" in said, out
    assert "no longer at" not in said
    if key.startswith("release"):
        # `vN` is at the commit the scenarios tried, and the watch still runs.
        assert world.remote["v7"] == "m1" and out.get("moved_at", "")
        return
    assert (world.remote["v7"], world.remote["v7-canary"]) == ("c0", "k0")
    assert not out.get("moved_at") and not world.releases
    assert ("raised" in out) == (key not in ("move", "canary"))
    assert ("v7.10.1" in world.remote) == (key in ("move", "canary"))


@pytest.mark.parametrize("key", ["move", "canary"])
def test_c3_a_move_that_cannot_be_read_at_the_end_says_so(tmp_path, monkeypatch, key):
    out, world = play(tmp_path, monkeypatch, key, [(False, HTTP)], unread=GIT)
    assert world.tries[key] == 1  # never written again without knowing
    tag = "v7" if key == "move" else "v7-canary"
    assert f"where {tag} is could not be read" in out.get("error", ""), out
    assert "did not move" not in out.get("error", "") and not out.get("moved_at")
    assert f"moving {tag} failed 4 times" in out.get("error", "") and GIT in out.get("error", "")


@pytest.mark.parametrize("key", ["move", "canary"])
def test_c3_only_a_refused_lease_says_the_tag_was_elsewhere(tmp_path, monkeypatch, key):
    out, _ = play(tmp_path, monkeypatch, key, [(False, "! [rejected] v7 -> v7 (stale info)")])
    assert "did not move: it was no longer at" in out.get("error", "") and not out.get("moved_at")
    out, _ = play(tmp_path, monkeypatch, key, [(False, "remote: error: GH013: Repository rule violations found")])
    assert "did not move" in out.get("error", "") and "GH013" in out.get("error", "") and "no longer at" not in out.get("error", "")


def test_c3_a_move_whose_read_is_refused_is_not_said_to_have_stayed(tmp_path, monkeypatch):
    out, world = play(tmp_path, monkeypatch, "move", [(True, HTTP)], unread="fatal: Authentication failed")
    assert world.tries_waits() == [5] and world.remote["v7"] == "m1"
    assert "where v7 is could not be read" in out.get("error", "") and "did not move" not in out.get("error", "")


# C4

REFUSALS = {
    "permission": "gh: Resource not accessible by integration (HTTP 403)",
    "ruleset": "remote: error: GH013: Repository rule violations found for refs/tags/v7.\nremote: - Required status check \"connection timed out\" is expected.",
    "check": "GraphQL: Required status check \"timeout\" is expected. (mergePullRequest)",
    "conflict": "gh: Conflict (HTTP 409)",
    "lease": " ! [rejected] v7 -> v7 (stale info)",
    # What git prints after a refusal is not a connection cut.
    "git-permission": "error: RPC failed; HTTP 403 curl 22 The requested URL returned error: 403\nsend-pack: unexpected disconnect while reading sideband packet\n"
                      "fatal: the remote end hung up unexpectedly",
}


@pytest.mark.parametrize("refusal", list(REFUSALS))
@each_write
def test_c4_a_write_refused_for_any_other_reason_is_not_tried_again(tmp_path, monkeypatch, key, refusal):
    out, world = play(tmp_path, monkeypatch, key, [(False, REFUSALS[refusal])] * 4)
    assert world.tries[key] == 1
    assert world.tries_waits() == []
    assert REFUSALS[refusal] in (out.get("raised") or out.get("error") or ""), out
    assert world.remote["v7"] == ("m1" if key.startswith("release") else "c0") and world.remote["v7-canary"] == "k0"
    assert world.tries["release" if key == "release-edit" else "release-edit"] == 0, "the refusal of one is not hidden by the other"


@each_write
def test_c4_a_refusal_after_a_failed_try_ends_the_tries(tmp_path, monkeypatch, key):
    out, world = play(tmp_path, monkeypatch, key, [(False, HTTP), (False, REFUSALS["permission"])])
    assert world.tries[key] == 2
    assert world.tries_waits() == [5]
    assert "HTTP 403" in (out.get("raised") or out.get("error") or ""), out


def test_c4_a_release_that_cannot_be_looked_at_is_not_created(tmp_path, monkeypatch):
    out, world = play(tmp_path, monkeypatch, "look", [(False, REFUSALS["permission"])])
    assert not world.releases and world.tries["release"] == 0
    assert "HTTP 403" in out.get("error", "") and out.get("moved_at", "")


def test_c4_a_release_made_by_the_workflow_first_is_edited(tmp_path, monkeypatch):
    # Not there when it is looked for, there when it is created.
    out, world = play(tmp_path, monkeypatch, "look", [(False, "release not found")], released=True)
    assert out.get("moved_at", "") and "error" not in out, out
    assert (world.tries["release"], world.tries["release-edit"]) == (1, 1)
    assert world.releases == [{"name": "v7.10.1", "body": "notes\n"}]


def test_c4_an_already_exists_after_a_failed_try_is_looked_for_and_never_created_again(tmp_path, monkeypatch):
    exists = "a pull request for branch \"chore/release-v7.10.1\" into branch \"main\" already exists"
    out, world = play(tmp_path, monkeypatch, "create", [(False, GRAPHQL), (False, exists)])
    assert world.tries["create"] == 2
    assert world.tries_waits() == [5, 10, 20]
    assert "opening the release pull request failed 4 times" in out.get("raised", "") and exists in out.get("raised", "")
    # On the first try it is a refusal.
    out, world = play(tmp_path, monkeypatch, "create", [(False, exists)])
    assert (world.tries["create"], world.tries_waits(), out.get("raised", "")) == (1, [], exists)


@pytest.mark.parametrize("text", [
    "HTTP 500: Internal Server Error (https://api.github.com/graphql)", "gh: Server Error (HTTP 503)", "HTTP 504: Gateway Timeout", "non-200 OK status code: 502 Bad Gateway",
    "error: RPC failed; HTTP 502 curl 22 The requested URL returned error: 502", " ! [remote rejected] v7 -> v7 (Internal Server Error)",
    "read tcp 10.0.0.1:1->140.82.112.5:443: read: connection reset by peer", "fatal: Recv failure: Connection was reset", "Post \"https://api.github.com/graphql\": EOF",
    "unexpected EOF", "fatal: early EOF", "Failed to connect to github.com port 443: Connection timed out", "net/http: TLS handshake timeout", HTTP, GIT, CUT, GRAPHQL])
def test_c4_what_counts_as_githubs_own_error(text):
    assert lane.github_own_error(text)


@pytest.mark.parametrize("text", list(REFUSALS.values()) + [
    "", "HTTP 422: Validation Failed", "HTTP 404: Not Found", "API rate limit exceeded for installation ID 1", "HTTP 429: too many requests",
    "Required status check \"timeout\" is expected", "release not found", "fatal: Authentication failed", "#502 is open on chore/release-v7.10.1"])
def test_c4_what_does_not(text):
    assert not lane.github_own_error(text)


def test_c4_a_release_there_but_not_shown_yet_is_looked_for(tmp_path, monkeypatch):
    # The first create made it and failed; every read is a moment late.
    gone = (False, "release not found")
    out, world = play(tmp_path, monkeypatch, "release", {"release": [(True, HTTP)], "look": [gone] * 3, "release-edit": [gone]})
    assert out.get("moved_at", "") and "error" not in out, out
    assert (world.tries["release"], world.landed["release"], len(world.releases)) == (2, 1, 1)
    assert world.tries_waits() == [5, 10]
