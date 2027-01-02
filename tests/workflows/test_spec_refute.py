"""What a Spec says of today's code, checked by agents that did not write it
(#2062, P1 of #1362): scripts/spec-refute.py `check_items` and `start_agent`,
driven with a stand-in of the CLI on disk that records how it was called, and
the policy that bounds them."""
import importlib.util
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "spec-refute.py"
LOG_KEY = "DX_REFUTE_LOG"

# The stand-in: it keeps its orders and its record beside itself, since the
# agent's environment is emptied before it starts.
STAND_IN = """#!{python}
import json, os, re, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
orders = json.loads((here / "orders.json").read_text())
prompt = sys.stdin.read()
argv = sys.argv[1:]
value = lambda name: argv[argv.index(name) + 1]
role = "finder" if "claims" in json.loads(value("--json-schema"))["properties"] else "refuter"
block = re.search(r"<items-(\\w+)>(.*)</items-\\1>", prompt, re.S).group(2)
ids = re.findall(r'"id": "([^"]+)"', block)
record = here / "calls.jsonl"
before = [json.loads(l) for l in record.read_text().splitlines()] if record.exists() else []
with record.open("a") as fh:
    fh.write(json.dumps({{"role": role, "argv": argv, "env": dict(os.environ), "ids": ids, "cwd": os.getcwd(), "prompt": prompt,
                         "home": sorted(os.listdir(os.environ["HOME"]))}}) + "\\n")
n = len(before)
costs = orders.get("costs", [])
cost = costs[n] if n < len(costs) else orders.get("cost", 0.01)
if role == "finder":
    answer = orders.get("finder", {{"claims": [], "stands_on": []}})
else:
    asked = [i for c in before for i in c["ids"] if c["role"] == "refuter"]
    answer = {{"items": [dict(orders["answer"], id=i, **orders.get("answers", {{}}).get(i, {{}})) for i in ids
                        if asked.count(i) >= orders.get("silent", {{}}).get(i, 0)]}}
print(json.dumps({{"type": "system", "subtype": "init"}}))
print("not an event")
print(json.dumps({{"type": "assistant", "message": {{"content": [{{"type": "text", "text": orders.get("says", "reading")}}]}}}}), flush=True)
if orders.get("hang") == n:
    time.sleep(60)
if cost is not None:
    print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": cost, "structured_output": answer}}))
"""

PRD = "### Problem\n\nIt breaks.\n\n### Criticality\n\nNormal\n"


def load():
    assert SCRIPT.is_file(), "the check is scripts/spec-refute.py"
    spec = importlib.util.spec_from_file_location("spec_refute", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fact(n, supports="C1", text="alpha"):
    return f"- FACT-{n:02d} quote supports: {supports}\n  file: src/a.py\n  line: 1\n  text: `{text}`\n"


def spec_of(facts, approach="It is done.", files=1, threats="", after="revert: no\n"):
    paths = "".join(f"- src/f{n}.py\n" for n in range(files))
    return (f"### Spec: approach\n\n{approach}\n\n### Spec: files\n\n{paths}\n### Spec: facts\n\n{''.join(facts)}\n{after}"
            + (f"\n### Spec: threats\n\n{threats}\n" if threats else ""))


def git(tree, *args):
    subprocess.run(["git", "-C", str(tree), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)


def make_tree(tmp_path):
    """A repository at a commit, with an edit left out of it."""
    tree = tmp_path / "tree"
    (tree / "src").mkdir(parents=True)
    (tree / "src" / "a.py").write_text("alpha = 1\nbeta = 2\n  alpha again\n", encoding="utf-8")
    (tree / "src" / "link.py").symlink_to("a.py")
    git(tree, "init", "-q")
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "one")
    (tree / "src" / "a.py").write_text("gamma = 3\n", encoding="utf-8")
    return tree


def stand_in(tmp_path, monkeypatch=None, **orders):
    """The stand-in with its ORDERS; `calls` reads what it recorded."""
    home = tmp_path / "cli"
    home.mkdir(exist_ok=True)
    orders.setdefault("answer", {"answer": "confirmed", "file": "src/a.py", "line": 1, "quote": "alpha = 1", "correction": "", "why": "it is there"})
    (home / "orders.json").write_text(json.dumps(orders), encoding="utf-8")
    cli = home / "claude"
    cli.write_text(STAND_IN.format(python=sys.executable), encoding="utf-8")
    cli.chmod(0o755)
    if monkeypatch:
        monkeypatch.setenv("DX_CLAUDE", str(cli))
        monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat-the-one-token-of-the-job")
        monkeypatch.setenv(LOG_KEY, str(tmp_path / "refute.log"))
    return cli


def calls(tmp_path, role=None):
    path = tmp_path / "cli" / "calls.jsonl"
    found = [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []
    return [c for c in found if role in (None, c["role"])]


def policy(**block):
    """The policy in force, its block changed by BLOCK."""
    pol = yaml.safe_load((ROOT / "policy" / "autonomy.yml").read_text(encoding="utf-8"))
    pol["spec-refutation"] = dict(pol["spec-refutation"], **block)
    return pol


def wide():
    return policy(**{"at-most": {s: {"low": 40, "high": 40} for s in ("small", "medium", "large")}})


def by_id(got):
    return {i["id"]: i for i in got["items"]}


# --- C2: three items an agent at most, and every item ends said -------------

def test_c2_eight_facts_no_agent_gets_more_than_three_and_each_ends_with_an_answer(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch, silent={"FACT-05": 1})
    got = mod.check_items(spec_of([fact(n) for n in range(1, 9)], after=""), PRD, str(tree), 1.0, wide())
    asked = [c["ids"] for c in calls(tmp_path, "refuter")]
    assert asked == [["FACT-01", "FACT-02", "FACT-03"], ["FACT-04", "FACT-05", "FACT-06"], ["FACT-07", "FACT-08"], ["FACT-05"]]
    assert len(calls(tmp_path, "finder")) == 1 and calls(tmp_path)[0]["role"] == "finder"
    assert [i["id"] for i in got["items"]] == [f"FACT-{n:02d}" for n in range(1, 9)]
    assert {i["answer"] for i in got["items"]} == {"confirmed"}
    assert got["usd"] == pytest.approx(0.05)
    assert set(got["items"][0]) == {"id", "stands_on", "sentence", "answer", "file", "line", "quote", "correction", "why"}


def test_c2_one_that_never_answers_is_said_to_have_no_answer(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch, silent={"FACT-02": 9}, answers={"FACT-04": {"answer": "perhaps"}})
    got = by_id(mod.check_items(spec_of([fact(n) for n in range(1, 9)], after=""), PRD, str(tree), 1.0, wide()))
    assert (got["FACT-02"]["answer"], got["FACT-02"]["why"]) == (None, "no answer")
    assert (got["FACT-04"]["answer"], got["FACT-04"]["why"]) == (None, "no answer"), "an answer that is none of the four is none"
    assert [c["ids"] for c in calls(tmp_path, "refuter")][3:] == [["FACT-02", "FACT-04"]], "asked once more, and no third time"
    assert all(i["answer"] or i["why"] for i in got.values())


def test_c2_the_policy_never_gives_an_agent_more_than_three(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch)
    pol = dict(wide())
    pol["spec-refutation"] = dict(pol["spec-refutation"], **{"per-agent": 8})
    mod.check_items(spec_of([fact(n) for n in range(1, 9)], after=""), PRD, str(tree), 1.0, pol)
    assert max(len(c["ids"]) for c in calls(tmp_path, "refuter")) == 3


def test_c2_the_time_that_ends_leaves_the_rest_said(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch)
    mod.UNTIL = time.time() - 1
    got = mod.check_items(spec_of([fact(1), fact(2)]), PRD, str(tree), 1.0, wide())
    assert calls(tmp_path) == [] and got["usd"] == 0
    assert {(i["answer"], i["why"]) for i in got["items"]} == {(None, "time")}


# --- the items, their order and at-most ---------------------------------------

def test_the_items_are_the_facts_the_assumptions_and_the_revert_in_order(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch, finder={"claims": [], "stands_on": [{"id": "FACT-03", "stands_on": ["threat", "criterion"]}, {"id": "FACT-99", "stands_on": ["threat"]}]})
    facts = [fact(1, "C2"), fact(2, "approach, C1"), fact(3, "C1"), fact(4, "threats"),
             "- ASSUME-01 unverified supports: impact\n  text: `the store is empty`\n"]
    got = mod.check_items(spec_of(facts, after="revert: yes\nstays: a key\nput right: by hand\n"), PRD, str(tree), 1.0, wide())
    assert [(i["id"], i["stands_on"]) for i in got["items"]] == [
        ("FACT-03", ["threat", "criterion"]), ("FACT-04", ["threat"]), ("FACT-02", ["decision", "criterion"]), ("ASSUME-01", ["decision"]),
        ("revert", ["decision"]), ("FACT-01", ["criterion"])]
    items = by_id(got)
    assert "src/a.py" in items["FACT-01"]["sentence"] and "`alpha`" in items["FACT-01"]["sentence"]
    assert "the store is empty" in items["ASSUME-01"]["sentence"] and "unverified" in items["ASSUME-01"]["sentence"]
    assert "yes" in items["revert"]["sentence"] and "a key" in items["revert"]["sentence"] and "by hand" in items["revert"]["sentence"]


def test_at_most_cuts_the_list_after_it_is_ordered_and_says_so(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch)
    most = {"small": {"low": 2, "high": 3}, "medium": {"low": 4, "high": 5}, "large": {"low": 6, "high": 7}}
    facts = [fact(n) for n in range(1, 9)] + [fact(9, "threats")]
    pol = policy(**{"at-most": most, "size": {"small": 3, "medium": 10}})

    def checked(**kw):
        prd = kw.pop("prd", PRD)
        got = mod.check_items(spec_of(facts, after="", **kw), prd, str(tree), 1.0, pol)
        assert all(i["why"] == "at-most" for i in got["items"] if i["answer"] is None)
        assert len(got["items"]) == 9
        return [i["id"] for i in got["items"] if i["answer"]]
    assert checked(files=3) == ["FACT-09", "FACT-01"]
    assert len(checked(files=3, threats="- Spoofing: none.")) == 3
    assert len(checked(files=3, prd=PRD.replace("Normal", "Critical"))) == 3
    assert (len(checked(files=4)), len(checked(files=10)), len(checked(files=11))) == (4, 4, 6)


def test_a_claim_is_a_sentence_of_the_spec_word_for_word(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    approach = "It is done.\n- The screens' saves check the nonce. Nothing else  writes a file."
    said = [{"sentence": "Nothing else writes a file.", "stands_on": ["criterion"]},
            {"sentence": "The screens' saves check the nonce.", "stands_on": ["threat"]},
            {"sentence": "The screens' saves check every nonce.", "stands_on": ["threat"]},
            {"sentence": "text: `alpha`", "stands_on": []}, {"sentence": "", "stands_on": []}, "x"]
    stand_in(tmp_path, monkeypatch, finder={"claims": said, "stands_on": []})
    spec = spec_of([fact(1)], approach=approach, after="")
    got = mod.check_items(spec, PRD, str(tree), 1.0, wide())
    claims = {i["id"]: i for i in got["items"] if i["id"].startswith("CLAIM-")}
    assert {k: v["sentence"] for k, v in claims.items()} == {"CLAIM-02": "The screens' saves check the nonce.", "CLAIM-03": "Nothing else writes a file."}
    assert "threat" in claims["CLAIM-02"]["stands_on"] and "criterion" in claims["CLAIM-03"]["stands_on"]
    # Again, by its ID alone: no finder, and that one only.
    before = len(calls(tmp_path))
    again = mod.check_items(spec, PRD, str(tree), 1.0, wide(), only={"CLAIM-02", "CLAIM-77"})
    assert [(i["id"], i["sentence"]) for i in again["items"]] == [("CLAIM-02", "The screens' saves check the nonce.")]
    assert [c["role"] for c in calls(tmp_path)[before:]] == ["refuter"]


def test_a_finder_with_no_answer_leaves_the_scripts_own_items(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch, finder=["not an object"])
    got = mod.check_items(spec_of([fact(1)]), PRD, str(tree), 1.0, wide())
    assert [(i["id"], i["answer"]) for i in got["items"]] == [("revert", "confirmed"), ("FACT-01", "confirmed")]


# --- the evidence ---------------------------------------------------------------

@pytest.mark.parametrize("said, line", [
    ({"quote": "alpha = 1", "line": 40}, 1),
    ({"quote": "alpha", "line": 3}, 3),
    ({"quote": "`beta = 2`", "line": 2}, None),
    ({"quote": "gamma = 3", "line": 1}, None),        # in the working tree, not at the commit
    ({"quote": "alpha = 1\nbeta = 2", "line": 1}, None),
    ({"quote": "", "line": 1}, None),
    ({"file": "src/link.py"}, None),
    ({"file": "../tree/src/a.py"}, None),
    ({"file": "src/none.py"}, None),
])
def test_a_quote_that_is_not_in_the_commit_proves_nothing(tmp_path, monkeypatch, said, line):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch, answers={"FACT-01": dict({"answer": "false"}, **said)})
    item = by_id(mod.check_items(spec_of([fact(1)], after=""), PRD, str(tree), 1.0, wide()))["FACT-01"]
    assert (item["answer"], item["line"]) == (("false", line) if line else ("not verifiable", None))
    assert item["why"]


# --- one agent ------------------------------------------------------------------

SCHEMA = {"type": "object", "properties": {"items": {"type": "array"}}}
ASK = '<items-x>{"id": "FACT-01"}</items-x>'


def test_an_agent_only_reads_and_holds_one_token(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch, says="my token is sk-ant-oat-the-one-token-of-the-job")
    monkeypatch.setenv("GH_TOKEN", "ghs_" + "a" * 30)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api-key-not-needed-here")
    answer, usd = mod.start_agent("refuter", ASK, SCHEMA, str(tree), 0.75)
    assert usd == 0.01 and answer["items"][0]["id"] == "FACT-01"
    call = calls(tmp_path)[0]
    argv = call["argv"]
    after = lambda name: argv[argv.index(name) + 1]
    assert argv[0] == "-p" and after("--tools") == after("--allowedTools") == "Read,Glob,Grep"
    assert (after("--model"), after("--permission-mode"), float(after("--max-budget-usd"))) == ("claude-sonnet-5-5", "dontAsk", 0.75)
    assert {"--restricted", "--strict-mcp-config", "--no-session-persistence", "--verbose"} <= set(argv)
    assert after("--output-format") == "stream-json" and json.loads(after("--json-schema")) == SCHEMA
    assert ASK not in argv and call["prompt"] == ASK, "the prompt goes on stdin"
    assert Path(call["cwd"]).resolve() == tree.resolve() and call["home"] == []
    assert set(call["env"]) - {"PWD", "SHLVL", "_", "LC_CTYPE"} == {"PATH", "HOME", "CLAUDE_CODE_OAUTH_TOKEN"}
    log = json.loads((tmp_path / "refute.log").read_text(encoding="utf-8"))
    assert log[-1] == {"type": "result", "total_cost_usd": 0.01}
    assert "the-one-token" not in json.dumps(log) and "[redacted]" in json.dumps(log)


def test_with_nothing_left_no_agent_starts(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch)
    for left in (0, -0.2, 0.00001):
        assert mod.start_agent("refuter", ASK, SCHEMA, str(tree), left) == (None, 0.0)
    monkeypatch.setenv("DX_CLAUDE", str(tmp_path / "none"))
    assert mod.start_agent("refuter", ASK, SCHEMA, str(tree), 1) == (None, 0.0)
    assert calls(tmp_path) == []


@pytest.mark.parametrize("cost", [None, "x", -1, True, math.nan])
def test_a_cost_nobody_can_read_counts_as_all_it_was_given(tmp_path, monkeypatch, cost):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch, costs=[cost])
    assert mod.start_agent("refuter", ASK, SCHEMA, str(tree), 0.4)[1] == 0.4


def test_an_agent_that_does_not_end_is_stopped_and_costs_all_it_had(tmp_path, monkeypatch):
    mod = load()
    tree = make_tree(tmp_path)
    stand_in(tmp_path, monkeypatch, hang=0)
    monkeypatch.setattr(mod, "AGENT_SECONDS", 2)
    began = time.time()
    assert mod.start_agent("refuter", ASK, SCHEMA, str(tree), 0.4) == (None, 0.4)
    assert time.time() - began < 20


# --- the policy -----------------------------------------------------------------

def autonomy():
    spec = importlib.util.spec_from_file_location("autonomy", ROOT / "scripts" / "autonomy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_policy_holds_the_cap_and_the_limits():
    load()
    mod, pol = autonomy(), policy()
    assert pol["budgets-usd"]["spec-refutation"] == 1
    block = pol["spec-refutation"]
    assert (block["per-agent"], block["size"]) == (3, {"small": 3, "medium": 10})
    assert block["at-most"] == {"small": {"low": 6, "high": 12}, "medium": {"low": 9, "high": 18}, "large": {"low": 12, "high": 24}}
    assert mod.problems(pol) == []
    bad = [{"per-agent": 4}, {"per-agent": 0}, {"per-agent": True}, {"size": {"small": 3}}, {"size": {"small": 10, "medium": 3}},
           {"at-most": {"small": {"low": 1, "high": 2}}}, {"at-most": dict(block["at-most"], large={"low": 9, "high": 2})}, {"other": 1}]
    for change in bad:
        assert any("spec-refutation" in p for p in mod.problems(policy(**change))), change
    assert any("spec-refutation" in p for p in mod.problems(dict(pol, **{"spec-refutation": []})))


def test_a_repository_only_lowers_the_cap_and_never_touches_the_block():
    load()
    mod, pol = autonomy(), policy()
    mine = {"budgets-usd": {"spec-refutation": 0.5}, "spec-refutation": {"per-agent": 1, "at-most": {"small": {"low": 0, "high": 0}}}}
    got = mod.merge(pol, mine, "o/r")
    assert got["budgets-usd"]["spec-refutation"] == 0.5 and got["spec-refutation"] == pol["spec-refutation"]
    assert mod.merge(pol, {"budgets-usd": {"spec-refutation": 9}}, "o/r")["budgets-usd"]["spec-refutation"] == 1
