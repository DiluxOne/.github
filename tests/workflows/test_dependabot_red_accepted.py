"""#1429: an issue the sweep opens for the `dependabot-red` lane (#1392 C8)
is accepted by policy when the lane takes it (`autonomy.py lane-accept`),
its decision is on the receipts and its PRD is sealed, and the autopilot
starts on it with no person's step (C1); one already open and unsealed is
taken by the next sweep the same way (C2); when the lane does not take it
(the lane off, DX_AUTOPILOT off), the issue says why, once (C3)."""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from steps import step  # noqa: E402
from test_dependabot_red_taken import FIX, dependabot_pr, fake_gh  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "DiluxOne/diluxone-offload-wordpress"


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Scripts:
    """The central scripts the pass runs (autonomy.py, receipts.py), faked:
    each call recorded with its arguments and environment."""

    def __init__(self, accepts=True, seal_rc=0):
        self.calls = []
        self.accepts = accepts
        self.seal_rc = seal_rc

    def __call__(self, script, args, env):
        self.calls.append((script, tuple(args), dict(env)))
        if script == "autonomy.py" and args[:1] == ["lane-accept"]:
            return (0, "the lane dependabot-red accepts it: opened by the lane's App\n", "") if self.accepts else (1, "the issue was edited by a person\n", "")
        if script == "receipts.py" and args[:1] == ["seal-prd"]:
            if self.seal_rc == 3:
                return 3, json.dumps({"errors": ["the Spec names no test"]}), ""
            return self.seal_rc, "{}", ""
        return 0, "", ""

    def of(self, script, first):
        return [c for c in self.calls if c[0] == script and c[1][:1] == (first,)]


def setup(monkeypatch, lane=(True, "the lane dependabot-red is open in diluxone-offload-wordpress"), looks=None, **kw):
    ap = load(f"autopilot_1429_{len(str(looks))}_{lane[0]}")
    monkeypatch.setattr(ap.autonomy, "lane_open", lambda *a: lane)
    monkeypatch.setattr(ap.autonomy, "policy_in_force", lambda: {})
    scripts = Scripts(**kw)
    monkeypatch.setattr(ap, "dependabot_red_script", scripts, raising=False)
    monkeypatch.setattr(ap, "dependabot_red_policy_ref", lambda: "abc123def456", raising=False)
    monkeypatch.setattr(ap, "dependabot_red_look", lambda repo, issue: (looks or {}).get(int(issue["number"]), ("unsealed", {})), raising=False)
    return ap, scripts


def lane_issue(ap, number=30, **kw):
    body = ap.dependabot_red_issue(PRODUCT, dependabot_pr(), FIX)["body"]
    issue = {"number": number, "state": "OPEN", "labels": [{"name": "lane:dependabot-red"}], "url": f"https://github.com/{PRODUCT}/issues/{number}",
             "body": body}
    issue.update(kw)
    return issue


def started(calls, number=30):
    return [c for c in calls if c[:2] == ("issue", "edit") and c[2] == str(number) and "autopilot:continue" in c]


def test_c1_the_issue_just_opened_is_accepted_sealed_and_started(monkeypatch):
    ap, scripts = setup(monkeypatch)
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [], [], calls)) == []
    assert len([c for c in calls if c[:3] == ("api", "-X", "POST")]) == 1
    # Accepted by the lane's own check, on the issue just opened (#30).
    accepted = scripts.of("autonomy.py", "lane-accept")
    assert len(accepted) == 1 and accepted[0][2]["NUMBER"] == "30" and accepted[0][2]["GITHUB_REPOSITORY"] == PRODUCT
    # Its decision on the receipts, by policy, with Dependabot's pull request.
    decided = scripts.of("receipts.py", "lane-decision")
    assert len(decided) == 1
    env = decided[0][2]
    assert env["LANE"] == "dependabot-red" and env["DECIDED"] == "policy" and env["NUMBER"] == "30" and env.get("POLICY_REF")
    assert json.loads(env["EVIDENCE_JSON"])["pr"] == 12
    # Its PRD sealed, by policy.
    sealed = scripts.of("receipts.py", "seal-prd")
    assert len(sealed) == 1 and sealed[0][2]["ACCEPTED_BY"] == "policy (lane dependabot-red)" and sealed[0][2].get("BODY")
    # The start: `swept_start` on its board first, then the label that starts the autopilot.
    marks = [c for c in scripts.of("receipts.py", "state") if any(a.startswith("swept_start=") and a != "swept_start=" for a in c[1])]
    assert len(marks) == 1 and marks[0][2]["NUMBER"] == "30"
    assert len(started(calls)) == 1
    assert scripts.calls.index(marks[0]) > scripts.calls.index(sealed[0])


def test_c1_a_label_not_added_takes_the_start_off_and_fails(monkeypatch):
    ap, scripts = setup(monkeypatch)
    calls = []
    inner = fake_gh([dependabot_pr()], [], [], calls)

    def read(*args):
        if args[:2] == ("issue", "edit"):
            calls.append(args)
            raise RuntimeError("HTTP 502")
        return inner(*args)
    assert ap.dependabot_red_apply(PRODUCT, True, read) != []
    sets = [c[1] for c in scripts.of("receipts.py", "state")]
    assert any("swept_start=" in s for s in sets), sets


def test_c1_the_step_names_the_hand_off():
    ap = load("autopilot_1429_step")
    step_ = getattr(ap, "dependabot_red_accept_step", None)
    assert step_ is not None, "the sweep's pass names no hand-off step"
    open_ = (True, "open")
    base = {"number": 30, "state": "OPEN", "labels": ["lane:dependabot-red"], "prs": []}
    assert step_(dict(base, seal="unsealed", board={}), open_)[0] == "accept"
    assert step_(dict(base, seal="match", board={}), open_)[0] == "start"
    assert step_(dict(base, seal="match", board={"swept_start": "t"}), open_)[0] == ""
    # Its PRD changed after the seal, or a seal that cannot be read: nothing.
    assert step_(dict(base, seal="changed", board={}), open_)[0] == ""
    assert step_(dict(base, seal="unknown", board={}), open_)[0] == ""
    # The autopilot's own pull request, `needs-human`, or a closed issue: not the sweep's.
    assert step_(dict(base, seal="unsealed", board={}, prs=[{"state": "OPEN"}]), open_)[0] == ""
    assert step_(dict(base, seal="unsealed", board={}, labels=["needs-human"]), open_)[0] == ""
    assert step_(dict(base, seal="unsealed", board={}, state="CLOSED"), open_)[0] == ""


def test_c1_the_sweep_step_has_what_the_hand_off_reads():
    s = step("autopilot-sweep.yml", "Take a red Dependabot pull request")
    assert s["env"].get("DX_AUTOPILOT") == "${{ vars.DX_AUTOPILOT }}"
    assert "RUN_URL" in s["env"]


def test_c2_an_issue_already_open_and_unsealed_is_accepted_by_the_next_sweep(monkeypatch):
    ap, scripts = setup(monkeypatch, looks={30: ("unsealed", {})})
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    # No second issue: the one open is taken.
    assert not any(c[:3] == ("api", "-X", "POST") for c in calls)
    assert [c[2]["NUMBER"] for c in scripts.of("autonomy.py", "lane-accept")] == ["30"]
    assert len(scripts.of("receipts.py", "lane-decision")) == 1 and len(scripts.of("receipts.py", "seal-prd")) == 1
    assert len(started(calls)) == 1


def test_c2_a_sealed_one_never_started_is_started_once(monkeypatch):
    ap, scripts = setup(monkeypatch, looks={30: ("match", {})})
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    assert scripts.of("autonomy.py", "lane-accept") == [] and scripts.of("receipts.py", "seal-prd") == []
    assert len(started(calls)) == 1
    # Started once: the next sweep finds `swept_start` and asks for nothing.
    ap, scripts = setup(monkeypatch, looks={30: ("match", {"swept_start": "2026-12-21T10:00:00Z"})})
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    assert started(calls) == [] and scripts.calls == []


def test_c2_one_the_autopilot_works_is_left_alone(monkeypatch):
    ap, scripts = setup(monkeypatch, looks={30: ("unsealed", {})})
    calls = []
    mine = [{"number": 31, "url": f"https://github.com/{PRODUCT}/pull/31", "state": "OPEN", "closingIssuesReferences": [{"number": 30}]}]
    ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], mine, calls))
    assert scripts.of("autonomy.py", "lane-accept") == [] and started(calls) == []


CLOSED = (False, "the organisation's DX_AUTOPILOT is off")


def comments(calls, number=30):
    return [c for c in calls if c[:2] == ("issue", "comment") and c[2] == str(number)]


def refused_marks(scripts):
    return [c for c in scripts.of("receipts.py", "state") if any(a.startswith("lane_refused=") and a != "lane_refused=" for a in c[1])]


def test_c3_the_lane_off_the_issue_says_why_once(monkeypatch):
    ap, scripts = setup(monkeypatch, lane=CLOSED, looks={30: ("unsealed", {})})
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    said = comments(calls)
    assert len(said) == 1
    text = said[0][-1]
    assert "Not accepted by policy" in text and "AUTOPILOT is off" in text and "accepted" in text and "🤖 AI-generated" in text
    # Nothing accepted, sealed or started; no check re-run, no issue opened.
    assert scripts.of("autonomy.py", "lane-accept") == [] and scripts.of("receipts.py", "seal-prd") == [] and started(calls) == []
    assert not any(c[:3] == ("api", "-X", "POST") for c in calls)
    # `lane_refused` on its board first, so it is said once.
    marks = refused_marks(scripts)
    assert len(marks) == 1 and marks[0][2]["NUMBER"] == "30"
    # The next sweep finds it there and says nothing.
    ap, scripts = setup(monkeypatch, lane=CLOSED, looks={30: ("unsealed", {"lane_refused": {"why": "x", "closed": True}})})
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    assert comments(calls) == [] and scripts.calls == []


def test_c3_the_lane_off_no_issue_is_opened(monkeypatch):
    ap, scripts = setup(monkeypatch, lane=(False, "the lane dependabot-red does not cover diluxone-offload-wordpress"))
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [], [], calls)) == []
    assert not any(c[:3] == ("api", "-X", "POST") for c in calls) and scripts.calls == [] and comments(calls) == []


def test_c3_the_lane_does_not_take_it_says_why_once(monkeypatch):
    ap, scripts = setup(monkeypatch, looks={30: ("unsealed", {})}, accepts=False)
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    said = comments(calls)
    assert len(said) == 1 and "Not accepted by policy" in said[0][-1] and "edited by a person" in said[0][-1]
    assert scripts.of("receipts.py", "lane-decision") == [] and scripts.of("receipts.py", "seal-prd") == [] and started(calls) == []
    assert len(refused_marks(scripts)) == 1
    # Said once: the next sweep neither asks the lane again nor says it.
    ap, scripts = setup(monkeypatch, looks={30: ("unsealed", {"lane_refused": {"why": "x", "closed": False}})}, accepts=False)
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    assert comments(calls) == [] and scripts.calls == []


def test_c3_a_spec_failing_g3_is_said_once_and_not_started(monkeypatch):
    ap, scripts = setup(monkeypatch, looks={30: ("unsealed", {})}, seal_rc=3)
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    said = comments(calls)
    assert len(said) == 1 and "G3" in said[0][-1] and "the Spec names no test" in said[0][-1]
    assert started(calls) == [] and len(refused_marks(scripts)) == 1


def test_c3_the_lane_on_again_takes_it_and_clears_the_refusal(monkeypatch):
    ap, scripts = setup(monkeypatch, looks={30: ("unsealed", {"lane_refused": {"why": "x", "closed": True}})})
    calls = []
    assert ap.dependabot_red_apply(PRODUCT, True, fake_gh([dependabot_pr()], [lane_issue(ap)], [], calls)) == []
    assert len(scripts.of("receipts.py", "seal-prd")) == 1 and len(started(calls)) == 1 and comments(calls) == []
    assert any("lane_refused=" in c[1] for c in scripts.of("receipts.py", "state"))
