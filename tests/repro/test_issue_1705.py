"""#1705: GitHub can answer `POST git/commits` with `Tree SHA does not
exist (HTTP 422)` for a tree it made a moment before (not yet visible).
`api-commit.py push` ended the round at that first refusal. It now waits
and sends the same commit again, a fixed number of times (C1, C2); any
other refusal still ends the push at the first one, without waiting (C3).
Real git repositories; GitHub stood in by a bare one (#1320's stand-in),
wrapped so that it refuses the requests the test names."""
import importlib.util
import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_issue_1320 import GitHub, Repo, git  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TREE_GONE = "POST repos/o/r/git/commits: gh: Tree SHA does not exist (HTTP 422)"
FORBIDDEN = "POST repos/o/r/git/commits: gh: Resource not accessible by integration (HTTP 403)"


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "api-commit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Refusing(GitHub):
    """The stand-in, refusing the first `times` requests that match
    (method, path suffix) with `message`."""

    def __init__(self, origin, tmp, times, message, method="POST", suffix="/git/commits"):
        super().__init__(origin, tmp)
        self.left, self.message, self.method, self.suffix = times, message, method, suffix
        self.refused = 0
        self.bodies = []

    def __call__(self, method, path, body=None):
        if method == self.method and path.endswith(self.suffix):
            self.bodies.append(body)
            if self.left > 0:
                self.left -= 1
                self.refused += 1
                self.calls.append((method, path))
                raise RuntimeError(self.message)
        return super().__call__(method, path, body)


def a_branch(tmp):
    """A branch on GitHub, and one local commit it lacks."""
    r = Repo(tmp)
    r.commit("chore: base", {"a.txt": "a\n"})
    git(r.work, "push", "-q", "origin", "main")
    r.checkout("-b", "fix/1705-x")
    git(r.work, "push", "-q", "origin", "fix/1705-x")
    on_github = r.head()
    r.commit("fix: the round's work (C1)", {"b.txt": "b\n", "c.txt": "c\n"})
    return r, on_github


def pushed(mod, repo, api, waits):
    """push's new head on GitHub, or its refusal as a string (never raised,
    so the base fails on an assertion). The waits are recorded, never slept."""
    kwargs = {"sleep": waits.append} if "sleep" in inspect.signature(mod.push).parameters else {}
    try:
        return mod.push("o/r", "fix/1705-x", api=api, cwd=str(repo.work), **kwargs)
    except RuntimeError as exc:
        return f"refused: {exc}"


# --- C1: refused once with Tree SHA does not exist: sent again, pushed -------

def test_c1_a_commit_refused_once_for_its_tree_is_sent_again_and_pushed(tmp_path):
    mod = load("api_commit_1705_c1")
    r, on_github = a_branch(tmp_path)
    api = Refusing(r.origin, tmp_path, 1, TREE_GONE)
    waits = []
    head = pushed(mod, r, api, waits)
    assert not head.startswith("refused"), head
    assert git(r.origin, "rev-parse", "refs/heads/fix/1705-x").strip() == head
    assert git(r.origin, "rev-parse", f"{head}^{{tree}}").strip() == r.head("HEAD^{tree}")
    assert git(r.origin, "log", "-1", "--format=%s", head).strip() == "fix: the round's work (C1)"
    assert len(api.bodies) == 2 and api.bodies[0] == api.bodies[1], "the same commit is not sent again"
    assert len(waits) == 1 and waits[0] > 0, "it does not wait before asking again"


# --- C2: refused every time: fails after a fixed number, branch not moved ----

def test_c2_a_commit_refused_every_time_fails_after_four_tries_and_the_branch_stays(tmp_path):
    mod = load("api_commit_1705_c2")
    r, on_github = a_branch(tmp_path)
    api = Refusing(r.origin, tmp_path, 99, TREE_GONE)
    waits = []
    got = pushed(mod, r, api, waits)
    commit = r.head()
    assert got == f"refused: {commit[:12]}: {TREE_GONE} (writing b.txt, c.txt)"
    assert api.refused == 4, f"asked {api.refused} times, not a fixed 4"
    assert waits == [2, 4, 8]
    assert git(r.origin, "rev-parse", "refs/heads/fix/1705-x").strip() == on_github, "the branch moved"
    assert not [c for c in api.calls if "/git/refs" in c[1] and c[0] in ("POST", "PATCH")], "a ref was written"


def test_c2_the_branch_moved_to_a_commit_not_yet_visible_is_asked_again(tmp_path):
    mod = load("api_commit_1705_c2r")
    r, on_github = a_branch(tmp_path)
    api = Refusing(r.origin, tmp_path, 1, "PATCH repos/o/r/git/refs/heads/fix/1705-x: gh: Object does not exist (HTTP 422)",
                   method="PATCH", suffix="/git/refs/heads/fix/1705-x")
    waits = []
    head = pushed(mod, r, api, waits)
    assert not head.startswith("refused"), head
    assert git(r.origin, "rev-parse", "refs/heads/fix/1705-x").strip() == head
    assert waits == [2]


# --- C3: any other refusal: at the first one, without waiting ----------------

def test_c3_a_403_ends_the_push_at_the_first_refusal_without_waiting(tmp_path):
    mod = load("api_commit_1705_c3")
    assert "sleep" in inspect.signature(mod.push).parameters, "push's wait cannot be watched: no `sleep` to tell it did not wait"
    r, on_github = a_branch(tmp_path)
    api = Refusing(r.origin, tmp_path, 99, FORBIDDEN)
    waits = []
    got = pushed(mod, r, api, waits)
    assert got == f"refused: {r.head()[:12]}: {FORBIDDEN} (writing b.txt, c.txt)"
    assert (api.refused, waits) == (1, [])
    assert git(r.origin, "rev-parse", "refs/heads/fix/1705-x").strip() == on_github


def test_c3_other_422s_and_a_missing_reference_are_not_asked_again(tmp_path):
    for i, message in enumerate(("POST repos/o/r/git/commits: gh: Validation Failed (HTTP 422)",
                                 "POST repos/o/r/git/commits: gh: API rate limit exceeded (HTTP 403)",
                                 "PATCH repos/o/r/git/refs/heads/fix/1705-x: gh: Reference does not exist (HTTP 422)")):
        mod = load(f"api_commit_1705_c3_{i}")
        (tmp_path / str(i)).mkdir()
        r, on_github = a_branch(tmp_path / str(i))
        suffix = "/git/refs/heads/fix/1705-x" if message.startswith("PATCH") else "/git/commits"
        api = Refusing(r.origin, tmp_path, 99, message, method=message.split()[0], suffix=suffix)
        waits = []
        got = pushed(mod, r, api, waits)
        assert got.startswith("refused") and message in got, got
        assert (api.refused, waits) == (1, []), message
