"""#1467: a green Dependabot minor or patch bump of a product merges on
evidence, as #1391 decides the autopilot's pull requests: the review not
blocking, a second review when a reason holds, the required checks green.
A major, a type that cannot be read, a commit that is not Dependabot's and
a bump that changes the engine's controls stay a person's, and
DiluxOne/.github's own are decided as before. The steps run as written,
with the real `dependabot-decide` and `second-asked`, gh and git stood in."""
import importlib.util
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from steps import evaluate, run, step, steps_of, workflow

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
AUTOPILOT_PY = ROOT / "scripts" / "autopilot.py"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = load("autonomy_1467", "autonomy.py")
ap = load("autopilot_1467", "autopilot.py")
ORG = autonomy.load(str(ROOT / "policy" / "autonomy.yml"))
CENTRAL = "DiluxOne/.github"
PRODUCT = "DiluxOne/a-product"
THERE = autonomy.merge(ORG, {}, PRODUCT)
BOT = "dilux-bot[bot]"
DEPENDABOT = "dependabot[bot]"
HEAD, BASE = "c" * 40, "d" * 40
MINOR, PATCH, MAJOR = (f"version-update:semver-{t}" for t in ("minor", "patch", "major"))
LOCK = ["package-lock.json", "package.json"]
NO = {"answer": "no", "file": "", "line": 0, "why": ""}
ALL_NO = {"sha": HEAD, "blocking": False, "reasons": {k: dict(NO) for k in ("security", "access", "rules", "no-way-back")}}


def answered(key, answer):
    return dict(ALL_NO, reasons=dict(ALL_NO["reasons"], **{key: {"answer": answer, "file": "package.json", "line": 3, "why": "an advisory"}}))


SECURITY_YES, SECURITY_UNSURE = answered("security", "yes"), answered("security", "unsure")
SECOND = {"sha": HEAD, "blocking": False, "proves": {"access": False, "no-way-back": False}, "tests": {"access": [], "no-way-back": []}}


def message(*types):
    """A Dependabot commit's message that updates one dependency per TYPE
    (None: Dependabot gave it no update type)."""
    rows = "".join(f'- dependency-name: "@scope/dep-{i}"\n  dependency-version: 1.2.{i}\n  dependency-type: direct:development\n'
                   + (f"  update-type: {t}\n" if t else "") + "  dependency-group: npm\n" for i, t in enumerate(types))
    return f"build(deps-dev): bump the npm group\n\nBumps the npm group.\n\n---\nupdated-dependencies:\n{rows}...\n\nSigned-off-by: dependabot[bot] <support@github.com>"


def commit(*types, sha=HEAD, author=DEPENDABOT, committer="web-flow", verified=True, text=None):
    return {"sha": sha, "author": {"login": author} if author else None, "committer": {"login": committer} if committer else None,
            "commit": {"message": message(*types) if text is None else text, "verification": {"verified": verified, "reason": "valid"}}}


def push(who=DEPENDABOT, after=HEAD):
    return {"after": after, "actor": {"login": who}, "activity_type": "push"}


def update(commits, head=HEAD, pushes=None):
    read = getattr(ap, "dependabot_update", None)
    assert callable(read), "autopilot.py reads no Dependabot update type"
    return read(commits, head, [push()] if pushes is None else pushes)


def decide(update_type=MINOR, files=LOCK, policy=THERE, record=ALL_NO, second=None, **kw):
    fn = getattr(ap, "dependabot_decide", None)
    assert callable(fn), "autopilot.py does not decide a Dependabot pull request"
    args = {"widening": [], "labels": ["dependencies", "npm"], "sensitive": [], "blocking": "false", "description_ok": "true", "autopilot_var": "",
            "head_checks": {"CI": "success"}, "required_checks": ["CI"], "head_sha": HEAD, **kw}
    return fn(policy, update_type, files, args.pop("widening"), args.pop("labels"), args.pop("sensitive"), args.pop("blocking"), args.pop("description_ok"),
              autonomy.review_reasons(record), second, args.pop("autopilot_var"), **args)


# The organisation's scripts the decision's step calls, stood in, but
# autopilot.py's own decision, which is the real one.
FAKE = f"""import json, os, subprocess, sys
name = os.path.basename(__file__)
sub = sys.argv[1] if len(sys.argv) > 1 else ""
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([name, *sys.argv[1:], "WHY=" + os.environ.get("WHY", ""), "DECIDED=" + os.environ.get("DECIDED", ""), "HEAD=" + os.environ.get("HEAD", "")]) + "\\n")
if name == "autopilot.py":
    sys.exit(subprocess.run([sys.executable, {str(AUTOPILOT_PY)!r}, *sys.argv[1:]]).returncode)
if name == "no-widening.py":
    print(os.environ.get("FAKE_WIDENING", ""))
    sys.exit(int(os.environ.get("FAKE_WIDENING_RC", "0")))
"""


def comments(first=ALL_NO, second=None):
    out = [{"user": {"login": BOT}, "body": f"<!-- dx-review -->\nx\n<!-- dx-review-record {json.dumps(first)} -->"}]
    if second:
        out.append({"user": {"login": BOT}, "body": f"<!-- dx-second-review -->\nx\n<!-- dx-second-review-record {json.dumps(second)} -->"})
    return out


def gh(commits, files, said, labels=("dependencies",), unread="", pushes=None):
    """gh for a Dependabot pull request: jq answers what --jq asks. UNREAD:
    the call that names it fails."""
    q = 'q=.; prev=""; for a in "$@"; do [ "$prev" = --jq ] && q=$a; prev=$a; done\n'
    give = lambda v: f"printf '%s' {shlex.quote(json.dumps(v))} | jq -r \"$q\""
    broken = f"  *{unread}*) echo 'HTTP 502' >&2; exit 1 ;;\n" if unread else ""
    return (q + 'case "$*" in\n' + broken +
            f"  *'/pulls/9/commits'*) {give(commits)} ;;\n"
            f"  *'/activity?'*) {give([push()] if pushes is None else pushes)} ;;\n"
            f"  *'/pulls/9/files'*) {give([{'filename': f} for f in files])} ;;\n"
            f"  *'/issues/9/comments'*) {give(said)} ;;\n"
            f"  *'/issues/9 '*) {give({'labels': [{'name': l} for l in labels]})} ;;\n"
            f"  *'/check-runs'*) {give({'check_runs': [{'name': 'CI', 'status': 'completed', 'conclusion': 'success', 'id': 1, 'check_suite': {'id': 5}}]})} ;;\n"
            f"  *'/rules/branches/'*) {give([{'type': 'required_status_checks', 'parameters': {'required_status_checks': [{'context': 'CI'}]}}])} ;;\n"
            f"  *'/actions/runs'*) {give({'workflow_runs': []})} ;;\n"
            "  *'/contents/'*) echo 'HTTP 404: Not Found' >&2; exit 1 ;;\n"
            "esac")


# yq for the step (the repository listed, with no kind) and, as the runners
# have it, for the scripts that read a YAML file or their input as JSON.
YQ = ('case "$*" in\n'
      f"  -o=json*) {shlex.quote(sys.executable)} -c 'import json, sys, yaml; print(json.dumps(yaml.safe_load("
      "sys.stdin if sys.argv[1] == \"-\" else open(sys.argv[1], encoding=\"utf-8\")), default=str))' \"$3\" ;;\n"
      "  *has*) echo true ;;\n  *) echo ;;\nesac")


def decision(tmp_path, commits=None, files=LOCK, said=None, unread="", pushes=None, **env):
    """auto-merge.yml's decision on a Dependabot pull request, run."""
    s = next((s for _, s in steps_of("auto-merge.yml", "decide") if s.get("id") == "dependabot"), None)
    assert s, "auto-merge.yml has no step that decides a Dependabot pull request"
    scripts = tmp_path / "temp" / "central" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("autopilot.py", "receipts.py", "merge-method.py", "credits.py", "no-widening.py", "surface.py"):
        (scripts / name).write_text(FAKE, encoding="utf-8")
    ran = run(s, tmp_path, central=False,
              stubs={"gh": gh([commit(MINOR, PATCH)] if commits is None else commits, files, comments() if said is None else said, unread=unread,
                               pushes=pushes),
                     "git": 'case "$1" in clone) mkdir -p "${@: -1}" ;; esac', "sleep": ":", "yq": YQ},
              env={"GITHUB_REPOSITORY": PRODUCT, "DX_BOT_LOGIN": BOT, "PR": "9", "HEAD": HEAD, "BASE": BASE, "BASE_REF": "main", "HEAD_REF": "dependabot/npm_and_yarn/x", "TITLE": "build(deps): bump",
                   "GH_TOKEN": "t", "CHECKS_TOKEN": "t", "DX_AUTOPILOT": "", "SWITCH": "true", "TRUSTED": "true", "BLOCKING": "false",
                   "DESCRIPTION_OK": "true", "DESCRIPTION_MISMATCH": "false", **env})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def merged(ran):
    return [c for c in ran.of("merge-method.py") if c[0] == "merge"]


def person_for(ran):
    return [c[1][len("WHY="):] for c in ran.of("merge-method.py") if c[0] == "person"]


# --- C1: a green minor or patch merges with no person's step ---------------
@pytest.mark.parametrize("update_type", [MINOR, PATCH])
def test_c1_a_minor_or_patch_with_every_reason_no_merges(update_type):
    handled, ok, why = decide(update_type)
    assert (handled, ok) == (True, True), why
    assert update_type in why


def test_c1_the_step_enables_the_merge_at_the_head(tmp_path):
    ran = decision(tmp_path)
    assert len(merged(ran)) == 1 and f"HEAD={HEAD}" in merged(ran)[0], ran.stdout
    assert person_for(ran) == [] and ran.output["handled"] == "true"
    # Withdrawn, then decided on the receipts, before the merge is set.
    assert [a for c in ran.of("receipts.py") for a in c if a.startswith("DECIDED=")] == ["DECIDED=withdrawn", "DECIDED=policy"]
    order = [c[0] + ":" + c[1] for c in ran.calls if c[0] in ("receipts.py", "merge-method.py")]
    assert order == ["receipts.py:merge-decision", "receipts.py:merge-decision", "merge-method.py:merge"]


def test_c1_the_type_is_the_highest_of_the_signed_commit():
    assert update([commit(PATCH, PATCH)]) == (PATCH, "")
    assert update([commit(PATCH, MINOR, PATCH)]) == (MINOR, "")


@pytest.mark.parametrize("kw, says", [
    ({"blocking": "true"}, "blocking"), ({"blocking": ""}, "blocking"), ({"description_ok": "false"}, "description"),
    ({"required_checks": []}, "no required check"), ({"switch": "false"}, "auto-merge off"), ({"trusted": "false"}, "trusted-authors")])
def test_c1_without_its_evidence_a_person_merges(kw, says):
    handled, ok, why = decide(**kw)
    assert (handled, ok) == (True, False) and says in why, why


# --- C2: a reason answered yes waits for the second review -----------------
def test_c2_security_yes_waits_for_the_second_review():
    handled, ok, why = decide(record=SECURITY_YES)
    assert (handled, ok) == (True, False)
    assert why.startswith("evidence missing: a second review") and "Security (package.json:3)" in why, why
    _, ok, why = decide(record=SECURITY_YES, second=SECOND)
    assert not ok and "a second review, by another model" not in why and "unauthorised user is refused" in why, why


def test_c2_unsure_merges_once_the_second_review_does_not_block():
    assert decide(record=SECURITY_UNSURE)[1] is False
    assert decide(record=SECURITY_UNSURE, second=dict(SECOND, blocking=True))[1] is False
    assert decide(record=SECURITY_UNSURE, second=dict(SECOND, sha="e" * 40))[1] is False
    _, ok, why = decide(record=SECURITY_UNSURE, second=SECOND)
    assert ok, why


def test_c2_no_record_at_the_head_waits_for_the_second_review():
    assert decide(record=None)[1] is False


def test_c2_the_step_reads_both_records(tmp_path):
    ran = decision(tmp_path / "a", said=comments(SECURITY_YES))
    assert merged(ran) == [] and "a second review, by another model" in person_for(ran)[0]
    ran = decision(tmp_path / "b", said=comments(SECURITY_UNSURE, SECOND))
    assert len(merged(ran)) == 1 and person_for(ran) == [], ran.stdout


def asked(tmp_path, record, repo=PRODUCT, author=DEPENDABOT, branch="dependabot/npm_and_yarn/npm-1"):
    """claude-review.yml's `Second review asked` on a pull request. #1544:
    it reads what the change widens in a product too (no-widening.py,
    whose merge base and `git show` of a file the base lacks it reads)."""
    ran = run(step("claude-review.yml", "second", job="review"), tmp_path,
              stubs={"gh": gh([], LOCK, comments(record)),
                     "git": ('case "$1" in diff) printf "package.json\\n" ;; '
                             'merge-base) echo base ;; show) echo "fatal: path does not exist in base" >&2; exit 128 ;; *) exit 1 ;; esac')},
              env={"GITHUB_REPOSITORY": repo, "DX_BOT_LOGIN": BOT, "PR": "9", "AUTHOR": author, "BRANCH": branch, "LABELS": "dependencies",
                   "BASE": BASE, "SHA": HEAD, "KIND": "", "GH_TOKEN": "t"})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran.output["asked"]


def test_c2_the_review_asks_the_second_for_a_products_bump(tmp_path):
    assert asked(tmp_path / "yes", SECURITY_YES) == "true"
    assert asked(tmp_path / "no", ALL_NO) == "false"
    assert asked(tmp_path / "person", SECURITY_YES, author="someone") == "false"
    assert asked(tmp_path / "branch", SECURITY_YES, branch="fix/1-x") == "false"
    assert asked(tmp_path / "central", SECURITY_YES, repo=CENTRAL) == "false"


def test_c2_the_second_review_runs_on_dependabots_event():
    allowed = str(step("claude-review.yml", "second-model", job="second-review")["with"]["allowed_bots"])
    assert DEPENDABOT in allowed.split(","), allowed


# --- C3: a major, and what cannot be trusted, is a person's -----------------
def test_c3_a_major_is_a_persons_and_the_board_says_so(tmp_path):
    handled, ok, why = decide(MAJOR)
    assert (handled, ok) == (True, False) and "major version" in why, why
    ran = decision(tmp_path, commits=[commit(MAJOR)])
    assert merged(ran) == [] and "major version" in person_for(ran)[0]


def test_c3_a_group_with_any_major_is_a_major():
    assert update([commit(PATCH, MAJOR, MINOR)])[0] == MAJOR
    assert update([commit(MAJOR, None)])[0] == MAJOR


@pytest.mark.parametrize("commits", [
    [], None, "x", [None], [commit(MINOR, sha="e" * 40)], [commit(MINOR, None)], [commit()], [commit("version-update:semver-tiny")],
    [commit(text="build(deps): bump x")], [commit(text=message(MINOR) + "\n" + message(PATCH))], [commit(text="x\n\n---\nupdated-dependencies: [\n...\n")]])
def test_c3_a_type_that_cannot_be_read_is_a_persons(commits):
    got, why = update(commits)
    assert got == "" and why
    handled, ok, said = decide(got, update_why=why)
    assert (handled, ok) == (True, False) and "could not be read" in said, said


@pytest.mark.parametrize("other", [
    dict(author="someone"), dict(author=None), dict(verified=False), dict(committer="someone"), dict(committer=None)])
def test_c3_a_commit_that_is_not_dependabots_is_a_persons(tmp_path, other):
    assert update([commit(MINOR, **other)])[0] == ""
    # Behind Dependabot's own, and on top of it.
    assert update([commit(MINOR, sha="e" * 40, **other), commit(MINOR)])[0] == ""
    mixed = [commit(MINOR, sha="e" * 40), commit(MINOR, **other)]
    assert update(mixed)[0] == ""
    ran = decision(tmp_path, commits=mixed)
    assert merged(ran) == [] and "not Dependabot's" in person_for(ran)[0]


def test_c3_a_push_by_another_is_a_persons_whatever_the_commit_says(tmp_path):
    for pushes in ([push("someone")], [push(), push("someone", "e" * 40)], [push(after="e" * 40)], [push(None)], []):
        assert update([commit(MINOR)], pushes=pushes)[0] == "", pushes
    ran = decision(tmp_path, pushes=[push("someone")])
    assert merged(ran) == [] and "not Dependabot's" in person_for(ran)[0]


@pytest.mark.parametrize("unread", ["/pulls/9/commits", "/activity?"])
def test_c3_commits_or_pushes_that_cannot_be_read_are_a_persons(tmp_path, unread):
    ran = decision(tmp_path, unread=unread)
    assert merged(ran) == [] and "could not be read" in person_for(ran)[0]


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", ".github/autonomy.yml", ".github/review-policy.yml"])
def test_c3_the_engines_controls_are_a_persons(tmp_path, path):
    handled, ok, why = decide(files=LOCK + [path])
    assert (handled, ok) == (True, False) and path in why and "a person merges it" in why, why
    ran = decision(tmp_path, files=LOCK + [path])
    assert merged(ran) == [] and path in person_for(ran)[0]


def test_c3_the_organisations_block_and_the_unknown_are_a_persons(tmp_path):
    line = "AGENTS.md: a line of the organisation's block (between its dx:org markers) changed"
    assert decide(files=["AGENTS.md"], widening=[line])[1] is False
    assert decide(widening=["unknown"])[1] is False
    assert decide(files=[])[1] is False
    ran = decision(tmp_path / "a", files=["AGENTS.md"], FAKE_WIDENING=line, FAKE_WIDENING_RC="1")
    assert merged(ran) == [] and "AGENTS.md" in person_for(ran)[0]
    ran = decision(tmp_path / "b", FAKE_WIDENING_RC="2")
    assert merged(ran) == [] and "could not be told" in person_for(ran)[0]


# --- C4: DiluxOne/.github, and everybody else's, as before ------------------
def test_c4_the_organisations_own_is_not_handled():
    assert decide(policy=autonomy.merge(ORG, {}, CENTRAL))[0] is False
    assert decide(policy=autonomy.merge(ORG, {}, ""))[0] is False
    assert decide(autopilot_var="off")[0] is False
    assert decide(policy=dict(THERE, autopilot=False))[0] is False


def test_c4_with_the_autopilot_off_the_usual_decision_follows(tmp_path):
    ran = decision(tmp_path, DX_AUTOPILOT="off")
    assert ran.output["handled"] == "false" and merged(ran) == [] and person_for(ran) == []


def runs(name, **event):
    s = step("auto-merge.yml", name, job="decide")
    ctx = {"github.repository": PRODUCT, "github.event.pull_request.user.login": DEPENDABOT, "github.event.pull_request.head.ref": "dependabot/npm_and_yarn/x",
           "github.event.pull_request.head.repo.full_name": PRODUCT, "steps.held.outputs.label": "",
           **{f"steps.{i}.outputs.handled": "" for i in ("autopilot", "revert", "release", "lane", "dependabot")}, **event}
    return bool(evaluate(s["if"], ctx))


def test_c4_only_a_products_dependabot_branch_reaches_the_step():
    assert any(s.get("id") == "dependabot" for _, s in steps_of("auto-merge.yml", "decide")), "auto-merge.yml has no step for Dependabot"
    assert runs("dependabot")
    assert not runs("dependabot", **{"github.repository": CENTRAL, "github.event.pull_request.head.repo.full_name": CENTRAL})
    assert not runs("dependabot", **{"github.event.pull_request.user.login": "someone"})
    assert not runs("dependabot", **{"github.event.pull_request.head.ref": "fix/1-x"})
    assert not runs("dependabot", **{"github.event.pull_request.head.repo.full_name": "someone/a-product"})
    assert not runs("dependabot", **{"steps.held.outputs.label": "security"})


def test_c4_the_usual_decision_runs_when_the_step_did_not_decide():
    assert "steps.dependabot.outputs.handled" in step("auto-merge.yml", "Enable or disable")["if"], "the usual decision does not know the step"
    assert runs("Enable or disable") and runs("Enable or disable", **{"steps.dependabot.outputs.handled": "false"})
    assert not runs("Enable or disable", **{"steps.dependabot.outputs.handled": "true"})


def test_c4_no_permission_is_widened():
    wf = workflow("auto-merge.yml")
    assert wf["permissions"] == {"contents": "read"}
    assert wf["jobs"]["decide"]["permissions"] == {"contents": "read", "checks": "read"}
    assert "permissions" not in workflow("claude-review.yml")["jobs"]["second-review"]
