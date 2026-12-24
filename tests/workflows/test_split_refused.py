"""#1357 C3: a proposed split that leaves out or repeats a criterion, has a
cycle, names a part that does not exist or uses something no contract
offers is refused by the script: no sub-issue opens, the model is asked
again with the reasons at most twice, and after that the issue is coded
whole.

scripts/split.py's check and its loop with a stand-in model, then the
workflow's steps as the runner runs them (split_fx), the real split.py,
its other helpers and `gh` stood in."""
import copy
import importlib.util
import json

import yaml
from split_fx import central
from steps import ROOT, run, step

spec = importlib.util.spec_from_file_location("split_c3", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

BODY = split.sample_prd(11)
IDS = list(split.criteria(BODY))
GOOD = split.sample_proposal(11)


def broken(how):
    p = copy.deepcopy(GOOD)
    if how == "left out":
        p["parts"][1]["criteria"].remove("C11")
    elif how == "repeated":
        p["parts"][1]["criteria"].append("C1")
    elif how == "cycle":
        p["parts"][0]["depends_on"] = ["P2"]
    elif how == "no such part":
        p["parts"][1]["depends_on"] = ["P9"]
    elif how == "no contract":
        p["parts"][1]["uses"] = ["import_row"]
    elif how == "carrier depended on":
        p["carrier"] = "P1"
    return p


def test_the_script_refuses_each_broken_proposal():
    assert split.check(GOOD, IDS) == []
    assert "C11 is in no part" in split.check(broken("left out"), IDS)
    assert "C1 is in more than one part (P1, P2)" in split.check(broken("repeated"), IDS)
    assert any(r.startswith("the dependencies make a cycle") for r in split.check(broken("cycle"), IDS))
    assert "part P2 depends on P9, which is no part" in split.check(broken("no such part"), IDS)
    assert "part P2 uses import_row, which no contract offers" in split.check(broken("no contract"), IDS)
    one = copy.deepcopy(GOOD)
    one["parts"] = [dict(one["parts"][0], criteria=IDS, depends_on=[])]
    assert any("only one part" in r for r in split.check(one, IDS))
    assert split.check("not json", IDS) == ["the answer is not JSON"]
    # Review of #1607: the carrier merges last, so no part depends on it.
    assert "the carrier P1 must merge last, yet P2 depends on it" in split.check(broken("carrier depended on"), IDS)
    assert "no part lists it in `depends_on`" in split.prompt(BODY)


def test_asked_again_with_the_reasons_twice_then_whole():
    prompts = []

    def model(prompt):
        prompts.append(prompt)
        return json.dumps(broken("cycle"))
    got, proposal = split.propose(model, BODY)
    assert (got["verdict"], proposal) == ("whole", None)
    assert len(prompts) == 3  # the first, and two more
    assert "was refused" not in prompts[0]
    assert all("was refused" in p and "cycle" in p for p in prompts[1:])
    # A proposal that holds on its second try opens.
    answers = iter([json.dumps(broken("left out")), json.dumps(GOOD)])
    got, proposal = split.propose(lambda p: next(answers), BODY)
    assert got["verdict"] == "open" and proposal == GOOD


def test_the_workflow_tries_three_times_at_most():
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    models = [s for s in jobs["split"]["steps"] if "claude-code-action" in str(s.get("uses"))]
    assert [s["id"] for s in models] == ["model1", "model2", "model3"]
    assert "steps.check1.outputs.verdict == 'retry'" in models[1]["if"] and "steps.check2.outputs.verdict == 'retry'" in models[2]["if"]
    assert models[1]["with"]["prompt"] == "${{ steps.check1.outputs.prompt }}"


def check_step(tmp_path, n, out, tries, model="success"):
    central(tmp_path)
    (tmp_path / "temp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "temp" / "body.md").write_text(BODY, encoding="utf-8")
    s = step("autopilot.yml", f"check{n}", job="split")
    return run(s, tmp_path, central=False, env={"OUT": out, "TRIES": str(tries), "REPO_AUTONOMY": "", "MODEL": model})


def test_the_check_steps_ask_again_then_give_up(tmp_path):
    ran = check_step(tmp_path / "1", 1, json.dumps(broken("repeated")), 0)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output["verdict"] == "retry" and "C1 is in more than one part" in ran.output["prompt"]
    ran = check_step(tmp_path / "3", 3, json.dumps(broken("no contract")), 2)
    assert ran.code == 0, ran.stdout + ran.stderr
    assert ran.output["verdict"] == "whole" and "refused 3 times" in ran.output["why"]
    assert "proposal" not in ran.output
    ran = check_step(tmp_path / "ok", 2, json.dumps(GOOD), 1)
    assert ran.output["verdict"] == "open" and json.loads(ran.output["proposal"]) == GOOD


def test_a_model_that_could_not_be_asked_is_no_refusal(tmp_path):
    # Review of #1607: an outage (the model's step failed, no answer) is
    # `lost`, never a refusal: nothing asked again, no `why`, no whole.
    for n in (1, 3):
        ran = check_step(tmp_path / f"lost{n}", n, "", n - 1, model="failure")
        assert ran.code == 0, ran.stdout + ran.stderr
        assert ran.output["verdict"] == "lost" and ran.output["lost"] and "why" not in ran.output and "prompt" not in ran.output
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    for n in (1, 2, 3):
        assert f"steps.check{n}.outputs.lost" in jobs["split"]["outputs"]["lost"]
        assert f"steps.check{n}.outputs.why" in jobs["split"]["outputs"]["why"]
    assert split.after_split("", "success", "", lost="the model's step ended failure") == "later"
    assert split.after_split("", "failure", "") == "later"
    assert split.after_split("", "success", "", rate_limited="1735000000") == "later"
    assert split.after_split("", "success", "its proposals were refused 3 times: x") == "whole"
    assert split.after_split("{}", "failure", "") == "open"


GH = """case "$*" in
  *"issues/7 --jq"*) cat "$FAKE_BODY" ;;
  *contents*) exit 1 ;;
esac
"""


def parts_step(tmp_path, proposal, why="its proposals were refused 3 times: x", result="success", board=None, lost="", split_="propose",
               rate=""):
    central(tmp_path)
    (tmp_path / "body.md").write_text(BODY, encoding="utf-8")
    log = tmp_path / "log.jsonl"
    log.write_text("")
    s = step("autopilot.yml", "The parts opened, or the issue coded whole", job="parts")
    ran = run(s, tmp_path, central=False, stubs={"gh": GH},
              env={"GH_TOKEN": "t", "SWEEP_TOKEN": "s", "NUMBER": "7", "PROPOSAL_JSON": proposal, "WHY3": why, "LOST": lost,
                   "RATE_LIMITED": rate, "SPLIT_RESULT": result, "SPLIT": split_, "FAKE_BOARD": json.dumps(board or {}),
                   "FAKE_LOG": str(log), "FAKE_BODY": str(tmp_path / "body.md")})
    return ran, [json.loads(line) for line in log.read_text().splitlines() if line.strip()]


def test_no_sub_issue_opens_and_the_issue_is_coded_whole(tmp_path):
    for name, proposal in (("none", ""), ("forged", json.dumps(broken("left out")))):
        ran, calls = parts_step(tmp_path / name, proposal)
        assert ran.code == 0, ran.stdout + ran.stderr
        assert not [c for c in ran.of("gh") if c[:2] == ["issue", "create"] or "sub_issues" in " ".join(c)], name
        sets = [c for c in calls if c[:3] == ["receipts.py", "state", "set"]]
        assert len(sets) == 1 and json.loads(sets[0][3].removeprefix("split="))["decided"] == "whole", name
        # Its start is asked of the sweep: the draft opens as today.
        assert ["autopilot.py", "dispatch-sweep"] in calls, name


def test_a_half_open_split_is_never_written_over(tmp_path):
    # Review of #1607: a board `opening` (some parts open) meets a failed
    # or refused split job, or a stored proposal that no longer holds:
    # `whole` is never written over it, and a lost model writes nothing.
    opening = {"split": {"decided": "opening", "proposal": broken("left out"), "proposal_sha256": "x"}}
    cases = {"refused": dict(why="its proposals were refused 3 times: x"),
             "lost": dict(why="", lost="the model's step ended failure"),
             "failed": dict(why="", result="failure"),
             "reopen": dict(why="", result="skipped", split_="reopen")}
    for name, kw in cases.items():
        ran, calls = parts_step(tmp_path / name, "", board=opening, **kw)
        assert ran.code != 0, name
        assert not [c for c in calls if c[:3] == ["receipts.py", "state", "set"]], name
        assert ["autopilot.py", "dispatch-sweep"] not in calls, name
    # A model lost on a fresh issue writes nothing either: not coded whole.
    ran, calls = parts_step(tmp_path / "fresh-lost", "", why="", lost="the model's step ended failure")
    assert ran.code != 0 and not [c for c in calls if c[:3] == ["receipts.py", "state", "set"]]
    # A rate limit waits for the rate-limited job, with no red job.
    ran, calls = parts_step(tmp_path / "rate", "", why="", rate="1735000000")
    assert ran.code == 0 and not [c for c in calls if c[:3] == ["receipts.py", "state", "set"]]
    assert split.may_write_whole(None) and split.may_write_whole({"decided": "whole"})
    assert not split.may_write_whole({"decided": "opening"}) and not split.may_write_whole({"parts": [{}]})


def test_the_draft_hands_a_half_open_split_to_the_parts_job_alone():
    board = {"split": {"decided": "opening", "proposal": GOOD}}
    assert split.needs(BODY, "Feature", board=board)[0] == "opening"
    jobs = yaml.safe_load((ROOT / ".github/workflows/autopilot.yml").read_text(encoding="utf-8"))["jobs"]
    assert "'reopen'" not in jobs["split"]["if"] and "needs.draft.outputs.split == 'reopen'" in jobs["parts"]["if"]
