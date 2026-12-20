"""One check of an issue's shape for G1 and the autopilot's start (#699 C1):
every mark the engine writes first in an issue's body is listed in one place
(scripts/issue-schema.py LEADING_MARKS, printed by `issue-schema.py markers`),
each writer's own constant passes it, and G1 (issue-accepted.yml) and the
autopilot's start (autopilot.py may_start) both call `issue-schema.py g1`, so
the two cannot give different answers again (#698)."""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


schema = load("issue_schema_c1", "issue-schema.py")

GOOD = ("### Problem\n\nIt breaks.\n\n### Scope\n\n- Fix it.\n\n### Out of scope\n\nNothing.\n\n"
        "### Acceptance criteria\n\nC1: Given a, when b, then c.\n\n### Criticality\n\nNormal\n")


def written_marks():
    """What each writer writes first in a body, from its own code."""
    release = load("release_lane_c1", "release-lane.py")
    nightly = load("nightly_review_c1", "nightly-review.py")
    scenarios = load("release_scenarios_c1", "release-scenarios.py")
    detect = load("detect_c1", "detect.py")
    autonomy = load("autonomy_c1", "autonomy.py")
    repro = load("repro_lane_c1", "repro-lane.py")
    lane_run = f"<!-- dx-lane: {repro.LANE} run: https://github.com/O/r/actions/runs/9 -->"
    marks = {
        "dx-release-lane": release.MARK,
        "dx-nightly-finding": nightly.BUG_MARK.format(repo="O/r"),
        "dx-scenario": scenarios.scenario_mark("edit-starts"),
        "dx-adopt": detect.adopt_body("diluxone-new", [], {}).splitlines()[0],
        "dx-lane sync": autonomy.sync_marker("org-sync", "O/r", "callers", "a" * 40, {"f": "x"}),
        "dx-lane run": lane_run,
        # #1068 C6: the reproduction's blocker, rendered from the step's own
        # printf, and the WordPress release's issue.
        "dx-repro-blocker": repro_blocker_mark(146),
    }
    # #1392 C8: a red Dependabot pull request's issue.
    marks["dx-lane pr"] = load("autopilot_c1_marks", "autopilot.py").DEPENDABOT_MARK.format(number=12)
    path = SCRIPTS / "wordpress-release.py"
    if path.exists():
        marks["dx-wordpress-release"] = load("wordpress_release_c1", "wordpress-release.py").mark("7.2")
    # #1328: a failing nightly run's PRD.
    path = SCRIPTS / "main-red.py"
    if path.exists():
        marks["dx-main-red"] = load("main_red_c1", "main-red.py").MARK
    return marks


def repro_blocker_mark(number):
    """The first line issue-repro.yml writes in a blocker's body: its own
    printf format, rendered with the number as bash would."""
    text = (ROOT / ".github/workflows/issue-repro.yml").read_text(encoding="utf-8")
    m = re.search(r"printf '(<!-- dx-repro-blocker: #%s -->)\\n", text)
    assert m, "issue-repro.yml writes no blocker mark with printf"
    return m.group(1).replace("%s", str(number))


def test_the_marks_are_listed_in_one_place():
    out = subprocess.run([sys.executable, str(SCRIPTS / "issue-schema.py"), "markers"], capture_output=True, text=True, check=True).stdout
    names = [m["name"] for m in json.loads(out)]
    assert sorted(names) == sorted(written_marks())
    # MARKER is built from that list, not written beside it.
    assert [m[0] for m in schema.LEADING_MARKS] == names


def test_every_writers_mark_passes_g1_and_the_start_alike():
    autopilot = load("autopilot_c1", "autopilot.py")
    policy = {"autopilot": True, "lanes": {autopilot.LANE: {"enabled": True}}}
    for name, mark in written_marks().items():
        body = mark + "\n" + GOOD
        assert schema.parse(body)[1] == [], name
        g1 = schema.g1(body)
        assert (g1.get("ok"), g1.get("errors")) == (True, []), (name, g1)
        assert autopilot.may_start(policy, body, "on")[0] is True, name
    # A mark nobody writes fails both, with the same reason.
    fake = "<!-- dx-anything: run it -->\n" + GOOD
    g1 = schema.g1(fake)
    ok, why = autopilot.may_start(policy, fake, "on")
    assert g1["ok"] is False and ok is False and g1["errors"][0] in why


def test_a_new_body_leading_mark_fails_until_listed():
    """A `<!-- dx-… -->` mark written right before a section heading, in any
    script or workflow, is one the list knows."""
    names = {m[0].split()[0] for m in schema.LEADING_MARKS}
    # A blank line between (a printf's `\n\n`) is still first in the body.
    lead = re.compile(r"<!-- (dx-[a-z-]+)[^\n>]*-->(?:\\n|\n){1,2}###")
    found = set()
    for path in list(SCRIPTS.glob("*.py")) + list((ROOT / ".github/workflows").glob("*.yml")):
        for m in lead.finditer(path.read_text(encoding="utf-8")):
            # The self-tests' fakes, and the review's comment on a pull
            # request, which is no issue's body.
            if m.group(1) not in ("dx-anything", "dx-x", "dx-review"):
                found.add((path.name, m.group(1)))
    assert found and all(name in names for _, name in found), sorted(f for f in found if f[1] not in names)


def test_g1_and_the_start_call_the_same_function():
    accepted = (ROOT / ".github/workflows/issue-accepted.yml").read_text(encoding="utf-8")
    assert "issue-schema.py check)" not in accepted and "issue-schema.py check <" not in accepted
    assert accepted.count("issue-schema.py g1)") + accepted.count("issue-schema.py g1 <") >= 2


def test_the_start_takes_g1s_answer(monkeypatch):
    """may_start asks issue-schema.py's g1, and only it, about the body."""
    autopilot = load("autopilot_c1_start", "autopilot.py")
    policy = {"autopilot": True, "lanes": {autopilot.LANE: {"enabled": True}}}
    asked = []

    def g1(body):
        asked.append(body)
        return {"ok": False, "errors": ["the sentinel G1 error"]}

    def check(*args, **kwargs):
        raise AssertionError("the start called schema.check")

    monkeypatch.setattr(autopilot.schema, "g1", g1)
    monkeypatch.setattr(autopilot.schema, "check", check, raising=False)
    ok, why = autopilot.may_start(policy, GOOD, "on")
    assert asked == [GOOD]
    assert ok is False and "the sentinel G1 error" in why


def test_the_reproductions_blocker_passes_g1():
    """#1068 C6: the issue the reproduction opens, its mark at the top and a
    complete PRD under it, passes G1, so a maintainer can accept it as it is."""
    body = repro_blocker_mark(146) + "\n\n" + GOOD
    got = schema.g1(body)
    assert (got.get("ok"), got.get("errors")) == (True, []), got
    # Only that exact form: a mark with no number is still refused.
    assert schema.g1("<!-- dx-repro-blocker: 146 -->\n" + GOOD)["ok"] is False
