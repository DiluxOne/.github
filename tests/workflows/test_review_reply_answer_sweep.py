"""#1177 C2: only a valid answer asks for the sweep. review-reply.yml's
`answer` job, on a comment where the autopilot asked a question, asks
DiluxOne/.github to sweep its repository (scripts/autopilot.py
dispatch-sweep) only once `deciders.py may answer` exits 0: a comment from
someone it refuses (exit 1) or cannot judge (exit 2) dispatches nothing."""
from pathlib import Path
from unittest import mock

try:
    import steps  # tests/workflows/steps.py: it runs a workflow's step with stubs
except ModuleNotFoundError:  # Test first's base has no steps.py (#845): there each call to it fails an assertion
    steps = mock.Mock(**{f"{n}.side_effect": AssertionError("tests/workflows/steps.py is missing") for n in ("evaluate", "run", "step", "workflow")})

ROOT = Path(__file__).resolve().parents[2]

# The central scripts stood in: the board says a question waits, and
# deciders.py answers with the exit the test sets (DECIDES).
CENTRAL = """import json, os, sys
cmd = sys.argv[1:]
open(os.environ["DX_CALLS"], "a").write(json.dumps([os.path.basename(sys.argv[0])] + cmd) + "\\n")
name = os.path.basename(sys.argv[0])
if name == "deciders.py":
    rc = int(os.environ["DECIDES"])
    print("may answer" if rc == 0 else "does not decide here")
    sys.exit(rc)
if cmd[:2] == ["state", "get"]:
    print(json.dumps("which one?"))
"""


def answered(tmp_path, decides):
    files = {f".dx-central/scripts/{n}": CENTRAL for n in ("receipts.py", "deciders.py", "autopilot.py")}
    gh = ('case "$*" in\n'
          '  *"--json labels"*) echo false ;;\n'
          "esac\n")
    s = steps.step("review-reply.yml", "back", job="answer")
    ran = steps.run(s, tmp_path, central=False, files=files, stubs={"gh": gh},
                    env={"NUMBER": "7", "IS_PR": "false", "LOGIN": "someone", "GH_TOKEN": "t", "DECIDES": str(decides),
                         "COMMENTED_AT": "2026-12-14T00:00:00Z", "IN_THREAD": "false", "COMMENT_BODY": "the first"})
    assert ran.code == (decides > 1), ran.stdout + ran.stderr
    return ran


def dispatches():
    """The answer job's steps that ask for the sweep, by their `if`."""
    job = steps.workflow("review-reply.yml")["jobs"]["answer"]
    return [s for s in job["steps"] if "dispatch-sweep" in s.get("run", "") or ".github" == (s.get("with") or {}).get("repositories")]


def test_c2_a_comment_deciders_refuses_or_cannot_judge_dispatches_no_sweep(tmp_path):
    for rc in (1, 2):
        ran = answered(tmp_path / str(rc), rc)
        assert ran.output.get("sweep") is None, (rc, ran.output)
        assert not [c for c in ran.of("gh") if c[:2] == ["issue", "edit"]], ran.calls
        assert not [c for c in ran.calls if "dispatch-sweep" in c], ran.calls


def test_c2_a_deciders_answer_asks_for_the_sweep(tmp_path):
    ran = answered(tmp_path, 0)
    assert ran.output.get("sweep") == "true" and ran.output.get("issue") == "7", ran.output
    assert ["issue", "edit", "7", "--repo", "o/r", "--add-label", "autopilot:continue"] in ran.of("gh")


def test_c2_the_dispatch_runs_only_on_that_output():
    asks = dispatches()
    assert len(asks) == 2, asks
    for s in asks:
        assert s["if"] == "steps.back.outputs.sweep == 'true'", s.get("name")
    token, ask = asks
    assert token["with"]["permission-actions"] == "write" and "owner" not in token["with"]
    assert ask["env"]["NUMBER"] == "${{ steps.back.outputs.issue }}"
    assert ask["env"]["REPO"] == "${{ github.repository }}"
    assert "python3 .dx-central/scripts/autopilot.py dispatch-sweep" in ask["run"]
    # The answer job says whether it asked, for whoever reads it.
    assert steps.workflow("review-reply.yml")["jobs"]["answer"]["outputs"]["sweep"] == "${{ steps.back.outputs.sweep }}"

