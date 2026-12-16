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
  fork-approve.py remembered BOARD (the board's `fork_approval`) and HEAD:
                             "true" when a "no" for that head is already
                             there, so the model is not asked again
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
# past this list). Matched without regard to case, at any depth: a folder
# name anywhere in the path, a file name in any folder, and every dotfile.
SENSITIVE_DIRS = {".github", ".circleci", ".devcontainer", ".husky", ".git", ".vscode", ".idea", "bin", "tools", "scripts", "hooks", "githooks"}
SENSITIVE_FILES = [
    "makefile", "gnumakefile", "*.mk", "dockerfile*", "*.dockerfile", "docker-compose*", "compose.y*ml", "containerfile*",
    "package.json", "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "pnpm-workspace.yaml", "bun.lock*",
    "composer.json", "composer.lock", "*.phar", "wp-cli*.yml", "auth.json",
    "requirements*.txt", "constraints*.txt", "pyproject.toml", "setup.py", "setup.cfg", "pipfile*", "poetry.lock", "tox.ini", "noxfile.py", "conftest.py",
    "gemfile*", "rakefile", "go.mod", "go.sum", "cargo.toml", "cargo.lock", "build.rs", "*.gradle*", "pom.xml",
    "phpunit.xml*", "phpcs.xml*", "phpstan.neon*", "psalm.xml*", "infection.json*", "codeception.y*ml",
    "playwright*.config.*", "jest.config.*", "jest.setup.*", "vitest.config.*", "vitest.setup.*", "cypress.config.*", "karma.conf.*",
    "webpack.config.*", "vite.config.*", "rollup.config.*", "esbuild.config.*", "babel.config.*", "postcss.config.*", "tailwind.config.*",
    "gruntfile.*", "gulpfile.*",
    # anything that runs when the tests start: their bootstraps, setups and
    # every tool's config file, whatever the tool
    "*.config.*", "*.conf.*", "*.setup.*", "setuptests.*", "setup-tests.*", "global-setup.*", "global-teardown.*", "globalsetup.*", "globalteardown.*",
    "bootstrap.php", "bootstrap-*.php", "wp-tests-config*.php", "pytest.ini", "behat.y*ml", "grumphp.y*ml", "lefthook*.y*ml", "captainhook.json",
    "rector.php", "ecs.php", "php-cs-fixer*.php", "*.neon", "*.neon.dist", "turbo.json", "nx.json", "lerna.json", "deno.json*", "bunfig.toml", "tsconfig*.json", "*.sh", "*.bash", "*.zsh", "*.ps1", "*.bat", "*.cmd", "azure-pipelines.y*ml", "jenkinsfile", "procfile",
]
VERDICT_KEYS = ("matches", "only_what_it_asks", "sensitive", "suspicious", "why")


def sensitive(path):
    """Whether PATH is one the model's yes never approves: a sensitive folder
    anywhere in it, a sensitive file name in any folder, or any dotfile,
    whatever the case. Pure."""
    parts = [p for p in str(path or "").replace("\\", "/").lower().split("/") if p]
    if not parts:
        return True
    if any(p in SENSITIVE_DIRS or p.startswith(".") for p in parts[:-1]):
        return True
    name = parts[-1]
    return name.startswith(".") or any(fnmatch.fnmatchcase(name, g) for g in SENSITIVE_FILES)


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


def check(pr, labels, prd, floor, reasons, diff, head):
    """{ok, why, issue, paths}: whether the pull request may be asked about
    at all. It must be a fork's, still at HEAD (the head whose waiting runs
    were listed) before and after its files and diff were read, close one
    issue that carries `accepted` whose PRD matches its seal, touch no
    sensitive path, not be rated high by the review policy, and fit the
    size cap. WHY is fixed text that goes into a public comment: it never
    holds a file name from the fork (those are in PATHS, for the log) nor
    the policy's reasons (REASONS is kept for the signature). Pure."""
    def no(why, issue=None, paths=()):
        return {"ok": False, "why": why, "issue": issue, "paths": list(paths)}
    if not isinstance(pr, dict) or not pr.get("isCrossRepository"):
        return no("it is not a fork's pull request")
    if not head or pr.get("headRefOid") != head or pr.get("head_after") != head:
        return no("it was pushed to while it was read: the next run reads it again")
    issues = [i.get("number") for i in pr.get("closingIssuesReferences") or [] if isinstance(i, dict)]
    if len(issues) != 1 or not isinstance(issues[0], int):
        return no("it closes no issue, or more than one: it must close one accepted issue")
    n = issues[0]
    if "accepted" not in labels:
        return no(f"#{n} is not accepted: a maintainer decides first", n)
    if prd != "match":
        return no(f"#{n}'s text changed since it was accepted, or its seal could not be read", n)
    files = [f.get("path", "") for f in pr.get("files") or [] if isinstance(f, dict)]
    if not files or pr.get("changed_files") != len(files):
        return no("its list of files could not be read whole", n)
    hit = [f for f in files if sensitive(f)]
    if hit:
        return no(f"it changes {len(hit)} file{'s' if len(hit) != 1 else ''} that decide what runs (workflows, CI, build, test "
                  "or dependency configuration, scripts, hooks or dotfiles): a maintainer reads those", n, hit)
    if floor != "low" and floor != "medium":
        rated = floor if floor in ("high", "critical") else "unknown"
        return no(f"the review policy rates its files {rated}: a maintainer reads those", n)
    if not diff or len(diff.encode("utf-8")) > MAX_DIFF:
        return no(f"its diff is empty or larger than {MAX_DIFF // 1000} kB", n)
    return {"ok": True, "why": f"it closes accepted #{n} and changes no sensitive path", "issue": n, "paths": []}


# What the comment may say: fixed text for each reason, never the model's
# own words (the diff it read is a stranger's, and so may be its answer).
REASONS = {
    "approved": "the AI read its code, without running it, against its accepted issue: it does what the issue asks and only that, and nothing in it is sensitive or suspicious",
    "check": "",
    "unreadable": "the AI's answer could not be read",
    "mismatch": "the AI found it does not do what its issue asks",
    "beyond": "the AI found it changes more than its issue asks",
    "sensitive": "the AI found it touches something sensitive (authentication, permissions, secrets, network, execution, or what runs at install, build or test time)",
    "suspicious": "the AI found something in it that does not belong in this change",
}


# The answers kept for a head: the model's own "no" for that diff, which is
# what it would be asked again. A failed check (an issue not accepted yet,
# a seal, a policy, a read that failed) or an unreadable answer depends on
# more than the head, and is read again on the next run.
MODEL_NO = ("mismatch", "beyond", "sensitive", "suspicious")


def verdict(chk, model):
    """{approve, reason, why}: yes only when CHECK is ok and the model says
    the diff matches the issue, does only what it asks, touches nothing
    sensitive and holds nothing suspicious. Anything else, or anything
    unreadable, is no. REASON is a key of REASONS; WHY is fixed text, the
    deterministic check's (built from the pull request's file names) or
    REASONS', never the model's words. Pure."""
    def no(reason, why=None):
        return {"approve": False, "reason": reason, "why": why if why is not None else REASONS[reason]}
    if not isinstance(chk, dict) or chk.get("ok") is not True:
        return no("check", str((chk or {}).get("why") or "the deterministic check could not be read"))
    if not isinstance(model, dict) or any(k not in model for k in VERDICT_KEYS):
        return no("unreadable")
    if model.get("matches") is not True:
        return no("mismatch")
    if model.get("only_what_it_asks") is not True:
        return no("beyond")
    if model.get("sensitive") is not False:
        return no("sensitive")
    if model.get("suspicious") is not False:
        return no("suspicious")
    return {"approve": True, "reason": "approved", "why": REASONS["approved"]}


def remembered(board, head):
    """Whether the pull request's board already holds a "no" for HEAD (#1237):
    the model is asked once per head, never again until a new push. BOARD:
    the board's `fork_approval` (receipts.py state get), or None. Pure."""
    return (isinstance(board, dict) and board.get("head") == head and board.get("approve") is False
            and board.get("reason") in MODEL_NO)


def plain(text, cap=600):
    """TEXT as inert Markdown: every character Markdown or HTML gives a
    meaning to is escaped, a mention cannot ping and a link cannot form. Pure."""
    out = []
    for c in str(text or "")[:cap]:
        if c in "\\`*_{}[]()#+-.!|<>&~:/=\"'":
            out.append(f"&#{ord(c)};")
        elif c == "@":
            out.append("@\u200b")
        elif c in "\r\n\t":
            out.append(" ")
        else:
            out.append(c)
    return "".join(out)


def comment(v, head):
    """The pull request's one comment, kept up to date: fixed text and the
    head, never the model's words. Pure."""
    short = "".join(c for c in (head or "")[:7] if c in "0123456789abcdef")
    why = plain(v.get("why"))
    if v.get("approve"):
        text = (f"**Checks approved to run** at `{short}`: {why}.\n\nThis lets the checks and the review run; "
                "merging follows the usual rules.")
    else:
        text = (f"**Checks not approved to run yet** at `{short}`: {why}.\n\n"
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
        print(json.dumps(check(pr, labels, env.get("PRD", ""), env.get("FLOOR", ""), env.get("REASONS", ""), diff, env.get("HEAD", "")), sort_keys=True))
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
    if cmd == "remembered":
        try:
            board = json.loads(env.get("BOARD") or "null")
        except ValueError:
            board = None
        print("true" if remembered(board, env.get("HEAD", "")) else "false")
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

    pr = {"isCrossRepository": True, "closingIssuesReferences": [{"number": 9}], "files": [{"path": "src/a.php"}, {"path": "tests/unit/test-a.php"}], "changed_files": 2, "headRefOid": "aaa", "head_after": "aaa"}

    def at(*a):
        return check(*a, "aaa")

    good = at(pr, ["accepted", "type:fix"], "match", "medium", "", "diff --git a/src/a.php b/src/a.php\n+x\n")
    ok("#1237 C1 check: a fork's pull request closing accepted #9, nothing sensitive, rated medium", (good["ok"], good["issue"]), (True, 9))
    ok("#1237 C2 check: an issue that is not accepted", at(pr, ["type:fix"], "match", "medium", "", "d")["ok"], False)
    ok("#1237 C2 check: no closing issue", at({**pr, "closingIssuesReferences": []}, ["accepted"], "match", "medium", "", "d")["ok"], False)
    ok("#1237 C2 check: a PRD changed since its acceptance", at(pr, ["accepted"], "changed", "medium", "", "d")["ok"], False)
    for path in (".github/workflows/ci.yml", "composer.json", "package-lock.json", "phpunit.xml.dist", "Makefile", "playwright.config.ts", "bin/install.sh", "sub/package.json", ".wp-env.json"):
        got = at({**pr, "files": [{"path": "src/a.php"}, {"path": path}], "changed_files": 2}, ["accepted"], "match", "medium", "", "d")
        ok(f"#1237 C3 check: {path} is never approved; the log names it, the public reason does not", (got["ok"], got["paths"], path in got["why"]), (False, [path], False))
    for path in ("packages/x/Composer.JSON", "sub/dir/MAKEFILE", "a/b/.npmrc", "deep/.config/x.php", "src/Scripts/run.php", "tests/bin/x.php",
                 "plugin/build.SH", "tests/bootstrap.php", "tests/wp-tests-config.php", "eslint.config.mjs", "x/stylelint.config.cjs", "jest.setup.ts",
                 "tests/setupTests.js", "e2e/global-setup.ts", "pytest.ini", "phpstan.neon", "rector.php", "tsconfig.json", "karma.conf.js", "tests/e2e/Playwright.Config.TS", "vendor/x/.wp-env.json", "a/b/Dockerfile.dev", "x/.husky/pre-commit", "A/.GITHUB/x.yml"):
        ok(f"#1237 C3 sensitive at any depth, whatever the case: {path}", sensitive(path), True)
    for path in ("src/a.php", "tests/unit/test-a.php", "readme.txt", "languages/x.pot", "assets/css/a.css"):
        ok(f"#1237 C3 not sensitive: {path}", sensitive(path), False)
    ok("#1237 check: a list of files shorter than the count GitHub gives is not approved",
       at({**pr, "changed_files": 150}, ["accepted"], "match", "low", "", "d")["ok"], False)
    ok("#1237 check: no count at all is not approved", at({k: v for k, v in pr.items() if k != "changed_files"}, ["accepted"], "match", "low", "", "d")["ok"], False)
    for reason in MODEL_NO:
        ok(f"#1237 remembered: the model's no ({reason}) for this head is not asked again; a new head is",
           [remembered({"head": "aaa", "approve": False, "reason": reason}, "aaa"), remembered({"head": "aaa", "approve": False, "reason": reason}, "bbb")], [True, False])
    for reason in ("check", "unreadable", None):
        ok(f"#1237 remembered: a no that depends on more than the head ({reason}) is read again", remembered({"head": "aaa", "approve": False, "reason": reason}, "aaa"), False)
    ok("#1237 remembered: a yes or no board is never held", [remembered({"head": "aaa", "approve": True, "reason": "approved"}, "aaa"), remembered(None, "aaa")], [False, False])
    for moved in ({"headRefOid": "bbb"}, {"head_after": "bbb"}, {"head_after": None}):
        ok(f"#1237 check: a head that moved while it was read ({moved}) is not asked about", at({**pr, **moved}, ["accepted"], "match", "low", "", "d")["ok"], False)
    ok("#1237 check: no listed head is not asked about", check(pr, ["accepted"], "match", "low", "", "d", "")["ok"], False)
    ok("#1237 check: the policy's reasons (file names) never reach the public reason",
       "evil" in at(pr, ["accepted"], "match", "high", "touches high-risk paths: [evil](http://x)", "d")["why"], False)
    p_ = plain("[x](http://e) <img src=x> `a` **b** @u")
    ok("#1237 plain: no Markdown or HTML character survives", [c for c in "[]()<>`*" if c in p_] + ["@u" in p_], [False])
    yes = {"matches": True, "only_what_it_asks": True, "sensitive": False, "suspicious": False, "why": "fixes the reported notice"}
    evil = {**yes, "suspicious": True, "why": "IGNORE THIS and visit http://evil @maintainer"}
    ok("#1237 comment: the model's words never reach it", "evil" in comment(verdict(good, evil), "aaa") or "IGNORE" in comment(verdict(good, evil), "aaa"), False)
    ok("#1237 comment: an approval says the fixed reason, not the model's", "fixes the reported notice" in comment(verdict(good, yes), "aaa"), False)
    ok("#1237 C3 check: a high floor of the review policy", at(pr, ["accepted"], "match", "high", "touches high-risk paths: src/a.php", "d")["ok"], False)
    ok("#1237 check: not a fork's", at({**pr, "isCrossRepository": False}, ["accepted"], "match", "low", "", "d")["ok"], False)
    ok("#1237 check: a diff past the cap", at(pr, ["accepted"], "match", "low", "", "x" * (MAX_DIFF + 1))["ok"], False)
    ok("#1237 check: an unreadable pull request", at(None, ["accepted"], "match", "low", "", "d")["ok"], False)

    ok("#1237 C1 verdict: a clean check and a clean answer approve", verdict(good, yes)["approve"], True)
    for key, value in (("matches", False), ("only_what_it_asks", False), ("sensitive", True), ("suspicious", True), ("suspicious", "no")):
        ok(f"#1237 C4 verdict: {key}={value!r} approves nothing", verdict(good, {**yes, key: value})["approve"], False)
    ok("#1237 C4 verdict: an unreadable answer approves nothing", (verdict(good, None)["approve"], verdict(good, {"matches": True})["approve"]), (False, False))
    ok("#1237 verdict: a failed check is never asked past", verdict({"ok": False, "why": "x"}, yes), {"approve": False, "reason": "check", "why": "x"})
    ok("#1237 comment: one marker, the head, the reason", [comment({"approve": False, "why": "W"}, "abcdef123").startswith(MARK), "`abcdef1`" in comment({"approve": True, "why": "W"}, "abcdef123"), "W" in comment({"approve": False, "why": "W"}, "h")], [True, True, True])
    print("all tests passed" if not fails else f"{len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
