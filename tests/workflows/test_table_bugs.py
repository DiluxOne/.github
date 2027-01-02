"""#2028 C1: the table of the next step (scripts/step_table.py) gives, for
the state of each of the 80 bugs it comes from, the step that bug's fix gives
today, or the one its report expected, and for each bug reported since (LATER).
tests/table/bugs.yml has each one once, with the facts that tell its state from
any other's (#2059): none lacks one. Four are about a job's own retry inside a
run, which is no item's state: they say so in `job`, and only they do (C2)."""
import collections
import functools
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT, DATA = ROOT / "scripts/step_table.py", ROOT / "tests/table/bugs.yml"
UNTAKEN = [1426, 1438, 1448, 1457, 1459, 1477, 1515, 1519, 1530, 1538, 1539, 1542, 1546, 1547, 1549, 1559, 1574, 1579, 1580, 1590, 1593, 1595, 1605, 1626, 1642,
           1651, 1660, 1663, 1670, 1672, 1680, 1684, 1689, 1706, 1708, 1718, 1729, 1736, 1738, 1740, 1745, 1749, 1770, 1782, 1784, 1812, 1819, 1831, 1855, 1868,
           1884, 1886, 1920, 1922, 1934, 1949]
MISSING_ANSWER = [1437, 1440, 1461, 1500, 1521, 1533, 1588, 1615, 1623, 1624, 1640, 1653, 1676, 1692, 1705, 1827, 1862, 1873, 1894, 1958, 1968, 1972, 1977, 1980]
# Reported since the table was there.
LATER = [2014, 2075, 2113, 2117]
BUGS = UNTAKEN + MISSING_ANSWER + LATER
# A job's own retry inside a run: no item's state, so no step of the table's.
JOBS = [1588, 1676, 1705, 1740]
# The engine that asks; an entry whose step another one tried says so.
ENGINE = "e"


@functools.lru_cache(maxsize=1)
def table():
    assert SCRIPT.exists(), "scripts/step_table.py is not there: nothing gives an item's next step from its facts"
    spec = importlib.util.spec_from_file_location("step_table", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@functools.lru_cache(maxsize=1)
def longest():
    """policy/waits.yml, as the command gives it to the table."""
    return table().facts_mod.waits()


@functools.lru_cache(maxsize=1)
def data():
    assert DATA.exists(), "tests/table/bugs.yml is not there: no state of a bug is recorded"
    return yaml.safe_load(DATA.read_text(encoding="utf-8"))


def entry(number):
    found = [bug for bug in data()["bugs"] if bug["number"] == number]
    assert len(found) == 1, f"tests/table/bugs.yml has #{number} {len(found)} times"
    return found[0]


def item(mod, kind, changed):
    """The facts of an item of KIND: the quiet one's, with those CHANGED."""
    found = data()
    base, changed = found["quiet"][kind], dict(changed)
    if set(changed) == {"unread"}:
        changed = {name: {"state": "unknown", "value": changed["unread"]} for name in base}
    assert list(base) == [name for name, fact in mod.facts_mod.FACTS.items() if kind in fact.of], f"the quiet {kind} lacks a fact, or has another's"
    assert set(changed) <= set(base), f"no fact of an {kind}: {set(changed) - set(base)}"
    for name, fact in {**base, **changed}.items():
        assert fact["state"] in mod.facts_mod.STATES and set(fact) <= {"state", "value", "since"}, f"{name}: {fact}"
    return {name: {"value": None, "since": None, "at": found["now"], **fact} for name, fact in {**base, **changed}.items()}


def asked(mod, bug):
    facts = item(mod, bug["item"], bug.get("facts") or {})
    steps = bug.get("steps") or {}
    if steps:
        steps = {"head": (facts.get("head") or {}).get("value"), "facts": mod.digest(facts), "times": 1, "engine": ENGINE, "by": "r", "asked": None, **steps}
    return mod.decide(facts, longest(), steps, data()["now"], ENGINE)


@pytest.mark.parametrize("number", [n for n in BUGS if n not in JOBS])
def test_c1_the_table_gives_the_step_the_bugs_fix_gives(number):
    mod, bug = table(), entry(number)
    want = bug["expect"]
    assert want["step"] in mod.STEPS and (want["step"] == "round") == (want.get("why") in mod.WHYS), want
    assert (want["step"] in ("wait", "ask")) == bool(want.get("fact")), want
    assert not {"missing", "gives"} & set(bug), f"#{number}: the facts tell its state, so it lacks none"
    got = asked(mod, bug)
    assert (got["step"], got["why"], got["fact"]) == (want["step"], want.get("why"), want.get("fact")), got["reason"]


@pytest.mark.parametrize("number,named", [(1968, "pipeline"), (1977, "HTTP 502"), (1440, "than were read")])
def test_c1_a_wait_names_the_check_or_the_read_it_waits_for(number, named):
    """The fact alone does not say which check has no run (#1968), nor which
    read failed (#1977): the reason does, for whoever reads the board."""
    got = asked(table(), entry(number))
    assert got["step"] == "wait" and got["fact"] == entry(number)["expect"]["fact"] and got["since"], got
    assert named in got["reason"] and f"`{got['fact']}`" in got["reason"], got


def test_c2_a_jobs_own_retry_says_it_is_no_items_state():
    """What a job retries inside its run is over before any item is asked of:
    the four say why, with neither facts nor a step, and no other may."""
    found = {bug["number"]: bug for bug in data()["bugs"] if "job" in bug}
    assert sorted(found) == JOBS
    for number, bug in found.items():
        assert set(bug) == {"number", "says", "job"}, f"#{number}: a job's own state has no facts and no step"
        assert re.search(r"\bjob\b.*\bitem\b", bug["job"]), f"#{number} does not say what the job does, and what the item is meanwhile: {bug['job']}"
    for bug in data()["bugs"]:
        assert "job" in bug or {"item", "expect"} <= set(bug), f"#{bug['number']} has neither a step nor why it has none"


def test_c1_each_of_the_80_has_one_entry():
    table()
    numbers = [bug["number"] for bug in data()["bugs"]]
    assert len(UNTAKEN + MISSING_ANSWER) == 80 and [n for n, times in collections.Counter(numbers).items() if times > 1] == []
    assert sorted(numbers) == sorted(BUGS)


def test_c1_the_quiet_items_are_the_ones_they_say():
    mod = table()
    given = {kind: mod.decide(item(mod, kind, {}), longest(), {}, data()["now"])["step"] for kind in data()["quiet"]}
    assert given == {"issue": "start", "pull request": "enqueue"}


def test_c1_the_engines_own_checks_are_known_by_the_names_they_have():
    """A red check of the review, of the decision or of the verdict is an
    answer of the engine's, not a check for a round: renamed there, the table
    must follow."""
    mod = table()
    autopilot = (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")
    gate = yaml.safe_load((ROOT / "org.yml").read_text(encoding="utf-8"))["identities"]["gate"]["check"]
    assert 'REVIEW_JOB_NAME = "Claude review"' in autopilot and 'DECISION_JOB = "Auto-merge decision"' in autopilot
    assert mod.JUDGED == {"Claude review": "review", "Auto-merge decision": "decision", gate: "decision"}


@pytest.mark.parametrize("name", ["Claude review", "Auto-merge decision", "unit / Merge verdict", "Claude review / unit", "review / Not a Claude review", "Merge verdict of the docs"])
def test_c1_a_check_that_only_looks_like_the_engines_starts_a_round(name):
    """The review and the decision are jobs of a workflow that is called, so
    their names always say its caller first; the verdict is a check of
    dilux-gate's, by its whole name. Any other is the change's own, and red it
    is for a round."""
    mod = table()
    facts = item(mod, "pull request", {"checks_green": {"state": "no", "value": [name], "since": "2026-12-31T08:30:00Z"}})
    got = mod.decide(facts, longest(), {}, data()["now"])
    assert (got["step"], got["why"]) == ("round", "checks"), got


@pytest.mark.parametrize("name,step", [("review / Claude review", "review"), ("auto-merge / Auto-merge decision", "decide"),
                                       ("Pipeline / Auto-merge / Auto-merge decision", "decide"), ("Merge verdict", "decide")])
def test_c1_a_red_check_of_the_engines_own_starts_no_round(name, step):
    mod = table()
    facts = item(mod, "pull request", {"checks_green": {"state": "no", "value": [name], "since": "2026-12-31T08:30:00Z"}})
    assert mod.decide(facts, longest(), {}, data()["now"])["step"] == step


def test_c1_a_developer_passes_a_file_of_facts_and_sees_the_step(tmp_path):
    """The command, on what `facts.py read` prints: of one item, and of a
    repository with the item's number."""
    mod = table()
    one, many, steps = tmp_path / "one.json", tmp_path / "many.json", tmp_path / "steps.json"
    facts = item(mod, "pull request", entry(1920)["facts"])
    one.write_text(json.dumps(facts), encoding="utf-8")
    many.write_text(json.dumps({"7": item(mod, "issue", {}), "8": facts}), encoding="utf-8")
    steps.write_text(json.dumps({"step": "round", "at": "2026-12-31T08:25:00Z", "head": facts["head"]["value"], "facts": mod.digest(facts)}), encoding="utf-8")

    def run(*args):
        out = subprocess.run([sys.executable, str(SCRIPT), "decide", *map(str, args)], capture_output=True, text=True, timeout=60)
        return out.returncode, json.loads(out.stdout)["step"] if out.stdout else out.stderr.strip()
    now = ("--now", data()["now"])
    assert run(one, *now) == (0, "round") == run(many, 8, *now)
    assert run(many, 7) == (0, "start")
    assert run(one, "--steps", steps, *now) == (0, "review")
    for wrong in ((many,), (many, 9), (tmp_path / "none.json",), (one, "--now", "soon"), (one, "--what", "x")):
        code, said = run(*wrong)
        assert code == 2 and said, wrong
