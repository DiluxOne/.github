"""#2030 C5 and C12: `decision-engine: table` makes the table decide, and
`today` turns it back. At `table` none of the ten passes the table took the
place of (tests/table/retired.yml) runs, and none of the keys by which they
remember a try is written, whoever asks for it; the sweep, the review's end,
the merge decision, the queue's drop and the acceptance's guard carry out the
table's step. The steps run as written, on this repository's own scripts, with
its repos.yml alone replaced."""
import functools
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steps  # noqa: E402
import test_autopilot_sweep_start as start_pass  # noqa: E402
import test_merge_decision_unlinked_issue as decision  # noqa: E402
import test_sweep_answers_queue_drop as step_pass  # noqa: E402

SWEEP, REPO, HEAD = "autopilot-sweep.yml", "o/r", "a" * 40
RETIRED = yaml.safe_load((ROOT / "tests/table/retired.yml").read_text(encoding="utf-8"))
PASSES, FIELDS = [p["sweep"] for p in RETIRED["passes"]], RETIRED["fields"]
LIMITED = json.dumps({"rate_limited": 1700000000})


def central(tmp_path, engine, without=()):
    """The organisation's checkout in the step's work directory: this one, but
    for its repos.yml, in which o/r is at ENGINE."""
    there = tmp_path / "work" / ".dx-central"
    there.mkdir(parents=True)
    for one in ROOT.iterdir():
        if one.name not in ("repos.yml", ".git", *without):
            (there / one.name).symlink_to(one)
    (there / "repos.yml").write_text(yaml.safe_dump({"repos": {"r": {"kinds": [], **({"decision-engine": engine} if engine else {})}}}), encoding="utf-8")
    return there / "scripts"


def command(tmp_path, scripts, *argv, **env):
    """(the command as it ended, its calls of gh, the boards' fixture)."""
    bin_dir, fx, calls = tmp_path / "bin", tmp_path / "fx", tmp_path / "gh.log"
    for one in (bin_dir, fx):
        one.mkdir(exist_ok=True)
    (bin_dir / "gh").write_text(f'#!/usr/bin/env bash\necho "$*" >> "{calls}"\necho "[]"\n', encoding="utf-8")
    (bin_dir / "gh").chmod(0o755)
    ran = subprocess.run([sys.executable, str(scripts / argv[0]), *argv[1:]], input=env.pop("INPUT", ""), capture_output=True, text=True,
                         env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "GITHUB_REPOSITORY": REPO, "NUMBER": "5", "ITEM": "pr",
                              "RECEIPTS_FIXTURE": str(fx), "LATEST_REF": "", "REPO_AUTONOMY": "", "DX_AUTOPILOT": "", **env})
    return ran, calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


def board(tmp_path, number):
    """What the board holds, but for its own digest."""
    return {k: v for k, v in step_pass.board(tmp_path, number).items() if k != "sha256"}


def writes(ran):
    """The calls of a step that change something on GitHub."""
    return [c for c in ran.of("gh") if {"edit", "comment", "merge", "create"} & set(c[1:2]) or {"POST", "PUT", "PATCH", "DELETE"} & set(c)]


# --- C5: the ten passes -----------------------------------------------------------------

@pytest.mark.parametrize("name", PASSES)
def test_c5_each_of_the_ten_is_refused_and_reads_nothing(tmp_path, name):
    ran, calls = command(tmp_path, central(tmp_path, "table"), "autopilot.py", "sweep", name, INPUT=LIMITED, LABELS="accepted")
    assert ran.returncode == 0 and calls == [], (calls, ran.stderr)
    # As `rate-limited` answers: no word, a tab, and why.
    assert ran.stdout.startswith(f"\tsweep {name} is refused in {REPO}"), ran.stdout


@pytest.mark.parametrize("name", ["start", "close-unlinked"])
def test_c5_what_is_none_of_the_ten_still_runs(tmp_path, name):
    ran, _ = command(tmp_path, central(tmp_path, "table"), "autopilot.py", "sweep", name, INPUT="{}")
    assert "refused" not in ran.stdout + ran.stderr


@pytest.mark.parametrize("how", ["absent", "empty", "no YAML"])
def test_c5_a_list_that_cannot_be_read_fails_and_is_no_empty_one(tmp_path, how):
    scripts = central(tmp_path, "table", without=("tests",))
    if how != "absent":
        (scripts.parent / "tests/table").mkdir(parents=True)
        (scripts.parent / "tests/table/retired.yml").write_text("passes: []\nfields: []\n" if how == "empty" else "passes: [", encoding="utf-8")
    ran, calls = command(tmp_path, scripts, "autopilot.py", "sweep", "decision-rerun")
    assert ran.returncode == 1 and "::error::" in ran.stderr and calls == []
    ran, _ = command(tmp_path, scripts, "receipts.py", "state", "set", "rounds=2")
    assert ran.returncode == 1 and "::error::" in ran.stderr and board(tmp_path, 5) == {}


# --- C5: their fields --------------------------------------------------------------------

@pytest.mark.parametrize("field", FIELDS)
def test_c5_no_field_of_theirs_is_given_a_value(tmp_path, field):
    scripts = central(tmp_path, "table")
    ran, _ = command(tmp_path, scripts, "receipts.py", "state", "set", "rounds=2", f'{field}="{HEAD}"')
    assert ran.returncode == 0 and field in ran.stderr, ran.stderr
    assert board(tmp_path, 5) == {"rounds": 2}
    # Alone, it writes nothing at all.
    there = tmp_path / "fx/comments/5/board.md"
    there.unlink()
    assert command(tmp_path, scripts, "receipts.py", "state", "set", f"{field}=true")[0].returncode == 0 and not there.exists()


def test_c5_a_field_from_before_the_switch_may_still_come_off(tmp_path):
    before, after = central(tmp_path / "a", "today"), central(tmp_path / "b", "table")
    command(tmp_path, before, "receipts.py", "state", "set", *(f"{one}=1" for one in FIELDS), "rounds=2")
    assert set(board(tmp_path, 5)) == {*FIELDS, "rounds"}
    command(tmp_path, after, "receipts.py", "state", "set", *(f"{one}=" for one in FIELDS))
    assert board(tmp_path, 5) == {"rounds": 2}


@functools.lru_cache(maxsize=None)
def autopilot_at(scripts):
    spec = importlib.util.spec_from_file_location("autopilot_switch", scripts / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("engine,left", [("table", set()), ("today", {"rereview", "decision_rerun_head", "required_push_head"})])
def test_c5_the_functions_the_table_reuses_leave_none_either(tmp_path, monkeypatch, engine, left):
    """What carries the steps `review`, `decide` and `run-check` are functions
    of today's passes, which note the try themselves."""
    ap = autopilot_at(central(tmp_path, engine))
    monkeypatch.setenv("RECEIPTS_FIXTURE", str(tmp_path / "fx"))
    monkeypatch.setattr(ap, "gh", lambda *args, **more: json.dumps([{"type": "workflows", "parameters": {"workflows": [{"path": "a.yml"}]}}]) if "/rules/branches/" in " ".join(args) else "")
    monkeypatch.setattr(ap, "set_body", lambda *args: None)
    monkeypatch.setattr(ap, "all_pages", lambda *args: [])
    monkeypatch.setattr(ap, "decision_job", lambda *args: (7, 8))
    monkeypatch.setattr(ap, "mirrored_job", lambda repo, head, *job: job)
    monkeypatch.setattr(ap, "review_push", lambda *args, **more: "b" * 40)
    monkeypatch.setattr(ap, "open_pr_nodes", lambda *args: [{"number": 5, "isDraft": False, "headRefOid": HEAD, "baseRefName": "main", "isCrossRepository": False,
                                                            "author": {"login": "dilux-bot"}, "labels": {"nodes": [{"name": "autopilot"}]}}])
    assert ap.rereview_apply(REPO, 5, HEAD, "text", {}, force=True) is True
    assert ap.decision_redo(REPO, 5, HEAD)[0] == "rerun"
    assert ap.sweep_required_start(REPO, only=5) == []
    assert set(board(tmp_path, 5)) & set(FIELDS) == left


# --- C5: the sweep's own steps --------------------------------------------------------------

def test_c5_the_steps_of_the_passes_change_nothing(tmp_path):
    names = list(dict.fromkeys(p["step"] for p in RETIRED["passes"] if p["step"] != "Bring each one in step"))
    assert len(names) == 7
    for i, name in enumerate(names):
        central(tmp_path / str(i), "table")
        ran = steps.run(steps.step(SWEEP, name), tmp_path / str(i), env={"REPO": REPO, "GH_TOKEN": "t", "DX_AUTOPILOT": ""}, stubs={"gh": "", "git": f"printf '{HEAD}\\trefs/tags/v7\\n'"})
        log = ran.stdout + ran.stderr
        assert ran.code == 0 and "is refused in o/r" in log and writes(ran) == [], (name, log)


ISSUE_BOARD = {"rate_limited": 1700000000, "infra_rerun": 55, "infra_retry": {"run": "56", "at": "2026-12-25T07:00:00Z", "why": "x"}}


@pytest.mark.parametrize("engine,acts", [("table", False), ("today", True)])
def test_c5_bring_each_one_in_step_takes_up_no_pull_request(tmp_path, monkeypatch, engine, acts):
    """One in conflict, whose issue waits for a limit and for the
    infrastructure: three of the ten are in this step."""
    central(tmp_path, engine)
    monkeypatch.setattr(step_pass, "PR", {**step_pass.PR, "mergeStateStatus": "DIRTY"})
    made, _ = command(tmp_path, ROOT / "scripts", "receipts.py", "state", "set", *(f"{k}={json.dumps(v)}" for k, v in ISSUE_BOARD.items()), NUMBER="7")
    assert made.returncode == 0, made.stderr
    ran = step_pass.sweep(tmp_path, step_pass.node())
    log = ran.stdout + ran.stderr
    assert bool(step_pass.continues(ran)) == acts and bool([c for c in ran.of("gh") if c[:2] == ["search", "prs"]]) == acts, log
    if not acts:
        assert ran.code == 0 and not [c for c in writes(ran) if c[:2] != ["label", "create"]], log
        assert {k: board(tmp_path, 7)[k] for k in ISSUE_BOARD} == ISSUE_BOARD


FAKE_SETTINGS = {".dx-central/scripts/settings.py": "import os\nprint(os.environ['ENGINE'])\n"}
LOGGED = """import json, os, sys
open(os.environ["DX_CALLS"], "a").write(json.dumps([os.path.basename(sys.argv[0]), *sys.argv[1:], "REPO_AUTONOMY=" + os.environ.get("REPO_AUTONOMY", "")]) + "\\n")
sys.exit(int(os.environ.get("EXIT") or 0))
"""


def start(tmp_path, monkeypatch, engine, **env):
    real = steps.run
    files = {**FAKE_SETTINGS, **{f".dx-central/scripts/{n}.py": LOGGED for n in ("depends", "split")}}
    monkeypatch.setattr(start_pass.steps, "run", lambda s, tmp, **more: real(s, tmp, **{**more, "files": {**more["files"], **files}}))
    return start_pass.sweep(tmp_path, ENGINE=engine, **env)[0]


def test_c5_start_a_missed_one_only_guards_the_relation_and_orders_the_splits(tmp_path, monkeypatch):
    ran = start(tmp_path / "a", monkeypatch, "table")
    assert ran.code == 0 and writes(ran) == [], ran.stdout + ran.stderr
    assert [c[0] for c in ran.of("depends.py")] == ["guard"] and not [c for c in ran.of("autopilot.py") if c[0] not in ("candidates",)], ran.calls
    split = json.dumps({"split": {"parts": [{"key": "P1", "number": 3}]}})
    ran = start(tmp_path / "b", monkeypatch, "table", FAKE_BOARD=split)
    assert [c[0] for c in ran.of("split.py")] == ["end"] and writes(ran) == [], ran.stdout + ran.stderr


# --- C5: the table's step in the place of theirs -----------------------------------------------

def table_step(tmp_path, engine="table", policy="", unreadable=False, **env):
    conf = tmp_path / "temp/conf/o_r"
    if policy is not None:
        conf.mkdir(parents=True)
        (conf / "autonomy.yml").write_text(policy, encoding="utf-8")
    if unreadable:
        (conf / "unreadable").write_text("autonomy\n", encoding="utf-8")
    return steps.run(steps.step(SWEEP, "Carry out the table's step"), tmp_path, central=False, env={"REPO": REPO, "GH_TOKEN": "t", "ENGINE": engine, **env},
                     files={**FAKE_SETTINGS, ".dx-central/scripts/step_run.py": LOGGED})


def test_c5_the_sweep_carries_out_the_tables_step_once_after_what_it_orders(tmp_path):
    ran = table_step(tmp_path / "a")
    assert ran.code == 0 and ran.calls == [["step_run.py", "sweep", REPO, f"REPO_AUTONOMY={tmp_path / 'a/temp/conf/o_r/autonomy.yml'}"]], ran.stderr
    names = [s.get("name") for _, s in steps.steps_of(SWEEP, "sweep")]
    assert names.index("Carry out the table's step") == names.index("Start a missed one") + 1
    found = steps.step(SWEEP, "Carry out the table's step")
    assert found["if"] == "${{ !cancelled() }}" and {"DX_AUTOPILOT", "ORG_IN_USE"} <= set(found["env"])


@pytest.mark.parametrize("how", [{"policy": None}, {"unreadable": True}, {"EXIT": "1"}])
def test_c5_a_policy_or_a_list_that_cannot_be_read_fails_the_step(tmp_path, how):
    ran = table_step(tmp_path, **how)
    assert ran.code == 1 and "::error::" in ran.stdout and bool(ran.calls) == ("EXIT" in how)


def prep(tmp_path, engine, mode="fix"):
    """The run's first job, as the review's end or the queue's drop calls it."""
    return steps.run(steps.step("autopilot.yml", "what", job="prep"), tmp_path, central=False, stubs={"gh": "exit 9"},
                     env={"MODE": mode, "ISSUE": "", "PR": "9", "ENGINE": engine, "DX_BOT_APP": "dilux-bot", "DX_BOT_LOGIN": "dilux-bot[bot]"},
                     files={**FAKE_SETTINGS, ".dx-central/scripts/step_run.py": LOGGED})


def test_c5_the_reviews_end_and_the_queues_drop_carry_out_the_step_and_run_no_round(tmp_path):
    ran = prep(tmp_path / "a", "table")
    assert ran.code == 0 and ran.output.get("go") != "true" and [c[:6] for c in ran.calls] == [["step_run.py", "run", REPO, "9", "--at", "review-end"]], ran.stdout + ran.stderr
    for other in (("compare", "fix"), ("today", "fix"), ("table", "start")):
        assert not prep(tmp_path / "-".join(other), *other).of("step_run.py")
    assert "DX_AUTOPILOT" in steps.step("autopilot.yml", "what", job="prep")["env"]


def decide(tmp_path, monkeypatch, engine, why="", **env):
    """The merge decision: a yes, or a no for WHY."""
    fake = decision.FAKE.replace('    print("the review is blocking")\n    sys.exit(1)', f'    print({why!r} or "all met")\n    sys.exit({1 if why else 0})')
    assert fake != decision.FAKE
    monkeypatch.setattr(decision, "FAKE", fake + 'if name == "settings.py":\n    print(os.environ["ENGINE"])\n')
    scripts = tmp_path / "temp/central/scripts"
    real = decision.run

    def run(s, tmp, **more):
        for name in ("settings.py", "step_run.py"):
            (scripts / name).write_text(decision.FAKE, encoding="utf-8")
        return real(s, tmp, **{**more, "env": {**more["env"], "ENGINE": engine, **env}})
    monkeypatch.setattr(decision, "run", run)
    return decision.decide(tmp_path, decision.LINKED)


def methods(ran):
    return [c[0] for c in ran.of("merge-method.py")]


def test_c5_a_yes_of_the_merge_decision_is_recorded_then_the_step_is_carried_out(tmp_path, monkeypatch):
    ran = decide(tmp_path, monkeypatch, "table")
    assert methods(ran) == ["decided"], ran.stdout + ran.stderr
    assert [c[:5] for c in ran.of("step_run.py")] == [["run", REPO, "9", "--at", "merge-decision"]]
    order = [c[0] for c in ran.calls if c[0] in ("merge-method.py", "step_run.py") or c[:2] == ["receipts.py", "merge-decision"]]
    assert order == ["receipts.py", "receipts.py", "merge-method.py", "step_run.py"], "on the receipts first, as before"


@pytest.mark.parametrize("why", ["the description does not match the code", "second review missing: none at this head"])
def test_c5_a_no_that_asked_for_a_review_again_is_a_persons_on_the_board(tmp_path, monkeypatch, why):
    ran = decide(tmp_path, monkeypatch, "table", why, ROUND_TOKEN="t")
    assert methods(ran) == ["person"] and not [c for c in ran.of("autopilot.py") if c[0] == "rereview"], ran.stdout + ran.stderr
    assert ran.of("step_run.py") == []


@pytest.mark.parametrize("why,asks", [("evidence missing: C1", "evidence-stop"), ("widening not asked: x", "widening-stop"), ("accept asked: x", "accept-ask")])
def test_c5_what_a_no_asks_in_words_stays(tmp_path, monkeypatch, why, asks):
    ran = decide(tmp_path, monkeypatch, "table", why, ROUND_TOKEN="t")
    assert [c[0] for c in ran.of("autopilot.py") if c[0] in ("refusal-fix", asks)] == ["refusal-fix", asks], ran.stdout + ran.stderr


def test_c5_the_decision_recorded_clears_what_an_earlier_one_left_and_turns_nothing_on(tmp_path):
    scripts = central(tmp_path, "table")
    command(tmp_path, scripts, "receipts.py", "state", "set", 'person_merges="x"', f'person_merges_head="{HEAD}"', "rounds=2")
    ran, calls = command(tmp_path, scripts, "merge-method.py", "decided", PR="5", HEAD=HEAD)
    found = board(tmp_path, 5)
    assert ran.returncode == 0 and calls == [], ran.stdout + ran.stderr
    assert found.pop("decision_ref", None) is not None and found == {"decision": "merge", "decision_head": HEAD, "rounds": 2}


def test_c5_it_is_not_decided_under_a_round(tmp_path):
    scripts = central(tmp_path, "table")
    command(tmp_path, scripts, "receipts.py", "state", "set", 'lost_round={"count": 1}')
    assert command(tmp_path, scripts, "merge-method.py", "decided", PR="5", HEAD=HEAD)[0].returncode == 0
    assert board(tmp_path, 5) == {"lost_round": {"count": 1}, "merge_held_head": HEAD}


def test_c5_the_configuration_takes_table():
    spec = importlib.util.spec_from_file_location("repos_config_switch", ROOT / "scripts/repos-config.py")
    config = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(config)
    said = lambda value: config.problems({"repos": {"r": {"kinds": [], "decision-engine": value}}}, set(), set())
    assert said("table") == [] and len(said("tables")) == 1
    assert not [n for n, e in yaml.safe_load((ROOT / "repos.yml").read_text(encoding="utf-8"))["repos"].items() if (e or {}).get("decision-engine") == "table"], \
        "moving one is a maintainer's, by docs/maintaining.md"


# --- C12: turned back ----------------------------------------------------------------------

# What the board of an item holds after a while at `table`: a step taken, one
# that failed, a question to a person.
LEFT = {"step": "round", "head": HEAD, "engine": "e" * 40, "facts": "f" * 64, "times": 2, "at": "2026-12-25T07:00:00Z", "by": None, "asked": "f" * 64}


def turned(tmp_path, to="today"):
    """The setting alone changes, as a maintainer's one line in repos.yml."""
    path = tmp_path / "work/.dx-central/repos.yml"
    path.write_text(path.read_text(encoding="utf-8").replace("decision-engine: table", f"decision-engine: {to}"), encoding="utf-8")


@pytest.mark.parametrize("name", PASSES)
def test_c12_each_of_the_ten_runs_again(tmp_path, name):
    scripts = central(tmp_path, "table")
    asked = lambda: command(tmp_path, scripts, "autopilot.py", "sweep", name, INPUT=LIMITED, LABELS="accepted", ITEM="issue")[0]
    assert "is refused in" in asked().stdout
    turned(tmp_path)
    again = asked()
    assert "is refused" not in again.stdout + again.stderr, again.stdout
    # As it runs in a repository that was never at `table`.
    other = tmp_path / "never"
    other.mkdir()
    never = command(other, central(other, None), "autopilot.py", "sweep", name, INPUT=LIMITED, LABELS="accepted", ITEM="issue")[0]
    assert (again.returncode, again.stdout) == (never.returncode, never.stdout)


def test_c12_todays_passes_remember_their_tries_again(tmp_path):
    scripts = central(tmp_path, "table")
    command(tmp_path, scripts, "receipts.py", "state", "set", f"steps={json.dumps(LEFT)}", *(f"{one}=1" for one in FIELDS))
    assert board(tmp_path, 5) == {"steps": LEFT}
    turned(tmp_path)
    command(tmp_path, scripts, "receipts.py", "state", "set", *(f"{one}=1" for one in FIELDS))
    assert board(tmp_path, 5) == {"steps": LEFT, **dict.fromkeys(FIELDS, 1)}


@pytest.mark.parametrize("what", [{"mergeStateStatus": "DIRTY"}, {"mergeStateStatus": "BEHIND"}, {}])
def test_c12_the_sweep_takes_todays_step_whatever_the_table_left_on_the_board(tmp_path, monkeypatch, what):
    monkeypatch.setattr(step_pass, "PR", {**step_pass.PR, **what})
    calls = []
    for name, was in (("turned back", "table"), ("never there", None)):
        here = tmp_path / name
        scripts = central(here, was)
        if was:
            for number in ("5", "7"):
                command(here, scripts, "receipts.py", "state", "set", f"steps={json.dumps(LEFT)}", NUMBER=number)
            turned(here)
        ran = step_pass.sweep(here, step_pass.node(step_pass.JOINED, step_pass.left()), [step_pass.group()])
        assert ran.code == 0, ran.stdout + ran.stderr
        calls.append([c[:6] for c in writes(ran)])
        assert board(here, 5).get("steps") == (LEFT if was else None), "the key stays, and is read by nobody"
    assert calls[0] == calls[1] and calls[0], "today's step, and the same one"


def test_c12_a_missed_start_is_todays_again(tmp_path, monkeypatch):
    one = start(tmp_path / "a", monkeypatch, "today", FAKE_BOARD=json.dumps({"steps": {**LEFT, "step": "start", "head": None}}))
    other = start(tmp_path / "b", monkeypatch, "today")
    assert one.code == 0 and len(start_pass.continued(one)) == 1 and [c[:5] for c in one.of("gh")] == [c[:5] for c in other.of("gh")]


def test_c12_every_other_entry_point_is_todays_again(tmp_path, monkeypatch):
    """Each asks for the setting when it is called: nothing was kept."""
    ran = decide(tmp_path / "a", monkeypatch, "today")
    assert methods(ran) == ["merge"] and ran.of("step_run.py") == [] and [c[0] for c in ran.of("credits.py")] == ["body"]
    assert not prep(tmp_path / "b", "today").of("step_run.py")
    ran = table_step(tmp_path / "c", "today", policy=None)
    assert ran.code == 0 and [c[:3] for c in ran.calls] == [["step_run.py", "sweep", REPO]], "which carries out nothing there"
    # The ones that say no at `table` ask for a review again, as they did.
    monkeypatch.undo()
    ran = decide(tmp_path / "d", monkeypatch, "today", "second review missing: none at this head", ROUND_TOKEN="t")
    assert methods(ran) == [] and [c for c in ran.of("autopilot.py") if c[0] == "rereview"], ran.stdout + ran.stderr


def test_c12_the_table_reads_and_does_nothing_there(tmp_path):
    scripts = central(tmp_path, "table")
    turned(tmp_path, "compare")
    for argv in (("run", REPO, "5"), ("run", REPO, "5", "--at", "guard"), ("sweep", REPO)):
        ran, calls = command(tmp_path, scripts, "step_run.py", *argv)
        assert ran.returncode == 0 and calls == [] and "`compare`" in ran.stdout


def test_c12_the_docs_say_how_to_move_a_repository_and_back():
    text = (ROOT / "docs/maintaining.md").read_text(encoding="utf-8")
    found = steps.sections(text).get("Moving a repository to the table of the next step", "")
    for needed in ("decision-engine: compare", "decision-engine: table", "decision-engine: today", "table-differences", "needs-human", "bugs.yml", "`steps`"):
        assert needed in found, needed
