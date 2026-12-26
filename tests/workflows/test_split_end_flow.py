"""#1370 C4: given every part merged and the test of the whole journey
failing, when the end is decided, the parent stays open and one more part
opens with what failed: `split.py end` returns the whole flow's failure as
its own item, and the new part's PRD names the flow test that failed on
`main` with every part merged, beside any criteria not met, and carries
that test again. Past `split.extra-parts`, a person decides, as before."""
import importlib.util

from steps import ROOT

spec = importlib.util.spec_from_file_location("split_c4_1370", ROOT / "scripts" / "split.py")
split = importlib.util.module_from_spec(spec)
spec.loader.exec_module(split)

BODY = split.sample_prd(11)
IDS = list(split.criteria(BODY))
REC = split.record(split.sample_proposal(11), {"P1": 21, "P2": 22}, "o/r")
FLOW = REC["flow_test"]
MERGED = dict(REC, parts=[dict(r, state="merged") for r in REC["parts"]])


def io(fails=()):
    done = {"closed": 0, "created": []}

    def create(title, body):
        done["created"].append(body)
        return 30 + len(done["created"])
    states = {"o/r#21": "merged", "o/r#22": "merged"}
    fake = {"read": lambda repo, n: states[f"{repo}#{n}"], "busy": lambda repo, n: False, "cost": lambda repo, n: 0,
            "start": lambda key: True, "validate": lambda row, c: c not in fails and c != "flow",
            "close": lambda: done.__setitem__("closed", done["closed"] + 1), "create": create, "link": lambda n: None}
    return fake, done


def test_c4_end_returns_the_whole_flow_as_its_own_item():
    action, detail = split.end(MERGED, IDS, lambda row, c: c != "flow")
    assert action == "extra" and split.FLOW in detail
    action, detail = split.end(MERGED, IDS, lambda row, c: c not in ("flow", "C3"))
    assert action == "extra" and detail[0] == "C3" and split.FLOW in detail


def test_c4_the_parent_stays_open_and_one_more_part_names_what_failed():
    fake, done = io()
    rec, _, _ = split.sweep_pass(REC, BODY, fake)
    assert done["closed"] == 0 and len(done["created"]) == 1
    body = done["created"][0]
    problem = split.section(body, "Problem")
    assert f"the whole flow's test `{FLOW}` failed on `main` with every part merged" in problem
    assert f"`{FLOW}`" in split.section(body, "Scope")
    assert split.schema.check(body)["ok"]
    # Its criteria are criteria, never the flow's item.
    assert split.FLOW not in rec["parts"][-1]["criteria"] and rec["parts"][-1]["criteria"]


def test_c4_beside_a_criterion_not_met_both_are_named():
    fake, done = io(fails=("C3",))
    rec, _, _ = split.sweep_pass(REC, BODY, fake)
    problem = split.section(done["created"][0], "Problem")
    assert "C3" in problem and f"`{FLOW}`" in problem
    assert rec["parts"][-1]["criteria"] == ["C3"]


def test_c4_a_criterion_alone_does_not_blame_the_flow():
    fake, done = io(fails=("C3",))
    fake["validate"] = lambda row, c: c != "C3"
    split.sweep_pass(REC, BODY, fake)
    assert "whole flow's test" not in split.section(done["created"][0], "Problem")


def test_past_the_cap_a_person_decides():
    rec = dict(MERGED, extra_parts=int(split.limits()["extra-parts"]))
    action, detail = split.end(rec, IDS, lambda row, c: c != "flow")
    assert action == "ask" and detail[0] != split.FLOW
