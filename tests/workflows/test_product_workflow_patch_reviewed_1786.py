"""#1786: in a product, a workflow patch that changes what a job holding a
secret or a write permission runs is pushed by the engine on two
conditions: the person's accepted issue names the file, and a review by
another model approves the patch before the push. The `workflows-review`
job asks it (`workflows-ask`, then `workflows-verdict` on its answer) and
holds no token that may write; the `workflows` job (`workflows-check`,
`workflows-push`) reads the verdict from that job's output, bound to the
patch's SHA-256 and to the head it applies to.

Run here as test_autopilot_workflow_widening.py runs the #1304 path: gh
stood in, real git repositories and the fixture boards; the model's answer
is the one thing given."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
import test_autopilot_workflow_widening as widening  # noqa: E402
from accepted_fx import seal  # noqa: E402
from test_autopilot_workflow_widening import HELD, board  # noqa: E402

FILE = ".github/workflows/nightly.yml"
PRD = """### Problem

The nightly build of `nightly.yml` still builds with the old target.

### Scope

- The build runs the new target.

### Out of scope

- Nothing else.

### Acceptance criteria

- C1: Given the nightly run, when it builds, then it runs `make build-new`.

### Criticality

Normal
"""
# The job reads a secret (HELD): what it runs changes, nothing else does.
CHANGED = HELD.replace("- run: make build\n", "- run: make build-new\n")
LINE = f"{FILE}: job build changes what it runs, and holds a secret or a write permission"
YES = {"files": [{"path": FILE, "asks": "yes", "exposes": "no", "why": "C1 asks for the new target"}], "summary": "asked for"}


def answer(**given):
    return {"files": [dict(YES["files"][0], **given)], "summary": "s"}


class Reviewed(widening.Round):
    """Pull request #8 of the product o/r, whose round left a patch that
    changes what a job with a secret runs, for issue #7, accepted by a
    person and sealed."""

    def __init__(self, tmp_path, monkeypatch, after=CHANGED, body=PRD, sealed=None, labels=("accepted",), before=HELD):
        made = widening.repo_with
        with monkeypatch.context() as m:
            m.setattr(widening, "repo_with", lambda path, text: made(path, text, before=before))
            super().__init__(tmp_path, monkeypatch, after)
        self.sha = hashlib.sha256(self.patch.encode("utf-8")).hexdigest()
        self.body = body
        self.brief = tmp_path / "brief.md"
        seal(self.fx, 7, sealed or body)
        fake = self.ap.gh

        def gh(*args, **kw):
            if args[:3] == ("issue", "view", "7"):
                return json.dumps({"body": self.body, "labels": [{"name": n} for n in labels]})
            return fake(*args, **kw)
        monkeypatch.setattr(self.ap, "gh", gh)

    def _said(self, command, **env):
        """What COMMAND wrote to GITHUB_OUTPUT, with ENV set for it."""
        self.out.write_text("", encoding="utf-8")
        with self.monkeypatch.context() as m:
            for k, v in env.items():
                m.setenv(k, v)
            assert self.ap.main([command]) == 0
        return self.outputs()

    def ask(self):
        """The review job's first step, on a checkout of its own."""
        return self._said("workflows-ask", WORKDIR=str(self.tmp / f"review-{len(self.calls)}"), BRIEF=str(self.brief))

    def verdict(self, asked, given, **env):
        """The review job's last step, on the model's answer GIVEN."""
        text = given if isinstance(given, str) else json.dumps(given)
        return self._said("workflows-verdict", ANSWER=text, SHA256=asked["sha256"], HEAD=asked["head"], FILES=asked["files"], **env)["verdict"]

    def judge(self, verdict):
        """The `workflows` job's check, given the review job's output."""
        return self._said("workflows-check", VERDICT=verdict, WORKDIR=str(self.tmp / "head"))

    def push_it(self, o, verdict):
        with self.monkeypatch.context() as m:
            for k, v in (("HEAD", o["head"]), ("BRANCH", o["branch"]), ("REVIEWED", o.get("reviewed", "")), ("VERDICT", verdict)):
                m.setenv(k, v)
            return self.ap.main(["workflows-push"])

    def nobody_called(self):
        assert "needs-human" not in self.labels["7"] + self.labels["8"]
        assert self.posted == []


# --- C1: the file named and the second review's yes: pushed ------------------

def test_c1_the_issue_names_the_file_and_the_review_approves_it_is_pushed(tmp_path, monkeypatch):
    r = Reviewed(tmp_path, monkeypatch)
    asked = r.ask()
    assert asked["ask"] == "true" and asked["sha256"] == r.sha and asked["head"] == r.base
    assert json.loads(asked["files"]) == [FILE]
    # The model is the one the organisation names for its second review.
    assert asked["model"] == "claude-opus-5-6" and asked["effort"] == "high"
    verdict = r.verdict(asked, YES)
    o = r.judge(verdict)
    assert o.get("go") == "true" and o["head"] == r.base and o["branch"] == "feat/7-daily", (o, board(r.fx, 8))
    assert r.pushed == [], "nothing pushed before the token that may write workflows"
    assert r.push_it(o, verdict) == 0
    [(branch, _)] = r.pushed
    assert branch == "feat/7-daily"
    st = board(r.fx, 8)
    assert "workflows" not in st and "workflows_refused" not in st
    # The board says what was asked and what the second review answered.
    said = st["workflows_asked"]
    assert said["lines"] == [LINE] and said["sha256"] == r.sha and said["head"] == r.base
    assert said["review"] == YES["files"]
    assert "autopilot:continue" in r.labels["7"]
    r.nobody_called()


def test_c1_the_review_reads_the_patch_the_whole_file_and_the_sealed_issue(tmp_path, monkeypatch):
    spec = PRD + "\n### Spec: approach\n\nThe Spec's own words.\n"
    r = Reviewed(tmp_path, monkeypatch, body=spec)
    assert r.ask()["ask"] == "true"
    text = r.brief.read_text(encoding="utf-8")
    assert r.patch in text and CHANGED in text
    assert "it runs `make build-new`" in text and "The Spec's own words." not in text
    assert LINE in text and "`asks`" in text and "`exposes`" in text
    # It writes nothing on GitHub, whose token there may only read.
    assert not any(c.startswith(("issue edit", "pr edit", "pr comment", "issue comment")) for c in r.calls), r.calls


def test_c1_lines_the_issue_names_go_with_it(tmp_path, monkeypatch):
    # #1544's lines beside it: a permission the Scope names by name.
    after = CHANGED.replace("    runs-on: ubuntu-latest\n", "    runs-on: ubuntu-latest\n    permissions:\n      contents: write\n")
    body = PRD.replace("runs the new target.", "runs the new target, with `contents: write`.")
    r = Reviewed(tmp_path, monkeypatch, after=after, body=body)
    asked = r.ask()
    assert asked["ask"] == "true"
    assert r.judge(r.verdict(asked, YES)).get("go") == "true"


def test_c1_the_file_is_named_by_path_or_name_in_the_prd_s_own_parts(tmp_path, monkeypatch):
    ap = widening.autopilot()
    named = lambda text: ap.workflows_runs_named([LINE], text)
    assert named(PRD) == [FILE]
    bare = PRD.replace("`nightly.yml`", "the job")
    assert named(bare) == []
    assert named(bare.replace("The build runs", f"`{FILE}`: the build runs")) == [FILE]
    assert named(bare.replace("then it runs", "then nightly.yml runs")) == [FILE]
    # Not outside those three parts, not in the Spec, not part of a name.
    assert named(bare.replace("Nothing else.", "`nightly.yml`.")) == []
    assert named(bare + f"\n### Spec: files\n\n{FILE}\n") == []
    for other in ("my-nightly.yml", "docs/nightly.yml", "nightly.yml.bak", "nightly.yml/x"):
        assert named(PRD.replace("nightly.yml", other)) == [], other
    # Nothing but the line it lets through, and what #1544 names.
    assert ap.workflows_runs_named([], PRD) == []
    for line in ("someone/action@v1 is not pinned to a full commit SHA", "job build is new code that holds a secret or a write permission",
                 "job build reads or passes OTHER_KEY"):
        assert ap.workflows_runs_named([LINE, f"{FILE}: {line}"], PRD) == [], line


def test_c1_a_patch_that_widens_nothing_asks_no_review(tmp_path, monkeypatch):
    daily = HELD.replace("'0 3 * * 1'", "'0 3 * * *'")
    r = Reviewed(tmp_path, monkeypatch, after=daily)
    assert r.ask() == {"ask": "false"}
    o = r.judge("")
    assert o.get("go") == "true" and "reviewed" not in o
    assert r.push_it(o, "") == 0 and len(r.pushed) == 1


# --- C2: a no to either question: not pushed, and the next round gets why ----

def test_c2_a_no_to_either_question_is_refused_with_its_reason(tmp_path, monkeypatch):
    cases = {"asks": dict(asks="no", why="the issue asks for the build, not the upload"),
             "exposes": dict(exposes="yes", why="the step sends TOKEN to a host"),
             "unsure": dict(exposes="unsure", why="scripts/up.sh cannot be read here")}
    for name, given in cases.items():
        (tmp_path / name).mkdir()
        r = Reviewed(tmp_path / name, monkeypatch)
        o = r.judge(r.verdict(r.ask(), answer(**given)))
        assert o.get("go") != "true" and r.pushed == [], name
        st = board(r.fx, 8)
        assert "workflows" not in st and st["workflows_refused"]["sha256"] == r.sha
        # The board says what the second review answered.
        assert st["workflows_asked"]["review"][0]["why"] == given["why"]
        assert given["why"] in st["workflows_redo"]["why"] and FILE in st["workflows_redo"]["why"]
        assert "autopilot:continue" in r.labels["7"]
        r.nobody_called()
        # The next round's agent reads the reason, and what to do with it.
        io = tmp_path / name / "io"
        io.mkdir()
        with monkeypatch.context() as m:
            m.setenv("DX_IO", str(io))
            assert r.ap.main(["workflows-note"]) == 0
        note = (io / r.ap.WF_NOTE).read_text(encoding="utf-8")
        assert given["why"] in note and r.patch in note and "second review" in note
        assert "never pushes" not in note, "the engine does push it once the review approves it"


def test_c2_one_file_refused_refuses_the_whole_patch():
    ap = widening.autopilot()
    two = [FILE, ".github/workflows/other.yml"]
    said = ap.workflows_said(json.dumps({"files": [YES["files"][0], {"path": two[1], "asks": "no", "exposes": "no", "why": "not asked"}],
                                         "summary": "s"}), "s", "h", two)
    got, why, _ = ap.workflows_second(json.dumps(said), "s", "h", two)
    assert got == "no" and two[1] in "; ".join(why) and FILE not in "; ".join(why)
