"""#1508: a Bug written with the maintain or admin role goes the outside
reporter's way. The triage answers it and its verdict starts the
reproduction (C1); reproduced, the `bugfix-reproduced` lane accepts it with
its test's SHA-256 in the PRD (C2); not reproduced, the G1 check sends it to
the fit check and it waits for who-decides (C3); a Feature's path is
unchanged (C4). The readers of an `own-bug` seal (#564, #624) stay, for
issues already accepted that way."""
import importlib.util
import subprocess
from pathlib import Path
from unittest import mock

import yaml

try:
    import steps  # tests/workflows/steps.py: it runs a workflow's step with stubs
except ModuleNotFoundError:  # Test first's base has no steps.py (#845): there each call to it fails an assertion
    steps = mock.Mock(**{f"{n}.side_effect": AssertionError("tests/workflows/steps.py is missing") for n in ("evaluate", "run", "step", "workflow")})
run, step = steps.run, steps.step

ROOT = Path(__file__).resolve().parents[2]


def load_autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_own", ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def jobs(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))["jobs"]


# #1508 C1: a Bug written with the maintain or admin role goes the outside
# reporter's way: the triage answers it and its verdict starts the
# reproduction; nothing accepts it with its writing.
OPENED_BY_ADMIN = {"github.event_name": "issues", "github.event.action": "opened", "github.event.issue.user.type": "User",
                   "github.event.issue.labels.*.name": [], "github.event.issue.user.login": "boss"}


def test_c1_no_own_job_and_the_triage_answers_an_admins_bug():
    triage = jobs("issue-triage.yml")
    assert "own" not in triage, "a Bug's author's role no longer changes its path (#1508)"
    job = triage["triage"]
    assert "own" not in str(job.get("needs", "")), job.get("needs")
    assert "needs.own" not in job["if"], job["if"]
    assert steps.evaluate(job["if"], OPENED_BY_ADMIN) is True
    # Its verdict starts the reproduction: the workflow's `bug` output, which
    # the caller's repro-triaged job reads.
    assert job["outputs"]["bug"] == "${{ steps.verdict.outputs.bug }}"
    caller = jobs("issues.yml")["repro-triaged"]
    assert caller["needs"] == "triage" and "needs.triage.outputs.bug == 'true'" in caller["if"]
    assert not any("needs.own" in str(j) for j in triage.values())


def test_c1_triage_act_has_no_own_bug_subcommand():
    script = (ROOT / "scripts/triage-act.sh").read_text(encoding="utf-8")
    assert "own-bug)" not in script and "own_accept" not in script
    assert "ACCEPTED_HOW=own-bug" not in script, "nothing writes a new own-bug seal"
    assert "skips the outside reporter's triage and reproduction" not in script


def test_c1_nothing_still_describes_or_feeds_the_retired_writer():
    # The review of #1568: the readers of an own-bug seal stay, but no text
    # of this change's files says the path still exists, and no test feeds
    # the removed job. autopilot.yml and autopilot.py are left to the open
    # pull requests that change them (#1462).
    for path in sorted((ROOT / "tests").rglob("*.py")):
        if path.name != Path(__file__).name:
            assert "needs.own.outputs" not in path.read_text(encoding="utf-8"), path
    assert "as a maintainer's own Bug" not in (ROOT / ".github/workflows/issue-accepted.yml").read_text(encoding="utf-8")


def test_c1_the_autopilot_does_not_start_on_an_opened_issue_from_an_own_acceptance():
    auto = jobs("issue-triage.yml")["autopilot"]
    assert "own" not in auto["needs"] and "steer" in auto["needs"]
    assert "needs.own" not in auto["if"]
    # An opened or accepted issue starts; only `autopilot:continue` continues (an edit's mode is edit-start's, #1002).
    expr = steps.EXPR.fullmatch(auto["with"]["mode"]).group(1)
    for action, label, want in (("opened", "", "start"), ("labeled", "accepted", "start"), ("labeled", "autopilot:continue", "continue")):
        ctx = {"github.event.action": action, "github.event.label.name": label, "needs.edit-start.outputs.mode": ""}
        assert steps.evaluate(expr, ctx) == want, (action, label)
    ctx = {"needs.steer.result": "skipped", "needs.steer.outputs.ok": "", "needs.edit-start.outputs.start": "",
           "github.event.sender.type": "User", "github.event.sender.login": "boss", "vars.DX_BOT_LOGIN": "dilux-bot",
           "github.event.issue.title": "It breaks", "github.event.issue.labels": [{"name": "accepted"}],
           "github.event.label.name": "", **OPENED_BY_ADMIN}
    assert steps.evaluate(auto["if"], ctx) is False, "an admin's opened Bug does not start the autopilot"


PRD = ("### Problem\n\nIt breaks.\n\n### Scope\n\n- Fix it.\n\n### Out of scope\n\n- Nothing.\n\n"
       "### Acceptance criteria\n\n- C1: Given a page, when it loads, then it does not break.\n\n### Criticality\n\nNormal\n")


def gh_for(role, comments="echo '[]'", typ="Bug"):
    """A stand-in for gh: issue #7 is of Type TYP (a Bug), its author holds
    ROLE on the repository, and COMMENTS answers for its comments."""
    return f"""case "$*" in
  "api graphql"*) echo 2026-11-08T10:00:00Z ;;
  "api repos/o/r/issues/7/comments"*) {comments} ;;
  "api repos/o/r/issues/7 --jq"*) echo {typ} ;;
  "api repos/o/r/collaborators/"*) echo {role} ;;
esac"""


def g1_on_opening(tmp_path, role, typ="Bug"):
    check = step("issue-accepted.yml", "check", job="ready")
    env = {"ACTION": "opened", "AUTHOR": "boss", "BODY": PRD, "GH_TOKEN": "t", "LABEL": "accepted", "NUMBER": "7",
           "SENDER": "boss", "DX_BOT_APP": "dilux-bot", "DECIDERS_FIXTURE": str(tmp_path / "deciders.json")}
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "deciders.json").write_text('{"roles": {}, "codeowners": "", "files": []}')
    return run(check, tmp_path, env=env, stubs={"gh": gh_for(role, typ=typ)})


def test_the_g1_check_on_opening_labels_anyone_elses_complete_issue(tmp_path):
    ran = g1_on_opening(tmp_path, "write")
    assert ran.code == 0, ran.stderr
    # #1347: complete, it goes to the fit check, which labels it.
    assert ["issue", "edit", "7", "--repo", "o/r", "--add-label", "awaiting-acceptance"] not in ran.of("gh")
    assert ran.output.get("fit") == "true", ran.output


def test_the_gate_and_the_autopilot_read_the_seal_as_its_authors_acceptance():
    gate = (ROOT / "scripts/issue-gate.sh").read_text(encoding="utf-8")
    assert 'receipts.py" own-bug' in gate and 'own_bug "$answer" "$n"' in gate
    autopilot = (ROOT / "scripts/autopilot.py").read_text(encoding="utf-8")
    assert "own, own_why = own_bug_status(repo, number, issue)" in autopilot
    assert "which_lane(pol, issue, autonomy.read_run(issue, repo), repo, var, own, own_why)" in autopilot


def test_the_autopilot_asks_who_decides_for_the_seals_author(monkeypatch):
    autopilot = load_autopilot()
    asked = []

    def fake_run(cmd, **kw):
        asked.append((cmd[1:], kw["env"]["NUMBER"], kw["env"]["GITHUB_REPOSITORY"]))
        return subprocess.CompletedProcess(cmd, 0 if cmd[-1] == "boss" else 1, "ok\n" if cmd[-1] == "boss" else "", "no\n")

    monkeypatch.setattr(autopilot.subprocess, "run", fake_run)
    assert autopilot._may_accept("o/r", 7, "boss") == (True, "ok")
    assert autopilot._may_accept("o/r", 7, "alice") == (False, "no")
    assert asked[0] == ([str(ROOT / "scripts" / "deciders.py"), "may", "accepted", "boss"], "7", "o/r")


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lane_issue_for(report, run_url, sha):
    """The `bugfix-reproduced` lane's issue issue-repro.yml opens for REPORT
    once its test failed: dilux-bot's, its PRD from repro-lane.py, the lane
    label added by dilux-bot."""
    lane = load("repro_lane_1508", "repro-lane.py").prd(report, run_url, sha, "b" * 40)
    return {
        "number": 9, "title": lane["title"], "body": lane["body"], "author": {"login": "dilux-bot"},
        "labels": {"nodes": [{"name": "lane:bugfix-reproduced"}]},
        "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "lane:bugfix-reproduced"},
                                     "actor": {"__typename": "Bot", "login": "dilux-bot"}}]},
    }


def test_c2_a_reproduced_admins_bug_is_accepted_by_the_lane_with_its_sha(monkeypatch):
    autonomy = load("autonomy_1508", "autonomy.py")
    autopilot = load_autopilot()
    monkeypatch.setattr(autonomy.org, "APP", "dilux-bot", raising=False)
    monkeypatch.setattr(autopilot.autonomy.org, "APP", "dilux-bot", raising=False)
    pol = autonomy.merge(autonomy.load(str(ROOT / "policy/autonomy.yml")), {})
    url, sha = "https://github.com/DiluxOne/x/actions/runs/42", "a" * 64
    issue = lane_issue_for(7, url, sha)
    run_ = {"id": 42, "path": ".github/workflows/issues.yml",
            "referenced_workflows": [{"path": "DiluxOne/.github/.github/workflows/issue-repro.yml@refs/tags/v7"}]}
    ok, why = autonomy.lane_accepts(pol, issue, run_, "DiluxOne/x", "")
    assert ok, why
    lane, why = autopilot.which_lane(pol, issue, run_, "DiluxOne/x", "")
    assert lane == "bugfix-reproduced", why
    # The failing test's SHA-256 is in its PRD, as the lane's evidence.
    ev = load("repro_lane_1508e", "repro-lane.py").evidence(issue["body"])
    assert ev and ev["sha256"] == sha and str(ev["report"]) == "7", ev
    # No own-bug seal is needed for it (which_lane gave the lane with none),
    # and no workflow nor the triage writes one any more (the gate's
    # self-test still builds one: the readers stay for the seals there are).
    for f in [ROOT / "scripts/triage-act.sh", *(ROOT / ".github/workflows").glob("*.yml")]:
        assert "ACCEPTED_HOW=own-bug" not in f.read_text(encoding="utf-8"), f


def test_c3_the_g1_check_on_opening_sends_an_admins_bug_to_the_fit_check(tmp_path):
    ran = g1_on_opening(tmp_path, "admin")
    assert ran.code == 0, ran.stderr
    assert ran.output["ready"] == "true"
    # #1508: as anyone else's, it goes to the fit check, which labels it
    # `awaiting-acceptance` for who-decides; nothing leaves it to the triage.
    assert ran.output.get("fit") == "true", ran.output
    assert "accepts it with its writing" not in ran.stdout
    assert not [c for c in ran.of("gh") if "--add-label" in c and "accepted" in c], ran.calls
    script = (ROOT / "scripts/triage-act.sh").read_text(encoding="utf-8")
    assert "own-bug-check" not in script and "own_bug()" not in script
    assert "own-bug-check" not in (ROOT / ".github/workflows/issue-accepted.yml").read_text(encoding="utf-8")


def test_c3_an_unreproduced_admins_bug_gets_no_lane_without_a_person(monkeypatch):
    autonomy = load("autonomy_1508c3", "autonomy.py")
    autopilot = load_autopilot()
    pol = autonomy.merge(autonomy.load(str(ROOT / "policy/autonomy.yml")), {})
    issue = {"number": 7, "body": PRD, "author": {"login": "boss"}, "labels": {"nodes": [{"name": "awaiting-acceptance"}]},
             "timelineItems": {"nodes": []}}
    lane, why = autopilot.which_lane(pol, issue, None, "DiluxOne/x", "")
    assert lane is None, why
    # Once a person who-decides adds `accepted`, it is theirs to start.
    issue["labels"]["nodes"].append({"name": "accepted"})
    issue["timelineItems"]["nodes"].append({"__typename": "LabeledEvent", "label": {"name": "accepted"}, "actor": {"__typename": "User", "login": "carol"}})
    assert autopilot.which_lane(pol, issue, None, "DiluxOne/x", "")[0] == autopilot.LANE


def test_c3_the_one_acceptance_by_who_decides_is_the_one_the_merge_verdict_reads(monkeypatch):
    """The maintainer's answer on #1568: a maintainer's Bug not reproduced
    waits for one acceptance by who-decides, and that same `accepted` is the
    one #1421's merge verdict reads when the change touches the engine's
    controls; nobody takes it off and puts it back. Nothing adds a bot's
    `accepted` before it (the retired own-Bug path did), so the person's
    label is the last added."""
    autonomy = load("autonomy_1508v", "autonomy.py")
    autopilot = load_autopilot()
    pol = autonomy.merge(autonomy.load(str(ROOT / "policy/autonomy.yml")), {})
    issue = {"number": 7, "body": PRD, "author": {"login": "boss"},
             "labels": {"nodes": [{"name": "awaiting-acceptance"}, {"name": "accepted"}]},
             "timelineItems": {"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                          "actor": {"__typename": "User", "login": "carol"}}]}}
    head = "c" * 40
    pr = {"number": 8, "state": "open", "base": {"ref": "main"}, "head": {"sha": head},
          "user": {"login": next(iter(autopilot.BOT_LOGINS))}, "labels": [{"name": "autopilot"}]}
    files = [".github/workflows/issue-triage.yml"]
    assert autonomy.engine_asks(pol, files, []), "the change must touch a control for the verdict's rule to apply"
    assert autopilot.person_accepted(issue)
    assert autopilot.decision_lane(dict(pol, engine=True, where="DiluxOne/.github"), autopilot.LANE, issue) == autopilot.LANE
    verdict, why = autopilot.engine_verdict(pol, pr, head, "main", files, [], issue, True, [], [], None)
    assert not why.startswith(autopilot.ACCEPT_ASKED), why
    assert verdict == "review", (verdict, why)
    # The acceptance the retired path wrote (dilux-bot's `accepted`) is the
    # one the verdict refuses: it would have had to be taken off and added
    # again by a person.
    bot = dict(issue, timelineItems={"nodes": [{"__typename": "LabeledEvent", "label": {"name": "accepted"},
                                                 "actor": {"__typename": "Bot", "login": "dilux-bot"}}]})
    assert autopilot.engine_verdict(pol, pr, head, "main", files, [], bot, True, [], [], None)[1].startswith(autopilot.ACCEPT_ASKED)


def test_c4_an_admins_feature_follows_todays_path(tmp_path):
    # G1 on opening: complete, it goes to the fit check, as before.
    ran = g1_on_opening(tmp_path, "admin", typ="Feature")
    assert ran.code == 0, ran.stderr
    assert ran.output["ready"] == "true" and ran.output.get("fit") == "true", ran.output
    assert not [c for c in ran.of("gh") if "--add-label" in c and "accepted" in c], ran.calls
    # And the triage job runs for it, with nothing before it to skip it.
    triage = jobs("issue-triage.yml")["triage"]
    assert "needs" not in triage, triage.get("needs")
    assert steps.evaluate(triage["if"], OPENED_BY_ADMIN) is True
    # A release issue still skips it, as before (#82).
    assert steps.evaluate(triage["if"], {**OPENED_BY_ADMIN, "github.event.issue.labels.*.name": ["lane:release"]}) is False
