#!/usr/bin/env python3
"""Gate G8 (#142, the plan in #78): a merge that turns the default branch red
is reverted, unless the red is a flaky job.

  revert.py scan          every repository the token reaches: for each
                          workflow whose runs on the default branch went red,
                          the run where the red began, the pull request whose
                          merge it ran on, and what to do. Writes the plan (a
                          JSON list of numbers only, `plan=` to GITHUB_OUTPUT)
                          and a report (GITHUB_STEP_SUMMARY, and stdout) that
                          counts a private repository without naming it
  revert.py locate        the name of a plan item's repository (ITEM, JSON),
                          masked when private, as `name=` to GITHUB_OUTPUT
  revert.py act           one item of the plan (ITEM): re-run the failed jobs
                          once, or open the Bug issue and the revert pull
                          request and label the original `reverted` (a merge
                          that does not revert cleanly, or that changed
                          workflow files, gets the issue alone, saying who
                          does what); the issues the original closed stay
                          closed, with a comment that links the revert
                          (#1381); or settle a revert (kind `settle`): once
                          it merged (or a person reverted by hand), reopen
                          those issues; once turned down, close its Bug
                          issue as not planned and take `reverted` off the
                          original. A marker comment makes it happen once
  revert.py decide        whether a revert pull request merges on its own
                          (within the `platform` lane); prints why; exit 0
                          when it may
  revert.py wait-comment  the comment that tells a person what to do when it
                          does not (WHY, PR_URL)
  revert.py --test        self-test, without the network

What is red, and when it is reverted (assess):
  - the red began on a run of a push to the default branch (every finished
    run before it, back to a green one, is that workflow's streak);
  - that run's commit is the merge of a pull request into the default branch;
  - a job that failed there passed on the pull request's head, and none of
    them failed there: the merge turned it red, not the change alone;
  - the first attempt failed: its failed jobs are re-run once. A re-run that
    passes is flaky, said in the report, and nothing is reverted; one that
    fails again holds, and the merge is reverted;
  - unless a failed job's log of that attempt shows the infrastructure (a
    registry's rate limit or refusal, a runner lost: infra_cause, #1272; a
    timeout or a 5xx line is not enough, a test can print one): then
    nothing is reverted, the failed jobs run again on a later sweep while
    autopilot.infra_plan allows it (to attempt 3), and then the report
    names the run and the line for a person;
  - never a revert's own merge, never twice (the `reverted` label, or the
    Bug issue that names the commit, in every state: a revert turned down
    is not proposed again, #1381), never with DX_AUTOPILOT=off or the
    autopilot off in the policy (the repository's .github/autonomy.yml can
    turn it off for that repository).

Environment: GH_TOKEN; DX_AUTOPILOT; ORG_AUTONOMY / REPO_AUTONOMY as
autonomy.py reads them. For decide: GITHUB_REPOSITORY, AUTHOR, RISK,
COMPLEXITY, BLOCKING, DESCRIPTION_OK (the review's outputs), FILES (a file,
one changed path per line, renames by their old path too).
"""
import base64
import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import org  # noqa: E402  the organisation, from org.yml (#191)


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


autonomy = _load("autonomy", "autonomy.py")
autopilot = _load("autopilot", "autopilot.py")
openspec = _load("openspec", "openspec.py")

LANE = "platform"
BOT = org.BOT
BOT_EMAIL = f"{org.BOT_ID}+{org.BOT}@users.noreply.github.com"
AI_LINE = autopilot.AI_LINE
RED = ("failure", "timed_out")
WAIT = "<!-- dx-revert-wait -->"
# A Bug issue whose original issues reopen once the revert merges (#1381):
# one from before, whose issues were reopened when it was proposed, is
# never settled. SETTLED: the marker `act` leaves once it settled one.
REOPENS = "<!-- dx-revert-reopens-on-merge -->"
SETTLED = "<!-- dx-revert-settled -->"
RUNS_READ = 100
# Where `act` clones from; the self-test points it at a local repository.
GIT_BASE = "https://github.com/"


# --- the decision, pure -----------------------------------------------------

def stopped(autopilot_var, policy):
    """Why nothing may be re-run or reverted, or None."""
    if (autopilot_var or "").strip().lower() == "off":
        return "the organisation's DX_AUTOPILOT is off"
    if not policy.get("autopilot", False):
        return "the autopilot is off in the policy"
    return None


def pick(runs):
    """A workflow's runs on the default branch, newest first ->
    (state, run, why). state: healthy, flaky? (green on a re-run: whether its
    first attempt failed decides), red (run: where the red began), none.
    A run still going (a re-run among them) leaves the workflow for the next
    sweep: read without it, the red would seem to begin on a later merge that
    only inherited it."""
    # Only the runs since the last green one count: an old run stuck in a
    # queue blocks nothing.
    window = []
    for r in runs:
        window.append(r)
        if r.get("status") == "completed" and r.get("conclusion") == "success":
            break
    going = [r for r in window if r.get("status") != "completed"]
    if going:
        red = any(r.get("conclusion") in RED for r in window)
        return "none", None, ("red, and " if red else "") + "a run is still going; the next sweep reads it"
    done = [r for r in runs if r.get("conclusion") in RED + ("success",)]
    if not done:
        return "none", None, "no finished run"
    if done[0]["conclusion"] == "success":
        if int(done[0].get("run_attempt") or 1) > 1:
            return "flaky?", done[0], "green on a re-run"
        return "healthy", done[0], "green"
    start = None
    for r in done:
        if r["conclusion"] == "success":
            return "red", start, "red since this run"
        start = r
    return "none", None, f"red on every run read ({len(done)}): it was red before any merge seen here; a person looks"


def is_revert(pr):
    labels = set(pr.get("labels") or [])
    return "revert" in labels or (pr.get("head_ref") or "").startswith("revert/") or bool(re.match(r"^revert(\(|!|:)", pr.get("title") or ""))


def assess(run, pr, failed_jobs, pr_checks, already=False, infra=""):
    """What to do with the run where a workflow's red began -> (action, why).
    action: none, rerun or revert. INFRA is the line of a failed job's log
    that shows the infrastructure failed it (infra_cause, #1272):
    a red that held on its re-run with one is re-run again on a later sweep
    while the attempts allow it (autopilot.infra_plan), then left to a person
    with the line, never reverted. Pure: everything is read before."""
    if pr is None:
        return "none", "its commit is not the merge of a pull request into the default branch"
    if is_revert(pr):
        return "none", f"the red merge is itself a revert (#{pr['number']}): a person looks"
    if "reverted" in (pr.get("labels") or []) or already:
        return "none", f"#{pr['number']} is already reverted"
    if not failed_jobs:
        return "none", "no failed job to compare with the pull request"
    red_there = [j for j in failed_jobs if pr_checks.get(j) not in (None, "success")]
    if red_there:
        return "none", f"{', '.join(red_there[:3])} did not pass on #{pr['number']} either: it merged red, not turned red by the merge"
    green = [j for j in failed_jobs if pr_checks.get(j) == "success"]
    if not green:
        return "none", f"the failed jobs ({', '.join(failed_jobs[:3])}) did not run on #{pr['number']}: nothing to compare"
    attempt = int(run.get("run_attempt") or 1)
    if attempt < 2:
        return "rerun", f"{', '.join(green[:3])} passed on #{pr['number']} and failed after its merge; re-run once to tell a flaky job"
    if infra:
        line = autopilot.quoted_line(infra)
        if autopilot.infra_plan(attempt, infra) == "rerun":
            return "rerun", (f"{', '.join(green[:3])} failed again on attempt {attempt}, for the infrastructure, not #{pr['number']}: "
                             f"`{line}`; nothing is reverted, the red holds and its failed jobs run again on a later sweep")
        return "none", (f"{', '.join(green[:3])} still failed for the infrastructure on attempt {attempt}, after the last re-run allowed: "
                        f"`{line}`; nothing is reverted, a person looks")
    return "revert", f"{', '.join(green[:3])} passed on #{pr['number']}, failed after its merge and again on the re-run"


def settle(issue, revert_pr):
    """What a revert's Bug issue asks for now (#1381) -> reopen, turned-down
    or none. ISSUE: {state, state_reason, settled}; REVERT_PR: its revert
    pull request {state, merged}, None when there is none (a person reverts
    by hand). Merged, or the Bug issue closed as completed with no pull
    request (reverted by hand): the original issues reopen. Closed without
    merging, or closed as not planned: turned down. Pure."""
    if issue.get("settled"):
        return "none"
    if revert_pr is not None:
        if revert_pr.get("merged"):
            return "reopen"
        return "turned-down" if revert_pr.get("state") == "closed" else "none"
    if issue.get("state") != "closed":
        return "none"
    return "turned-down" if issue.get("state_reason") == "not_planned" else "reopen"


def revert_pr_of(number, items):
    """The revert pull request among ITEMS (the `revert` list, pull requests
    included) that closes Bug issue NUMBER, or None."""
    want = f"Closes #{number}."
    return next((i for i in items if i.get("pull_request") is not None and want in (i.get("body") or "")), None)


def as_pr(item):
    """An item of the issues list that is a pull request, as settle reads it."""
    return None if item is None else {"number": item["number"], "state": item.get("state"),
                                      "merged": bool((item.get("pull_request") or {}).get("merged_at"))}


def original_of(body):
    """The original pull request's number, from the Bug issue's body."""
    m = re.search(r"\*\*Original pull request:\*\* https://github\.com/[^/\s]+/[^/\s]+/pull/(\d+)", body or "")
    return int(m.group(1)) if m else None


def flaky(first_attempt_conclusion):
    return first_attempt_conclusion in RED


def decide(policy, repository, files, risk, complexity, blocking, description_ok, author, autopilot_var):
    """Gate G8's merge: a revert pull request merges on its own only within
    the `platform` lane's limits. Pure."""
    if author != BOT:
        return False, f"a revert pull request is opened by {BOT}, not {author or 'unknown'}"
    why = stopped(autopilot_var, policy)
    if why:
        return False, why
    lane = (policy.get("lanes") or {}).get(LANE)
    if not lane or not lane.get("enabled", True):
        return False, f"the {LANE} lane is off"
    name = repository.split("/", 1)[-1]
    covered = lane.get("repositories") or []
    if "*" not in covered and name not in covered:
        return False, f"{name} is outside the {LANE} lane (it covers {', '.join(covered) or 'none'})"
    import fnmatch
    protected = [f for f in files if any(fnmatch.fnmatch(f, p) for p in policy.get("constitution") or [])]
    if protected:
        return False, "it touches rules that govern autonomy (" + ", ".join(protected[:3]) + "): a person merges it"
    if blocking != "false":
        return False, "the review is blocking"
    if description_ok != "true":
        return False, "the description does not match the code"
    caps = lane.get("merge") or {}
    if not autopilot.within(risk, caps.get("max-risk", "none")):
        return False, f"risk {risk or 'unknown'} is above the {LANE} lane's {caps.get('max-risk', 'none')}"
    if not autopilot.within(complexity, caps.get("max-complexity", "none")):
        return False, f"complexity {complexity or 'unknown'} is above the {LANE} lane's {caps.get('max-complexity', 'none')}"
    return True, f"merges by policy: G8, lane {LANE}, risk {risk}, complexity {complexity}"


# --- the texts --------------------------------------------------------------

def short(text, limit):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def revert_title(title):
    """`revert: <original title>`, 72 characters at most."""
    return short(f"revert: {title}", 72)


def branch(number, title):
    return f"revert/{number}-{autopilot.kebab(title)}"


def issue_title(item):
    return short(f"Default branch red after #{item['pr']}: {item['pr_title']}", 100)


def issue_body(item, reopens=True):
    repo = item["repo"]
    jobs = ", ".join(f"`{j}`" for j in item["failed"][:5])
    return f"""The default branch went red after #{item['pr']} merged, and stayed red when its failed jobs ran again, so it is not a flaky job (gate G8 of #78).

- **Merge:** https://github.com/{repo}/commit/{item['sha']} (`{item['sha']}`)
- **Failing run:** {item['run_url']} ({item['workflow']}: {jobs})
- **Original pull request:** {item['pr_url']}, whose head passed the same checks.

{org.APP} reverts the merge in a pull request that closes this issue, or says below why a person does. The revert goes through the gates like any change and merges on its own only within the `{LANE}` lane of policy/autonomy.yml; otherwise this issue says who does what. Fixing the cause is the original issue's: it stays closed while the revert is only proposed, and reopens once the revert merges.

{AI_LINE}""" + (f"\n{REOPENS}" if reopens else "")


def behaviour(work, env):
    """What the revert, the last commit of the clone WORK, takes out of the
    description of openspec/ and puts back in it (#2043): a `Behaviour:`
    line each, for its pull request's What changes, as the conventions check
    asks. [] when it cannot be read: a revert waits for no description."""
    try:
        return openspec.undone("HEAD~1", "HEAD", functools.partial(openspec.git, cwd=work, env=env))
    except (openspec.Unread, OSError, ValueError, subprocess.SubprocessError):
        print("::warning::What the revert takes out of openspec/ could not be read: its pull request does not say it.")
        return []


def pr_body(item, issue, lines=()):
    said = "\n".join([openspec.behaviour_line("none", "", "a revert brings no behaviour of its own: the product does again what it did before that merge"), *lines])
    return f"""## 📝 What changes

Reverts #{item['pr']} ({item['pr_title']}), merge commit {item['sha']}, on the default branch.

{said}

## 💡 Why

Closes #{issue}. After that merge, {item['workflow']} failed on the default branch ({item['run_url']}) and again on a re-run, while the same jobs had passed on the pull request's head: the merge turned the default branch red, and every pull request opened since inherits it.

## 🧪 How I tested it

The revert is `git revert` of the merge commit, applied cleanly on the default branch. The checks of this pull request show the default branch green again.

{AI_LINE}"""


def wait_comment(why, pr_url, merging=False):
    """The one comment on a revert's issue, kept up to date: the action and
    its URL while it waits for a person; what changed once it no longer does."""
    if merging:
        return f"""{WAIT}
**The revert no longer waits for a person (G8):** {why}.

{AI_LINE}"""
    return f"""{WAIT}
**The revert waits for a person (G8):** {why}.

Approve and merge {pr_url}

{AI_LINE}"""


def by_hand_comment(item, why):
    return f"""**{org.APP} did not open the revert:** {why}. A person reverts it by hand.

Revert #{item['pr']} by hand: {item['pr_url']}

{AI_LINE}"""


def proposed_comment(item, url, by_hand=False):
    """The comment on an issue the original pull request closed, once its
    revert is proposed (#1381): where the revert is, and that the issue
    reopens only once it merges."""
    what = f"a person reverts it by hand, as {url} says" if by_hand else f"the revert is {url}"
    return f"""**#{item['pr']} is to be reverted (G8):** the default branch went red after it merged; {what}.

This issue stays closed while the revert is only proposed, so nothing that depends on it waits, and reopens once the revert merges. A revert turned down leaves it closed.

{AI_LINE}"""


def cannot_push(files):
    """Why dilux-bot cannot push the revert itself, or None: the App may not
    change workflow files (it has no `workflows` permission)."""
    wf = [f for f in files if f.startswith(".github/workflows/")]
    return f"the merge changed workflow files ({', '.join(wf[:3])}), which {org.APP} may not change" if wf else None


def already_issue(issues, sha):
    """The number of the issue among `issues` (number, body) that names this
    merge commit, or None."""
    return next((i["number"] for i in issues if sha in (i.get("body") or "")), None)


def report_line(item_label, workflow, verdict, why, run_url=None):
    where = f" ([run]({run_url}))" if run_url else ""
    return f"- **{item_label}**, {workflow}: {verdict}: {why}{where}."


# --- the network ------------------------------------------------------------

def gh(*args, input_text=None):
    out = subprocess.run(["gh"] + list(args), input=input_text, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[:300])
    return out.stdout


def api(path, *args):
    return json.loads(gh("api", path, *args) or "null")


def api_lines(path, jq):
    """Every page of a list, one line per item as `jq` prints it."""
    return [l for l in gh("api", "--paginate", path, "--jq", jq).split("\n") if l]


def repo_policy(repo, default):
    org = autonomy.load(os.environ.get("ORG_AUTONOMY") or os.path.join(HERE, "..", "policy", "autonomy.yml"))
    mine = {}
    try:
        content = api(f"repos/{repo}/contents/.github/autonomy.yml?ref={default}").get("content", "")
        path = os.path.join(tempfile.mkdtemp(), "autonomy.yml")
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(content))
        mine = autonomy.load(path)
    except RuntimeError as e:
        # Only a file that is not there is no file: any other failure would
        # read a repository that turned the autopilot off as one that has it on.
        if "404" not in str(e) and "Not Found" not in str(e):
            raise
    return autonomy.merge(org, mine)


def find_pr(repo, sha, default):
    for p in api(f"repos/{repo}/commits/{sha}/pulls") or []:
        if p.get("merged_at") and p.get("merge_commit_sha") == sha and (p.get("base") or {}).get("ref") == default:
            return {"number": p["number"], "title": p.get("title", ""), "url": p.get("html_url", ""),
                    "head_sha": p["head"]["sha"], "head_ref": p["head"].get("ref", ""),
                    "labels": [l["name"] for l in p.get("labels") or []]}
    return None


def checks_at(repo, sha):
    """{check name: success, or the first conclusion that is not}, every page."""
    out = {}
    for line in api_lines(f"repos/{repo}/commits/{sha}/check-runs?filter=latest&per_page=100",
                          '.check_runs[] | [.name, (.conclusion // .status)] | @json'):
        name, concl = json.loads(line)
        if out.get(name, "success") == "success":
            out[name] = concl
    return out


def failed_jobs(repo, run_id):
    return [json.loads(l) for l in api_lines(f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100",
                                             '.jobs[] | select(.conclusion == "failure" or .conclusion == "timed_out") | .name | @json')]


def infra_cause(log):
    """The first line of LOG that shows the runner or a registry failed the
    job (autopilot.INFRA: a runner shut down, lost or out of disk, killed
    with exit code 143, a registry's 429 or refusal), "" when none (#1272).
    Not autopilot.infra_failure as a whole: its GitHub-transient reading
    (autopilot.TRANSIENT) takes any `timeout`, `timed out`, `connection
    reset` or 5xx line, which a test the merge broke can print, and such a
    red is the merge's, reverted as before. Pure."""
    for line in str(log or "").splitlines():
        if autopilot.INFRA.search(line):
            return line.strip()
    return ""


def infra_line(repo, run):
    """infra_cause's line in the log of a failed job of the run's attempt
    that failed (#1272): each failed job in turn (the first 100 the API
    lists), the first line found; "" when none shows one or the jobs cannot
    be read (the revert as before)."""
    attempt = int(run.get("run_attempt") or 1)
    try:
        jobs = [json.loads(l) for l in api_lines(f"repos/{repo}/actions/runs/{run['id']}/attempts/{attempt}/jobs?per_page=100",
                                                 '.jobs[] | select(.conclusion == "failure" or .conclusion == "timed_out") | [.id, .name] | @json')]
    except (RuntimeError, ValueError):
        # No detail: gh's error names the repository, which may be private.
        print("::warning::A run's failed jobs could not be read: its red is taken as the merge's.")
        return ""
    for job_id, _name in jobs:
        try:
            line = infra_cause(gh("api", f"repos/{repo}/actions/jobs/{job_id}/logs"))
        except RuntimeError:
            continue
        if line:
            return line
    return ""


def issue_for(repo, sha):
    """The Bug issue dilux-bot opened for this merge, from the issue list (not
    the search, which lags): every issue labelled `revert` it opened."""
    issues = [json.loads(l) for l in api_lines(f"repos/{repo}/issues?state=all&labels=revert&creator={BOT}&per_page=100",
                                               'map(select(.pull_request == null) | {number, body}) | .[] | @json')]
    return already_issue(issues, sha)


def revert_items(repo):
    """Every issue and pull request labelled `revert` dilux-bot opened, in
    every state."""
    return [json.loads(l) for l in api_lines(
        f"repos/{repo}/issues?state=all&labels=revert&creator={BOT}&per_page=100",
        '.[] | {number, state, state_reason, body, pull_request, user: {login: .user.login}} | @json')]


def is_settled(repo, number):
    """Whether dilux-bot left its settled marker on the issue."""
    bodies = [json.loads(l) for l in api_lines(f"repos/{repo}/issues/{number}/comments?per_page=100",
                                               f'.[] | select(.user.login == "{BOT}") | .body | @json')]
    return any((b or "").startswith(SETTLED) for b in bodies)


def to_settle(repo):
    """The Bug issues whose revert is settled now (#1381): numbers. Only a
    closed one, or one whose revert pull request closed, has its comments
    read, for the marker."""
    items = revert_items(repo)
    out = []
    for i in items:
        if i.get("pull_request") is not None or REOPENS not in (i.get("body") or ""):
            continue
        if (i.get("user") or {}).get("login", BOT) != BOT:
            continue
        pr = as_pr(revert_pr_of(i["number"], items))
        if settle(i, pr) != "none" and not is_settled(repo, i["number"]):
            out.append(i["number"])
    return out


def write_output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={value}\n")


def write_summary(text):
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def plan_item(action, repo, run, pr):
    """One item of the plan: numbers only. A job's outputs are dropped when
    they hold a masked value, and a private repository's details stay out of
    this public repository's logs; `act` reads the rest again."""
    return {"kind": action, "repo_id": int(repo["id"]), "run_id": int(run["id"]), "pr": int(pr["number"])}


def mask(repo, bare=True):
    """This repository is public, and so are its logs: a private repository's
    name never shows in them. The scan masks only the full name: it never
    prints a private repository's, and a bare name that is also a word of the
    plan (revert, kind, pr) would make GitHub drop the plan output."""
    print(f"::add-mask::{repo['full_name']}")
    if bare:
        print(f"::add-mask::{repo['name']}")


def is_private(repo):
    """Private unless the API says it is not."""
    return repo.get("private") is not False


def scan():
    head = "## Red default branches (G8)\n"
    org = autonomy.merge(autonomy.load(os.environ.get("ORG_AUTONOMY") or os.path.join(HERE, "..", "policy", "autonomy.yml")), {})
    why = stopped(os.environ.get("DX_AUTOPILOT", ""), org)
    if why:
        write_output("plan", "[]")
        write_summary(f"{head}\nNothing is re-run or reverted: {why}.")
        return 0
    lines, plan = [], []
    repos = [json.loads(l) for l in api_lines("installation/repositories?per_page=100", ".repositories[] | @json")]
    for r in repos:
        if r.get("archived") or r.get("disabled"):
            continue
        full, default, private = r["full_name"], r.get("default_branch") or "main", is_private(r)
        if private:
            mask(r, bare=False)
        say = lambda workflow, verdict, why, url=None: lines.append(
            f"- **A private repository**: {verdict}." if private else report_line(full, workflow, verdict, why, url))
        try:
            why = stopped(os.environ.get("DX_AUTOPILOT", ""), repo_policy(full, default))
            if why:
                say("every workflow", "skipped", why)
                continue
            runs = (api(f"repos/{full}/actions/runs?branch={default}&event=push&per_page={RUNS_READ}") or {}).get("workflow_runs") or []
            groups = {}
            for run in runs:
                if run.get("head_branch") == default:
                    groups.setdefault(run["workflow_id"], []).append(run)
            reverting = set()
            for wruns in groups.values():
                workflow = wruns[0].get("name") or "a workflow"
                state, run, why = pick(wruns)
                if state == "flaky?":
                    first = (api(f"repos/{full}/actions/runs/{run['id']}/attempts/1") or {}).get("conclusion")
                    if flaky(first):
                        say(workflow, "flaky", "it failed, then passed when re-run; nothing is reverted", run["html_url"])
                    continue
                if state == "none" and why.startswith("red"):
                    say(workflow, "left alone", why)
                if state != "red":
                    continue
                pr = find_pr(full, run["head_sha"], default)
                failed = failed_jobs(full, run["id"])
                checks = checks_at(full, pr["head_sha"]) if pr else {}
                action, why = assess(run, pr, failed, checks)
                if action == "revert":
                    # #1272: the infrastructure's red is not the merge's.
                    action, why = assess(run, pr, failed, checks, infra=infra_line(full, run))
                if action == "revert" and (run["head_sha"] in reverting or issue_for(full, run["head_sha"])):
                    action, why = assess(run, pr, failed, {}, already=True)
                say(workflow, {"none": "left alone", "rerun": "re-run planned", "revert": "revert planned"}[action], why, run["html_url"])
                if action == "revert":
                    reverting.add(run["head_sha"])
                if action in ("rerun", "revert"):
                    plan.append(plan_item(action, r, run, pr))
            for n in to_settle(full):
                say("a revert", "settle planned", f"its Bug issue #{n} is settled: the revert merged or was turned down")
                plan.append({"kind": "settle", "repo_id": int(r["id"]), "issue": int(n)})
        except (RuntimeError, KeyError, ValueError) as e:
            say("every workflow", "not read", str(e)[:200])
    write_output("plan", json.dumps(plan, separators=(",", ":")))
    write_summary(head + "\n" + ("\n".join(lines) if lines else "Every default branch read is green, or red before any merge seen here."))
    return 0


def locate():
    """The plan's repository, by its id: its name for the next steps' token,
    masked first when it is private."""
    item = json.loads(os.environ["ITEM"])
    r = api(f"repositories/{item['repo_id']}")
    if is_private(r):
        mask(r)
    write_output("name", r["name"])
    return 0


def read_item(planned):
    """Everything the texts need, read again with the repository's own token."""
    r = api(f"repositories/{planned['repo_id']}")
    repo = r["full_name"]
    run = api(f"repos/{repo}/actions/runs/{planned['run_id']}")
    pr = api(f"repos/{repo}/pulls/{planned['pr']}")
    return repo, run, pr, {
        "repo": repo, "default": r.get("default_branch") or "main", "sha": run["head_sha"], "run_url": run["html_url"],
        "workflow": run.get("name") or "a workflow", "failed": failed_jobs(repo, run["id"]),
        "pr": pr["number"], "pr_title": pr.get("title", ""), "pr_url": pr["html_url"], "private": is_private(r)}


def labels_yml():
    """labels.yml's labels every repository has (#805: its `labels:`; a
    list before it)."""
    data = autonomy.read_yaml(os.path.join(HERE, "..", "labels.yml"))
    return (data.get("labels") or []) if isinstance(data, dict) else (data or [])


def ensure_label(repo, name):
    try:
        api(f"repos/{repo}/labels/{name}")
        return
    except RuntimeError as e:
        if "404" not in str(e) and "Not Found" not in str(e):
            raise
    spec = next((l for l in labels_yml() if l.get("name") == name), {})
    gh("label", "create", name, "--repo", repo, "--color", spec.get("color", "B60205"), "--description", spec.get("description", ""))


def open_issue(repo, item, tmp, comment=None, reopens=True):
    body = os.path.join(tmp, "issue.md")
    with open(body, "w", encoding="utf-8") as fh:
        fh.write(issue_body(item, reopens))
    issue = gh("issue", "create", "--repo", repo, "--title", issue_title(item), "--body-file", body, "--label", "revert").strip().rsplit("/", 1)[-1]
    try:
        gh("api", "-X", "PATCH", f"repos/{repo}/issues/{issue}", "-f", "type=Bug")
    except RuntimeError as e:
        print(f"::warning::The issue's Type was not set: {detail(e)}")
    if comment:
        gh("issue", "comment", issue, "--repo", repo, "--body", comment)
    return issue


# Until act knows the repository is public, it treats it as private: no
# command, output or title reaches this public repository's logs.
PRIVATE = True


def detail(e):
    """An error's text for the log: only for a public repository."""
    return "details are kept out of this public log" if PRIVATE else str(e)[:200]


def run_git(args, env, check=True):
    """git, failing with its subcommand and exit code only: its command line
    holds the branch (words of the pull request's title) and the commit
    message, and its output may too."""
    out = subprocess.run(["git"] + list(args), env=env, capture_output=True, text=True)
    if check and out.returncode != 0:
        sub = next((a for a in args if not a.startswith("-") and a not in ("-C",) and not os.path.isabs(a)), "git")
        raise RuntimeError(f"git {sub} exited {out.returncode}")
    return out


def push_branch(repo, work, name, env):
    """The revert's commit on its branch, made again through the API so
    GitHub signs it (scripts/api-commit.py, #190). Fails with its exit code
    only, as run_git: its output may hold the branch."""
    out = subprocess.run([sys.executable, os.path.join(HERE, "api-commit.py"), "push", name, "--onto", "HEAD~1"],
                         cwd=work, env=dict(env, GITHUB_REPOSITORY=repo), capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"the signed push exited {out.returncode}")


def guarded_act():
    """act, whose failure in a private repository says only that it failed."""
    try:
        return act()
    except Exception as e:  # noqa: BLE001 - every failure, nothing of it printed
        if PRIVATE:
            print(f"::error::The act failed ({type(e).__name__}); details are kept out of this public log.")
            return 1
        raise


def act():
    global PRIVATE
    PRIVATE = True
    planned = json.loads(os.environ["ITEM"])
    if (os.environ.get("DX_AUTOPILOT", "") or "").strip().lower() == "off":
        print("Nothing is done: the organisation's DX_AUTOPILOT is off.")
        return 0
    if planned["kind"] == "settle":
        return act_settle(planned)
    repo, run, pr, item = read_item(planned)
    PRIVATE = item["private"]
    if planned["kind"] == "rerun":
        gh("api", "-X", "POST", f"repos/{repo}/actions/runs/{run['id']}/rerun-failed-jobs")
        print("The failed jobs run again; the next sweep reads their verdict.")
        return 0
    # Read again: nothing changed since the scan?
    if run.get("status") != "completed" or run.get("conclusion") not in RED or int(run.get("run_attempt") or 1) < 2:
        print("The run changed since the scan; the next sweep reads it again.")
        return 0
    # Still red now? A fix pushed since the scan makes the revert needless.
    latest = (api(f"repos/{repo}/actions/workflows/{run['workflow_id']}/runs?branch={item['default']}&event=push&status=completed&per_page=1")
              or {}).get("workflow_runs") or []
    if latest and latest[0].get("conclusion") == "success":
        print("The default branch is green again since the scan; nothing is reverted.")
        return 0
    if "reverted" in [l["name"] for l in pr.get("labels") or []] or issue_for(repo, item["sha"]):
        print("Already reverted.")
        return 0
    for name in ("revert", "reverted"):
        ensure_label(repo, name)
    files = api_lines(f"repos/{repo}/commits/{item['sha']}", ".files[] | .filename, (.previous_filename // empty)")
    with tempfile.TemporaryDirectory() as tmp:
        cannot = cannot_push(files)
        if cannot:
            issue = open_issue(repo, item, tmp, by_hand_comment(item, cannot))
            announce(repo, item, f"https://github.com/{repo}/issues/{issue}", by_hand=True)
            print(f"The revert is a person's: the issue (#{issue}) says why.")
            return 0
        # The revert first, on a branch of its own; the issue only once it applies.
        work = os.path.join(tmp, "repo")
        auth = base64.b64encode(f"x-access-token:{os.environ['GH_TOKEN']}".encode()).decode()
        env = dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
                   GIT_CONFIG_VALUE_0=f"AUTHORIZATION: basic {auth}", GIT_TERMINAL_PROMPT="0")
        git = lambda *a, check=True: run_git(["-C", work] + list(a), env, check)
        run_git(["clone", "-q", "--filter=blob:none", "--branch", item["default"], f"{GIT_BASE}{repo}", work], env)
        git("config", "user.name", BOT)
        git("config", "user.email", BOT_EMAIL)
        parents = len(api(f"repos/{repo}/commits/{item['sha']}").get("parents") or [])
        mainline = ["-m", "1"] if parents > 1 else []
        if git("revert", "--no-edit", "--no-commit", *mainline, item["sha"], check=False).returncode != 0:
            git("revert", "--abort", check=False)
            issue = open_issue(repo, item, tmp, by_hand_comment(item, "it does not revert cleanly on today's default branch: later changes touch the same lines"))
            announce(repo, item, f"https://github.com/{repo}/issues/{issue}", by_hand=True)
            print(f"The merge does not revert cleanly; the issue (#{issue}) says so.")
            return 0
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            issue = open_issue(repo, item, tmp, by_hand_comment(item, "reverting it changes nothing on today's default branch: the change is already undone, so the red has another cause"), reopens=False)
            print(f"The revert would be empty; the issue (#{issue}) says so.")
            return 0
        title = revert_title(item["pr_title"])
        git("commit", "-q", "-m", title, "-m", f"This reverts commit {item['sha']} (#{item['pr']}): the default branch went red after it merged.")
        issue = open_issue(repo, item, tmp)
        name = branch(issue, item["pr_title"])
        try:
            push_branch(repo, work, name, env)
            pbody = os.path.join(tmp, "pr.md")
            with open(pbody, "w", encoding="utf-8") as fh:
                fh.write(pr_body(item, issue, behaviour(work, env)))
            revert_url = gh("pr", "create", "--repo", repo, "--base", item["default"], "--head", name, "--title", title,
                            "--body-file", pbody, "--label", "revert").strip()
        except RuntimeError as e:
            # The issue stays, and stops the next sweep from trying again:
            # it says what failed and who does what.
            try:
                gh("issue", "comment", issue, "--repo", repo, "--body",
                   by_hand_comment(item, f"the revert pull request could not be opened (the branch `{name}` may hold the revert)"))
            except RuntimeError as c:
                print(f"::warning::The issue could not say so either: {detail(c)}")
            raise RuntimeError(f"the revert pull request could not be opened: {detail(e)}") from None
    gh("pr", "edit", str(item["pr"]), "--repo", repo, "--add-label", "reverted")
    announce(repo, item, revert_url if revert_url.startswith("https://") else f"https://github.com/{repo}/issues/{issue}")
    print(f"The revert is open; it closes #{issue}.")
    return 0


def act_settle(planned):
    """A revert's Bug issue whose revert merged or was turned down (#1381),
    read and decided again: the original issues reopen, or the revert is
    turned down; then the settled marker, so it happens once."""
    global PRIVATE
    r = api(f"repositories/{planned['repo_id']}")
    repo = r["full_name"]
    PRIVATE = is_private(r)
    n = int(planned["issue"])
    issue = api(f"repos/{repo}/issues/{n}")
    if ((issue.get("user") or {}).get("login") != BOT or issue.get("pull_request") is not None
            or "revert" not in [l["name"] for l in issue.get("labels") or []] or REOPENS not in (issue.get("body") or "")):
        print(f"Not a revert's Bug issue of {BOT}'s: nothing is done.")
        return 0
    found = revert_pr_of(n, revert_items(repo))
    revert_pr = None
    if found is not None:
        full = api(f"repos/{repo}/pulls/{found['number']}")
        if (full.get("user") or {}).get("login") != BOT or not (full.get("head") or {}).get("ref", "").startswith(f"revert/{n}-"):
            print(f"The revert pull request is not {BOT}'s: nothing is done.")
            return 0
        revert_pr = {"number": full["number"], "state": full.get("state"), "merged": bool(full.get("merged_at") or full.get("merged")),
                     "url": full.get("html_url", "")}
    what = settle({**issue, "settled": is_settled(repo, n)}, revert_pr)
    if what == "none":
        print("Nothing to settle now.")
        return 0
    original = original_of(issue.get("body"))
    if original is None:
        # A refusal is a decision too: recorded with the marker, or every
        # sweep plans this issue again and nothing ever shows it.
        return refuse(repo, n, "the Bug issue no longer names its original pull request, so nothing is reopened or closed;"
                               " a person settles it by hand")
    pr = api(f"repos/{repo}/pulls/{original}")
    labels = [l["name"] for l in pr.get("labels") or []]
    where = (revert_pr or {}).get("url") or f"https://github.com/{repo}/issues/{n}"
    if what == "reopen":
        if revert_pr is not None and "reverted" not in labels:
            issues = ", ".join(f"#{i}" for i in closed_by(repo, original)) or "none"
            return refuse(repo, n, f"the revert ({where}) merged, but #{original} is not labelled `reverted`, so nothing is"
                                   f" reopened; a person reopens what it closed ({issues}) by hand if the revert is right")
        for i in closed_by(repo, original):
            if (api(f"repos/{repo}/issues/{i}") or {}).get("state") == "closed":
                gh("issue", "reopen", str(i), "--repo", repo, "--comment",
                   f"Reopened: #{original} is reverted ({where}), the default branch went red after it merged; the cause is this issue's to fix.\n\n{AI_LINE}")
        said = f"The revert of #{original} merged: its issues are reopened."
    else:
        # Turned down: the Bug issue closes as not planned, and the original
        # is no longer `reverted`. Its issue was never reopened. A later
        # sweep still finds this Bug issue (issue_for, every state), so the
        # same merge is not proposed again.
        if issue.get("state") != "closed":
            gh("issue", "close", str(n), "--repo", repo, "--reason", "not planned", "--comment",
               f"Closed as not planned: the revert ({where}) was closed without merging, so #{original} stays.\n\n{AI_LINE}")
        if "reverted" in labels:
            gh("pr", "edit", str(original), "--repo", repo, "--remove-label", "reverted")
        said = f"The revert of #{original} was turned down: #{original} is no longer `reverted`, and its issues stay closed."
    gh("issue", "comment", str(n), "--repo", repo, "--body", f"{SETTLED}\n{said}\n\n{AI_LINE}")
    print(said if not PRIVATE else "Settled.")
    return 0


def refuse(repo, n, why):
    """Settle Bug issue N without acting: the marker, with why nothing was
    done, so the next sweep does not plan it again; and a warning."""
    print(f"::warning::A revert's Bug issue is settled without acting: {'see its comment' if PRIVATE else why}.")
    gh("issue", "comment", str(n), "--repo", repo, "--body", f"{SETTLED}\nSettled without acting: {why}.\n\n{AI_LINE}")
    return 0


def closed_by(repo, number):
    """The numbers of the issues pull request NUMBER closed."""
    refs = json.loads(gh("pr", "view", str(number), "--repo", repo, "--json", "closingIssuesReferences") or "{}")
    return [int(r["number"]) for r in refs.get("closingIssuesReferences") or []]


def announce(repo, item, url, by_hand=False):
    """A revert proposed (#1381): each issue the original pull request
    closed stays closed, so nothing that depends on it waits (#1347), and
    says where the revert is. It reopens once the revert merges (settle)."""
    try:
        for n in closed_by(repo, item["pr"]):
            gh("issue", "comment", str(n), "--repo", repo, "--body", proposed_comment(item, url, by_hand))
    except RuntimeError as e:
        print(f"::warning::The original issue was not told of the revert: {detail(e)}")



# --- the self-test ----------------------------------------------------------

def run_git_error():
    try:
        run_git(["-C", "/nonexistent-dx", "push", "-q", "origin", "HEAD:refs/heads/revert/40-a-secret-title"], dict(os.environ))
    except RuntimeError as e:
        return re.sub(r"exited \d+$", "exited N", str(e))
    return None


def self_test():
    failed = 0

    # C5: no test reaches the network; a call to gh fails the run.
    def offline(*args, **kwargs):
        raise AssertionError(f"the self-test called gh {' '.join(args[:2])}")
    globals()["gh"] = offline

    def check(name, got, want):
        nonlocal failed
        if got == want:
            print(f"ok   {name}")
        else:
            print(f"FAIL {name}: got {got!r}, want {want!r}")
            failed = 1

    org = autonomy.load(os.path.join(HERE, "..", "policy", "autonomy.yml"))
    pol = autonomy.merge(org, {})

    def run(i, concl, attempt=1, status="completed"):
        return {"id": i, "status": status, "conclusion": concl, "run_attempt": attempt, "head_sha": f"sha{i}",
                "html_url": f"https://github.com/DiluxOne/x/actions/runs/{i}"}

    pr = {"number": 12, "title": "fix(sync): retry once", "url": "https://github.com/DiluxOne/x/pull/12",
          "head_sha": "head12", "head_ref": "fix/9-retry", "labels": []}
    checks = {"checks / PHP 8.3": "success", "checks / PHPCS": "success"}

    # Where the red began.
    check("pick: green is healthy", pick([run(3, "success"), run(2, "failure")])[0], "healthy")
    state, r, _ = pick([run(5, "failure"), run(4, "failure"), run(3, "success")])
    check("pick: the red began on the oldest failure after a green run", (state, r["id"]), ("red", 4))
    check("pick: a run still going waits for the next sweep", pick([run(6, None, status="in_progress"), run(5, "failure"), run(4, "success")])[:2], ("none", None))
    check("pick: a re-run going does not move the red to a later merge", pick([run(6, "failure"), run(5, None, 2, "in_progress"), run(4, "success")])[:2], ("none", None))
    check("pick: and the report says so", pick([run(6, "failure"), run(5, None, 2, "in_progress"), run(4, "success")])[2].startswith("red"), True)
    check("pick: a run stuck before the last green one blocks nothing", pick([run(6, "failure"), run(5, "success"), run(4, None, status="queued")])[:2], ("red", run(6, "failure")))
    check("pick: a cancelled run is skipped", pick([run(6, "cancelled"), run(5, "failure"), run(4, "success")])[1]["id"], 5)
    check("pick: red on every run read is left to a person", pick([run(5, "failure"), run(4, "failure")])[:2], ("none", None))
    check("pick: green on a re-run asks whether it was flaky", pick([run(5, "success", 2), run(4, "success")])[0], "flaky?")

    # C1: a green pull request, red after its merge, red again on the re-run.
    first = run(4, "failure", 1)
    check("C1: the first red is re-run once, not reverted", assess(first, pr, ["checks / PHP 8.3"], checks)[0], "rerun")
    again = run(4, "failure", 2)
    check("C1: red again on the re-run: reverted", assess(again, pr, ["checks / PHP 8.3"], checks)[0], "revert")
    hub = "failed to fetch oauth token: unexpected status from POST request to https://auth.docker.io/token: 429 Too Many Requests"
    check("#1272 C1: red again for a registry's 429: re-run later, the line as the reason",
          (assess(again, pr, ["checks / PHP 8.3"], checks, infra=hub)[0], "auth.docker.io" in assess(again, pr, ["checks / PHP 8.3"], checks, infra=hub)[1]), ("rerun", True))
    check("#1272 C2: red again with no infrastructure line: reverted as before", assess(again, pr, ["checks / PHP 8.3"], checks, infra="")[0], "revert")
    check("#1272 C3: the infrastructure after the last re-run allowed: nothing reverted, the line reported",
          (assess(run(4, "failure", 3), pr, ["checks / PHP 8.3"], checks, infra=hub)[0], "auth.docker.io" in assess(run(4, "failure", 3), pr, ["checks / PHP 8.3"], checks, infra=hub)[1]), ("none", True))
    check("#1272 infra_cause: a registry's 429 is the infrastructure", infra_cause(f"> wp-env start\n{hub}\n##[error]exit 1"), hub)
    check("#1272 infra_cause: a runner lost is the infrastructure",
          infra_cause("##[error]The runner has received a shutdown signal."), "##[error]The runner has received a shutdown signal.")
    for said in ("1) SyncTest::test_retry_after_timeout", "Failed asserting that the request timed out.", "curl: (28) Operation timed out",
                 "> phpunit --timeout=30", "Error: connect ETIMEDOUT 10.0.0.1:443", "HTTP/1.1 503 Service Unavailable", "connection reset by peer"):
        check(f"#1272 infra_cause: a test's {said!r} is the merge's, not the infrastructure", infra_cause(f"> phpunit\n{said}\n##[error]exit 1"), "")
    # #1272: jobs that cannot be read are no infrastructure line, and the
    # warning never names the (maybe private) repository gh's error names.
    def unreadable(path, jq):
        raise RuntimeError(f"HTTP 404: Not Found (https://api.github.com/{path})")
    saved, globals()["api_lines"] = globals()["api_lines"], unreadable
    import contextlib
    import io
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        got = infra_line("DiluxOne/secret-repo", again)
    globals()["api_lines"] = saved
    check("#1272 infra_line: unreadable jobs are no line, and the warning keeps the repository out", (got, "secret-repo" in said.getvalue()), ("", False))
    item = {"repo": "DiluxOne/x", "sha": "abc123", "run_url": again["html_url"], "workflow": "Checks", "failed": ["checks / PHP 8.3"],
            "pr": 12, "pr_title": pr["title"], "pr_url": pr["url"], "default": "main"}
    ib = issue_body(item)
    check("C1: the issue links the merge", "https://github.com/DiluxOne/x/commit/abc123" in ib, True)
    check("C1: the issue links the failing run", again["html_url"] in ib, True)
    check("C1: the issue links the original pull request", pr["url"] in ib, True)
    pb = pr_body(item, 40)
    check("C1: the revert closes the new issue", "Closes #40." in pb, True)
    check("C1: the revert links the failing run", again["html_url"] in pb, True)
    check("C1: the revert's description has What changes and Why", ("## 📝 What changes" in pb, "## 💡 Why" in pb), (True, True))
    check("C1: the revert's title", revert_title(pr["title"]), "revert: fix(sync): retry once")
    check("C1: a long title stays within 72", len(revert_title("feat(x): " + "a" * 200)), 72)
    check("C1: the revert's branch", branch(40, pr["title"]), "revert/40-fix-sync-retry-once")
    check("C1: the branch passes the conventions", bool(re.match(r"^revert/[a-z0-9][a-z0-9._-]*$", branch(40, "Ünïcode: déjà vu!"))), True)
    wf = autonomy.read_yaml(os.path.join(HERE, "..", ".github", "workflows", "revert-on-red.yml"))
    cron = ((wf.get("on") or wf.get(True) or {}).get("schedule") or [{}])[0].get("cron", "")
    m = re.match(r"^\*/(\d+) \* \* \* \*$", cron)
    check("C1: the sweep runs often enough to revert within the hour (every 20 minutes or less)", bool(m) and int(m.group(1)) <= 20, True)

    # Nothing to revert.
    check("left alone: not a pull request's merge", assess(again, None, ["a"], {})[0], "none")
    check("left alone: already reverted (label)", assess(again, {**pr, "labels": ["reverted"]}, ["checks / PHP 8.3"], checks)[0], "none")
    check("left alone: already reverted (its issue)", assess(again, pr, ["checks / PHP 8.3"], checks, already=True)[0], "none")
    check("left alone: a revert's own merge, never reverted in turn", assess(again, {**pr, "head_ref": "revert/40-x", "title": "revert: x"}, ["checks / PHP 8.3"], checks)[0], "none")
    check("left alone: it was red on the pull request too", assess(again, pr, ["checks / PHP 8.3"], {"checks / PHP 8.3": "failure"})[0], "none")
    check("left alone: the failed job never ran on the pull request", assess(again, pr, ["deploy / dev build"], checks)[0], "none")
    check("left alone: no failed job named", assess(again, pr, [], checks)[0], "none")

    # C2: failed once, passed on the re-run.
    state, r, _ = pick([run(4, "success", 2), run(3, "success")])
    check("C2: a run green on its re-run is flaky when its first attempt failed", (state, flaky("failure")), ("flaky?", True))
    check("C2: not flaky when the first attempt passed too", flaky("success"), False)
    line = report_line("DiluxOne/x", "Checks", "flaky", "it failed, then passed when re-run; nothing is reverted", r["html_url"])
    check("C2: the run says it was flaky, and nothing is reverted", ("flaky" in line, "nothing is reverted" in line), (True, True))

    # C3: DX_AUTOPILOT=off.
    check("C3: DX_AUTOPILOT=off stops it, and says why", stopped("off", pol), "the organisation's DX_AUTOPILOT is off")
    check("C3: so does the autopilot off in a repository's policy", stopped("", autonomy.merge(org, {"autopilot": False})), "the autopilot is off in the policy")
    check("C3: on otherwise", stopped("", pol), None)
    with tempfile.TemporaryDirectory() as tmp:
        out, summary = os.path.join(tmp, "out"), os.path.join(tmp, "summary")
        saved = {k: os.environ.get(k) for k in ("DX_AUTOPILOT", "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY")}
        os.environ.update(DX_AUTOPILOT="off", GITHUB_OUTPUT=out, GITHUB_STEP_SUMMARY=summary)
        try:
            scan()
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        check("C3: the sweep plans nothing", open(out, encoding="utf-8").read().strip(), "plan=[]")
        check("C3: and its run says why", "Nothing is re-run or reverted: the organisation's DX_AUTOPILOT is off." in open(summary, encoding="utf-8").read(), True)

    # C4: the merge, within the platform lane only.
    def merge(repository="DiluxOne/.github", files=("README.md",), risk="low", complexity="low", blocking="false", ok="true", author=BOT, var="", p=pol):
        return decide(p, repository, list(files), risk, complexity, blocking, ok, author, var)
    check("C4: within the platform lane, it merges on its own", merge()[0], True)
    check("C4: a repository outside the lane waits for a person", merge(repository="DiluxOne/diluxone-offload-wordpress")[0], False)
    check("C4: a protected path waits for a person", merge(files=("scripts/revert.py",))[0], False)
    check("C4: risk above the lane's waits", merge(risk="high")[0], False)
    check("C4: complexity above the lane's waits", merge(complexity="high")[0], False)
    check("C4: a blocking review waits", merge(blocking="true")[0], False)
    check("C4: an untrue description waits", merge(ok="false")[0], False)
    check("C4: not dilux-bot's: a person merges", merge(author="someone")[0], False)
    check("C4: DX_AUTOPILOT=off: a person merges", merge(var="off")[0], False)
    check("C4: the lane off in the repository: a person merges", merge(p=autonomy.merge(org, {"lanes": {"platform": {"enabled": False}}}))[0], False)
    why = merge(repository="DiluxOne/diluxone-offload-wordpress")[1]
    wc = wait_comment(why, "https://github.com/DiluxOne/diluxone-offload-wordpress/pull/41")
    check("C4: its issue shows the action and its URL", "Approve and merge https://github.com/DiluxOne/diluxone-offload-wordpress/pull/41" in wc, True)
    check("C4: and why it waits", why in wc, True)
    done = wait_comment("merges by policy", "https://github.com/DiluxOne/.github/pull/41", merging=True)
    check("C4: once it merges by policy, the comment no longer asks for a person", ("Approve and merge" in done, done.startswith(WAIT)), (False, True))
    bh = by_hand_comment(item, "it does not revert cleanly")
    check("C4: a revert that does not apply says why and who does what", ("it does not revert cleanly" in bh, f"Revert #12 by hand: {pr['url']}" in bh), (True, True))
    check("a merge that changed workflow files is a person's revert", bool(cannot_push(["README.md", ".github/workflows/ci.yml"])), True)
    check("a merge of anything else is dilux-bot's", cannot_push(["README.md", "src/a.php"]), None)
    check("never twice: the issue that names the merge is found", already_issue([{"number": 3, "body": "x"}, {"number": 9, "body": "Merge: `abc123`"}], "abc123"), 9)
    check("never twice: none names it", already_issue([{"number": 3, "body": "x"}], "abc123"), None)

    # The plan and the act job never carry a repository's name (#142's local review).
    pi = plan_item("revert", {"id": 7, "name": "secret", "full_name": "DiluxOne/secret"}, again, pr)
    check("the plan holds numbers only", (sorted(pi), all(isinstance(pi[k], int) for k in ("repo_id", "run_id", "pr"))), (["kind", "pr", "repo_id", "run_id"], True))
    ror = open(os.path.join(HERE, "..", ".github", "workflows", "revert-on-red.yml"), encoding="utf-8").read()
    actjob = ror[ror.index("\n  act:"):]
    check("the act job reads no name from the plan", re.search(r"matrix\.item\.(repo|name|private)\b", actjob), None)
    check("the act job's tokens are for the repository `locate` named", actjob.count("repositories: ${{ steps.where.outputs.name }}"), 3)
    check("`locate` runs before any token for the repository", actjob.index("revert.py locate") < actjob.index("id: rerun") < actjob.index("id: revert") < actjob.index("id: settle"), True)
    settle_step = actjob[actjob.index("id: settle"):actjob.index("- name: Act")]
    check("#1381: the settle token asks for issues and pull requests alone",
          sorted(re.findall(r"permission-([a-z-]+): (\w+)", settle_step)), [("issues", "write"), ("pull-requests", "write")])

    # scan and locate, offline, over a private repository: masked, counted, never named.
    def scan_private():
        secret = {"id": 7, "name": "secret-pro", "full_name": "DiluxOne/secret-pro", "private": True, "default_branch": "main"}
        answers = {
            "repos/DiluxOne/secret-pro/actions/runs?branch=main&event=push&per_page=100": {"workflow_runs": [
                {**run(5, "failure"), "head_sha": "sha5", "workflow_id": 1, "head_branch": "main", "name": "Secret checks"},
                {**run(4, "success"), "workflow_id": 1, "head_branch": "main", "name": "Secret checks"}]},
            "repos/DiluxOne/secret-pro/commits/sha5/pulls": [{"number": 12, "title": "feat: the secret thing", "html_url": "u", "merged_at": "t",
                                                             "merge_commit_sha": "sha5", "base": {"ref": "main"}, "head": {"sha": "h", "ref": "feat/1-x"}, "labels": []}],
            "repositories/7": secret,
        }

        def fake_api(path, *args):
            if "contents/.github/autonomy.yml" in path:
                raise RuntimeError("HTTP 404: Not Found")
            return answers[path]

        def fake_lines(path, jq):
            if path.startswith("installation/repositories"):
                return [json.dumps(secret)]
            if "/jobs" in path:
                return ['"checks / PHP 8.3"']
            if "/check-runs" in path:
                return ['["checks / PHP 8.3", "success"]']
            return []

        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            out, summary = os.path.join(tmp, "out"), os.path.join(tmp, "summary")
            saved = {k: globals()[k] for k in ("api", "api_lines")}
            env = {k: os.environ.get(k) for k in ("DX_AUTOPILOT", "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "ITEM")}
            globals().update(api=fake_api, api_lines=fake_lines)
            os.environ.update(DX_AUTOPILOT="", GITHUB_OUTPUT=out, GITHUB_STEP_SUMMARY=summary, ITEM=json.dumps({"kind": "rerun", "repo_id": 7, "run_id": 5, "pr": 12}))
            printed = io.StringIO()
            try:
                with contextlib.redirect_stdout(printed):
                    scan()
                    locate()
            finally:
                globals().update(saved)
                for k, v in env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
            return printed.getvalue(), open(out, encoding="utf-8").read(), open(summary, encoding="utf-8").read()

    printed, outputs, report = scan_private()
    plan = json.loads(next(l for l in outputs.split("\n") if l.startswith("plan="))[len("plan="):])
    check("a repository whose visibility the API does not give counts as private", (is_private({}), is_private({"private": False})), (True, False))
    check("scan: a private repository's red is planned, numbers only", plan, [{"kind": "rerun", "repo_id": 7, "run_id": 5, "pr": 12}])
    check("scan: its name is masked before anything prints it", printed.index("::add-mask::DiluxOne/secret-pro") < printed.index("## Red default branches"), True)
    check("scan: the report counts it and names nothing of it", ("A private repository" in report, any(w in report for w in ("secret", "Secret", "#12", "PHP"))), (True, False))
    check("scan: the plan output is not dropped by a mask of a bare name", "::add-mask::secret-pro\n" in printed.split("## Red default branches")[0], False)
    check("locate: masks it again in its own job, then names it for the token", ("::add-mask::secret-pro" in printed.split("## Red default branches")[1], "name=secret-pro" in outputs), (True, True))

    # act, offline: a local repository in place of GitHub, gh and the API faked.
    def act_offline(conflict=False, files=("src/a.txt",), kind="revert", green_since=False, undone=False, private=False, refuse_push=False, out=None):
        calls = []
        with tempfile.TemporaryDirectory() as base:
            src = os.path.join(base, "DiluxOne", "x")
            sh = lambda *a: subprocess.run(["git", "-C", src] + list(a), capture_output=True, text=True, check=True).stdout.strip()
            os.makedirs(os.path.join(src, "src"))
            subprocess.run(["git", "init", "-q", "-b", "main", src], check=True)
            sh("config", "user.name", "t")
            sh("config", "user.email", "t@example.com")
            open(os.path.join(src, "src", "a.txt"), "w").write("one\n")
            sh("add", "-A")
            sh("commit", "-q", "-m", "first")
            open(os.path.join(src, "src", "a.txt"), "w").write("two\n")
            sh("commit", "-q", "-am", "fix(sync): retry once (#12)")
            merge = sh("rev-parse", "HEAD")
            if conflict or undone:
                open(os.path.join(src, "src", "a.txt"), "w").write("three\n" if conflict else "one\n")
                sh("commit", "-q", "-am", "later")
            sh("switch", "-q", "-c", "elsewhere")  # main is not checked out: a push to a branch of it is accepted
            if refuse_push:
                hook = os.path.join(src, ".git", "hooks", "pre-receive")
                with open(hook, "w") as fh:
                    fh.write("#!/bin/sh\necho 'refused: fix(sync): retry once' >&2\nexit 1\n")
                os.chmod(hook, 0o755)
            answers = {
                "repositories/7": {"full_name": "DiluxOne/x", "name": "x", "default_branch": "main", "private": private},
                "repos/DiluxOne/x/actions/runs/4": {"id": 4, "status": "completed", "conclusion": "failure", "run_attempt": 2,
                                                    "head_sha": merge, "html_url": again["html_url"], "name": "Checks", "workflow_id": 99},
                "repos/DiluxOne/x/actions/workflows/99/runs?branch=main&event=push&status=completed&per_page=1":
                    {"workflow_runs": [{"conclusion": "success" if green_since else "failure"}]},
                "repos/DiluxOne/x/pulls/12": {"number": 12, "title": pr["title"], "html_url": pr["url"], "labels": []},
                f"repos/DiluxOne/x/commits/{merge}": {"parents": [{"sha": "p"}]},
                "repos/DiluxOne/x/labels/revert": {"name": "revert"},
                "repos/DiluxOne/x/labels/reverted": {"name": "reverted"},
            }

            def fake_api(path, *args):
                calls.append(("api", path))
                return answers[path]

            def fake_lines(path, jq):
                calls.append(("lines", path))
                if "/jobs" in path:
                    return ['"checks / PHP 8.3"']
                if "/issues?" in path:
                    return []
                return list(files)

            def fake_gh(*args, input_text=None):
                calls.append(("gh",) + args[:2])
                return "https://github.com/DiluxOne/x/issues/40\n" if args[:2] == ("issue", "create") else "{}"

            saved = {k: globals()[k] for k in ("api", "api_lines", "gh", "GIT_BASE", "push_branch")}
            env = {k: os.environ.get(k) for k in ("ITEM", "GH_TOKEN", "DX_AUTOPILOT")}
            # GitHub's API is played by the local remote: the push is git's.
            def git_push(repo, work, name, env):
                calls.append(("push", name))
                run_git(["-C", work, "push", "-q", "origin", f"HEAD:refs/heads/{name}"], env)
            globals().update(api=fake_api, api_lines=fake_lines, gh=fake_gh, GIT_BASE=base + os.sep, push_branch=git_push)
            os.environ.update(ITEM=json.dumps({"kind": kind, "repo_id": 7, "run_id": 4, "pr": 12}), GH_TOKEN="t", DX_AUTOPILOT="")
            import contextlib
            import io
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    rc = guarded_act() if refuse_push else act()
            finally:
                if out is not None:
                    out.append((rc if "rc" in locals() else None, buf.getvalue()))
                print(buf.getvalue(), end="")
                globals().update(saved)
                for k, v in env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
            pushed = subprocess.run(["git", "-C", src, "log", "-1", "--format=%s", "revert/40-fix-sync-retry-once"], capture_output=True, text=True)
            return calls, (pushed.stdout.strip() if pushed.returncode == 0 else None)

    calls, pushed = act_offline()
    gh_calls = [c[1:] for c in calls if c[0] == "gh"]
    check("act: the revert is pushed on its branch", pushed, "revert: fix(sync): retry once")
    check("#190: through push_branch, the signed push", [c for c in calls if c[0] == "push"], [("push", "revert/40-fix-sync-retry-once")])
    check("act: the issue, then the pull request, then `reverted`", [c for c in gh_calls if c in (("issue", "create"), ("pr", "create"), ("pr", "edit"))],
          [("issue", "create"), ("pr", "create"), ("pr", "edit")])
    lookup = [c[1] for c in calls if c[0] == "lines" and "/issues?" in c[1]]
    check("act: never twice reads the `revert` issues dilux-bot opened, in every state",
          bool(lookup) and all(k in lookup[0] for k in ("state=all", "labels=revert", f"creator={BOT}")), True)
    saved_api = globals()["api"]

    def no_access(path, *args):
        raise RuntimeError("HTTP 403: Resource not accessible by integration")
    globals()["api"] = no_access
    try:
        ensure_label("DiluxOne/x", "revert")
        raised = False
    except RuntimeError:
        raised = True
    finally:
        globals()["api"] = saved_api
    check("act: a label read that fails, not missing, stops the act", raised, True)
    globals()["api"] = no_access
    try:
        repo_policy("DiluxOne/x", "main")
        raised = False
    except RuntimeError:
        raised = True
    finally:
        globals()["api"] = saved_api
    check("scan: a repository's policy that cannot be read is not read as on", raised, True)

    def missing(path, *args):
        raise RuntimeError("HTTP 404: Not Found")
    globals()["api"] = missing
    try:
        check("scan: a repository without a policy of its own has the organisation's", repo_policy("DiluxOne/x", "main")["autopilot"], True)
    finally:
        globals()["api"] = saved_api
    seen = []
    calls, pushed = act_offline(private=True, refuse_push=True, out=seen)
    rc, log = seen[0]
    check("act: a private repository's refused push fails the job", (rc, pushed), (1, None))
    check("act: and its log holds no title, branch or command", any(w in log for w in ("retry", "fix(sync)", "revert/40", "push -q", "refused")), False)
    check("act: and the issue still says who does what", ("issue", "comment") in [c[1:] for c in calls if c[0] == "gh"], True)
    check("act: git fails with its subcommand and exit code only", run_git_error(), "git push exited N")
    calls, pushed = act_offline(green_since=True)
    check("act: green again since the scan, nothing is reverted", (pushed, any(c[0] == "gh" for c in calls)), (None, False))
    calls, pushed = act_offline(undone=True)
    gh_calls = [c[1:] for c in calls if c[0] == "gh"]
    check("act: a merge already undone opens the issue alone, saying so", (pushed, ("issue", "comment") in gh_calls, ("pr", "create") in gh_calls), (None, True, False))
    calls, pushed = act_offline(kind="rerun")
    gh_calls = [c[1:] for c in calls if c[0] == "gh"]
    check("act: a first red re-runs its failed jobs, and nothing else", (gh_calls, pushed), ([("api", "-X")], None))
    calls, pushed = act_offline(conflict=True)
    gh_calls = [c[1:] for c in calls if c[0] == "gh"]
    check("act: a revert that does not apply opens the issue alone", (pushed, ("issue", "create") in gh_calls, ("issue", "comment") in gh_calls, ("pr", "create") in gh_calls), (None, True, True, False))
    calls, pushed = act_offline(files=("src/a.txt", ".github/workflows/ci.yml"))
    gh_calls = [c[1:] for c in calls if c[0] == "gh"]
    check("act: a merge that changed workflow files opens the issue alone", (pushed, ("issue", "create") in gh_calls, ("pr", "create") in gh_calls), (None, True, False))

    # The workflows that apply it.
    am = open(os.path.join(HERE, "..", ".github", "workflows", "auto-merge.yml"), encoding="utf-8").read()
    check("auto-merge.yml decides a revert pull request with this script", "scripts/revert.py\" decide" in am, True)
    check("auto-merge.yml posts the wait comment on the revert's issue", "revert.py\" wait-comment" in am, True)
    check("auto-merge.yml updates that comment once the revert merges by policy", 'MERGING="$ok"' in am, True)
    g8 = am[am.index("name: A revert pull request (G8)"):am.index("name: A sync run's pull request")]
    check("auto-merge.yml: only a missing .github/autonomy.yml reads as none; any other failure leaves it to a person",
          ("|| : >" not in g8, "grep -qE '404|Not Found'" in g8, 'if [ "$read_ok" = false ]; then' in g8), (True, True, True))
    check("the labels exist in labels.yml", {"revert", "reverted"} <= {l.get("name") for l in labels_yml()}, True)

    if not failed:
        print("all tests passed")
    return failed


def main(argv):
    mode = argv[0] if argv else ""
    if mode == "--test":
        return self_test()
    if mode == "scan":
        return scan()
    if mode == "locate":
        return locate()
    if mode == "act":
        return guarded_act()
    if mode == "decide":
        files = [l.strip() for l in open(os.environ["FILES"], encoding="utf-8") if l.strip()] if os.environ.get("FILES") else []
        ok, why = decide(autonomy.policy_in_force(), os.environ.get("GITHUB_REPOSITORY", ""), files, os.environ.get("RISK", ""),
                         os.environ.get("COMPLEXITY", ""), os.environ.get("BLOCKING", ""), os.environ.get("DESCRIPTION_OK", ""),
                         os.environ.get("AUTHOR", ""), os.environ.get("DX_AUTOPILOT", ""))
        print(why)
        return 0 if ok else 1
    if mode == "wait-comment":
        print(wait_comment(os.environ.get("WHY", "").strip().rstrip("."), os.environ["PR_URL"], os.environ.get("MERGING") == "true"))
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
