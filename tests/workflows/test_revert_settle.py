"""#1381: a revert that is only proposed holds nothing back. Gate G8
(scripts/revert.py) used to reopen the issue of the merge it reverts as soon
as it proposed the revert, so every issue that depends on it waited (#1347)
for a revert nobody had accepted yet. The issue now stays closed, with a
comment that links the revert, and reopens once the revert merges; a revert
closed without merging closes its Bug issue as not planned and takes
`reverted` off the original pull request; and a revert turned down is not
proposed again. Runs `act` and `scan` with GitHub stood in, the way
test_revert_infra.py does, and a local repository in place of the clone."""
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = "DiluxOne/x"
RUN_URL = "https://github.com/DiluxOne/x/actions/runs/4"
PR_URL = "https://github.com/DiluxOne/x/pull/12"
REVERT_URL = "https://github.com/DiluxOne/x/pull/41"


def load():
    spec = importlib.util.spec_from_file_location("revert_1381", ROOT / "scripts" / "revert.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Hub:
    """GitHub, stood in: the issues and pull requests of DiluxOne/x, and
    every gh call `act` and `scan` make."""

    def __init__(self, mod, merge):
        self.mod, self.merge, self.calls = mod, merge, []
        bot = mod.BOT
        # Issue 9: what #12 closed. Issue 30 depends on it (#1347).
        self.issues = {9: {"number": 9, "state": "closed", "state_reason": "completed", "user": "someone", "labels": [],
                           "body": "The feature.", "comments": [], "pr": False},
                       30: {"number": 30, "state": "open", "state_reason": None, "user": "someone", "labels": [],
                            "body": "Depends on #9.", "comments": [], "pr": False}}
        self.pulls = {12: {"number": 12, "title": "fix(sync): retry once", "html_url": PR_URL, "labels": [], "user": "someone",
                           "head_ref": "fix/9-retry", "state": "closed", "merged_at": "t", "closes": [9]}}
        self.bot = bot
        self.next = 40

    # --- what the tests set up -------------------------------------------
    def revert_opened(self, merged=None):
        """The state the engine leaves once it proposed the revert of #12:
        Bug issue #40, revert pull request #41 (open, merged or closed)."""
        self.issues[40] = {"number": 40, "state": "open", "state_reason": None, "user": self.bot, "labels": ["revert"],
                           "body": self.mod.issue_body(self.item()), "comments": [], "pr": False}
        self.pulls[12]["labels"].append("reverted")
        state = "open" if merged is None else "closed"
        self.pulls[41] = {"number": 41, "title": "revert: fix(sync): retry once", "html_url": REVERT_URL, "labels": ["revert"],
                          "user": self.bot, "head_ref": "revert/40-fix-sync-retry-once", "state": state,
                          "merged_at": "t" if merged else None, "body": self.mod.pr_body(self.item(), 40), "closes": [40]}
        if merged:
            self.issues[40].update(state="closed", state_reason="completed")

    def item(self):
        return {"repo": REPO, "sha": self.merge, "run_url": RUN_URL, "workflow": "Checks", "failed": ["checks / PHP 8.3"],
                "pr": 12, "pr_title": "fix(sync): retry once", "pr_url": PR_URL, "default": "main", "private": False}

    # --- the API -----------------------------------------------------------
    def issue_json(self, n):
        i = self.issues.get(n)
        if i is None:
            p = self.pulls[n]
            return {"number": n, "state": p["state"], "user": {"login": p["user"]}, "labels": [{"name": l} for l in p["labels"]],
                    "body": p.get("body", ""), "pull_request": {"merged_at": p["merged_at"]}}
        return {"number": n, "state": i["state"], "state_reason": i["state_reason"], "user": {"login": i["user"]},
                "labels": [{"name": l} for l in i["labels"]], "body": i["body"]}

    def api(self, path, *args):
        self.calls.append(("api", path))
        if path == "repositories/7":
            return {"full_name": REPO, "name": "x", "default_branch": "main", "private": False, "id": 7}
        if path == f"repos/{REPO}/actions/runs/4":
            return {"id": 4, "status": "completed", "conclusion": "failure", "run_attempt": 2, "head_sha": self.merge,
                    "html_url": RUN_URL, "name": "Checks", "workflow_id": 99}
        if path.startswith(f"repos/{REPO}/actions/workflows/99/runs"):
            return {"workflow_runs": [{"conclusion": "failure"}]}
        m = re.match(rf"repos/{REPO}/pulls/(\d+)$", path)
        if m:
            p = self.pulls[int(m.group(1))]
            return {"number": p["number"], "title": p["title"], "html_url": p["html_url"], "state": p["state"],
                    "merged_at": p["merged_at"], "merged": bool(p["merged_at"]), "user": {"login": p["user"]},
                    "head": {"ref": p["head_ref"], "sha": "h"}, "body": p.get("body", ""),
                    "labels": [{"name": l} for l in p["labels"]]}
        m = re.match(rf"repos/{REPO}/issues/(\d+)$", path)
        if m:
            return self.issue_json(int(m.group(1)))
        if path == f"repos/{REPO}/commits/{self.merge}":
            return {"parents": [{"sha": "p"}]}
        m = re.match(rf"repos/{REPO}/labels/([^/]+)$", path)
        if m:
            return {"name": m.group(1)}
        raise AssertionError(f"unexpected api {path}")

    def api_lines(self, path, jq):
        self.calls.append(("lines", path))
        if "/jobs" in path:
            return ['"checks / PHP 8.3"']
        if f"repos/{REPO}/issues?" in path:
            assert "state=all" in path and "labels=revert" in path and f"creator={self.bot}" in path
            out = []
            for n in sorted(set(self.issues) | set(self.pulls)):
                if n in self.issues and "revert" in self.issues[n]["labels"] and self.issues[n]["user"] == self.bot:
                    out.append(self.issue_json(n))
                elif n not in self.issues and "revert" in self.pulls[n]["labels"] and self.pulls[n]["user"] == self.bot:
                    out.append(self.issue_json(n))
            if "pull_request == null" in jq:  # issue_for's reading
                return [json.dumps({"number": i["number"], "body": i["body"]}) for i in out if "pull_request" not in i]
            return [json.dumps(i) for i in out]
        m = re.match(rf"repos/{REPO}/issues/(\d+)/comments", path)
        if m:
            return [json.dumps(c["body"]) for c in self.issues[int(m.group(1))]["comments"] if c["user"] == self.bot]
        if f"repos/{REPO}/commits/" in path:
            return list(getattr(self, "files", ["src/a.txt"]))
        return []

    def gh(self, *args, input_text=None):
        self.calls.append(("gh",) + tuple(args))
        a = list(args)
        if a[:2] == ["issue", "create"]:
            n = self.next
            self.next += 2
            self.issues[n] = {"number": n, "state": "open", "state_reason": None, "user": self.bot, "labels": ["revert"],
                              "body": open(a[a.index("--body-file") + 1], encoding="utf-8").read(), "comments": [], "pr": False}
            return f"https://github.com/{REPO}/issues/{n}\n"
        if a[:2] == ["pr", "create"]:
            n = self.next - 1
            self.pulls[n] = {"number": n, "title": a[a.index("--title") + 1], "html_url": f"https://github.com/{REPO}/pull/{n}",
                             "labels": ["revert"], "user": self.bot, "head_ref": a[a.index("--head") + 1], "state": "open",
                             "merged_at": None, "body": open(a[a.index("--body-file") + 1], encoding="utf-8").read(), "closes": []}
            return f"https://github.com/{REPO}/pull/{n}\n"
        if a[:2] == ["pr", "edit"]:
            p = self.pulls[int(a[2])]
            if "--add-label" in a:
                p["labels"].append(a[a.index("--add-label") + 1])
            if "--remove-label" in a:
                p["labels"] = [l for l in p["labels"] if l != a[a.index("--remove-label") + 1]]
            return ""
        if a[:2] == ["pr", "view"]:
            return json.dumps({"closingIssuesReferences": [{"number": n} for n in self.pulls[int(a[2])]["closes"]]})
        if a[:2] == ["issue", "comment"]:
            self.issues[int(a[2])]["comments"].append({"user": self.bot, "body": a[a.index("--body") + 1]})
            return ""
        if a[:2] == ["issue", "reopen"]:
            i = self.issues[int(a[2])]
            i.update(state="open", state_reason="reopened")
            if "--comment" in a:
                i["comments"].append({"user": self.bot, "body": a[a.index("--comment") + 1]})
            return ""
        if a[:2] == ["issue", "close"]:
            i = self.issues[int(a[2])]
            reason = a[a.index("--reason") + 1] if "--reason" in a else "completed"
            i.update(state="closed", state_reason="not_planned" if reason == "not planned" else "completed")
            if "--comment" in a:
                i["comments"].append({"user": self.bot, "body": a[a.index("--comment") + 1]})
            return ""
        if a[:3] == ["api", "-X", "PATCH"]:
            return "{}"
        raise AssertionError(f"unexpected gh {args}")

    def calls_of(self, *head):
        return [c for c in self.calls if c[0] == "gh" and c[1:1 + len(head)] == head]


@pytest.fixture
def hub(monkeypatch, tmp_path):
    """A local repository whose last commit is #12's merge, and GitHub
    stood in around it."""
    src = tmp_path / "DiluxOne" / "x"
    (src / "src").mkdir(parents=True)

    def sh(*a):
        return subprocess.run(["git", "-C", str(src)] + list(a), capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "init", "-q", "-b", "main", str(src)], check=True)
    sh("config", "user.name", "t")
    sh("config", "user.email", "t@example.com")
    (src / "src" / "a.txt").write_text("one\n")
    sh("add", "-A")
    sh("commit", "-q", "-m", "first")
    (src / "src" / "a.txt").write_text("two\n")
    sh("commit", "-q", "-am", "fix(sync): retry once (#12)")
    merge = sh("rev-parse", "HEAD")
    sh("switch", "-q", "-c", "elsewhere")
    mod = load()
    h = Hub(mod, merge)
    h.src, h.sh = src, sh
    monkeypatch.setattr(mod, "api", h.api)
    monkeypatch.setattr(mod, "api_lines", h.api_lines)
    monkeypatch.setattr(mod, "gh", h.gh)
    monkeypatch.setattr(mod, "GIT_BASE", str(tmp_path) + os.sep)

    def push(repo, work, name, env):
        mod.run_git(["-C", work, "push", "-q", "origin", f"HEAD:refs/heads/{name}"], env)
    monkeypatch.setattr(mod, "push_branch", push)
    monkeypatch.setenv("GH_TOKEN", "t")
    monkeypatch.setenv("DX_AUTOPILOT", "")
    return h


def act(monkeypatch, hub, item):
    monkeypatch.setenv("ITEM", json.dumps(item))
    assert hub.mod.act() == 0


def propose(monkeypatch, hub):
    act(monkeypatch, hub, {"kind": "revert", "repo_id": 7, "run_id": 4, "pr": 12})


def test_c1_the_issue_stays_closed_and_says_where_the_revert_is(monkeypatch, hub):
    propose(monkeypatch, hub)
    # The revert is proposed: Bug issue #40, revert pull request #41, #12 labelled.
    assert 41 in hub.pulls and "reverted" in hub.pulls[12]["labels"]
    # The issue #12 closed is not reopened...
    assert hub.calls_of("issue", "reopen") == []
    assert hub.issues[9]["state"] == "closed"
    # ...and says where the revert is, and that it reopens once it merges.
    said = [c["body"] for c in hub.issues[9]["comments"]]
    assert len(said) == 1
    assert REVERT_URL in said[0] and "reopens once" in said[0]


def scan(monkeypatch, hub, tmp_path, runs=()):
    """`revert.py scan` over DiluxOne/x, whose default branch is green (or
    has RUNS): the plan it writes."""
    api, lines = hub.api, hub.api_lines
    monkeypatch.setattr(hub.mod, "api", lambda path, *a: {"workflow_runs": list(runs)} if "/actions/runs?" in path else api(path, *a))
    monkeypatch.setattr(hub.mod, "api_lines", lambda path, jq: (
        [json.dumps({"full_name": REPO, "name": "x", "id": 7, "private": False, "default_branch": "main"})]
        if path.startswith("installation/repositories") else lines(path, jq)))
    monkeypatch.setattr(hub.mod, "repo_policy", lambda repo, default: {"autopilot": True})
    out = tmp_path / "out"
    out.write_text("")
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("DX_AUTOPILOT", "on")
    try:
        assert hub.mod.scan() == 0
    finally:
        monkeypatch.setattr(hub.mod, "api", api)
        monkeypatch.setattr(hub.mod, "api_lines", lines)
    monkeypatch.setenv("DX_AUTOPILOT", "")
    return json.loads(next(l for l in out.read_text().splitlines() if l.startswith("plan="))[len("plan="):])


def test_c2_the_issue_reopens_once_the_revert_merges(monkeypatch, hub, tmp_path):
    hub.revert_opened(merged=True)
    plan = scan(monkeypatch, hub, tmp_path)
    assert plan == [{"kind": "settle", "repo_id": 7, "issue": 40}]
    act(monkeypatch, hub, plan[0])
    assert hub.issues[9]["state"] == "open"
    assert len(hub.calls_of("issue", "reopen", "9")) == 1
    assert REVERT_URL in hub.issues[9]["comments"][-1]["body"]
    # Settled: the next sweep plans nothing, and nothing reopens twice.
    assert scan(monkeypatch, hub, tmp_path) == []
    act(monkeypatch, hub, plan[0])
    assert len(hub.calls_of("issue", "reopen", "9")) == 1


def test_c2_a_revert_still_open_settles_nothing(monkeypatch, hub, tmp_path):
    hub.revert_opened()
    assert scan(monkeypatch, hub, tmp_path) == []
    assert hub.issues[9]["state"] == "closed"


def test_c2_a_merge_a_person_reverts_by_hand_reopens_the_issue(monkeypatch, hub, tmp_path):
    hub.revert_opened()
    del hub.pulls[41]
    hub.pulls[12]["labels"].remove("reverted")
    # The Bug issue a person closes as completed: they reverted it by hand.
    hub.issues[40].update(state="closed", state_reason="completed")
    plan = scan(monkeypatch, hub, tmp_path)
    assert plan == [{"kind": "settle", "repo_id": 7, "issue": 40}]
    act(monkeypatch, hub, plan[0])
    assert hub.issues[9]["state"] == "open"
    assert scan(monkeypatch, hub, tmp_path) == []


def test_c2_a_merged_revert_whose_original_lost_reverted_is_settled_once(monkeypatch, hub, tmp_path):
    """The tampering guard refuses the reopen; the refusal is a decision,
    recorded with the marker, not a no-op the next sweep plans again."""
    hub.revert_opened(merged=True)
    hub.pulls[12]["labels"].remove("reverted")
    plan = scan(monkeypatch, hub, tmp_path)
    assert plan == [{"kind": "settle", "repo_id": 7, "issue": 40}]
    act(monkeypatch, hub, plan[0])
    assert hub.calls_of("issue", "reopen") == []
    said = hub.issues[40]["comments"][-1]["body"]
    assert said.startswith(hub.mod.SETTLED) and "not labelled `reverted`" in said and "#9" in said
    assert scan(monkeypatch, hub, tmp_path) == []


def test_c2_a_bug_issue_with_no_original_is_settled_once(monkeypatch, hub, tmp_path):
    hub.revert_opened(merged=True)
    hub.issues[40]["body"] = re.sub(r"\*\*Original pull request:\*\*", "Original:", hub.issues[40]["body"])
    plan = scan(monkeypatch, hub, tmp_path)
    assert plan == [{"kind": "settle", "repo_id": 7, "issue": 40}]
    act(monkeypatch, hub, plan[0])
    assert hub.calls_of("issue", "reopen") == []
    assert hub.issues[40]["comments"][-1]["body"].startswith(hub.mod.SETTLED)
    assert scan(monkeypatch, hub, tmp_path) == []


def test_c2_the_settle_decision(hub):
    settle = getattr(hub.mod, "settle", None)
    assert callable(settle), "revert.py has no settle (#1381)"
    issue = {"number": 40, "state": "closed", "state_reason": "completed", "settled": False}
    merged = {"number": 41, "state": "closed", "merged": True}
    closed = {"number": 41, "state": "closed", "merged": False}
    assert settle(issue, merged) == "reopen"
    assert settle(issue, closed) == "turned-down"
    assert settle({**issue, "state": "open", "state_reason": None}, {**closed, "state": "open"}) == "none"
    assert settle(issue, None) == "reopen"
    assert settle({**issue, "state_reason": "not_planned"}, None) == "turned-down"
    assert settle({**issue, "state": "open"}, None) == "none"
    assert settle({**issue, "settled": True}, merged) == "none"


def test_c2_a_bug_issue_from_before_1381_is_never_settled(monkeypatch, hub, tmp_path):
    # Its issues were reopened when the revert was proposed: reopening them
    # again now would undo a fix made since.
    hub.revert_opened(merged=True)
    hub.issues[40]["body"] = re.sub(r"<!--[^>]*-->\n?", "", hub.issues[40]["body"])
    assert scan(monkeypatch, hub, tmp_path) == []


def test_c3_a_revert_closed_without_merging_is_turned_down(monkeypatch, hub, tmp_path):
    hub.revert_opened(merged=False)
    plan = scan(monkeypatch, hub, tmp_path)
    assert plan == [{"kind": "settle", "repo_id": 7, "issue": 40}]
    act(monkeypatch, hub, plan[0])
    # The Bug issue closes as not planned...
    closes = hub.calls_of("issue", "close", "40")
    assert len(closes) == 1 and "not planned" in closes[0]
    assert (hub.issues[40]["state"], hub.issues[40]["state_reason"]) == ("closed", "not_planned")
    # ...`reverted` comes off the original, and nothing reopens.
    assert any("--remove-label" in c and "reverted" in c for c in hub.calls_of("pr", "edit", "12"))
    assert "reverted" not in hub.pulls[12]["labels"]
    assert hub.calls_of("issue", "reopen") == []
    assert hub.issues[9]["state"] == "closed"
    # Settled once.
    assert scan(monkeypatch, hub, tmp_path) == []


def test_c3_a_bug_issue_closed_as_not_planned_is_turned_down(monkeypatch, hub, tmp_path):
    hub.revert_opened()
    del hub.pulls[41]
    hub.issues[40].update(state="closed", state_reason="not_planned")
    plan = scan(monkeypatch, hub, tmp_path)
    assert plan == [{"kind": "settle", "repo_id": 7, "issue": 40}]
    act(monkeypatch, hub, plan[0])
    assert hub.calls_of("issue", "close") == []  # already closed as not planned
    assert "reverted" not in hub.pulls[12]["labels"]
    assert hub.calls_of("issue", "reopen") == []
    assert scan(monkeypatch, hub, tmp_path) == []


def waits_on(hub, number):
    """The open issues NUMBER waits on, as the autopilot reads them (#1347):
    issue 30 depends on #9 through GitHub's `blocked_by` link."""
    linked = [{"number": 9, "state": hub.issues[9]["state"]}] if number == 30 else []
    return hub.mod.autopilot.open_blockers(linked, "<!-- dx-depends: #9 -->", lambda n: hub.issues[n]["state"])


@pytest.mark.parametrize("way", ["pull request", "does not revert cleanly", "workflow files"])
def test_c4_nothing_that_depends_on_it_waits_while_the_revert_is_proposed(monkeypatch, hub, way):
    if way == "does not revert cleanly":
        hub.sh("switch", "-q", "main")
        (hub.src / "src" / "a.txt").write_text("three\n")
        hub.sh("commit", "-q", "-am", "later")
        hub.sh("switch", "-q", "elsewhere")
    if way == "workflow files":
        hub.files = ["src/a.txt", ".github/workflows/ci.yml"]
    assert waits_on(hub, 30) == []
    propose(monkeypatch, hub)
    assert 40 in hub.issues and (41 in hub.pulls) == (way == "pull request")
    # Proposed, not merged: #9 stays closed, and #30 waits on nothing.
    assert hub.calls_of("issue", "reopen") == []
    assert waits_on(hub, 30) == []
    # #9 says where the revert is: the pull request, or the Bug issue a person reverts from.
    said = "".join(c["body"] for c in hub.issues[9]["comments"])
    assert (REVERT_URL if way == "pull request" else f"https://github.com/{REPO}/issues/40") in said


def test_c5_a_revert_turned_down_is_not_proposed_again(monkeypatch, hub, tmp_path):
    hub.revert_opened(merged=False)
    plan = scan(monkeypatch, hub, tmp_path)
    assert plan == [{"kind": "settle", "repo_id": 7, "issue": 40}]
    act(monkeypatch, hub, plan[0])
    assert "reverted" not in hub.pulls[12]["labels"] and hub.issues[40]["state_reason"] == "not_planned"
    # main is still red on #12's merge, red again on its re-run, as when the revert was proposed.
    red = {"id": 4, "status": "completed", "conclusion": "failure", "run_attempt": 2, "head_sha": hub.merge, "workflow_id": 99,
           "name": "Checks", "head_branch": "main", "html_url": RUN_URL}
    green = {**red, "id": 3, "conclusion": "success", "run_attempt": 1, "head_sha": "before"}
    pr = {"number": 12, "title": "fix(sync): retry once", "url": PR_URL, "head_sha": "head12", "head_ref": "fix/9-retry", "labels": []}
    monkeypatch.setattr(hub.mod, "find_pr", lambda repo, sha, default: dict(pr) if sha == hub.merge else None)
    monkeypatch.setattr(hub.mod, "failed_jobs", lambda repo, run_id: ["checks / PHP 8.3"])
    monkeypatch.setattr(hub.mod, "checks_at", lambda repo, sha: {"checks / PHP 8.3": "success"})
    monkeypatch.setattr(hub.mod, "infra_line", lambda repo, run: "")
    # The same red with no revert before it is proposed: the scan reads it.
    assert hub.mod.assess(red, pr, ["checks / PHP 8.3"], {"checks / PHP 8.3": "success"})[0] == "revert"
    plan = scan(monkeypatch, hub, tmp_path, runs=[red, green])
    assert [p for p in plan if p["kind"] == "revert"] == []
    assert "already reverted" in (tmp_path / "summary").read_text()
    assert hub.calls_of("issue", "create") == []
