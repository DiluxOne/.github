"""#2029 C4: with `decision-engine: compare` the table of the next step runs
beside today's code. Where the two differ on an item, one line of
table-differences.jsonl says both answers; only today's step is carried out:
`step_run.py beside` can write nothing on GitHub and never fails the job, the
sweep's passes act as they did, and `step_run.py run`, which carries out
nothing in a repository that is not at `table`, is called only where the
setting says so (#2030)."""
import ast
import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402
import test_autopilot_sweep_start as start_pass  # noqa: E402
import test_sweep_answers_queue_drop as step_pass  # noqa: E402
from fake_github import FakeGitHub, issue, pull, repository, seals  # noqa: E402
from test_sweep_holds_unaccepted import check, wf_run  # noqa: E402

SWEEP = ".github/workflows/autopilot-sweep.yml"
REPO, NOW = "o/r", "2026-12-31T12:00:00Z"
BODY = "### Problem\n\nx\n"


def load(name, path):
    assert (ROOT / path).exists(), f"{path} is not there: nothing compares the table with today's step"
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def step_run():
    return load("step_run_compare", "scripts/step_run.py")


def world(**pr):
    """An accepted issue, which starts, and a pull request that is behind."""
    items = [issue(1, labels=["accepted"], body=BODY), issue(4, labels=["accepted"]), pull(2, **{"closes": [4], "labels": ["autopilot"], "merge_state": "BEHIND", **pr})]
    return FakeGitHub({REPO: repository(items=items, seals=seals(1, BODY))})


def beside(mod, tmp_path, monkeypatch, fake, number, today):
    """(exit code, the lines written) of the command."""
    out = tmp_path / "table-differences.jsonl"
    monkeypatch.setenv("TABLE_DIFFERENCES", str(out))
    monkeypatch.setattr(mod.facts_mod, "run_gh", fake.gh)
    code = mod.main(["beside", REPO, str(number), "--today", today if isinstance(today, str) else json.dumps(today)])
    return code, [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()] if out.exists() else []


# --- the difference is recorded ------------------------------------------------

def test_c4_two_that_differ_give_one_line_with_both_answers(tmp_path, monkeypatch):
    mod, fake = step_run(), world()
    today = {"by": "a pass", "what": "rerun", "why": "a check is red"}
    code, lines = beside(mod, tmp_path, monkeypatch, fake, 2, today)
    assert code == 0 and len(lines) == 1, lines
    line = lines[0]
    assert set(line) == {"at", "repo", "number", "by", "today", "table", "states"}
    assert (line["repo"], line["number"], line["by"]) == (REPO, 2, "a pass")
    assert line["today"] == {"what": "rerun", "why": "a check is red"}
    assert set(line["table"]) == {"step", "why", "fact", "since", "reason"} and line["table"]["step"] == "update"
    # The states alone: a fact's value may be of a private repository.
    assert line["states"]["merge_state"] == "no" and set(line["states"].values()) <= set(mod.facts_mod.STATES)
    # A pull request is two points, its issue's seals the second, and another
    # item adds its own line.
    assert fake.points == 2
    assert len(beside(mod, tmp_path, monkeypatch, fake, 1, {"by": "b", "what": "", "why": "x"})[1]) == 2


@pytest.mark.parametrize("number,said", [(2, {"what": "update"}), (1, {"what": "start"}), (1, {"what": "continue"}), (2, {"step": "update"}), (1, {"step": "start"})])
def test_c4_two_that_agree_give_none(tmp_path, monkeypatch, number, said):
    assert beside(step_run(), tmp_path, monkeypatch, world(), number, {"by": "a", "why": "w", **said}) == (0, [])


def test_c4_what_does_nothing_is_the_same_whatever_it_is_called(tmp_path, monkeypatch):
    mod, fake = step_run(), world(merge_state="CLEAN", labels=["autopilot", "needs-human"])
    for said in ({"what": ""}, {"what": "note"}, {"what": "wait"}, {"step": "none"}, {"step": "wait"}):
        assert beside(mod, tmp_path, monkeypatch, fake, 2, {"by": "a", "why": "w", **said}) == (0, []), said


def test_c4_long_reasons_are_cut_and_kept_on_one_line(tmp_path, monkeypatch):
    lines = beside(step_run(), tmp_path, monkeypatch, world(), 2, {"by": "a", "what": "note", "why": "x\n::error::y " * 90})[1]
    assert len(lines) == 1 and len(lines[0]["today"]["why"]) <= 200 and "\n" not in lines[0]["today"]["why"]


def returned(tree, function):
    """The first word of each answer FUNCTION gives."""
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function)
    out = set()
    for one in ast.walk(node):
        value = one.value if isinstance(one, ast.Return) else None
        first = value.elts[0] if isinstance(value, ast.Tuple) and value.elts else None
        words = [first.body, first.orelse] if isinstance(first, ast.IfExp) else [first]
        out |= {w.value for w in words if isinstance(w, ast.Constant) and isinstance(w.value, str)}
    return out


def test_c4_every_word_of_the_sweeps_passes_is_one_of_the_tables_steps():
    mod = step_run()
    tree = ast.parse((ROOT / "scripts/autopilot.py").read_text(encoding="utf-8"))
    words = set().union(*(returned(tree, name) for name in ("sweep_step", "head_steps_step", "sweep_start")))
    words |= set(re.findall(r"\bwhat=([a-z-]+)", steps.step(SWEEP, "Bring each one in step")["run"]))
    assert {"update", "continue", "rerun", "note", "start", "say", "wait", "dropped", ""} <= words
    assert words <= set(mod.TODAY), f"nothing says which step is {sorted(words - set(mod.TODAY))}"
    assert all(set(told) <= set(mod.step_table.STEPS) and told for told in mod.TODAY.values())


# --- nothing is written, and the job goes on -----------------------------------------

def test_c4_nothing_changes_on_github(tmp_path, monkeypatch):
    mod, fake = step_run(), world()
    before = copy.deepcopy(fake.world)
    for number, what in ((1, ""), (2, ""), (2, "update"), (3, "")):
        assert beside(mod, tmp_path, monkeypatch, fake, number, {"by": "a", "what": what, "why": ""})[0] == 0
    assert fake.world == before and fake.rest == []


MUTATION = json.dumps({"query": "mutation { x }"})


@pytest.mark.parametrize("args,given", [
    (["issue", "edit", "1", "--repo", REPO, "--add-label", "x"], None), (["api", "-X", "PUT", "repos/o/r/pulls/2/update-branch"], None),
    (["api", "repos/o/r/issues/1/comments", "-f", "body=x"], None), (["pr", "merge", "2"], None), (["api", "graphql", "--input", "-"], MUTATION),
    (["api", "graphql", "--input", "-"], json.dumps({"query": "query a { x } mutation b { y }", "operationName": "b"})),
    (["api", "graphql", "--input", "-"], None), (["api", "graphql", "-f", "query=mutation { x }"], json.dumps({"query": "query { x }"}))])
def test_c4_its_gh_refuses_whatever_is_no_query(args, given):
    asked = []
    with pytest.raises(RuntimeError):
        step_run().only_queries(lambda *a, **k: asked.append(a))(args, input=given)
    assert asked == []


@pytest.mark.parametrize("how", ["refused", "failed", "unparsable", "limited"])
def test_c4_facts_that_could_not_be_read_are_a_wait_and_exit_0(tmp_path, monkeypatch, how):
    mod, fake = step_run(), world()
    fake.fail("graphql", how)
    code, lines = beside(mod, tmp_path, monkeypatch, fake, 2, {"by": "a", "what": "update", "why": "w"})
    assert code == 0 and len(lines) == 1 and lines[0]["table"]["step"] == "wait" and set(lines[0]["states"].values()) == {"unknown"}
    assert beside(mod, tmp_path, monkeypatch, fake, 2, {"by": "a", "what": "", "why": "w"}) == (0, lines)


@pytest.mark.parametrize("given", ["", "{", "[]", "3", "{}", '{"by": "a"}', '{"what": 3}', '{"what": ["x"]}'])
def test_c4_what_is_no_answer_of_todays_is_said_and_exits_0(tmp_path, monkeypatch, capsys, given):
    assert beside(step_run(), tmp_path, monkeypatch, world(), 2, given) == (0, [])
    assert "::warning::" in capsys.readouterr().out


@pytest.mark.parametrize("said", [{"what": "a new word"}, {"step": "a new word"}])
def test_c4_a_word_it_does_not_know_is_a_difference_never_a_guess(tmp_path, monkeypatch, said):
    code, lines = beside(step_run(), tmp_path, monkeypatch, world(), 2, {"by": "a", "why": "w", **said})
    assert code == 0 and [line["today"]["what"] for line in lines] == ["a new word"]


def test_c4_a_call_or_a_file_that_fails_exits_0(tmp_path, monkeypatch, capsys):
    mod = step_run()
    monkeypatch.setattr(mod.facts_mod, "run_gh", world().gh)
    monkeypatch.setenv("TABLE_DIFFERENCES", str(tmp_path / "no" / "such" / "folder"))
    calls = (["beside", REPO, "2", "--today", '{"what": ""}'], ["beside", REPO, "2"], ["beside", REPO, "x", "--today", "{}"], ["beside"])
    for argv in calls:
        assert mod.main(argv) == 0, argv
        assert "::warning::" in capsys.readouterr().out, argv

    def broken(*args):
        raise AssertionError("a bug of the reader")
    monkeypatch.setattr(mod.facts_mod, "read_item", broken)
    assert mod.main(calls[0]) == 0 and "::warning::" in capsys.readouterr().out


# --- the setting -----------------------------------------------------------------------

def settings_of(tmp_path, monkeypatch, entry):
    mod = load("settings_2029", "scripts/settings.py")
    assert hasattr(mod, "decision_engine"), "settings.py has no decision_engine(repo): no repository can be set to compare"
    (tmp_path / "repos.yml").write_text(entry if isinstance(entry, str) else yaml.safe_dump({"repos": {"r": {"kinds": [], **entry}}}), encoding="utf-8")
    monkeypatch.setattr(mod, "ROOT", str(tmp_path))
    return mod


@pytest.mark.parametrize("entry,want,warned", [
    ({}, "today", False), *(({"decision-engine": v}, v, False) for v in ("today", "compare", "table")),
    *(({"decision-engine": v}, "today", True) for v in ("Compare", "", None, True, ["compare"], {"a": 1})), ("repos: [", "today", True)])
def test_c4_the_setting_is_today_unless_the_entry_says(tmp_path, monkeypatch, capsys, entry, want, warned):
    mod = settings_of(tmp_path, monkeypatch, entry)
    assert mod.main(["decision-engine", REPO]) == 0
    out = capsys.readouterr()
    assert out.out == want + "\n" and ("::warning::" in out.err) == warned, out
    assert mod.decision_engine("o/of-no-entry") == "today"


def test_c4_the_check_takes_the_three_values_and_no_other():
    config = load("repos_config_2029", "scripts/repos-config.py")
    said = lambda value: config.problems({"repos": {"r": {"kinds": [], "decision-engine": value}}}, set(), set())
    assert said("today") == said("compare") == said("table") == []
    for wrong in ("on", "", None, True, ["compare"]):
        assert len(said(wrong)) == 1 and said(wrong)[0].startswith("repos.r.decision-engine"), wrong


# --- only today's step is carried out ----------------------------------------------------

@pytest.mark.parametrize("value", ["today", "compare"])
def test_c4_the_carrier_does_nothing_where_the_table_does_not_decide(monkeypatch, capsys, value):
    mod = step_run()
    monkeypatch.setattr(mod.settings, "decision_engine", lambda repo: value)

    def touched(*args, **more):
        raise AssertionError("GitHub was called")
    for name in ("run_gh", "read_item", "read_head"):
        monkeypatch.setattr(mod.facts_mod, name, touched)
    assert mod.main(["run", REPO, "2"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert (said["step"], said["done"]) == ("none", False) and value in said["reason"]


def test_c4_whoever_calls_the_carrier_asks_the_setting_first():
    """#2030: the switch is there. Each caller names a place it knows, and
    asks for the setting where it calls, so that only `table` gets there."""
    where = [p for folder in (".github", "workflow-templates", "scripts") for p in (ROOT / folder).rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml", ".sh", ".py")]
    calls = {p: re.findall(r"step_run\.py[\"',\s]+run\b.*", p.read_text(encoding="utf-8", errors="replace")) for p in where if p.name != "step_run.py"}
    calls = {p: found for p, found in ((p, [c for c in all_of if "$" in c]) for p, all_of in calls.items()) if found}
    assert ROOT / "scripts/accept-guard.sh" in calls
    for path, found in calls.items():
        text = path.read_text(encoding="utf-8")
        for call in found:
            at = re.search(r"--at ([a-z-]+)", call)
            assert at and at.group(1) in step_run().PLACES, (path, call)
            before = text[:text.index(call)]
            assert "settings.py" in before[-1500:] and "decision-engine" in before[-1500:] and "= table" in before[-1500:], (path, call)
    assert "step_run.py beside" in (ROOT / SWEEP).read_text(encoding="utf-8")


@pytest.fixture
def swept(monkeypatch):
    """A pass of the sweep in a repository at ENGINE, its scripts the real
    ones but for the setting's answer and `beside`, which only records its
    call and fails."""
    real = steps.run

    def run(engine):
        python = (f'case "$*" in\n  *"settings.py decision-engine"*) echo {engine} ;;\n  *"step_run.py beside"*) exit 3 ;;\n'
                  f'  *) exec "{sys.executable}" "$@" ;;\nesac')
        monkeypatch.setattr(steps, "run", lambda s, tmp, **more: real(s, tmp, **{**more, "stubs": {**(more.get("stubs") or {}), "python3": python}}))
    return run


def compared(ran):
    """[(where it is among the calls, what it was told today does)]."""
    return [(i, json.loads(c[c.index("--today") + 1])) for i, c in enumerate(ran.calls) if c[0] == "python3" and c[1:2] == [".dx-central/scripts/step_run.py"]]


def acts(ran, *words):
    return [i for i, c in enumerate(ran.calls) if c[0] == "gh" and all(w in c for w in words)]


ADD = ("issue", "edit", "--add-label", "autopilot:continue")
JOINED, LEFT = step_pass.JOINED, step_pass.left()
# What the pull request is, and what today's pass says and does.
STEPS = {
    "behind": ({"mergeStateStatus": "BEHIND"}, {}, "update", ("PUT", "repos/o/r/pulls/5/update-branch")),
    "in conflict": ({"mergeStateStatus": "DIRTY"}, {}, "continue", ADD),
    "a check that was cut": ({}, {"checks": [check(1)], "runs": [wf_run(1)]}, "rerun", ("POST", "repos/o/r/actions/jobs/1/rerun")),
    "out of the queue": ({}, {"dropped": True}, "dropped", ADD),
    "nothing to do": ({}, {}, "", None),
}


def pass_over(tmp_path, monkeypatch, pr, dropped=False, labels=("accepted",), **answers):
    monkeypatch.setattr(step_pass, "PR", {**step_pass.PR, **pr})
    where = step_pass.node(JOINED, LEFT) if dropped else step_pass.node()
    return step_pass.sweep(tmp_path, where, [step_pass.group()] if dropped else [], labels, **answers)


@pytest.mark.parametrize("what", STEPS)
def test_c4_the_sweep_compares_right_before_its_own_step_and_takes_that_one(tmp_path, monkeypatch, swept, what):
    pr, answers, word, act = STEPS[what]
    swept("compare")
    ran = pass_over(tmp_path / "compare", monkeypatch, pr, **answers)
    assert ran.code == 0, ran.stdout + ran.stderr
    told = compared(ran)
    assert [t["what"] for _, t in told] == [word], ran.stdout
    assert told[0][1]["by"] == "Bring each one in step" and told[0][1]["why"]
    assert not act or (acts(ran, *act) and told[0][0] < min(acts(ran, *act))), ran.calls
    # The same calls of GitHub, whatever the table is asked.
    swept("today")
    alone = pass_over(tmp_path / "today", monkeypatch, pr, **answers)
    assert compared(alone) == []
    assert [c[:4] for c in alone.of("gh")] == [c[:4] for c in ran.of("gh")]


def test_c4_one_the_sweep_leaves_is_compared_with_why(tmp_path, monkeypatch, swept):
    swept("compare")
    ran = pass_over(tmp_path, monkeypatch, {"mergeStateStatus": "DIRTY"}, labels=())
    assert "is not accepted" in ran.stdout and not acts(ran, *ADD), ran.stdout
    assert [(t["what"], "not accepted" in t["why"]) for _, t in compared(ran)] == [("", True)]


CENTRAL = {f".dx-central/scripts/{name}.py": f"""import json, os, sys
open(os.environ["DX_CALLS"], "a").write(json.dumps(["python3", ".dx-central/scripts/{name}.py", *sys.argv[1:]]) + "\\n")
{then}
""" for name, then in (("settings", "print(os.environ['ENGINE'])"), ("step_run", "sys.exit(3)"))}


@pytest.mark.parametrize("env,word", [({}, "start"), ({"FAKE_BOARD": json.dumps({"swept_start": "2026-11-26T10:07:00Z", "swept_tries": 3})}, "say"),
                                      ({"labels": ("accepted", "needs-human")}, ""), ({"FAKE_BOARD": '{"core_wait": 3}'}, ""),
                                      ({"labels": ("accepted", "autopilot:continue"), "FAKE_STALE": "1"}, "continue")])
def test_c4_so_does_the_pass_that_starts_a_missed_one(tmp_path, monkeypatch, env, word):
    real = steps.run
    monkeypatch.setattr(start_pass.steps, "run", lambda s, tmp, **more: real(s, tmp, **{**more, "files": {**more["files"], **CENTRAL}}))
    ran, _ = start_pass.sweep(tmp_path / "compare", ENGINE="compare", **env)
    assert ran.code == 0, ran.stdout + ran.stderr
    told = compared(ran)
    assert [(t["what"], t["by"]) for _, t in told] == [(word, "Start a missed one")], ran.stdout
    act = acts(ran, *ADD) if word in ("start", "continue") else acts(ran, "issue", "comment") if word == "say" else []
    assert bool(act) == bool(word) and all(told[0][0] < i for i in act), ran.calls
    alone, _ = start_pass.sweep(tmp_path / "today", ENGINE="today", **env)
    assert compared(alone) == [] and len(alone.of("gh")) == len(ran.of("gh"))


@pytest.mark.parametrize("name", ["Bring each one in step", "Start a missed one"])
def test_c4_every_act_of_the_two_passes_comes_after_a_comparison(name):
    """In the text of the passes: an act with no `beside` since the item was
    taken up is one the comparison would miss."""
    text = steps.step(SWEEP, name)["run"]
    assert re.search(r'\[ "\$\{engine\[\$repo\]\}" = compare \] \|\| return 0', text), "it is asked in every repository"
    act = re.compile(r"update-branch|--add-label \"autopilot:continue\"|autopilot\.py (?:queue-answer|no-round|own-fix|main-red-retry|main-red-green|seal-recover|swept-comment)|split\.py end")
    seen, compared_since, missed = 0, True, []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        if re.search(r"^\s*while .*read -r repo n|^\s*(?:drop_answer|drop_read)\(\) \{", line):
            # What a function does, its callers compare.
            compared_since = "drop_answer()" in line
        # Lines carry several commands: the comparison is before the act in it.
        for part in re.split(r";|&&|\|\||\{", line):
            if re.search(r"\bbeside(?:_maybe)? ", part):
                compared_since = True
            if act.search(part) or re.search(r"^\s*drop_answer\b(?!\()", part):
                seen += 1
                if not compared_since:
                    missed.append(line.strip())
    assert seen >= 4 and missed == []


def test_c4_the_job_shows_what_it_found_and_keeps_it(tmp_path):
    found = steps.step(SWEEP, "beside", job="sweep")
    empty = steps.run(found, tmp_path / "none", env={"REPO": REPO})
    assert empty.code == 0 and empty.output == {} and not (tmp_path / "none" / "summary").exists()
    line = {"at": NOW, "repo": REPO, "number": 5, "by": "a", "today": {"what": "", "why": "x\n```\n# y"}, "table": {"step": "update", "why": None, "fact": None, "since": None, "reason": "it is behind"}, "states": {}}
    (tmp_path / "some" / "temp").mkdir(parents=True)
    (tmp_path / "some" / "temp" / "table-differences.jsonl").write_text((json.dumps(line) + "\n") * 40, encoding="utf-8")
    ran = steps.run(found, tmp_path / "some", env={"REPO": REPO})
    text = (tmp_path / "some" / "summary").read_text(encoding="utf-8")
    assert ran.code == 0 and ran.output["name"] == "table-differences-o_r", ran.stderr
    assert "40" in text and "o/r#5" in text and "update" in text and len(text.splitlines()) < 40
    # What GitHub said ends no block and opens no heading of the summary.
    assert text.count("```") == 2 and not re.search(r"(?m)^# y", text)
    keeps = [s for _, s in steps.steps_of(SWEEP, "sweep") if str(s.get("uses") or "").startswith("actions/upload-artifact@")]
    assert found["continue-on-error"] is True and keeps[0]["continue-on-error"] is True, "a report would fail the sweep"
    assert len(keeps) == 1 and keeps[0]["with"]["retention-days"] == 30 and "steps.beside.outputs.name" in keeps[0]["if"]


def test_c4_its_self_test_passes():
    assert (ROOT / "scripts/step_run.py").exists(), "scripts/step_run.py is not there"
    ran = subprocess.run([sys.executable, str(ROOT / "scripts/step_run.py"), "--test"], capture_output=True, text=True)
    assert ran.returncode == 0, ran.stdout + ran.stderr
