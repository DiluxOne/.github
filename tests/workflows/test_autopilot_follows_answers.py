"""#1202: the autopilot follows the answers, not stale text or synced files.

C1: the agent's prompt carries what the maintainers who decide answered on
the issue and its pull request right after the PRD, with the rule that a
later answer overrides the PRD where they differ (it was the other way
round: "the PRD wins").
C2: a change the agent makes to a caller the organisation's sync writes
(sync-repos.py callers: each template's caller in the repository) is
dropped from the workflow patch with a note, so the pull request never
waits on `/autopilot workflows` for it.
C3: on a pull request whose workflow patch waits on `/autopilot workflows`,
an answer in words of someone who decides leaves that wait: review-reply.yml's
answer job drops the patch from the board and the autopilot runs a round
without it.
C4: a maintainer's own Bug accepted with its writing is checked as G3
checks it (`issue-schema.py check --stage spec`) before its PRD is sealed:
a Spec that fails is not sealed nor accepted, and the issue says what G3
needs."""
import importlib.util
import json
import re
import subprocess
from pathlib import Path

from steps import run, step

ROOT = Path(__file__).resolve().parents[2]
BOT = "app/dilux-bot"
BOT_REST = "dilux-bot[bot]"
PR_URL = "https://github.com/o/r/pull/8"


def autopilot():
    spec = importlib.util.spec_from_file_location("autopilot_1202", ROOT / "scripts/autopilot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- C1 ----------------------------------------------------------------------

PRD = ("### Problem\n\nThe tool versions drift.\n\n### Scope\n\n- Add `tool-versions.env` with the versions.\n\n"
       "### Acceptance criteria\n\n- C1: Given the checks, when they run, then they use one version.\n")
ANSWER = "No version file: leave tool-versions.env out, the central solution reads the versions."


def test_c1_prompt_puts_answers_after_prd_with_override():
    ap = autopilot()
    documents = f'<answers>\n<document author="boss" at="2026-12-14T11:58:00Z">\n{ANSWER}\n</document>\n</answers>'
    work = ap.prompt_work("o/r", "7", "8", "feat/7-x", PRD, [("C1", "they use one version", None)], False, answered=documents)
    # Right after the PRD, before the work's steps, with the override rule
    # between the PRD and the answer.
    assert work.index("</prd>") < work.index(ANSWER) < work.index("The criteria left"), "the answer does not follow the PRD"
    assert "overrides the PRD" in work, "no rule says the later answer overrides the PRD"
    assert work.index("</prd>") < work.index("overrides the PRD") < work.index(ANSWER)
    assert work.count(ANSWER) == 1
    # The rule names when the PRD was sealed: an answer before it does not override it.
    sealed = ap.prompt_work("o/r", "7", "8", "feat/7-x", PRD, [("C1", "x", None)], False, answered=documents, sealed_at="2026-12-14T10:00:00Z")
    assert "sealed (at 2026-12-14T10:00:00Z) overrides the PRD" in sealed and "before the seal does not override it" in sealed
    # No answer, no rule.
    assert "overrides the PRD" not in ap.prompt_work("o/r", "7", "8", "feat/7-x", PRD, [("C1", "x", None)], False)
    # The Spec's prompt: what they settled since the acceptance, after the
    # PRD, overriding it; never "the PRD wins".
    # An answer on the issue before the pull request exists (#924) too.
    for spec in (ap.prompt_spec("o/r", 7, PRD, answered=f"boss: {ANSWER}"), ap.prompt_spec("o/r", 7, PRD, answer=f"boss: {ANSWER}")):
        assert "overrides the PRD" in spec and "the PRD wins" not in spec
        assert spec.index("</prd>") < spec.index("overrides the PRD") < spec.index(ANSWER)


# --- C2 ----------------------------------------------------------------------

def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def repository(tmp_path):
    """A plugin's checkout whose `.github/workflows/plugin-checks.yml` is the
    caller of workflow-templates/plugin-checks-wp.yml, which the
    organisation's sync writes, beside a workflow of its own."""
    repo = tmp_path / "repo"
    (repo / ".github/workflows").mkdir(parents=True)
    (repo / ".github/review-policy.yml").write_text("kind: wordpress-plugin\n", encoding="utf-8")
    synced = (ROOT / "workflow-templates/plugin-checks-wp.yml").read_text(encoding="utf-8")
    (repo / ".github/workflows/plugin-checks.yml").write_text(synced, encoding="utf-8")
    (repo / ".github/workflows/mine.yml").write_text("on: push\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo 1\n", encoding="utf-8")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: base")
    base = git(repo, "rev-parse", "HEAD").strip()
    # The agent's change takes the caller out of step: the sync would write over it.
    (repo / ".github/workflows/plugin-checks.yml").write_text(synced.replace("plugin-tests-wp.yml@v7", "plugin-tests-wp.yml@main"), encoding="utf-8")
    (repo / ".github/workflows/mine.yml").write_text("on: push\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo 2\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "ci: the versions (C1)")
    both = git(repo, "diff", "--binary", "--no-renames", f"{base}..HEAD", "--", ".github/workflows/")
    only = git(repo, "diff", "--binary", "--no-renames", f"{base}..HEAD", "--", ".github/workflows/plugin-checks.yml")
    # An input the repository owns (repos.yml `repository-owned`): the sync keeps it.
    (repo / ".github/workflows/plugin-checks.yml").write_text(synced.replace("slug: my-plugin", "slug: mine"), encoding="utf-8")
    owned = git(repo, "diff", "--binary", "--no-renames", "HEAD~1", "--", ".github/workflows/plugin-checks.yml")
    git(repo, "checkout", "-q", "--", ".")
    git(repo, "checkout", "-q", base)
    return repo, both, only, owned


class World:
    """Pull request #8 of o/r, the autopilot's draft for issue #7, gh stood
    in, its board in RECEIPTS_FIXTURE; the checkout is the current directory."""

    def __init__(self, tmp_path, monkeypatch, repo):
        self.fx = tmp_path / "fx"
        self.fx.mkdir()
        self.tmp, self.posted, self.comments, self.labels = tmp_path, [], [], []
        monkeypatch.chdir(repo)
        for k, v in {"RECEIPTS_FIXTURE": str(self.fx), "GITHUB_REPOSITORY": "o/r", "DX_BOT_APP": "dilux-bot",
                     "DX_BOT_LOGIN": BOT_REST, "PR": "8", "NUMBER": "7"}.items():
            monkeypatch.setenv(k, v)
        for k in ("DX_IO", "REPO_AUTONOMY", "GITHUB_OUTPUT"):
            monkeypatch.delenv(k, raising=False)
        self.ap = ap = autopilot()
        pr = {"number": 8, "url": PR_URL, "state": "OPEN", "isCrossRepository": False, "headRefName": "feat/7-x",
              "author": {"login": BOT}, "labels": [{"name": "autopilot"}], "closingIssuesReferences": [{"number": 7}]}

        def fake_gh(*args, input_text=None):
            if args[:4] == ("api", "-X", "POST", "repos/o/r/issues/8/comments"):
                body = json.loads(input_text)["body"]
                n = 1000 + len(self.comments)
                c = {"id": n, "html_url": f"{PR_URL}#issuecomment-{n}", "user": {"login": BOT_REST}, "body": body,
                     "created_at": "2026-12-14T12:00:00Z", "updated_at": "2026-12-14T12:00:00Z"}
                self.comments.append(c)
                self.posted.append(body)
                return json.dumps(c)
            if args[:2] == ("api", "repos/o/r/issues/8/comments"):
                return json.dumps([self.comments])
            if args[:2] == ("pr", "view"):
                return json.dumps(pr)
            if args[:2] in (("pr", "comment"), ("issue", "comment")):
                self.posted.append(args[args.index("--body") + 1])
                return ""
            if args[:2] in (("pr", "edit"), ("issue", "edit")) and "--add-label" in args:
                self.labels.append(args[args.index("--add-label") + 1])
            return ""

        monkeypatch.setattr(ap, "gh", fake_gh)
        monkeypatch.setattr(ap, "refresh_board", lambda repo, number: None)
        self.monkeypatch = monkeypatch

    def patch(self, text):
        path = self.tmp / "workflows.patch"
        path.write_text(text, encoding="utf-8")
        self.monkeypatch.setenv("PATCH", str(path))
        self.monkeypatch.setenv("HEAD", "a" * 40)
        return self.ap.main(["workflows-patch"])

    def marked(self):
        return [c["body"] for c in self.comments if c["body"].startswith("<!-- dx-autopilot-workflows v1 ")]

    def board(self):
        path = self.fx / "comments" / "8" / "board.md"
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        m = re.search(r"<!-- dx-state v1 (.*?) -->", text, re.S)
        return json.loads(m.group(1)) if m else {}


def test_c2_synced_caller_change_is_dropped(tmp_path, monkeypatch, capsys):
    repo, both, only, owned = repository(tmp_path)
    # A patch with the synced caller and a workflow of the repository's own:
    # only the own one waits for `/autopilot workflows`.
    (tmp_path / "both").mkdir()
    w = World(tmp_path / "both", monkeypatch, repo)
    assert w.patch(both) == 0
    [marked] = w.marked()
    assert ".github/workflows/mine.yml" in marked, marked
    assert "plugin-checks.yml" not in marked, "the synced caller's change still waits for /autopilot workflows"
    # The drop is said on the pull request, naming the file.
    notes = [b for b in w.posted if "plugin-checks.yml" in b and not b.startswith("<!-- dx-autopilot-workflows v1 ")]
    assert notes and "dropped" in notes[0] and "workflow-templates" in notes[0], w.posted
    # A patch that is the synced caller alone: nothing waits.
    capsys.readouterr()
    (tmp_path / "only").mkdir()
    w = World(tmp_path / "only", monkeypatch, repo)
    assert w.patch(only) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "none"
    assert w.marked() == [] and "workflows" not in w.board(), "a pull request waits on /autopilot workflows for a synced caller"
    assert any("plugin-checks.yml" in b and "dropped" in b for b in w.posted), w.posted
    assert "needs-human" not in w.labels
    # A change the sync keeps is no synced change: it waits as any other.
    (tmp_path / "owned").mkdir()
    w = World(tmp_path / "owned", monkeypatch, repo)
    assert w.patch(owned) == 0
    [marked] = w.marked()
    assert "plugin-checks.yml" in marked and not any("dropped" in b for b in w.posted), w.posted


# --- C3 ----------------------------------------------------------------------

HELPER = """import json, os, sys
with open(os.environ["DX_CALLS"], "a") as f:
    f.write(json.dumps([{name!r}, *([os.environ.get("ITEM", ""), os.environ.get("NUMBER", "")] if {name!r} == "receipts.py" else []), *sys.argv[1:]]) + "\\n")
{body}
"""
ENTRY = {"sha256": "5" * 64, "comment": f"{PR_URL}#issuecomment-1", "id": 1, "head": "a" * 40}
WAITS = {"role": "a maintainer", "what": "comment /autopilot workflows on the pull request to push its workflow patch"}


def answer_on_workflows_wait(tmp_path, body, ready=False, in_thread=False, is_pr=True):
    """review-reply.yml's answer step as written, gh stood in: a decider
    comments BODY on draft pull request #9 (closing #7, opened by dilux-bot,
    labelled `autopilot`), whose board's workflow patch waits."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "comments.json").write_text("[]")
    (tmp_path / "events.json").write_text("[]")
    gh = ('case "$*" in\n'
          "  *closingIssuesReferences*) echo 7 ;;\n"
          "  *closedByPullRequestsReferences*) echo 9 ;;\n"
          "  'pr view 9 '*'--json state,labels'*) echo true ;;\n"
          "  *'--json labels --jq [.labels[].name] | index'*) echo false ;;\n"
          "  'pr view 9 '*'--json state --jq'*) echo OPEN ;;\n"
          f"  'pr view 9 '*'--json isDraft,state'*) echo 'OPEN {str(not ready).lower()}' ;;\n"
          f"  'pr view 9 '*'--json isDraft'*) echo {str(not ready).lower()} ;;\n"
          "  'pr view 9 '*'--json labels'*) echo autopilot ;;\n"
          f"  'pr view 9 '*'--json author'*) echo '{BOT_REST}' ;;\n"
          '  *"/events"*|*"/comments"*)\n'
          '    f=events; case "$*" in *"/comments"*) f=comments ;; esac\n'
          '    while [ $# -gt 0 ]; do [ "$1" = --jq ] && { shift; q=$1; }; shift; done\n'
          f'    jq -r "$q" "{tmp_path}/$f.json" ;;\n'
          "esac\n")
    scripts = ROOT / "scripts"
    board = {"waits": WAITS, "workflows": ENTRY}
    files = {
        ".dx-central/scripts/deciders.py": HELPER.format(name="deciders.py", body="print('decides')"),
        ".dx-central/scripts/receipts.py": HELPER.format(name="receipts.py", body=(
            f"board = {json.dumps(board)!r}\n"
            "board = json.loads(board)\n"
            "if sys.argv[1:3] == ['state', 'get']:\n"
            "    print(json.dumps(board.get(sys.argv[3])) if os.environ.get('ITEM') == 'pr' else 'null')")),
        ".dx-central/scripts/autopilot.py": HELPER.format(name="autopilot.py", body=(
            f"import runpy\nsys.path.insert(0, {str(scripts)!r})\nrunpy.run_path({str(scripts / 'autopilot.py')!r}, run_name='__main__')")),
    }
    ran = run(step("review-reply.yml", "back", "answer"), tmp_path, stubs={"gh": gh}, files=files, central=False,
              env={"DX_BOT_LOGIN": BOT_REST, "LOGIN": "boss", "NUMBER": "9", "IS_PR": str(is_pr).lower(), "IN_THREAD": str(in_thread).lower(),
                   "COMMENT_BODY": body, "COMMENTED_AT": "2026-12-14T11:58:00Z"})
    assert ran.code == 0, ran.stdout + ran.stderr
    return ran


def test_c3_words_answer_leaves_workflows_wait(tmp_path):
    ran = answer_on_workflows_wait(tmp_path / "words", "Leave it out: no version file, and no change to plugin-checks.yml.")
    sets = [c for c in ran.calls if c[:5] == ["receipts.py", "pr", "9", "state", "set"]]
    assert any("workflows=" in c[5:] for c in sets), f"the workflow patch still waits: {ran.calls}"
    declined = [json.loads(a.removeprefix("workflows_declined=")) for c in sets for a in c[5:] if a.startswith("workflows_declined=")]
    assert declined and declined[0]["sha256"] == ENTRY["sha256"] and declined[0]["by"] == "boss", sets
    # A round runs: dilux-bot's continue on the issue, and no person's label.
    assert ["gh", "issue", "edit", "7", "--repo", "o/r", "--add-label", "autopilot:continue"] in ran.calls, ran.calls
    assert not [c for c in ran.calls if any("needs-human" in str(a) for a in c)], ran.calls
    # On a ready pull request the round is a fix round: its board carries the answer.
    ran = answer_on_workflows_wait(tmp_path / "ready", "Leave it out.", ready=True)
    sets = [c for c in ran.calls if c[:5] == ["receipts.py", "pr", "9", "state", "set"]]
    assert any("workflows=" in c[5:] for c in sets) and any(a.startswith("answered_stop=") for c in sets for a in c[5:]), ran.calls
    # A reply in a review thread is no words answer to the patch.
    ran = answer_on_workflows_wait(tmp_path / "thread", "Why this line?", in_thread=True)
    assert not [c for c in ran.calls if c[:5] == ["receipts.py", "pr", "9", "state", "set"]], ran.calls
    # A comment on the issue is no words answer to the pull request's patch.
    ran = answer_on_workflows_wait(tmp_path / "issue", "Leave it out.", ready=True, is_pr=False)
    assert ["autopilot.py", "hint"] in ran.calls, ran.calls
    assert not [c for c in ran.calls if c[:5] == ["receipts.py", "pr", "9", "state", "set"] and any("workflows" in a for a in c[5:])], ran.calls
    # `/autopilot workflows` is the command's (issue-claim.yml), never a words answer.
    ran = answer_on_workflows_wait(tmp_path / "command", "/autopilot workflows")
    assert not [c for c in ran.calls if c[:5] == ["receipts.py", "pr", "9", "state", "set"]], ran.calls
    assert not [c for c in ran.calls if "autopilot:continue" in c], ran.calls


# --- C4 ----------------------------------------------------------------------

BUG = """### Problem

It breaks.

### Scope

- Fix it.

### Out of scope

- Nothing.

### Acceptance criteria

- C1: Given a page, when it loads, then it does not break.
- C2: Given a form, when it is sent, then it is kept.

### Criticality

Normal
"""
SPEC_OK = """
### Spec: approach

Fix the loader.

### Spec: files

src/loader.py

### Spec: tests

- C1 → tests/test_loader.py::test_c1
- C2 → tests/test_loader.py::test_c2
"""
SPEC_BAD = SPEC_OK.replace("- C2 → tests/test_loader.py::test_c2\n", "")


def accept_own(tmp_path, body, kind=""):
    """triage-act.sh own-bug, as issue-triage.yml's `own` job runs it, for a
    Bug its admin author wrote with BODY; gh and who-decides stood in, the
    seal in RECEIPTS_FIXTURE."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    seals = tmp_path / "seals"
    seals.mkdir()
    (tmp_path / "body.md").write_text(body, encoding="utf-8")
    decider = tmp_path / "deciders.py"
    decider.write_text("import sys\nprint('ok')\nsys.exit(0)\n", encoding="utf-8")
    gh = ('case "$*" in\n'
          "  'api repos/o/r/issues/7 --jq'*) echo Bug ;;\n"
          "  'api repos/o/r/collaborators/boss/permission'*) echo admin ;;\n"
          "  *) : ;;\n"
          "esac\n")
    own = {"run": 'BODY="$BODY_FILE" bash .dx-central/scripts/triage-act.sh own-bug'}
    ran = run(own, tmp_path, stubs={"gh": gh},
              env={"BODY_FILE": str(tmp_path / "body.md"), "AUTHOR": "boss", "NUMBER": "7", "GH_TOKEN": "t",
                   "DECIDERS_PY": str(decider), "RECEIPTS_FIXTURE": str(seals), "KIND": kind, "AUTOPILOT_JSON": "null", "LABELS_JSON": "[]", "HELD": ""})
    assert ran.code == 0, ran.stdout + ran.stderr
    sealed = sorted(p.name for p in seals.rglob("prd-*.json"))
    return ran, sealed


def test_c4_accept_with_writing_checks_spec_before_seal(tmp_path):
    ran, sealed = accept_own(tmp_path / "bad", BUG + SPEC_BAD)
    assert ran.output.get("own") == "true"
    assert ran.output.get("accepted") == "false", "a Spec that fails G3 was accepted with its writing"
    assert sealed == [], "a Spec that fails G3 was sealed"
    assert not [c for c in ran.of("gh") if c[:2] == ["issue", "edit"] and "accepted" in c], ran.calls
    said = " ".join(" ".join(c) for c in ran.of("gh") if c[:2] == ["issue", "comment"])
    assert "G3" in said and "no test named for C2" in said, said
    # G3's threat trigger too: a Spec that touches a workflow needs its threats.
    ran, sealed = accept_own(tmp_path / "threats", BUG + SPEC_OK.replace("src/loader.py", ".github/workflows/ci.yml"))
    assert ran.output.get("accepted") == "false" and sealed == [], ran.calls
    assert any("Spec: threats" in " ".join(c) for c in ran.of("gh") if c[:2] == ["issue", "comment"]), ran.calls
    # A check that cannot run (a kind with no pack) is no G3 verdict: no
    # seal, and the reply says the seal failed, not what G3 needs.
    ran, sealed = accept_own(tmp_path / "crash", BUG + SPEC_OK, kind="no-such-kind")
    said = " ".join(" ".join(c) for c in ran.of("gh") if c[:2] == ["issue", "comment"])
    assert ran.output.get("accepted") == "false" and sealed == [] and "could not be sealed" in said and "G3 needs" not in said, said
    # A Spec that passes G3, or none yet (the autopilot writes it), is
    # accepted with its writing and sealed, as before.
    for name, body in (("good", BUG + SPEC_OK), ("none", BUG)):
        ran, sealed = accept_own(tmp_path / name, body)
        assert ran.output.get("accepted") == "true" and sealed, (name, ran.stdout, ran.stderr, ran.calls)


# --- the review's findings on #1209: the seal's time, dated answers, every seal path

ISSUE_BODY = BUG + SPEC_OK


def test_the_seal_time_survives_a_reaccept_of_the_same_prd(tmp_path):
    """The prompt's rule names when the PRD as it stands was first sealed,
    from the receipts: a re-acceptance of the unchanged PRD (a new seal with
    the same hash) keeps that time, so the answers given since stay after it."""
    seals = tmp_path / "seals"
    (seals / "issues" / "7").mkdir(parents=True)
    old = {"kind": "prd-seal", "issue": 7, "prd_sha256": "a" * 64, "at": "2026-12-01T10:00:00Z"}
    first = {"kind": "prd-seal", "issue": 7, "prd_sha256": "b" * 64, "at": "2026-12-10T10:00:00Z"}
    again = dict(first, at="2026-12-14T10:00:00Z")
    for s in (old, first, again):
        (seals / "issues" / "7" / f"prd-{s['at']}.json").write_text(json.dumps(s), encoding="utf-8")
    ran = run({"run": "NUMBER=7 python3 .dx-central/scripts/receipts.py sealed-at"}, tmp_path / "w", env={"RECEIPTS_FIXTURE": str(seals)})
    assert ran.code == 0 and ran.stdout.strip() == "2026-12-10T10:00:00Z", ran.stdout + ran.stderr
    # The prep step reads it from there, never from the last `accepted`.
    prep = step("autopilot.yml", "task", "prep")["run"]
    assert "receipts.py sealed-at" in prep and "export SEALED_AT" in prep


def test_the_specs_settled_answers_carry_their_time():
    ap = autopilot()
    said = [{"body": "Leave the version file out.", "createdAt": "2026-12-12T09:00:00Z", "author": {"login": "boss"}},
            {"body": "Add it after all.", "createdAt": "2026-12-14T11:58:00Z", "author": {"login": "boss"}}]
    text = ap.settled(said, {"boss"}, "")
    assert "boss (2026-12-12T09:00:00Z): Leave the version file out." in text and "boss (2026-12-14T11:58:00Z): Add it after all." in text
    prompt = ap.prompt_spec("o/r", 7, PRD, answered=text, sealed_at="2026-12-13T00:00:00Z")
    assert "sealed (at 2026-12-13T00:00:00Z) overrides the PRD" in prompt and "(2026-12-14T11:58:00Z)" in prompt


def test_every_seal_path_checks_the_spec_first(tmp_path):
    """A person's `accepted` (a re-acceptance included) seals through
    issue-accepted.yml: a Spec on the issue that fails G3 is not sealed,
    `accepted` comes off and the issue says what G3 needs; one that passes
    is sealed as before."""
    gh = ('case "$*" in\n'
          "  'api repos/o/r/issues/7/comments'*) echo '' ;;\n"
          "  *) : ;;\n"
          "esac\n")

    def seal(name, body):
        seals = tmp_path / name / "seals"
        seals.mkdir(parents=True)
        ran = run(step("issue-accepted.yml", "Seal the PRD and update the issue's board", "ready"), tmp_path / name, stubs={"gh": gh},
                  env={"BODY_TEXT": body, "NUMBER": "7", "ACCEPTED_BY": "boss", "GH_TOKEN": "t", "ISSUE_TYPE": "Bug",
                       "RECEIPTS_FIXTURE": str(seals), "DX_BOT_APP": "dilux-bot"})
        return ran, sorted(p.name for p in seals.rglob("prd-*.json"))

    ran, sealed = seal("bad", ISSUE_BODY.replace("- C2 → tests/test_loader.py::test_c2\n", ""))
    assert ran.code == 0, ran.stdout + ran.stderr
    assert sealed == [], "a Spec that fails G3 was sealed on acceptance"
    assert ["issue", "edit", "7", "--repo", "o/r", "--remove-label", "accepted"] in ran.of("gh"), ran.calls
    said = " ".join(" ".join(c) for c in ran.of("gh") if c[:2] == ["issue", "comment"])
    assert "G3" in said and "no test named for C2" in said, said
    ran, sealed = seal("good", ISSUE_BODY)
    assert ran.code == 0 and sealed, ran.stdout + ran.stderr
    assert not [c for c in ran.of("gh") if "--remove-label" in c and "accepted" in c], ran.calls


# --- review 2 of #1209 ---------------------------------------------------------

def stand_ins(scripts):
    """Files for .dx-central/scripts: each a stand-in that records its call
    and runs BODY (the real autopilot.py for `answers`)."""
    return {f".dx-central/scripts/{name}": HELPER.format(name=name, body=body) for name, body in scripts.items()}


def test_the_first_work_round_reads_the_answers_and_the_seal(tmp_path):
    """C1 for the draft job too: its `prompt work` reads the deciders'
    answers on the issue (ANSWERS) and when the PRD was sealed (SEALED_AT)."""
    comments = [{"body": ANSWER, "createdAt": "2026-12-14T11:58:00Z", "author": {"login": "boss"}}]
    gh = ('case "$*" in\n'
          f"  'issue view 7 '*'--json comments'*) echo '{json.dumps(comments)}' ;;\n"
          "  *) : ;;\n"
          "esac\n")
    scripts = ROOT / "scripts"
    files = stand_ins({
        "deciders.py": "print('boss')",
        "receipts.py": "print('2026-12-10T10:00:00Z') if sys.argv[1:] == ['sealed-at'] else None",
        "next-version.py": "",
        "autopilot.py": (
            "if sys.argv[1:] == ['answers']:\n"
            f"    import runpy; sys.path.insert(0, {str(scripts)!r}); runpy.run_path({str(scripts / 'autopilot.py')!r}, run_name='__main__')\n"
            "elif sys.argv[1:] == ['prompt', 'work']:\n"
            "    print('SEALED_AT=' + os.environ.get('SEALED_AT', ''))\n"
            "    print(open(os.environ['ANSWERS'], encoding='utf-8').read() if os.environ.get('ANSWERS') else 'no ANSWERS')"),
    })
    ran = run(step("autopilot.yml", "The work's task", "draft"), tmp_path, stubs={"gh": gh}, files=files, central=False,
              env={"NUMBER": "7", "PR": "8", "BRANCH": "feat/7-x", "LANE": "standard", "DEFAULT": "main"})
    assert ran.code == 0, ran.stdout + ran.stderr
    prompt = (tmp_path / "work" / ".dx-io" / "prompt.md").read_text(encoding="utf-8")
    assert "SEALED_AT=2026-12-10T10:00:00Z" in prompt and ANSWER in prompt and 'author="boss"' in prompt, prompt


def test_the_lanes_seal_says_what_g3_needs(tmp_path):
    """issue-repro.yml's lane seals (#1202): a Spec `seal-prd` refuses
    (exit 3) is said on the issue, and the lane does not start it."""
    work = tmp_path / "work" / ".dx-central"
    work.mkdir(parents=True)
    git(work, "init", "-q")
    git(work, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "base")
    refusal = json.dumps({"ok": False, "errors": ["### Spec: tests: no test named for C2"]})
    files = stand_ins({
        "repro-lane.py": "print(json.dumps({'run': 'u', 'scenario': 's'}))",
        "autonomy.py": "print('the lane accepts it')",
        "receipts.py": f"if sys.argv[1:] == ['seal-prd']:\n    print({refusal!r}); sys.exit(3)\nprint('')",
    })
    ran = run(step("issue-repro.yml", "Accept it by policy", "release-bug"), tmp_path, stubs={"gh": "echo ''"}, files=files, central=False,
              env={"NUMBER": "7", "RUN_URL": "u", "BT": "`"})
    assert ran.code == 0, ran.stdout + ran.stderr
    said = " ".join(" ".join(c) for c in ran.of("gh") if c[:2] == ["issue", "comment"])
    assert "does not pass G3" in said and "no test named for C2" in said, ran.calls
    assert "issue" not in ran.output and not [c for c in ran.calls if c[:2] == ["receipts.py", "board"]], ran.calls


def test_a_declined_patch_is_not_proposed_again_and_a_drop_is_said_once(tmp_path, monkeypatch):
    repo, both, only, _ = repository(tmp_path)
    (tmp_path / "w").mkdir()
    w = World(tmp_path / "w", monkeypatch, repo)
    # The same synced change dropped in two rounds is said once.
    assert w.patch(only) == 0 and w.patch(only) == 0
    assert len([b for b in w.posted if "dx-autopilot-workflows-synced" in b]) == 1, w.posted
    # A patch a decider declined in words (its sha256 on the board's
    # `workflows_declined`) is not proposed again; another one is.
    import hashlib
    kept = w.ap.drop_synced(both, (".github/workflows/plugin-checks.yml",))[0]
    w.ap.set_board("o/r", "8", "pr", workflows_declined={"by": "boss", "at": "t", "sha256": hashlib.sha256(kept.encode("utf-8")).hexdigest()})
    assert w.patch(both) == 0
    assert w.marked() == [] and "workflows" not in w.board(), w.posted
    other = kept.replace("echo 2", "echo 3")
    assert w.patch(other) == 0 and len(w.marked()) == 1
