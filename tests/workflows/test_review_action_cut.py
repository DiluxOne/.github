"""#1980: the review's action itself failed on GitHub's API rate limit,
before its model ran, so it left no execution file that says so (#1981 reads
one). claude-review.yml's step `cut`, right after the last model step and
before any step that calls GitHub, reads whether the App's limit is spent
(scripts/gh-wait.sh `--spent-reset`); the `verdict` step notes that reset
(`--note`) when the review has no verdict, and the rest is #1533's: the
`rate-limited` output, the board, the callers' guards and the sweep.

Each test runs the workflow's own steps with a stub `gh`. The limit is spent
at `cut` and has reset by `verdict`, as when the `overlap` step waited it
out in between."""
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import ROOT, evaluate, expand, run, step, steps_of, workflow  # noqa: E402

WF = "claude-review.yml"
HEAD = "a" * 40
RESET = int(time.time()) - 5  # it reset while the job went on
ACTIONS = ("claude", "more1", "more2", "more3")
CALLS_GH = re.compile(r"(^|[\s(|;&`$])gh\s")
GH = """case "$*" in
  "api rate_limit") [ -n "${LIMITS:-}" ] || { echo "gh: Bad gateway (HTTP 502)" >&2; exit 1; }; echo "$LIMITS" ;;
  *"--json files"*|"api repos/"*) echo "[]" ;;
  *"--json title"*) echo "fix: x" ;;
esac"""
VERDICT = {"risk": "low", "complexity": "low", "blocking": False, "type": "fix", "summary": "Fine.", "findings": [],
           "description_matches": True, "resolved_threads": [], "examined": [{"file": "a.py", "checked": "read"}]}


def limits(**spent):
    """`gh api rate_limit`: each resource of SPENT has nothing remaining
    until its reset; the others have room."""
    return json.dumps({"resources": {name: {"limit": 5000, "remaining": 0 if name in spent else 4000, "reset": spent.get(name, 1)}
                                     for name in ("core", "graphql", "search")}})


def cut_step():
    found = [s for _, s in steps_of(WF, "review") if s.get("id") == "cut"]
    assert len(found) == 1, "the review job has one step that reads whether the limit cut its action"
    return found[0]


def event(**actions):
    """The context the review's conditions read, with ACTIONS ({step id:
    {outcome, conclusion, execution_file}}) and every other one skipped."""
    ctx = {}
    for name in ACTIONS:
        got = actions.get(name, {})
        ctx[f"steps.{name}.outcome"] = got.get("outcome", "skipped")
        for key in ("conclusion", "execution_file"):
            ctx[f"steps.{name}.outputs.{key}"] = got.get(key, "")
    return ctx


REFUSED = {"outcome": "failure"}  # it failed before its model: no conclusion, no file


class Review:
    """The review job's end: `cut` on AT_CUT (when its condition holds),
    then `verdict` with the answer OUT, then `rate` when that failed."""

    def __init__(self, tmp_path, actions, at_cut=limits(core=RESET), out="", at_verdict=limits(), shown=("a.py",)):
        cut, self.ctx = cut_step(), event(**actions)
        temp = tmp_path / "temp"
        temp.mkdir()
        (temp / "previous.json").write_text("{}")
        (temp / "open-threads.json").write_text("[]")
        (temp / "shown-files.txt").write_text("".join(f"{f}\n" for f in shown))
        note = tmp_path / "note"
        env = {"DX_RATE_NOTE": str(note), "DX_SERVER_NOTE": "1", "GH_TOKEN": "x"}
        self.reset, self.calls = "", []
        if evaluate(cut["if"], self.ctx):
            ran = run(cut, tmp_path, env={**env, "LIMITS": at_cut}, stubs={"gh": GH})
            assert ran.code == 0, "it never fails the job: " + ran.stdout + ran.stderr
            assert not note.exists(), "it notes nothing: the review may still have a verdict"
            self.reset, self.calls = ran.output.get("reset", ""), ran.calls
        self.ctx["steps.cut.outputs.reset"] = self.reset
        self.done = run(step(WF, "verdict"), tmp_path, stubs={"gh": GH}, exprs=self.ctx, env={
            **env, "LIMITS": at_verdict, "OUT": out, "BOT": "b[bot]", "PR": "9", "SHA": HEAD, "BASE": "b" * 40, "MODE": "full",
            "OWN": "true", "FLOOR": "low", "COUNT": "0", "GITHUB_SERVER_URL": "https://github.com"})
        self.calls = self.calls + self.done.calls
        self.limited = ""
        if self.done.code:
            self.limited = run(step(WF, "rate"), tmp_path, env=env).output.get("reset", "")

    def said(self):
        return " ".join(" ".join(c) for c in self.calls)


def left_to_the_limit(review):
    done = review.done
    assert done.code == 1, "nothing merges on a review that never finished"
    assert (done.output["risk"], done.output["complexity"], done.output["blocking"]) == ("high", "high", "true")
    errors = [line for line in done.stdout.splitlines() if line.startswith("::error::")]
    assert len(errors) == 1 and "GitHub's API rate limit cut the review" in errors[0], done.stdout + done.stderr
    assert time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(RESET)) in errors[0]
    assert {tuple(c) for c in review.calls} == {("gh", "api", "rate_limit")}, "no label, no comment"
    assert review.limited == str(RESET), "the reset noted is the one read before the job waited it out"


def board_of(review, tmp_path):
    """What the `rate-limited` job writes on the board for REVIEW."""
    jobs = workflow(WF)["jobs"]
    assert jobs["review"]["outputs"]["rate-limited"] == "${{ steps.rate.outputs.reset }}"
    until = run(step(WF, "reset", "rate-limited"), tmp_path, env={"DX_RATE_UNTIL_MAX": "0"}, exprs={"needs.review.outputs.rate-limited": review.limited})
    assert until.code == 0 and "it waits" not in until.stdout, "at once: the limit has reset"
    env = {k: expand(v, {"steps.reset.outputs.at": until.output["at"], "github.event.pull_request.number": "9",
                         "github.event.pull_request.head.sha": HEAD})
           for k, v in step(WF, "The pull request's board", "rate-limited")["env"].items()}
    spec = importlib.util.spec_from_file_location("merge_method_1980", ROOT / "scripts" / "merge-method.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    wrote = []
    mod.board = lambda repo, pr, *pairs: (wrote.append((repo, pr, pairs)), (True, ""))[1]
    assert mod.rate_limited("o/r", env["PR"], env["HEAD"], env["RESET"], env["JOB"]) == 0
    assert len(wrote) == 1 and wrote[0][:2] == ("o/r", "9")
    return {k: json.loads(v) for k, v in (p.split("=", 1) for p in wrote[0][2])}


# --- C1 -------------------------------------------------------------------

@pytest.mark.parametrize("spent", [{"core": RESET}, {"graphql": RESET}, {"core": RESET - 60, "graphql": RESET, "search": RESET + 900}],
                         ids=["core", "graphql", "the-later-of-both"])
def test_an_action_the_limit_refused_puts_its_reset_on_the_board(tmp_path, spent):
    review = Review(tmp_path, {"claude": REFUSED}, at_cut=limits(**spent))
    left_to_the_limit(review)
    assert board_of(review, tmp_path) == {"rate_limited": RESET, "rate_limited_head": HEAD, "rate_limited_job": "review"}


@pytest.mark.parametrize("name", ["more1", "more2", "more3"])
def test_a_continuation_the_limit_refused_is_left_to_it_too(tmp_path, name):
    """Its answer so far left files unexamined: no verdict (#953)."""
    review = Review(tmp_path, {"claude": {"outcome": "success", "conclusion": "success", "execution_file": "/x"}, name: REFUSED},
                    out=json.dumps(VERDICT), shown=("a.py", "b.py"))
    left_to_the_limit(review)
    assert board_of(review, tmp_path)["rate_limited"] == RESET


def test_the_limit_is_read_before_any_step_that_can_wait_it_out():
    steps = [s for _, s in steps_of(WF, "review")]
    ids = [s.get("id") for s in steps]
    cut, first = steps.index(cut_step()), ids.index("claude")
    assert ids.index("more3-next") < cut < ids.index("whole") < ids.index("overlap") < ids.index("verdict")
    calls_gh = {at: s.get("name") for at, s in enumerate(steps) if CALLS_GH.search(str(s.get("run") or ""))}
    assert ids.index("verdict") in calls_gh, "a step that calls gh is seen"
    assert [name for at, name in calls_gh.items() if first < at < cut] == [], "no gh call between the action and the read"
    assert steps[cut]["env"]["GH_TOKEN"] == steps[first]["with"]["github_token"], "the limit of the token the action used"
    assert step(WF, "verdict")["env"]["LIMIT_CUT"] == "${{ steps.cut.outputs.reset }}"
    assert "${{" not in steps[cut]["run"]


def test_a_central_ref_without_the_options_does_as_before(tmp_path):
    old = tmp_path / "work" / ".dx-central" / "scripts" / "gh-wait.sh"
    old.parent.mkdir(parents=True)
    old.write_text("#!/bin/sh\necho 1900000000\n")
    ran = run(cut_step(), tmp_path, stubs={"gh": GH}, env={"GH_TOKEN": "x", "LIMITS": limits(core=RESET)}, central=False)
    assert ran.code == 0 and ran.output == {} and ran.calls == []


# --- C2 -------------------------------------------------------------------

class Failed(dict):
    """The context of a pipeline's guard after a review that failed on an
    autopilot's pull request: a path not named is ''."""

    def __init__(self, limited, repo):
        super().__init__({
            "github.event_name": "pull_request", "github.repository": repo, "github.event.pull_request.draft": False,
            "github.event.pull_request.labels.*.name": ["autopilot"], "github.event.pull_request.user.login": "dilux-bot[bot]",
            "vars.DX_BOT_LOGIN": "dilux-bot[bot]", "github.event.action": "synchronize", "needs.review.result": "failure",
            "needs.review.outputs.blocking": "true", "needs.review.outputs.current": "true", "needs.read.outputs.go": "true",
            "needs.read.outputs.kind": "push", "needs.read.outputs.autopilot": "true", "needs.read.outputs.draft": "false",
            "needs.review.outputs.rate-limited": limited})

    def __contains__(self, key):
        return True

    def __missing__(self, key):
        return ""


@pytest.mark.parametrize("caller, repo", [("org-pull-request.yml", "o/r"), ("pull-request-engine.yml", "DiluxOne/.github")])
def test_no_fix_round_starts_and_nobody_is_asked(tmp_path, caller, repo):
    review = Review(tmp_path, {"claude": REFUSED})
    assert review.limited == str(RESET)
    jobs = workflow(caller)["jobs"]
    started = {limited: {name: bool(evaluate(jobs[name]["if"], Failed(limited, repo))) for name in ("autopilot-fix", "auto-merge")}
               for limited in ("", review.limited)}
    assert started[""] == {"autopilot-fix": True, "auto-merge": True}, "a review that failed for anything else, as before"
    assert started[review.limited] == {"autopilot-fix": False, "auto-merge": False}
    said = review.said()
    assert "needs-human" not in said and "label" not in said and "comment" not in said, said


# --- C3 (the sweep itself: test_sweep_pr_rate_limited.py) -------------------

def test_the_sweep_runs_the_review_of_that_board_again_once(tmp_path):
    board = board_of(Review(tmp_path, {"claude": REFUSED}), tmp_path)
    spec = importlib.util.spec_from_file_location("autopilot_1980", ROOT / "scripts" / "autopilot.py")
    ap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ap)
    assert ap.pr_rate_limit_step(board, HEAD)[0] == "rerun"
    assert ap.pr_rate_limit_step({**board, "rate_limited_rerun": RESET}, HEAD)[0] == "", "once for that reset"


def test_the_partial_answer_of_a_cut_continuation_is_not_kept_for_the_rerun():
    """The sweep's re-run is an automatic one, which reuses a kept answer
    and calls no model (#694): the partial one would leave the same files
    unexamined, with no limit to name, and a fix round would start."""
    kept = {limited: bool(evaluate(step(WF, "keep")["if"], {
        "steps.cached.outputs.key": "k", "steps.whole.outputs.answer": "{}", "steps.claude-next.outputs.structured_output": "",
        "steps.claude.outputs.structured_output": "{}", "steps.cut.outputs.reset": limited})) for limited in ("", str(RESET))}
    assert kept == {"": True, str(RESET): False}


# --- C4 -------------------------------------------------------------------

RAN = {"outcome": "failure", "conclusion": "failure", "execution_file": "/nowhere"}


def did_not_finish(review):
    done = review.done
    assert review.reset == "" and review.limited == "", "no limit is noted"
    assert done.code == 1 and "rate limit cut" not in done.stdout
    assert (done.output["risk"], done.output["complexity"], done.output["blocking"]) == ("high", "high", "true")
    said = review.said()
    assert "--add-label risk:high,complexity:high" in said and "did not finish" in said


@pytest.mark.parametrize("actions, at_cut", [
    ({"claude": REFUSED}, limits()), ({"claude": REFUSED}, limits(search=RESET)), ({"claude": REFUSED}, ""),
    ({"claude": REFUSED}, "not json"), ({"claude": RAN}, limits(core=RESET)),
    ({"claude": {**REFUSED, "execution_file": "/nowhere"}}, limits(core=RESET)), ({"claude": {**RAN, "outcome": "success"}}, limits(core=RESET)),
], ids=["not-spent", "only-search-spent", "unreadable", "no-json", "its-model-ran", "its-model-left-a-log", "no-answer"])
def test_a_review_with_no_verdict_and_no_limit_did_not_finish_as_before(tmp_path, actions, at_cut):
    review = Review(tmp_path, actions, at_cut=at_cut)
    did_not_finish(review)
    assert "::error::The reviewer returned no structured verdict." in review.done.stdout


@pytest.mark.parametrize("more, at_cut", [(REFUSED, limits()), (RAN, limits(core=RESET))], ids=["not-spent", "its-model-ran"])
def test_files_left_out_with_no_limit_did_not_finish_as_before(tmp_path, more, at_cut):
    review = Review(tmp_path, {"claude": {"outcome": "success", "conclusion": "success"}, "more1": more}, at_cut=at_cut,
                    out=json.dumps(VERDICT), shown=("a.py", "b.py"))
    did_not_finish(review)
    assert "::error::The reviewer did not examine 1 of the changed files" in review.done.stdout


# --- C5 -------------------------------------------------------------------

@pytest.mark.parametrize("found", [[], [{"severity": "blocker", "file": "a.py", "line": 1, "title": "It loses data"}]], ids=["clean", "blocking"])
def test_a_verdict_stands_whatever_the_limit_did_to_the_action(tmp_path, found):
    review = Review(tmp_path, {"claude": {"outcome": "success", "conclusion": "success"}, "more1": REFUSED},
                    out=json.dumps({**VERDICT, "blocking": bool(found), "findings": found}))
    assert review.reset == str(RESET), "the limit was spent when the action failed"
    done = review.done
    assert done.output["blocking"] == ("true" if found else "false"), done.stdout + done.stderr
    assert done.output["risk"] == "low" and done.code == (1 if found else 0)
    assert "rate limit" not in done.stdout and "did not finish" not in review.said()
    assert not (tmp_path / "note").exists() and review.limited == "", "no limit is noted"
