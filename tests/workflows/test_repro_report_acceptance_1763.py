"""#1763 C1: a reproduced report that someone who decides accepted carries
its lane's fix: nobody is asked for `accepted` a second time, and the second
review reads the accepted report as the asking issue, after the lane's own
sealed PRD. C3: an acceptance given before the report's text or title was
edited, or by a bot or someone who does not decide, does not count.

The predicate, main's verdict and G7 are called as functions; the commands
run with GitHub replaced by fixtures; the workflows' steps run as written,
with stubs."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests" / "workflows"))
from engine_steps import decide_step  # noqa: E402
from steps import run, step  # noqa: E402


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ap = load("autopilot_1763", "autopilot.py")
autonomy = ap.autonomy
HERE = autonomy.merge(autonomy.load(str(ROOT / "policy" / "autonomy.yml")), {}, autonomy.CENTRAL)
REPO, HEAD, SHA = "DiluxOne/.github", "c" * 40, "a" * 64
REPORT, LANE = 1759, 1760
TEST = f"tests/repro/test_issue_{REPORT}.py"
CONTROL = "policy/autonomy.yml"
WIDENS = "policy/autonomy.yml: lanes.platform.merge.max-risk raised from medium to high"
WORDS = "The second review runs twice at one head."


def lane_issue(report=REPORT, author="dilux-bot", title=None):
    """The lane's own issue, its PRD as repro-lane.py writes it."""
    spec = {"run": "python3 -m pytest {test}", "junit": "build/j.xml", "test": f"tests/repro/test_issue_{report}.py"}
    p = ap.repro.prd(report, f"https://github.com/{REPO}/actions/runs/42", SHA, "b" * 40, "python", spec, "Python test")
    return {"number": LANE, "title": title or p["title"], "body": p["body"], "author": {"login": author},
            "labels": {"nodes": [{"name": "lane:bugfix-reproduced"}]}, "timelineItems": {"nodes": []}}


def labeled(who="maint", kind="User", at="2026-12-26T18:15:00Z"):
    return {"__typename": "LabeledEvent", "createdAt": at, "label": {"name": "accepted"}, "actor": {"__typename": kind, "login": who}}


def report_issue(events=None, edited=None, edits=(), labels=("accepted",)):
    """The report, as its history is read."""
    return {"number": REPORT, "state": "OPEN", "title": "Two second reviews", "author": {"login": "someone"},
            "body": f"### Problem\n\n{WORDS}\n\n### Acceptance criteria\n\n- C1: Given a head, when it is reviewed, then once.\n- C2: Given two, then two.\n",
            "lastEditedAt": edited, "labels": {"nodes": [{"name": n} for n in labels]},
            "userContentEdits": {"nodes": [{"createdAt": at, "editor": {"login": who}} for at, who in edits]},
            "timelineItems": {"nodes": [labeled()] if events is None else events}}


def may(login):
    """who-decides, as deciders.py answers: only `maint` decides here."""
    return login == "maint"


def accepted(lane, report, decides=may):
    fn = getattr(ap, "report_accepted", None)
    assert fn is not None, "autopilot.report_accepted is missing: a report's acceptance carries nothing"
    return fn(lane, report, decides)[0]


# --- C1 ----------------------------------------------------------------------

def test_c1_the_reports_acceptance_carries_its_own_lanes_fix_only():
    assert accepted(lane_issue(), report_issue()) is True
    # The link is the lane's own: the bot's issue, its exact title, and the
    # evidence in its PRD naming this report; never one a person writes.
    assert accepted(lane_issue(author="mallory"), report_issue()) is False
    assert accepted(lane_issue(title="The bug reproduced from #1759, and more"), report_issue()) is False
    assert accepted(lane_issue(report=7), report_issue()) is False
    assert accepted(dict(lane_issue(), body="### Problem\n\nSee #1759.\n"), report_issue()) is False
    assert accepted(lane_issue(), report_issue(events=[], labels=())) is False
    assert accepted(lane_issue(), {}) is False


def verdict(files=(CONTROL, TEST), **kw):
    """main's rule on the lane's pull request, whose own issue nobody accepted."""
    pull = {"number": 7, "state": "open", "user": {"login": ap.BOT}, "labels": [{"name": "autopilot"}], "base": {"ref": "main"}, "head": {"sha": HEAD}}
    try:
        return ap.engine_verdict(HERE, pull, HEAD, "main", list(files), [], lane_issue(), kw.pop("sealed", True), [], [], kw.pop("record", None), **kw)
    except TypeError as err:
        return "", f"engine_verdict takes no report ({err})"


def second(files, answer="yes", widening=()):
    asks = autonomy.engine_asks(HERE, list(files), list(widening))
    return {"sha": HEAD, "blocking": False, "proves": {}, "widens": [], "asked": {a: answer for a in asks}, "summary": ""}


def test_c1_mains_verdict_asks_no_second_accepted_and_runs_the_second_review():
    state, why = verdict(report=report_issue(), may_accept=may)
    assert state == "review", why
    state, why = verdict(report=report_issue(), may_accept=may, record=second([CONTROL, TEST]))
    assert state == "success", why
    # The second review still decides, and the lane's own seal still holds.
    state, why = verdict(report=report_issue(), may_accept=may, record=second([CONTROL, TEST], "no"))
    assert state == "failure" and why.startswith(ap.WIDENING_NOT_ASKED), why
    state, why = verdict(report=report_issue(), may_accept=may, sealed=False)
    assert state == "failure" and "sealed" in why, why
    # With no accepted report, it asks, as today.
    state, why = verdict()
    assert state == "failure" and why.startswith(ap.ACCEPT_ASKED), why


def decide(report_ok, record=None, sha=SHA):
    body = lane_issue()["body"] + (f"\n### Spec: approach\n\nFix it.\n\n### Spec: files\n\n{CONTROL}\n\n### Spec: tests\n\n- C1 → {TEST}\n"
                                   "\n### Spec: threats\n\n- Tampering: none.\n")
    files = [CONTROL, TEST]
    try:
        return ap.decide(HERE, body, "medium", "medium", "false", "true", files, files, "", ap.BOT, ap.REPRO, sha, issue_type="Bug",
                         criteria_verdict={"C1": True}, sensitive=[], widening=[WIDENS], head_sha=HEAD, review_reasons=[], second_review=record,
                         repro_outcome="passed", **({"report_ok": True} if report_ok else {}))
    except TypeError as err:
        return False, f"decide takes no report_ok ({err})"


def test_c1_g7_decides_the_fix_of_an_accepted_report_with_its_second_review():
    ok, why = decide(False)
    assert not ok and why.startswith(ap.ACCEPT_ASKED), why
    # Not asked again: the second review is what is missing, then what decides.
    ok, why = decide(True)
    assert not ok and why.startswith(ap.SECOND_MISSING), why
    ok, why = decide(True, second([CONTROL, TEST], widening=[WIDENS]))
    assert ok, why
    # The reproduction test is still held to the one that failed.
    ok, why = decide(True, second([CONTROL, TEST], widening=[WIDENS]), sha="f" * 64)
    assert not ok and "SHA-256" in why, why


def command(monkeypatch, tmp_path, report, seal="match", decides=lambda repo, who, n="": who == "maint"):
    """`repro-report-accepted` on the lane's issue: (exit, the file it appends to)."""
    monkeypatch.setattr(ap.autonomy, "read_issue", lambda repo, n: lane_issue())
    monkeypatch.setattr(ap.autonomy, "may_accept_live", decides)
    monkeypatch.setattr(ap, "_receipts", lambda: type("R", (), {"last_seal": staticmethod(lambda repo, n: {}), "verdict": staticmethod(lambda body, s: seal)}))
    monkeypatch.setattr(ap, "gh", lambda *a, input_text=None: json.dumps({"data": {"repository": {"issue": report}}}))
    out = tmp_path / "issue.md"
    out.write_text(lane_issue()["body"], encoding="utf-8")
    for k, v in {"GITHUB_REPOSITORY": REPO, "NUMBER": str(LANE), "APPEND": str(out)}.items():
        monkeypatch.setenv(k, v)
    return ap.main(["repro-report-accepted"]), out.read_text(encoding="utf-8")


def test_c1_the_command_gives_the_second_review_the_accepted_report(monkeypatch, tmp_path, capsys):
    code, text = command(monkeypatch, tmp_path, report_issue())
    said = capsys.readouterr().out
    assert code == 0 and said.strip() == str(REPORT), said
    prd = lane_issue()["body"]
    assert text.startswith(prd), "the lane's fixed PRD comes first, as it was"
    assert f"The accepted report #{REPORT} (the asking issue)" in text and WORDS in text[len(prd):], text
    # Nothing of the report without its acceptance, or with a lane issue
    # whose text is not the one sealed.
    for kw in ({"report": report_issue(events=[], labels=())}, {"report": report_issue(), "seal": "changed"}):
        code, text = command(monkeypatch, tmp_path, **kw)
        assert code == 1 and text == prd, (code, text)


# The organisation's scripts a step calls, stood in: `repro-report-accepted`
# says the report is accepted and appends it, as the real one does.
FAKE = """import json, os, sys
name = os.path.basename(__file__)
sub = sys.argv[1] if len(sys.argv) > 1 else ""
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([name, *sys.argv[1:], "NUMBER=" + os.environ.get("NUMBER", "")]) + "\\n")
if sub == "repro-report-accepted":
    with open(os.environ["APPEND"], "a") as f:
        f.write("THE-ACCEPTED-REPORT")
    print("1759")
if sub == "verify-prd":
    print("match")
"""


def test_c1_mains_job_gives_its_second_review_the_report(tmp_path):
    names = ("autopilot.py", "receipts.py", "no-widening.py")
    ran = run(step("merge-verdict.yml", "change"), tmp_path, central=False, files={f"scripts/{n}": FAKE for n in names},
              stubs={"git": f'case "$*" in *rev-parse*) echo {HEAD} ;; esac', "gh": 'case "$*" in "issue view"*) echo "THE-LANES-PRD" ;; esac'},
              env={"GH_TOKEN": "t", "PR": "7", "BASE": "b" * 40, "HEAD_SHA": HEAD, "ISSUE": str(LANE)})
    assert ran.code == 0, ran.stderr
    assert ran.output["sealed"] == "match", "the seal is the lane issue's own"
    assert (ran.temp / "issue.md").read_text().split() == ["THE-LANES-PRD", "THE-ACCEPTED-REPORT"], ran.stdout
    assert ["autopilot.py", "repro-report-accepted", f"NUMBER={LANE}"] in ran.calls
    seal = ran.calls.index(["receipts.py", "verify-prd", f"NUMBER={LANE}"])
    assert seal < ran.calls.index(["autopilot.py", "repro-report-accepted", f"NUMBER={LANE}"]), "the seal is checked before anything is added"


def test_c1_the_reviews_second_brief_reads_the_report_too(tmp_path):
    brief = 'cp "$ISSUE_BODY" "$RUNNER_TEMP/read.md"\n'
    ran = run(step("claude-review.yml", "second-brief"), tmp_path, central=False,
              stubs={"git": ":", "gh": f'case "$*" in "issue view"*) echo THE-LANES-PRD ;; "pr view"*) echo {LANE} ;; *) echo "[]" ;; esac'},
              files={".dx-central/scripts/autopilot.py": FAKE, ".dx-central/scripts/second-review.py": FAKE, ".dx-central/scripts/no-widening.py": FAKE,
                     ".dx-central/scripts/second-review-brief.sh": brief, ".dx-central/policy/review-policy.default.yml": "second-review: {model: m}\n"},
              env={"GH_TOKEN": "t", "PR": "7", "BASE": "b", "HEAD": HEAD, "DX_BOT_LOGIN": "dilux-bot[bot]"})
    assert ran.code == 0, ran.stderr
    assert (ran.temp / "read.md").read_text().split() == ["THE-LANES-PRD", "THE-ACCEPTED-REPORT"], ran.stdout + ran.stderr


def test_c1_g7_is_told_the_report_is_accepted(tmp_path):
    env = {"FAKE_LANE": "bugfix-reproduced", "GITHUB_REPOSITORY": REPO}
    calls = decide_step(tmp_path / "accepted", "the review is blocking", exits={"repro-report-accepted": 0}, env=dict(env, FAKE_OUT_REPRO_REPORT_ACCEPTED=str(REPORT)))
    assert ["autopilot.py", "repro-report-accepted"] in [c[:2] for c in calls], calls
    order = [c[1] for c in calls]
    assert order.index("repro-report-accepted") < order.index("decide"), calls
    # Whether it is accepted could not be read: a person, never an ask.
    calls = decide_step(tmp_path / "unread", "the review is blocking", exits={"repro-report-accepted": 2}, env=env)
    assert "decide" not in [c[1] for c in calls], calls


# --- C3 ----------------------------------------------------------------------

BEFORE, AT, AFTER = "2026-12-26T18:00:00Z", "2026-12-26T18:15:00Z", "2026-12-26T19:00:00Z"
BY_BOT, BY_SOMEONE = "dilux-bot", "someone"


def test_c3_an_accepted_someone_who_does_not_decide_or_a_bot_added_does_not_count():
    assert accepted(lane_issue(), report_issue()) is True
    assert accepted(lane_issue(), report_issue(events=[labeled("someone")])) is False
    assert accepted(lane_issue(), report_issue(events=[labeled("dilux-bot", "Bot")])) is False
    # The last to add it is who counts.
    assert accepted(lane_issue(), report_issue(events=[labeled(), labeled("someone", at=AFTER)])) is False
    assert accepted(lane_issue(), report_issue(events=[labeled("someone", at=BEFORE), labeled()])) is True


def test_c3_a_text_or_a_title_changed_after_the_acceptance_voids_it():
    renamed = lambda at: {"__typename": "RenamedTitleEvent", "createdAt": at}
    assert accepted(lane_issue(), report_issue(edited=BEFORE, edits=[(BEFORE, BY_SOMEONE)])) is True
    assert accepted(lane_issue(), report_issue(edited=AFTER, edits=[(AFTER, BY_SOMEONE)])) is False
    # In the same second, which came first is not known: it does not count.
    assert accepted(lane_issue(), report_issue(edited=AT, edits=[(AT, BY_SOMEONE)])) is False
    assert accepted(lane_issue(), report_issue(events=[renamed(BEFORE), labeled()])) is True
    assert accepted(lane_issue(), report_issue(events=[labeled(), renamed(AFTER)])) is False
    # An answer the engine writes into the PRD and seals again keeps it; a
    # person's edit among the bot's does not.
    assert accepted(lane_issue(), report_issue(edited=AFTER, edits=[(BEFORE, BY_SOMEONE), (AFTER, BY_BOT)])) is True
    assert accepted(lane_issue(), report_issue(edited=AFTER, edits=[(AFTER, BY_SOMEONE), (AFTER, BY_BOT)])) is False


def test_c3_a_history_that_cannot_be_read_does_not_count():
    unread = report_issue()
    del unread["lastEditedAt"]
    assert accepted(lane_issue(), unread) is False
    assert accepted(lane_issue(), report_issue(edited=AFTER)) is False, "an edit whose author is not known"
    assert accepted(lane_issue(), report_issue(events=[dict(labeled(), createdAt=None)])) is False


def test_c3_main_and_g7s_command_refuse_a_voided_acceptance(monkeypatch, tmp_path):
    edited = report_issue(edited=AFTER, edits=[(AFTER, BY_SOMEONE)])
    state, why = verdict(report=edited, may_accept=may, record=second([CONTROL, TEST]))
    assert state == "failure" and why.startswith(ap.ACCEPT_ASKED), why
    code, text = command(monkeypatch, tmp_path, edited)
    assert code == 1 and WORDS not in text, "an edited report reaches the second review"
    # Who decides could not be read: no answer, never a yes nor an ask.
    code, text = command(monkeypatch, tmp_path, report_issue(), decides=lambda repo, who, n="": None)
    assert code == 2 and WORDS not in text


def test_c1_a_security_report_leaves_the_merge_to_a_person(tmp_path):
    state, why = verdict(report=report_issue(labels=("accepted", "security")), may_accept=may)
    assert state == "success" and "a person merges it" in why, why
    # G7 reads the report's labels beside its lane issue's.
    env = {"FAKE_LANE": "bugfix-reproduced", "GITHUB_REPOSITORY": REPO, "FAKE_OUT_REPRO_REPORT_ACCEPTED": str(REPORT)}
    decide_step(tmp_path, "the review is blocking", exits={"repro-report-accepted": 0}, env=env)
    calls = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert ["gh", "api", f"repos/{REPO}/issues/{REPORT}", "--jq", ".labels[].name"] in calls, calls
    assert "decide" in [c[1] for c in calls if c[0] == "autopilot.py"]
