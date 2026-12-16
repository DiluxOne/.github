"""#1177 C8, C10: `expedite`, a decider's label, one per repository.

issue-triage.yml's `steer` judges `expedite` as it judges `accepted`
(`deciders.py may accepted`): C8, from someone it refuses (exit 1) or cannot
judge (exit 2), the label comes off with one comment naming who may add it;
C10, from a decider while another open issue of the repository already
carries it, it comes off the new one with a comment that links the first.
A label kept asks for the sweep and starts no autopilot run."""
import re
from pathlib import Path
from unittest import mock

try:
    import steps  # tests/workflows/steps.py: it runs a workflow's step with stubs
except ModuleNotFoundError:  # Test first's base has no steps.py (#845): there each call to it fails an assertion
    steps = mock.Mock(**{f"{n}.side_effect": AssertionError("tests/workflows/steps.py is missing") for n in ("evaluate", "run", "step", "workflow")})

ROOT = Path(__file__).resolve().parents[2]

# deciders.py stood in: the exit the test sets (DECIDES), and why.
DECIDERS = """import json, os, sys
open(os.environ["DX_CALLS"], "a").write(json.dumps(["deciders.py"] + sys.argv[1:]) + "\\n")
rc = int(os.environ["DECIDES"])
print("may" if rc == 0 else "Only the code owners of what it touches (@boss) may add it.")
sys.exit(rc)
"""


def central_files():
    """The step's script (#1200: scripts/steer-guard.sh) and the stand-in deciders.py."""
    return {".dx-central/scripts/deciders.py": DECIDERS,
            ".dx-central/scripts/steer-guard.sh": (ROOT / "scripts" / "steer-guard.sh").read_text(encoding="utf-8")}


def steered(tmp_path, decides, others="", label="expedite"):
    """steer's step on #7 labelled LABEL by `someone`; OTHERS is what
    `gh issue list --label expedite` prints (numbers, one per line)."""
    gh = ('case "$*" in\n'
          f'  "issue list"*) printf "{others}" ;;\n'
          "esac\n")
    s = steps.step("issue-triage.yml", "may", job="steer")
    return steps.run(s, tmp_path, central=False, files=central_files(), stubs={"gh": gh},
                     env={"GH_TOKEN": "t", "NUMBER": "7", "LABEL": label, "SENDER": "someone", "DECIDES": str(decides)})


def comments(ran):
    return [c[c.index("--body") + 1] for c in ran.of("gh") if c[:2] == ["issue", "comment"]]


def removed(ran):
    return [c for c in ran.of("gh") if c[:2] == ["issue", "edit"] and "--remove-label" in c]


def test_c8_steer_runs_on_expedite_and_judges_it_as_accepted(tmp_path):
    job = steps.workflow("issue-triage.yml")["jobs"]["steer"]
    assert "github.event.label.name == 'expedite'" in job["if"]
    ran = steered(tmp_path, 0)
    assert ["deciders.py", "may", "accepted", "someone"] in ran.calls


def test_c8_an_expedite_deciders_refuses_or_cannot_judge_comes_off_with_one_comment(tmp_path):
    for rc in (1, 2):
        ran = steered(tmp_path / str(rc), rc)
        assert ran.code == 0, ran.stdout + ran.stderr
        assert removed(ran) == [["issue", "edit", "7", "--repo", "o/r", "--remove-label", "expedite"]], ran.calls
        said = comments(ran)
        assert len(said) == 1 and said[0].startswith("**Not expedited:** `expedite` was taken off."), said
        # Judged as `accepted` is, never as a continue.
        assert ["deciders.py", "may", "accepted", "someone"] in ran.calls
        if rc == 1:
            assert "Only the code owners of what it touches (@boss) may add it." in said[0]
        else:
            assert "could not be read now" in said[0]
        assert ran.output.get("ok") == "false" and "sweep" not in ran.output


def test_c10_a_second_expedite_in_the_repository_comes_off_with_a_link_to_the_first(tmp_path):
    ran = steered(tmp_path, 0, others="3\\n7\\n")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert removed(ran) == [["issue", "edit", "7", "--repo", "o/r", "--remove-label", "expedite"]], ran.calls
    said = comments(ran)
    assert len(said) == 1 and re.search(r"#3 already carries it", said[0]), said
    assert "sweep" not in ran.output
    assert ["issue", "list", "--repo", "o/r", "--state", "open", "--label", "expedite", "--limit", "100", "--json", "number",
            "--jq", ".[].number"] in ran.of("gh")


def test_c10_the_first_expedite_of_a_decider_stays_and_asks_for_the_sweep(tmp_path):
    ran = steered(tmp_path, 0, others="7\\n")
    assert ran.code == 0, ran.stdout + ran.stderr
    assert removed(ran) == [] and comments(ran) == []
    assert ran.output.get("sweep") == "true"


def test_c10_an_unreadable_list_keeps_no_expedite(tmp_path):
    gh = 'case "$*" in\n  "issue list"*) exit 1 ;;\nesac\n'
    s = steps.step("issue-triage.yml", "may", job="steer")
    ran = steps.run(s, tmp_path, central=False, files=central_files(), stubs={"gh": gh},
                    env={"GH_TOKEN": "t", "NUMBER": "7", "LABEL": "expedite", "SENDER": "someone", "DECIDES": "0"})
    assert ran.code == 0, ran.stdout + ran.stderr
    assert removed(ran) and "sweep" not in ran.output


def test_expedite_starts_no_autopilot_run_and_skips_no_gate():
    job = steps.workflow("issue-triage.yml")["jobs"]["autopilot"]
    ctx = {p: "" for p in re.findall(r"\b(?:github|needs|vars)\.[A-Za-z0-9_.*-]+", job["if"])}
    ctx.update({"true": True, "false": False, "github.event_name": "issues", "github.event.action": "labeled",
                "github.event.label.name": "expedite", "github.event.sender.type": "User", "needs.steer.result": "success",
                "needs.steer.outputs.ok": "true", "github.event.issue.labels.*.name": ["accepted", "expedite"]})
    assert steps.evaluate(job["if"], ctx) is False
    labels = (ROOT / "labels.yml").read_text(encoding="utf-8")
    assert "name: expedite" in labels and "first in its repository's core queue" in labels
