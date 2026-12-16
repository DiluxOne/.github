#!/usr/bin/env python3
"""An outside contribution's runs, approved by the AI when it matches (#1237).

GitHub holds every workflow run of an outside contributor's pull request in
a public repository until someone approves it (#488,
`all_external_contributors`): the conventions check and the review wait
too. fork-run-approval.yml reads such a pull request as text, never checks
it out nor runs it, and approves its runs only when this script and the
model both say yes. This script holds the deterministic part, pure:

  fork-approve.py pending    which fork pull requests have runs waiting:
                             RUNS (a file, `actions/runs?status=
                             action_required`'s JSON) and PULLS (a file,
                             `gh pr list --json number,headRefOid,
                             isCrossRepository,headRepositoryOwner`), REPO;
                             prints one JSON line per pull request:
                             {"repo", "pr", "head", "runs": [ids]}
  fork-approve.py check      whether the pull request may go to the model:
                             PR (a file, `gh pr view --json files,
                             closingIssuesReferences,headRefOid,
                             isCrossRepository`), ISSUE_LABELS (a file, the
                             closing issue's label names, one a line), PRD
                             (receipts.py verify-prd's answer), FLOOR and
                             REASONS (policy.py's), DIFF (a file, the diff);
                             prints {"ok": bool, "why": str, "issue": n}
  fork-approve.py verdict    CHECK (check's JSON) and MODEL (the model's
                             structured answer, or empty): prints
                             {"approve": bool, "why": str}; anything that
                             cannot be read is no (fail closed)
  fork-approve.py comment    VERDICT (verdict's JSON) and HEAD: the pull
                             request's one comment, its marker first
  fork-approve.py --test     self-test

Approved runs go through the usual review, gates and merge rules: this
approves running the checks, never a merge.
"""
import fnmatch
import json
import os
import sys

MARK = "<!-- dx-fork-approval -->"
# The most diff the model is asked about; past it, a person reads it.
MAX_DIFF = 200_000
# What changes what runs, whatever the review policy rates it: never
# approved on the model's word (prompt injection in the diff cannot reach
# past this list).
SENSITIVE = [
    ".github/**", ".gitlab-ci.yml", ".circleci/**", ".travis.yml", "azure-pipelines.yml",
    "Makefile", "*.mk", "**/Makefile", "Dockerfile", "**/Dockerfile", "docker-compose*.yml", ".devcontainer/**",
    "package.json", "**/package.json", "package-lock.json", "**/package-lock.json", "yarn.lock", "pnpm-lock.yaml", ".npmrc", ".yarnrc*",
    "composer.json", "**/composer.json", "composer.lock", "**/composer.lock",
    "requirements*.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile*", "poetry.lock", "Gemfile*", "go.mod", "go.sum", "Cargo.toml", "Cargo.lock",
    "phpunit.xml*", "phpcs.xml*", ".phpcs.xml*", "phpstan.neon*", "psalm.xml*", ".wp-env*.json",
    "playwright*.config.*", "jest.config.*", "vitest.config.*", "webpack.config.*", "vite.config.*", "rollup.config.*", "babel.config.*", ".babelrc*",
    "bin/**", "tools/**", "scripts/**", ".husky/**", ".git*",
]
VERDICT_KEYS = ("matches", "only_what_it_asks", "sensitive", "suspicious", "why")


def sensitive(path):
    """Whether PATH is one the model's yes never approves. Pure."""
    return any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch("/" + path, "/" + g) for g in SENSITIVE)


def pending(repo, runs, pulls):
    """[{repo, pr, head, runs}] of the open fork pull requests whose head has
    runs waiting for approval. RUNS: actions/runs' JSON; PULLS: gh pr list's.
    A run from the repository itself, or whose head no open fork pull request
    has, is left alone. Pure."""
    forks = {}
    for p in pulls or []:
        if p.get("isCrossRepository") and isinstance(p.get("number"), int) and p.get("headRefOid"):
            forks[p["headRefOid"]] = p["number"]
    out = {}
    for r in (runs or {}).get("workflow_runs") or []:
        if r.get("status") != "action_required" and r.get("conclusion") != "action_required":
            continue
        head = r.get("head_sha") or ""
        if (r.get("head_repository") or {}).get("full_name") == repo or head not in forks:
            continue
        item = out.setdefault(head, {"repo": repo, "pr": forks[head], "head": head, "runs": []})
        if isinstance(r.get("id"), int):
            item["runs"].append(r["id"])
    return [v for v in out.values() if v["runs"]]


def check(pr, labels, prd, floor, reasons, diff):
    """{ok, why, issue}: whether the pull request may be asked about at all.
    It must be a fork's, close one issue that carries `accepted` whose PRD
    matches its seal, touch no sensitive path, not be rated high by the
    review policy, and fit the size cap. Pure."""
    def no(why, issue=None):
        return {"ok": False, "why": why, "issue": issue}
    if not isinstance(pr, dict) or not pr.get("isCrossRepository"):
        return no("it is not a fork's pull request")
    issues = [i.get("number") for i in pr.get("closingIssuesReferences") or [] if isinstance(i, dict)]
    if len(issues) != 1 or not isinstance(issues[0], int):
        return no("it closes no issue, or more than one: it must say `Closes #<n>` of one accepted issue")
    n = issues[0]
    if "accepted" not in labels:
        return no(f"#{n} is not accepted: a maintainer decides first", n)
    if prd != "match":
        return no(f"#{n}'s text changed since it was accepted, or its seal could not be read", n)
    files = [f.get("path", "") for f in pr.get("files") or [] if isinstance(f, dict)]
    if not files:
        return no("its files could not be read", n)
    hit = [f for f in files if sensitive(f)]
    if hit:
        return no("it changes what runs: " + ", ".join(hit[:5]) + (" …" if len(hit) > 5 else ""), n)
    if floor != "low" and floor != "medium":
        return no(f"the review policy rates it {floor or 'unknown'}: {reasons or 'no reason given'}", n)
    if not diff or len(diff.encode("utf-8")) > MAX_DIFF:
        return no(f"its diff is empty or larger than {MAX_DIFF // 1000} kB", n)
    return {"ok": True, "why": f"it closes accepted #{n} and changes no sensitive path", "issue": n}


def verdict(chk, model):
    """{approve, why}: yes only when CHECK is ok and the model says the diff
    matches the issue, does only what it asks, touches nothing sensitive and
    holds nothing suspicious. Anything else, or anything unreadable, is no.
    Pure."""
    if not isinstance(chk, dict) or chk.get("ok") is not True:
        return {"approve": False, "why": (chk or {}).get("why") or "the deterministic check could not be read"}
    if not isinstance(model, dict) or any(k not in model for k in VERDICT_KEYS):
        return {"approve": False, "why": "the model's answer could not be read"}
    why = str(model.get("why") or "")[:500]
    if model.get("matches") is not True:
        return {"approve": False, "why": f"it does not do what the issue asks: {why}"}
    if model.get("only_what_it_asks") is not True:
        return {"approve": False, "why": f"it does more than the issue asks: {why}"}
    if model.get("sensitive") is not False:
        return {"approve": False, "why": f"it touches something sensitive: {why}"}
    if model.get("suspicious") is not False:
        return {"approve": False, "why": f"it holds something suspicious: {why}"}
    return {"approve": True, "why": why or chk.get("why", "")}


def comment(v, head):
    """The pull request's one comment, kept up to date. Pure."""
    short = (head or "")[:7]
    if v.get("approve"):
        text = (f"**Checks approved to run** at `{short}`: the AI read this pull request's code, without running it, "
                f"against its accepted issue. {v.get('why', '')}\n\nThis lets the checks and the review run; "
                "merging follows the usual rules.")
    else:
        text = (f"**Checks not approved to run yet** at `{short}`: {v.get('why', '')}\n\n"
                "A maintainer may approve the runs on GitHub after reading it; a new push is read again.")
    return f"{MARK}\n{text}\n\n🤖 AI-generated · Claude (Anthropic)"


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    env = os.environ
    if cmd == "--test":
        return test()
    if cmd == "pending":
        for item in pending(env["REPO"], json.loads(read(env["RUNS"]) or "{}"), json.loads(read(env["PULLS"]) or "[]")):
            print(json.dumps(item, sort_keys=True))
        return 0
    if cmd == "check":
        try:
            pr = json.loads(read(env["PR"]))
        except (OSError, ValueError):
            pr = None
        labels = [l.strip() for l in read(env["ISSUE_LABELS"]).splitlines() if l.strip()] if os.path.exists(env.get("ISSUE_LABELS", "")) else []
        diff = read(env["DIFF"]) if os.path.exists(env.get("DIFF", "")) else ""
        print(json.dumps(check(pr, labels, env.get("PRD", ""), env.get("FLOOR", ""), env.get("REASONS", ""), diff), sort_keys=True))
        return 0
    if cmd == "verdict":
        try:
            chk = json.loads(env.get("CHECK") or "null")
        except ValueError:
            chk = None
        try:
            model = json.loads(env.get("MODEL") or "null")
        except ValueError:
            model = None
        print(json.dumps(verdict(chk, model), sort_keys=True))
        return 0
    if cmd == "comment":
        try:
            v = json.loads(env.get("VERDICT") or "{}")
        except ValueError:
            v = {"approve": False, "why": "the verdict could not be read"}
        print(comment(v if isinstance(v, dict) else {}, env.get("HEAD", "")))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


def test():
    fails = []

    def ok(name, got, want):
        print(("ok   " if got == want else "FAIL ") + name)
        if got != want:
            print(f"     got  {got!r}\n     want {want!r}")
            fails.append(name)

    runs = {"workflow_runs": [
        {"id": 1, "status": "action_required", "head_sha": "aaa", "head_repository": {"full_name": "x/r"}},
        {"id": 2, "status": "completed", "conclusion": "action_required", "head_sha": "aaa", "head_repository": {"full_name": "x/r"}},
        {"id": 3, "status": "action_required", "head_sha": "bbb", "head_repository": {"full_name": "o/r"}},
        {"id": 4, "status": "action_required", "head_sha": "ccc", "head_repository": {"full_name": "y/r"}},
        {"id": 5, "status": "completed", "conclusion": "success", "head_sha": "aaa", "head_repository": {"full_name": "x/r"}}]}
    pulls = [{"number": 7, "headRefOid": "aaa", "isCrossRepository": True}, {"number": 8, "headRefOid": "bbb", "isCrossRepository": False}]
    ok("#1237 pending: a fork's waiting runs, grouped by its pull request; the repository's own and an unknown head left alone",
       pending("o/r", runs, pulls), [{"repo": "o/r", "pr": 7, "head": "aaa", "runs": [1, 2]}])
    ok("#1237 pending: nothing to read is nothing", pending("o/r", None, None), [])

    pr = {"isCrossRepository": True, "closingIssuesReferences": [{"number": 9}], "files": [{"path": "src/a.php"}, {"path": "tests/unit/test-a.php"}], "headRefOid": "aaa"}
    good = check(pr, ["accepted", "type:fix"], "match", "medium", "", "diff --git a/src/a.php b/src/a.php\n+x\n")
    ok("#1237 C1 check: a fork's pull request closing accepted #9, nothing sensitive, rated medium", (good["ok"], good["issue"]), (True, 9))
    ok("#1237 C2 check: an issue that is not accepted", check(pr, ["type:fix"], "match", "medium", "", "d")["ok"], False)
    ok("#1237 C2 check: no closing issue", check({**pr, "closingIssuesReferences": []}, ["accepted"], "match", "medium", "", "d")["ok"], False)
    ok("#1237 C2 check: a PRD changed since its acceptance", check(pr, ["accepted"], "changed", "medium", "", "d")["ok"], False)
    for path in (".github/workflows/ci.yml", "composer.json", "package-lock.json", "phpunit.xml.dist", "Makefile", "playwright.config.ts", "bin/install.sh", "sub/package.json", ".wp-env.json"):
        got = check({**pr, "files": [{"path": "src/a.php"}, {"path": path}]}, ["accepted"], "match", "medium", "", "d")
        ok(f"#1237 C3 check: {path} is never approved, and the reason names it", (got["ok"], path in got["why"]), (False, True))
    ok("#1237 C3 check: a high floor of the review policy", check(pr, ["accepted"], "match", "high", "touches high-risk paths: src/a.php", "d")["ok"], False)
    ok("#1237 check: not a fork's", check({**pr, "isCrossRepository": False}, ["accepted"], "match", "low", "", "d")["ok"], False)
    ok("#1237 check: a diff past the cap", check(pr, ["accepted"], "match", "low", "", "x" * (MAX_DIFF + 1))["ok"], False)
    ok("#1237 check: an unreadable pull request", check(None, ["accepted"], "match", "low", "", "d")["ok"], False)

    yes = {"matches": True, "only_what_it_asks": True, "sensitive": False, "suspicious": False, "why": "fixes the reported notice"}
    ok("#1237 C1 verdict: a clean check and a clean answer approve", verdict(good, yes)["approve"], True)
    for key, value in (("matches", False), ("only_what_it_asks", False), ("sensitive", True), ("suspicious", True), ("suspicious", "no")):
        ok(f"#1237 C4 verdict: {key}={value!r} approves nothing", verdict(good, {**yes, key: value})["approve"], False)
    ok("#1237 C4 verdict: an unreadable answer approves nothing", (verdict(good, None)["approve"], verdict(good, {"matches": True})["approve"]), (False, False))
    ok("#1237 verdict: a failed check is never asked past", verdict({"ok": False, "why": "x"}, yes), {"approve": False, "why": "x"})
    ok("#1237 comment: one marker, the head, the reason", [comment({"approve": False, "why": "W"}, "abcdef123").startswith(MARK), "`abcdef1`" in comment({"approve": True, "why": "W"}, "abcdef123"), "W" in comment({"approve": False, "why": "W"}, "h")], [True, True, True])
    print("all tests passed" if not fails else f"{len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
