"""The families the engine proposes, as a job of org-drift.yml (#1368 C4).

The proposal is one issue in the private repository of the list, `.families`;
its state is a hidden marker in that issue's body. Nothing writes
`families.yml` before a maintainer who decides accepts the proposal, and even
then only a pull request a person merges does: a proposal nobody accepted
leaves the list as it was, however many days pass."""
import base64
import importlib.util
import io
import json
import re
import urllib.error
import urllib.parse
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "family-proposal.py"
WORKFLOW = ROOT / ".github" / "workflows" / "org-drift.yml"
OWNER = "DiluxOne"
LIST = "version: 1\nfamilies:\n  old:\n    repos: [old-a, old-b]\n"


def proposal():
    assert SCRIPT.exists(), "scripts/family-proposal.py is missing"
    spec = importlib.util.spec_from_file_location("family_proposal_c4", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name in ("scan_cmd", "propose_cmd", "accept_cmd", "sections_cmd"):
        assert hasattr(mod, name), f"family-proposal.py has no {name}"
    return mod


def plugin(name, requires=""):
    head = f"<?php\n/*\n * Plugin Name: {name}\n * Description: The {name} plugin\n"
    if requires:
        head += f" * Requires Plugins: {requires}\n"
    return head + " */\n"


class World:
    """GitHub, as far as the job reads and writes it. Every request is kept
    in `log` as (method, path, body)."""

    def __init__(self):
        self.repos = {
            "core": {"sha": "c1", "files": {"core.php": plugin("core")}},
            "addon": {"sha": "a1", "files": {"addon.php": plugin("addon", "core")}},
        }
        self.files = {"main": {"families.yml": LIST}}
        self.issues = []
        self.comments = {}
        self.events = {}
        self.pulls = []
        self.log = []
        self.refuse_pulls = 0
        self.refuse_reads = {}
        self.refuse_branches = {}
        self.refuse_comments = 0
        self.refuse_patches = 0

    def issue(self, number):
        return next(i for i in self.issues if i["number"] == number)

    def opener(self, req, timeout=30):
        url = urllib.parse.urlsplit(req.full_url)
        path, query = url.path, dict(urllib.parse.parse_qsl(url.query))
        method = req.get_method()
        body = json.loads(req.data.decode()) if req.data else None
        self.log.append((method, path, body))

        def ok(data, status=200):
            out = io.BytesIO(json.dumps(data).encode())
            out.status = status
            out.headers = {}
            return out

        def error(code):
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(b"{}"))

        fam = f"/repos/{OWNER}/.families"
        if path == "/installation/repositories":
            if query.get("page", "1") != "1":
                return ok({"repositories": []})
            names = sorted(self.repos) + [".families"]
            return ok({"total_count": len(names), "repositories": [
                {"name": n, "default_branch": "main", "description": "", "archived": False, "private": n == ".families"} for n in names]})
        if path == fam and method == "GET":
            return ok({"default_branch": "main", "private": True})
        m = re.fullmatch(rf"/repos/{OWNER}/([^/]+)", path)
        if m and m.group(1) in self.repos and method == "GET":
            return ok({"default_branch": "main", "private": False})
        m = re.fullmatch(rf"/repos/{OWNER}/([^/]+)/branches/main", path)
        if m and m.group(1) in self.repos:
            if self.refuse_branches.get(m.group(1)):
                self.refuse_branches[m.group(1)] -= 1
                error(403)
            return ok({"commit": {"sha": self.repos[m.group(1)]["sha"]}})
        m = re.fullmatch(rf"{fam}/git/ref/heads/(.+)", path)
        if m:
            if m.group(1) not in self.files:
                error(404)
            return ok({"object": {"sha": "m1"}})
        m = re.fullmatch(rf"/repos/{OWNER}/([^/]+)/contents(?:/(.*))?", path)
        if m and m.group(1) in self.repos and method == "GET":
            if self.refuse_reads.get(m.group(1)):
                self.refuse_reads[m.group(1)] -= 1
                error(403)
            files = self.repos[m.group(1)]["files"]
            if not m.group(2):
                return ok([{"type": "file", "name": p, "path": p, "size": len(t)} for p, t in sorted(files.items())])
            if m.group(2) in files:
                return ok({"type": "file", "encoding": "base64", "content": base64.b64encode(files[m.group(2)].encode()).decode()})
            error(404)
        if path == f"{fam}/contents/families.yml":
            ref = query.get("ref", "main") if method == "GET" else (body or {}).get("branch", "main")
            if method == "GET":
                if "families.yml" not in self.files.get(ref, {}):
                    error(404)
                text = self.files[ref]["families.yml"]
                return ok({"type": "file", "sha": f"f-{ref}", "encoding": "base64", "content": base64.b64encode(text.encode()).decode()})
            if method == "PUT":
                if ref not in self.files:
                    error(422)
                self.files[ref]["families.yml"] = base64.b64decode(body["content"]).decode()
                return ok({"content": {}}, 201)
        if path == f"{fam}/git/refs" and method == "POST":
            name = body["ref"].removeprefix("refs/heads/")
            if name in self.files:
                error(422)
            self.files[name] = dict(self.files["main"])
            return ok({}, 201)
        if path == f"{fam}/pulls":
            if method == "POST" and self.refuse_pulls:
                self.refuse_pulls -= 1
                error(502)
            if method == "POST":
                self.pulls.append(body)
                return ok({"number": 100 + len(self.pulls), "html_url": "u"}, 201)
            _, _, head = query.get("head", "").rpartition(":")
            return ok([p for p in self.pulls if p["head"] == head])
        if path == f"{fam}/issues":
            if method == "POST":
                number = len(self.issues) + 1
                self.issues.append({"number": number, "title": body["title"], "body": body["body"], "state": "open",
                                    "state_reason": None, "labels": [], "user": {"login": "dilux-bot[bot]"}})
                return ok(self.issues[-1], 201)
            return ok(sorted(self.issues, key=lambda i: -i["number"]) if query.get("page", "1") == "1" else [])
        m = re.fullmatch(rf"{fam}/issues/(\d+)(/comments|/events|/labels/accepted)?", path)
        if m:
            number, tail = int(m.group(1)), m.group(2)
            if tail == "/comments":
                if method == "POST" and self.refuse_comments:
                    self.refuse_comments -= 1
                    error(502)
                if method == "POST":
                    self.comments.setdefault(number, []).append({"id": 9000 + len(self.log), "user": {"login": "dilux-bot[bot]"}, "body": body["body"]})
                    return ok({}, 201)
                return ok(self.comments.get(number, []) if query.get("page", "1") == "1" else [])
            if tail == "/events":
                return ok(self.events.get(number, []) if query.get("page", "1") == "1" else [])
            if tail == "/labels/accepted" and method == "DELETE":
                self.issue(number)["labels"] = [l for l in self.issue(number)["labels"] if l["name"] != "accepted"]
                return ok([])
            if method == "PATCH" and self.refuse_patches:
                self.refuse_patches -= 1
                error(502)
            if method == "PATCH":
                self.issue(number).update(body)
                return ok(self.issue(number))
            return ok(self.issue(number))
        error(500)

    def label(self, number, who):
        self.issue(number)["labels"].append({"name": "accepted"})
        self.events.setdefault(number, []).append({"event": "labeled", "label": {"name": "accepted"}, "actor": {"login": who}})

    def writes(self):
        """Every request that could change the list: its file, a branch, a
        pull request."""
        return [(m, p) for m, p, _ in self.log
                if m != "GET" and ("/contents/" in p or p.endswith("/git/refs") or p.endswith("/pulls"))]


def day(mod, world, tmp_path, n):
    """One daily run of the job: scan, (no model: nobody's words here),
    propose, accept, as the workflow's steps run them."""
    out = tmp_path / f"day{n}"
    out.mkdir()
    decides = lambda action, logins, number: {l for l in logins if l == "boss"}
    mod.scan_cmd(str(out), OWNER, "code", "list", opener=world.opener, decides=decides)
    mod.propose_cmd(str(out), OWNER, "list", opener=world.opener)
    return mod.accept_cmd(str(out), OWNER, "list", opener=world.opener, decides=decides)


def test_c4_a_proposal_nobody_accepted_leaves_families_yml_as_it_was(tmp_path):
    mod, world = proposal(), World()
    day(mod, world, tmp_path, 1)
    assert len(world.issues) == 1, "the proposal is one issue in .families"
    number = world.issues[0]["number"]
    assert "| addon | core |" in world.issues[0]["body"] and "requires" in world.issues[0]["body"]
    # Time passes: a new repository, a comment of someone who does not
    # decide, and their `accepted`, which is not an acceptance.
    world.repos["extra"] = {"sha": "e1", "files": {"extra.php": plugin("extra", "core")}}
    day(mod, world, tmp_path, 2)
    world.comments.setdefault(number, []).append({"id": 5, "user": {"login": "someone"}, "body": "accept it all"})
    world.label(number, "someone")
    for n in range(3, 8):
        day(mod, world, tmp_path, n)
    assert world.files["main"]["families.yml"] == LIST
    assert world.writes() == [], world.writes()
    assert world.pulls == []
    assert len(world.issues) == 1, "the same proposal issue, updated"
    assert "accepted" not in [l["name"] for l in world.issues[0]["labels"]], "a non-decider's label comes off"


def test_c4_only_a_deciders_acceptance_opens_a_pull_request_and_main_stays(tmp_path):
    mod, world = proposal(), World()
    day(mod, world, tmp_path, 1)
    world.label(world.issues[0]["number"], "boss")
    day(mod, world, tmp_path, 2)
    day(mod, world, tmp_path, 3)
    assert len(world.pulls) == 1, "one pull request, never two for the same proposal"
    head = world.pulls[0]["head"]
    assert head != "main" and world.pulls[0]["base"] == "main"
    assert world.files["main"]["families.yml"] == LIST, "main changes only when a person merges"
    written = world.files[head]["families.yml"]
    assert re.search(r"(?m)^  addon:\n    repos: \[addon, core\]$", written), written
    # Every write went to the pull request's branch, never main.
    for method, path, body in world.log:
        if method == "PUT":
            assert body.get("branch") == head, (path, body)


def test_an_acceptance_cut_half_way_is_finished_on_the_next_run(tmp_path):
    mod, world = proposal(), World()
    day(mod, world, tmp_path, 1)
    world.label(world.issues[0]["number"], "boss")
    world.refuse_pulls = 1
    try:
        day(mod, world, tmp_path, 2)
    except Exception:
        pass
    assert world.pulls == [] and len(world.files) == 2, "the branch is left, with no pull request"
    day(mod, world, tmp_path, 3)
    assert len(world.pulls) == 1
    assert world.files["main"]["families.yml"] == LIST


def sections_after_merge(mod, world):
    """The sections step once a person merged the pull request: the
    repositories it sent a section to."""
    sent = []

    def change(repo, default, wanted, *rest, **kw):
        sent.append(repo["name"])
        return "1", "u"
    head = world.pulls[0]["head"]
    world.files["main"]["families.yml"] = world.files[head]["families.yml"]
    mod.sections_cmd(OWNER, "sync", opener=world.opener, change=change)
    return sorted(sent)


def test_an_acceptance_cut_after_the_pull_request_still_sends_the_sections(tmp_path):
    """The review of #1600: the acceptance's state was written last, so a
    run cut after the pull request never recorded it and the sections were
    never sent. The comment after the pull request fails here; the next run
    finishes it, and the merged list sends the sections."""
    mod, world = proposal(), World()
    day(mod, world, tmp_path, 1)
    world.label(world.issues[0]["number"], "boss")
    world.refuse_comments = 1
    try:
        day(mod, world, tmp_path, 2)
    except Exception:
        pass
    assert len(world.pulls) == 1, "the pull request was opened before the cut"
    day(mod, world, tmp_path, 3)
    assert len(world.pulls) == 1
    assert sections_after_merge(mod, world) == ["addon", "core"]


def test_an_acceptance_whose_state_write_fails_is_finished_on_the_next_run(tmp_path):
    mod, world = proposal(), World()
    day(mod, world, tmp_path, 1)
    world.label(world.issues[0]["number"], "boss")
    world.refuse_patches = 1
    try:
        day(mod, world, tmp_path, 2)
    except Exception:
        pass
    day(mod, world, tmp_path, 3)
    assert len(world.pulls) == 1
    assert sections_after_merge(mod, world) == ["addon", "core"]


def test_a_failed_read_is_not_recorded_as_no_evidence(tmp_path):
    """The review of #1600: a refused read (a rate limit) was stored as an
    empty repository at its sha, and never read again until its next
    commit. Here it is read again the next day, and the family is found."""
    mod, world = proposal(), World()
    world.refuse_reads["addon"] = 1
    day(mod, world, tmp_path, 1)
    day(mod, world, tmp_path, 2)
    body = world.issues[0]["body"]
    assert "| addon | core |" in body and "requires" in body, body


def test_a_repository_already_declaring_its_family_closes_the_proposal(tmp_path):
    """Every member already has its section: nothing to open, and the
    proposal is done (closed), not read again every day."""
    mod, world = proposal(), World()
    for r in ("core", "addon"):
        world.repos[r]["files"]["AGENTS.md"] = "# AGENTS.md\n\n## Repo family\n\nIt is one.\n"
    day(mod, world, tmp_path, 1)
    world.label(world.issues[0]["number"], "boss")
    day(mod, world, tmp_path, 2)
    assert sections_after_merge(mod, world) == []
    assert world.issues[0]["state"] == "closed"


def test_once_merged_each_repository_of_a_family_gets_its_own_section(tmp_path):
    """The Spec's step 4: once a person merged the accepted list, each
    repository of a family gets one pull request of its own `## Repo family`
    section, which names no other repository; never before the merge, and
    never twice."""
    mod, world = proposal(), World()
    world.repos["core"]["files"]["core.php"] += "do_action('core_ready');\n"
    world.repos["addon"]["files"]["addon.php"] += "add_action('core_ready', 'go');\n"
    world.repos["alone"] = {"sha": "l1", "files": {"AGENTS.md": "# AGENTS.md\n"}}
    day(mod, world, tmp_path, 1)
    world.label(world.issues[0]["number"], "boss")
    day(mod, world, tmp_path, 2)
    sent = []

    def change(repo, default, wanted, title, body, branch_form, pr_title, pr_body, message_form, mode=None):
        sent.append((repo["name"], wanted, title, body))
        return "1", "u"
    assert mod.sections_cmd(OWNER, "sync", opener=world.opener, change=change) == "waiting"
    assert sent == [], "nothing before a person merges the list"
    head = world.pulls[0]["head"]
    world.files["main"]["families.yml"] = world.files[head]["families.yml"]
    mod.sections_cmd(OWNER, "sync", opener=world.opener, change=change)
    assert sorted(r for r, *_ in sent) == ["addon", "core"], sent
    for repo, wanted, title, body in sent:
        text = wanted["AGENTS.md"]
        assert "## Repo family" in text
        other = "core" if repo == "addon" else "addon"
        assert other not in text.replace("core_ready", ""), (repo, text)
        assert "### Acceptance criteria" in body
    assert "`core_ready`" in dict((r, w["AGENTS.md"]) for r, w, *_ in sent)["core"]
    mod.sections_cmd(OWNER, "sync", opener=world.opener, change=change)
    assert len(sent) == 2, "one pull request per repository, never a second"
    assert world.files["main"]["families.yml"] == world.files[head]["families.yml"]


def job():
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert "family-proposal" in data["jobs"], "org-drift.yml has no `family-proposal` job"
    return data["jobs"]["family-proposal"]


def test_c4_the_job_runs_beside_the_list_check_on_main_under_the_guard():
    j = job()
    assert j["needs"] == "drift"
    assert "needs.drift.outputs.go == 'true'" in j["if"] and "github.ref == 'refs/heads/main'" in j["if"]
    runs = "\n".join(s.get("run", "") for s in j["steps"])
    for sub in ("scan", "propose", "accept"):
        assert f"family-proposal.py {sub}" in runs, sub
    for step in j["steps"]:
        # The Claude token's chooser (#1400) is this checkout's own action.
        if "uses" in step and step["uses"] != "./.github/actions/claude-token":
            assert re.search(r"@[0-9a-f]{40}$", step["uses"]), step["uses"]


def test_c4_the_tokens_are_the_maintainers_option_a():
    tokens = [s for s in job()["steps"] if "create-github-app-token" in s.get("uses", "")]
    perms = {s["id"]: {k: v for k, v in s["with"].items() if k.startswith("permission-")} for s in tokens}
    repos = {s["id"]: s["with"].get("repositories") for s in tokens}
    assert len(tokens) == 2, perms
    code = next(i for i, p in perms.items() if "permission-pull-requests" not in p)
    write = next(i for i in perms if i != code)
    # Code, read-only, every repository, naming none in the public log.
    assert perms[code] == {"permission-contents": "read", "permission-metadata": "read"}
    assert repos[code] is None
    # Writes, on the list's repository alone.
    assert repos[write] == ".families"
    for k in ("permission-contents", "permission-pull-requests", "permission-issues"):
        assert perms[write][k] == "write", perms[write]


def test_c4_the_models_secret_is_in_the_choosers_step_alone():
    """#1400: the chooser's step alone names the secrets, right before the
    answer's step, which gets the one token chosen; both on the same words."""
    steps = job()["steps"]
    holding = [s.get("name") for s in steps if "secrets.CLAUDE_CODE_OAUTH_TOKEN" in json.dumps(s) or "secrets.ANTHROPIC_API_KEY" in json.dumps(s)]
    assert len(holding) == 1, holding
    at = next(i for i, s in enumerate(steps) if s.get("name") == holding[0])
    chooser, model = steps[at], steps[at + 1]
    assert chooser["uses"] == "./.github/actions/claude-token" and "claude-code-action" in model["uses"]
    assert model["with"]["claude_code_oauth_token"] == f"${{{{ steps.{chooser['id']}.outputs.token }}}}"
    for s in (chooser, model):
        assert "steps.scan.outputs.ask == 'true'" in s["if"], "no model without a decider's new words"
    assert "--max-budget-usd" in model["with"]["claude_args"]


def test_c4_nothing_about_the_repositories_prints_in_the_public_log():
    for step in job()["steps"]:
        run = step.get("run", "")
        if "family-proposal.py" in run and "--test" not in run:
            # stdout and stderr of the script go to files, read only by the
            # step that writes them into the private issue.
            for line in run.splitlines():
                if "family-proposal.py" in line:
                    assert ">" in line and "2>" in line, line


def test_the_sections_go_through_the_sync_token_and_print_nothing():
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = [s for s in data["jobs"]["drift"]["steps"] if "family-proposal.py sections" in s.get("run", "")]
    assert len(steps) == 1, "the drift job has no step for the family sections"
    step = steps[0]
    assert step["env"]["GH_TOKEN"] == "${{ steps.sync.outputs.token }}"
    assert "github.ref == 'refs/heads/main'" in step["if"]
    assert "family-proposal.py sections >/dev/null 2>&1" in step["run"]


def test_the_model_writes_its_answer_file_alone_and_runs_no_script():
    """The review of #1600: the model step's `Write` reached the whole
    checkout, and the steps after it ran the checkout's scripts with the
    `.families` write token. Its tools are limited to its two files, and
    every step runs the script from a read-only copy made before it. The
    DIR is absolute, so `/${{ env.DIR }}` is Claude Code's `//abs/path`."""
    steps = job()["steps"]
    model = next(s for s in steps if "claude-code-action" in s.get("uses", ""))
    args = model["with"]["claude_args"]
    tools = re.search(r'--allowedTools "([^"]*)"', args).group(1).split(",")
    for tool in tools:
        assert re.fullmatch(r"(Read|Write|Edit)\(/\$\{\{ env\.DIR \}\}/(ask\.md|edits\.json)\)", tool), tool
    assert any(t.startswith("Read(") and "ask.md" in t for t in tools)
    assert all("edits.json" in t for t in tools if not t.startswith("Read("))
    names = [s.get("name") for s in steps]
    copy = next(i for i, s in enumerate(steps) if "git archive" in s.get("run", ""))
    assert "chmod -R a-w" in steps[copy]["run"]
    assert copy < names.index(model["name"])
    for step in steps:
        for line in step.get("run", "").splitlines():
            if "family-proposal.py" in line:
                assert '"$RUNNER_TEMP"/dx-family-proposal-code/scripts/family-proposal.py' in line, line
            assert "policy/autonomy.yml" not in line or "dx-family-proposal-code" in line, line


def test_c4_the_budget_is_in_policy():
    pol = yaml.safe_load((ROOT / "policy" / "autonomy.yml").read_text(encoding="utf-8"))
    assert isinstance(pol["budgets-usd"].get("families-proposal"), (int, float))


def test_a_failed_branch_lookup_is_not_recorded_as_no_evidence(tmp_path):
    """The review of #1600: a refused lookup of a repository's default
    branch (a rate limit) was taken for an empty repository, its evidence
    dropped, the table redrawn and a pending `accepted` taken off. Here the
    table, its fingerprint and the label stay, the repository is named as
    unread, and the next day it is read again as it was."""
    mod, world = proposal(), World()
    day(mod, world, tmp_path, 1)
    number = world.issues[0]["number"]
    before = world.issues[0]["body"]
    table = mod.STATE_RE.sub("", before)
    proposed = mod.state_of(before)["proposed"]
    world.label(number, "boss")
    world.refuse_branches["addon"] = 1
    day(mod, world, tmp_path, 2)
    after = world.issues[0]["body"]
    assert mod.STATE_RE.sub("", after) == table, after
    state = mod.state_of(after)
    assert state["proposed"] == proposed
    assert state["repos"]["addon"]["sha"] == "a1" and state["repos"]["addon"]["facts"], state["repos"]["addon"]
    assert {"name": "accepted"} in world.issue(number)["labels"]
    said = [c["body"] for c in world.comments.get(number, [])]
    assert any("could not be read" in b and "addon" in b for b in said), said
    assert not any("redrawn" in b for b in said), said
    assert len(world.pulls) == 1, "the pending acceptance went on"
    day(mod, world, tmp_path, 3)
    assert mod.state_of(world.issues[0]["body"])["proposed"] == proposed
    assert len(world.pulls) == 1


def test_a_new_proposal_after_a_finished_round_waits_for_its_own_acceptance(tmp_path):
    """The review of #1600: a new proposal, opened after a round was
    accepted, merged and closed, carried the old `accepted` in its state, and
    the next sections run closed it as completed with no decision. Here a
    new repository after a finished round is proposed, and the proposal
    stays open, with no acceptance, however many days pass."""
    mod, world = proposal(), World()
    day(mod, world, tmp_path, 1)
    world.label(world.issues[0]["number"], "boss")
    day(mod, world, tmp_path, 2)
    assert sections_after_merge(mod, world) == ["addon", "core"]
    assert world.issues[0]["state"] == "closed", "the first round is done"
    world.repos["extra"] = {"sha": "e1", "files": {"extra.php": plugin("extra", "core")}}
    for n in (3, 4):
        day(mod, world, tmp_path, n)
        mod.sections_cmd(OWNER, "sync", opener=world.opener, change=lambda *a, **k: ("1", "u"))
    assert len(world.issues) == 2, "one new proposal for the new repository"
    new = world.issues[1]
    assert new["state"] == "open", "nobody accepted the new proposal: it stays open"
    state = mod.state_of(new["body"])
    assert "accepted" not in state and "sections" not in state, state
    assert "| extra |" in new["body"] or "extra" in new["body"]
    assert len(world.pulls) == 1, "no pull request without a new acceptance"


def test_an_unread_repository_is_named_in_the_private_issue(tmp_path):
    """The review of #1600: a repository whose read was refused was named
    only in the job's stderr, which reaches the private issue on a failed
    run alone, and `scan` does not fail for it. Here it is named in a
    comment of the proposal issue in `.families`."""
    mod, world = proposal(), World()
    world.refuse_reads["addon"] = 1
    day(mod, world, tmp_path, 1)
    said = [c["body"] for c in world.comments.get(world.issues[0]["number"], [])]
    assert any("could not be read" in b and "addon" in b for b in said), said
    day(mod, world, tmp_path, 2)
    said2 = [c["body"] for c in world.comments.get(world.issues[0]["number"], [])]
    assert len([b for b in said2 if "could not be read" in b]) == 1, "a read that worked names nothing"
