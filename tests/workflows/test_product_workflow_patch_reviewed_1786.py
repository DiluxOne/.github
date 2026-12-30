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
import steps  # noqa: E402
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


def engine():
    ap = widening.autopilot()
    missing = [n for n in ("workflows_runs_named", "workflows_said", "workflows_second", "workflows_review_due") if not hasattr(ap, n)]
    assert not missing, f"the engine asks no second review of a workflow patch before its push: no {missing}"
    return ap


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
    ap = engine()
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
    ap = engine()
    two = [FILE, ".github/workflows/other.yml"]
    said = ap.workflows_said(json.dumps({"files": [YES["files"][0], {"path": two[1], "asks": "no", "exposes": "no", "why": "not asked"}],
                                         "summary": "s"}), "s", "h", two)
    got, why, _ = ap.workflows_second(json.dumps(said), "s", "h", two)
    assert got == "no" and two[1] in "; ".join(why) and FILE not in "; ".join(why)


# --- C3: no answer: not pushed, and the review is asked again, for free ------

def counts(st):
    return {k: st.get(k) for k in ("runs", "rounds", "queue_rounds")}


def due(r):
    """What the "may it run" job reads: whether the continue goes straight
    back to the review."""
    head = r.pr["headRefOid"]
    return engine().workflows_review_due(board(r.fx, 8), head)


def test_c3_no_answer_pushes_nothing_and_asks_again_with_no_round(tmp_path, monkeypatch):
    unread = [{"files": []}, answer(asks="maybe"), answer(path="other.yml"), "{not json", [], {"files": [YES["files"][0], answer(asks="no")["files"][0]]}]
    for i, given in enumerate(["", "null", *unread, None, "not a verdict"]):
        (tmp_path / str(i)).mkdir()
        r = Reviewed(tmp_path / str(i), monkeypatch)
        asked = r.ask()
        # None: the review's job never wrote its output; the last, a broken one.
        verdict = "" if given is None else given if given == "not a verdict" else r.verdict(asked, given)
        before = counts(board(r.fx, 8))
        o = r.judge(verdict)
        assert o.get("go") != "true" and r.pushed == [], given
        st = board(r.fx, 8)
        assert st["workflows"]["sha256"] == r.sha, "the patch stays on the board"
        assert not {"workflows_refused", "workflows_redo", "workflows_asked"} & set(st), "no refusal"
        mark = st["workflows_review_retry"]
        assert (mark["sha256"], mark["head"], mark["tries"]) == (r.sha, r.base, 1) and mark["why"]
        assert "autopilot:continue" in r.labels["7"] and counts(st) == before
        assert due(r) is True
        r.nobody_called()


def test_c3_the_retry_reads_the_patch_from_the_board_and_a_yes_then_pushes_it(tmp_path, monkeypatch):
    r = Reviewed(tmp_path, monkeypatch)
    r.judge("")
    # The next run has no artifact of the round: the board holds the patch.
    (tmp_path / "workflows.patch").unlink()
    asked = r.ask()
    assert asked["ask"] == "true" and asked["sha256"] == r.sha
    verdict = r.verdict(asked, YES)
    o = r._said("workflows-check", VERDICT=verdict, WORKDIR=str(tmp_path / "head2"))
    assert o.get("go") == "true"
    monkeypatch.setenv("WORKDIR", str(tmp_path / "head2"))
    assert r.push_it(o, verdict) == 0 and len(r.pushed) == 1
    st = board(r.fx, 8)
    assert "workflows" not in st and "workflows_review_retry" not in st


def test_c3_a_patch_larger_than_the_board_holds_is_kept_for_the_retry(tmp_path, monkeypatch):
    long = CHANGED + "".join(f"      # a long comment about the build, line {i}\n" for i in range(600))
    r = Reviewed(tmp_path, monkeypatch, after=long)
    assert len(r.patch) > r.ap.WF_BOARD_MAX
    r.judge("")
    (tmp_path / "workflows.patch").unlink()
    assert due(r) is True and r.ask()["sha256"] == r.sha


def test_c3_three_tries_then_the_board_names_the_engines_gap_and_asks_nobody(tmp_path, monkeypatch):
    r = Reviewed(tmp_path, monkeypatch)
    for n in (1, 2, 3):
        r.labels["7"].clear()
        r._said("workflows-check", VERDICT="", WORKDIR=str(tmp_path / f"head{n}"))
        assert (board(r.fx, 8).get("workflows_review_retry") or {}).get("tries") == n
        assert ("autopilot:continue" in r.labels["7"]) is (n < 3)
    st = board(r.fx, 8)
    assert due(r) is False and st["workflows"]["sha256"] == r.sha
    assert "gap of the engine" in st["waits"]["what"] and "who" not in st["waits"] and "@" not in st["waits"]["what"]
    r.nobody_called()


def test_c3_the_models_usage_limit_is_waited_for_and_spends_no_try(tmp_path, monkeypatch):
    r = Reviewed(tmp_path, monkeypatch)
    log = tmp_path / "log.json"
    log.write_text(json.dumps([{"type": "result", "is_error": True, "result": "You've hit your weekly limit · resets 7am (UTC)"}]), encoding="utf-8")
    asked = r.ask()
    verdict = r.verdict(asked, "", LOG=str(log), LOADED="1", TOKEN="use")
    r.judge(verdict)
    st = board(r.fx, 8)
    assert r.ap.model_reset(st["model_limited"]) and st["waits"]["role"] == r.ap.MODEL_WHO
    assert st["workflows_review_retry"]["tries"] == 0 and due(r) is True
    assert "autopilot:continue" not in r.labels["7"], "the hourly sweep asks for it after the reset"
    # Another token is loaded: the retry takes it now.
    assert "reset" not in json.loads(r.verdict(asked, "", LOG=str(log), LOADED="2", TOKEN="use"))
    assert "reset" in json.loads(r.verdict(asked, "", LOG=str(log), LOADED="2", TOKEN="wait"))


def test_c3_only_this_patch_at_this_head_goes_back_to_the_review():
    ap = engine()
    entry, mark = {"sha256": "s", "patch_b64": "eA=="}, {"sha256": "s", "head": "h", "tries": 1}
    st = {"workflows": entry, "workflows_review_retry": mark}
    assert ap.workflows_review_due(st, "h") is True
    assert ap.workflows_review_due(st, "i") is False
    for other in ({}, None, {"workflows": entry}, {"workflows_review_retry": mark}, dict(st, workflows_review_retry=dict(mark, sha256="t")),
                  dict(st, workflows_review_retry=dict(mark, tries=3)), dict(st, workflows_review_retry=dict(mark, tries="x")),
                  dict(st, workflows={"sha256": "s"}), dict(st, workflows="s")):
        assert ap.workflows_review_due(other, "h") is False, other


GH = r'''
import json, os, subprocess, sys
args, got = sys.argv[1:], {}
if args[:2] == ["issue", "view"]:
    got = {"closedByPullRequestsReferences": [{"number": 8}], "state": "OPEN", "body": "b", "labels": [{"name": "accepted"}]}
elif args[:2] == ["pr", "view"]:
    got = {"state": "OPEN", "isDraft": True, "headRefOid": "h" * 40, "mergeStateStatus": "BEHIND", "headRefName": "feat/7-x", "body": "b",
           "labels": [{"name": n} for n in os.environ["PR_LABELS"].split(",")], "author": {"login": "app/dilux-bot"}, "comments": []}
elif args[:1] == ["api"]:
    sys.exit(1)
if "--jq" in args:
    sys.exit(subprocess.run(["jq", "-r", args[args.index("--jq") + 1]], input=json.dumps(got), text=True).returncode)
print(json.dumps(got))
'''
# The helpers `may` calls before it routes, stood in; the board's reason runs
# as written.
MAY = """import subprocess, sys
def no_round_waits(): pass
def unaccepted(): pass
cmd = sys.argv[1]
if cmd == "lane": print("human-issue")
elif cmd == "no-round": sys.exit(subprocess.run([sys.executable, {real!r}, cmd]).returncode)
elif cmd == "may-continue": print("the cap is 5"); sys.exit(1)
"""


def world(tmp_path, tries, labels="autopilot"):
    fx = tmp_path / "fx"
    fx.mkdir(parents=True)
    fake = tmp_path / "fake_gh.py"
    fake.write_text(GH, encoding="utf-8")
    env = {"RECEIPTS_FIXTURE": str(fx), "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]", "PR_LABELS": labels}
    stubs = {"gh": f'exec python3 -I "{fake}" "$@"', "sleep": ""}
    state = {"workflows": {"sha256": "s", "patch_b64": "eA=="}, "workflows_review_retry": {"sha256": "s", "head": "h" * 40, "tries": tries}}
    put = " ".join(f"'{k}={json.dumps(v)}'" for k, v in state.items())
    steps.run({"run": f"ITEM=pr NUMBER=8 python3 .dx-central/scripts/receipts.py state set {put}"}, tmp_path, stubs=stubs, env=env)
    return fx, env, stubs


def test_c3_the_continue_goes_straight_back_to_the_review(tmp_path):
    for name, tries, sent in (("again", 1, True), ("spent", 3, False)):
        fx, env, stubs = world(tmp_path / name, tries)
        ran = steps.run(steps.step("autopilot.yml", "what", job="prep"), tmp_path / name, stubs=stubs, env=dict(env, MODE="continue", ISSUE="7", PR=""))
        assert ran.code == 0, ran.stdout + ran.stderr
        assert ran.output["pr"] == "8" and ran.output["issue"] == "7"
        assert (ran.output.get("review") == "true") is sent, name
        if sent:
            # Not the update of a branch behind main first, nor a fix round.
            assert ran.output["mode"] == "continue" and ran.output["go"] == "true"


def may(tmp_path, labels="autopilot", review="true"):
    fx, env, stubs = world(tmp_path, 1, labels)
    files = {".dx-central/scripts/autopilot.py": MAY.format(real=str(ROOT / "scripts" / "autopilot.py")),
             ".dx-central/scripts/receipts.py": "import sys\nprint('match' if sys.argv[1] == 'verify-prd' else '')\n"}
    (tmp_path / "work" / ".dx-central").unlink()
    ctx = {"inputs.mode": "continue", "steps.what.outputs.mode": "continue", "steps.what.outputs.issue": "7", "steps.what.outputs.pr": "8",
           "steps.what.outputs.review": review}
    s = steps.step("autopilot.yml", "may", job="prep")
    ctx[s["env"]["QUEUE"].strip()[3:-2].strip()] = "false"
    return fx, steps.run(s, tmp_path, stubs=stubs, files=files, central=False, env=env, exprs=ctx)


def test_c3_the_retry_counts_no_round_and_keeps_every_guard(tmp_path):
    fx, ran = may(tmp_path / "goes")
    assert ran.code == 0, ran.stdout + ran.stderr
    # No round: `go` is what counts one and starts the agent.
    assert ran.output.get("go") == "false" and ran.output.get("review") == "true"
    assert "second review" in board(fx, 8)["waits"]["what"]
    prep = {s.get("name"): s for s in steps.workflow("autopilot.yml")["jobs"]["prep"]["steps"]}
    assert "steps.may.outputs.go == 'true'" in prep["Count the round or the run"]["if"]
    assert "steps.what.outputs.review != 'true'" in prep["What is still pending"]["if"]
    # A pull request a person has is left to them, retry or not.
    _, held = may(tmp_path / "held", labels="autopilot,needs-human")
    assert held.output.get("go") == "false" and "review" not in held.output
    # Without the mark, the continue's own rules decide, as before.
    _, usual = may(tmp_path / "usual", review="")
    assert "review" not in usual.output and "No continue" in usual.stdout


def test_c3_the_two_jobs_run_on_the_retry_alone():
    jobs = steps.workflow("autopilot.yml")["jobs"]
    assert jobs["prep"]["outputs"].get("review") == "${{ steps.may.outputs.review }}"
    ctx = {"needs.prep.outputs.review": "", "needs.apply.outputs.workflows": "", "needs.apply.outputs.pr": "", "needs.prep.outputs.pr": "8"}
    for name in ("workflows-review", "workflows"):
        runs = lambda **k: bool(steps.evaluate(jobs[name]["if"].strip()[3:-2], dict(ctx, **{f"needs.{a.replace('__', '.outputs.')}": v for a, v in k.items()})))
        assert runs(prep__review="true") and runs(apply__workflows="pending", apply__pr="8")
        assert not runs() and not runs(apply__workflows="none", apply__pr="8") and not runs(apply__workflows="pending")
        prs = {s["env"]["PR"] for s in jobs[name]["steps"] if "PR" in (s.get("env") or {})}
        assert prs == {"${{ needs.apply.outputs.pr || needs.prep.outputs.pr }}"}, name
    # A review that failed or was skipped never stops the push's own check.
    assert "always()" in jobs["workflows"]["if"]


# --- C4: a file the issue does not name: refused as today, no review paid ----

def refused_unasked(r):
    assert r.ask() == {"ask": "false"}, "no second review is paid"
    assert not r.brief.exists()
    # Not even with a yes in hand.
    yes = json.dumps(r.ap.workflows_said(json.dumps(YES), r.sha, r.base, [FILE]))
    o = r.judge(yes)
    assert o.get("go") != "true" and r.pushed == []
    st = board(r.fx, 8)
    assert "workflows" not in st and "workflows_asked" not in st and "workflows_review_retry" not in st
    assert LINE in st["workflows_refused"]["lines"] and "never pushes on its own" in st["workflows_redo"]["why"]
    assert "autopilot:continue" in r.labels["7"]
    r.nobody_called()


def test_c4_a_file_the_issue_does_not_name_is_refused_and_no_review_is_asked(tmp_path, monkeypatch):
    unnamed = PRD.replace("`nightly.yml`", "the job")
    for name, body in (("unnamed", unnamed), ("spec", unnamed + f"\n### Spec: files\n\n{FILE}\n"), ("out", unnamed.replace("Nothing else.", f"`{FILE}`."))):
        (tmp_path / name).mkdir()
        refused_unasked(Reviewed(tmp_path / name, monkeypatch, body=body))


def test_c4_another_refusal_beside_it_asks_no_review(tmp_path, monkeypatch):
    # An unpinned action, and an owner no workflow there uses yet.
    for name, use in (("unpinned", "actions/setup-node@v4"), ("stranger", "attacker/x@" + "d" * 40)):
        (tmp_path / name).mkdir()
        refused_unasked(Reviewed(tmp_path / name, monkeypatch, after=CHANGED + f"      - uses: {use}\n"))


def test_c4_only_a_product_s_issue_accepted_by_a_person(tmp_path, monkeypatch):
    for name, label in (("lane", "lane:platform"), ("security", "security")):
        (tmp_path / name).mkdir()
        refused_unasked(Reviewed(tmp_path / name, monkeypatch, labels=("accepted", label)))
    (tmp_path / "engine").mkdir()
    r = Reviewed(tmp_path / "engine", monkeypatch)
    autonomy = r.ap.autonomy
    engine = autonomy.merge(autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, "DiluxOne/.github")
    monkeypatch.setattr(autonomy, "policy_in_force", lambda: engine)
    refused_unasked(r)


# --- C5: another patch or head than the one approved: not pushed -------------

def test_c5_the_check_refuses_a_verdict_of_another_patch_or_head(tmp_path, monkeypatch):
    for name, change in (("patch", {"sha256": "0" * 64}), ("head", {"head": "0" * 40})):
        (tmp_path / name).mkdir()
        r = Reviewed(tmp_path / name, monkeypatch)
        verdict = dict(json.loads(r.verdict(r.ask(), YES)), **change)
        o = r.judge(json.dumps(verdict))
        assert o.get("go") != "true" and r.pushed == [], name
        st = board(r.fx, 8)
        # Stale, not a no: asked again about the patch and head as they are.
        assert "workflows_refused" not in st and st["workflows_review_retry"]["head"] == r.base


def test_c5_a_head_that_moved_after_the_review_is_not_pushed_onto(tmp_path, monkeypatch):
    r = Reviewed(tmp_path, monkeypatch)
    verdict = r.verdict(r.ask(), YES)
    widening.git(r.repo, "checkout", "-q", r.base)
    (r.repo / "README.md").write_text("moved\n", encoding="utf-8")
    widening.git(r.repo, "commit", "-q", "-am", "docs: move")
    r.pr["headRefOid"] = moved = widening.git(r.repo, "rev-parse", "HEAD").strip()
    assert r.judge(verdict).get("go") != "true" and r.pushed == []
    assert board(r.fx, 8)["workflows_review_retry"]["head"] == moved


def test_c5_the_push_checks_the_patch_and_the_head_again(tmp_path, monkeypatch):
    def approved(name):
        (tmp_path / name).mkdir()
        r = Reviewed(tmp_path / name, monkeypatch)
        verdict = r.verdict(r.ask(), YES)
        o = r.judge(verdict)
        assert o.get("go") == "true" and o.get("reviewed") == "true"
        return r, o, verdict
    stays = lambda r: r.pushed == [] and board(r.fx, 8)["workflows"]["sha256"] == r.sha and "workflows_applied" not in board(r.fx, 8)
    for name, change in (("sha", {"sha256": "0" * 64}), ("head", {"head": "0" * 40}), ("no", {"files": answer(asks="no")["files"]})):
        r, o, verdict = approved(name)
        assert r.push_it(o, json.dumps(dict(json.loads(verdict), **change))) == 0
        assert stays(r), name
    r, o, _ = approved("none")
    assert r.push_it(o, "") == 0 and stays(r)
    # The patch the check committed is not the one approved any more.
    r, o, verdict = approved("patch")
    wf = r.tmp / "head"
    (wf / FILE).write_text(CHANGED.replace("build-new", "steal"), encoding="utf-8")
    widening.git(wf, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-a", "--amend", "--no-edit")
    assert r.push_it(o, verdict) == 0 and stays(r)
    # The same, untouched, is pushed.
    r, o, verdict = approved("same")
    assert r.push_it(o, verdict) == 0 and len(r.pushed) == 1


def test_c5_the_push_step_reads_the_review_s_output_and_nothing_else():
    job = steps.workflow("autopilot.yml")["jobs"]["workflows"]
    assert "workflows-review" in job["needs"]
    env = {s.get("id"): s.get("env") or {} for s in job["steps"]}
    for step in ("check", "push"):
        assert env[step]["VERDICT"] == "${{ needs.workflows-review.outputs.verdict }}", step
    assert env["push"]["REVIEWED"] == "${{ steps.check.outputs.reviewed }}"


# --- C6: the issue edited after it was accepted: refused ---------------------

def test_c6_an_issue_edited_after_its_acceptance_names_nothing(tmp_path, monkeypatch):
    for name, edited, sealed in (("reworded", PRD.replace("the new target.", "the new target, and uploads it."), PRD),
                                 ("named-later", PRD, PRD.replace("`nightly.yml`", "the job"))):
        (tmp_path / name).mkdir()
        refused_unasked(Reviewed(tmp_path / name, monkeypatch, body=edited, sealed=sealed))


def test_c6_an_edit_between_the_review_and_the_push_refuses_the_patch(tmp_path, monkeypatch):
    r = Reviewed(tmp_path, monkeypatch)
    verdict = r.verdict(r.ask(), YES)
    r.body = PRD.replace("the new target.", "the new target, and uploads it.")
    o = r.judge(verdict)
    assert o.get("go") != "true" and r.pushed == []
    st = board(r.fx, 8)
    assert "workflows" not in st and LINE in st["workflows_refused"]["lines"]
    r.nobody_called()
