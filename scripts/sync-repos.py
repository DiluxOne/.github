#!/usr/bin/env python3
"""Keep every repository of the organisation in step with this one.

What GitHub lets the organisation hold itself (rulesets, issue types and
fields, Projects, secrets, the community files of this repository) lives
there. What it does not, this script brings to every repository that is not
archived and not excluded in repos.yml:

  labels    labels.yml: creates each label or brings its colour and
            description in line, after one read of the repository's labels,
            so only a label missing or different is written (#1200); never
            deletes one. Then (#803) the open
            issues lose the labels retired from it: `enhancement` and `bug`
            (their Type set from them first when they have none, a Type
            already set kept) and `needs:maintainer` (moved to
            `needs-human`).
  settings  repos.yml `settings` and `security` (Dependabot's alerts and
            security updates among them, and, on a public repository, every
            outside contributor's workflow runs approved by a maintainer,
            #488), through the API.
  security  the organisation's code security configuration repos.yml
            `security: configuration` names for the repository's
            visibility (#562, #603: one name, or `public` / `private`, the
            latter for internal too), attached to the repository when it
            is not, and kept the default for new ones of that visibility;
            none for a visibility the mapping does not name: secret
            scanning and push protection are its, never a per-repository
            setting.
  rulesets  the organisation's custom property (org.yml `adopted-property`,
            dx-adopted) set to true on every repository repos.yml lists
            (#562); then, once, the org rulesets ("org: main", "org: release
            tag creation", "org: release tags") moved from their list of
            names to the repositories with the property, only after every
            adopted one holds it, and never while that list covers a
            repository repos.yml does not list or excludes (it names them).
            Then (#748) the required workflow in a ruleset of its own, "org:
            required workflow": created first with "org: main"'s `workflows`
            rule as it is (org-pull-request.yml at `v7`), its target, bypass
            actors and `ref_name`, and only then that rule taken out of "org:
            main", which keeps its other rules everywhere. It leaves out the
            test repository (org.yml `test-repo`) by a second custom property,
            org.yml `test-property` (dx-engine-test), true there alone, once
            that repository has its own pull-request caller
            (workflow-templates/test-pull-request.yml) on its default branch;
            until then it covers it, and says so. A ruleset whose conditions
            would lack `ref_name` or `repository_property` is never written.
  pending   the repositories repos.yml lists that do not hold that
            property yet, one per line (#562): what org-adopt.yml adopts,
            read from the organisation rather than from a push, so a run
            GitHub drops while it waits loses no adoption. Nothing until the
            org rulesets cover the repositories by the property.
  project   the repository linked to its Project (its entry's `project`);
            said when it has none.
  files     repos.yml `files` (CODEOWNERS), the opening block of
            AGENTS.md (agents-block.md, between its dx:org markers; a
            repository agents work in with no AGENTS.md gets one of the
            block alone, and one with no CLAUDE.md a CLAUDE.md of
            `@AGENTS.md`, #1303) and, in
            a public repository (its visibility on GitHub) whose kind's pack
            names a `readme-block`, that block at the end of its README.md,
            between its dx:dev-build markers (#1128; never a README.md
            created). These
            never go straight to main: for a repository whose files differ,
            it opens an issue (Type Task, its body a PRD that passes G1,
            #432) and a pull request that closes it.
            When this checkout is a commit merged into main, with nothing the
            sync reads changed locally, the issue carries the run's marker
            and `lane:org-sync`, and the autonomy policy accepts it (and may
            merge its pull request) with no person (policy/autonomy.yml,
            lane org-sync, #155); otherwise the maintainer accepts the issue
            and merges, like any other change. Its own open pull request is
            judged first (#1708): one with a commit not of dilux-bot is left
            as it is, saying whose; one whose files are what a run writes
            now, from the sources its issue's marker names, stays open, as
            does one whose sources cannot be read (a warning); any
            other is replaced, a new issue and pull request first, then the
            old pull request and its issue closed with a comment that links
            the new one (none closed when the new one cannot be opened).
  dependabot  .github/dependabot.yml, written from the template of the
            repository's kind (kinds/<kind>/dependabot.yml, else
            policy/dependabot.default.yml) with only the ecosystems it has
            (github-actions always; npm, composer, docker by their manifest at
            its root) and what repos.yml `dependabot` adds for it. Its own
            issue and pull request, as `files` opens them, which a person
            accepts by policy as the org-sync lane's `dependabot` run (#562):
            kept apart from the shared files, one pull request each. Not in
            `all`.
  pre-pr    `make pre-pr`, the one check before a pull request (#479): a
            repository whose kind's pack has `pre-pr-make` gets dx.mk,
            written from it (scripts/pre-pr.py render), and its Makefile
            includes it (one is created where it has none; a Makefile whose
            own `pre-pr` has a recipe keeps it, and the pull request says to
            make it a prerequisite). Its own issue and pull request, as
            `files` opens them, the org-sync lane's `pre-pr` run (#562). A repository of no
            kind, or of a kind with no `pre-pr-make`, gets nothing. Not in
            `all`.
  own-checks  a repository whose kind asks for it (kinds/<kind>/pack.yml,
            `own-checks`) gets a ruleset named "own checks" requiring its own
            jobs' checks, from its last merged pull request, and the
            integration checks its caller of plugin-tests-wp.yml runs
            (#1517); one that exists only gains those it lacks (and the PHP
            floor's, #1118). Then its rulesets the organisation's cover
            (another one on the default branch, a tag ruleset the same as the
            organisation's) are deleted. A repository whose repos.yml entry
            names its `required-checks` (#842; DiluxOne/.github: "Scripts
            (self-tests)" and "test-first / Test first") gets "own checks"
            requiring exactly those, not strict, in place of the pack's pick:
            created, or its required checks replaced in the whole ruleset
            the GET gave (never a part of its conditions); nothing deleted.
  callers   the workflows that call the shared ones, held job for job (and trigger for trigger, #324, and permission for
            permission, #329) to
            the templates in workflow-templates/ (repos.yml `callers`): the
            ones in `every-repository`, and any other whose shared workflows
            the repository calls. A caller it lacks of those, or of a template
            that calls its kind's battery (kinds/<kind>/pack.yml `workflows`),
            is written whole from its template, its inputs to fill in with
            the values repos.yml gives (its entry's `callers`, else `callers:
            defaults`, #562), so none is a placeholder: a repository being
            adopted, with no caller yet, gets them all (#552), and a caller
            still holding a template's placeholder gets the value. But the
            caller of its kind's release (one whose pack has
            `release.stable`, release-wp.yml) only when its entry gives its
            `slug` or that place publishes it (#671), and no caller that
            would still hold a placeholder, or a new one saying "Fill in":
            that file is left out, named with the input, the others go in.
            Nor, for a kind whose pack has `battery-needs` (#681), a
            caller of its battery to a repository whose root does not meet
            the pack's `detect` or lacks one of those files (a plugin with
            no readme.txt, main plugin file or composer.json gets no
            plugin-checks-wp.yml): the run says what it lacks; one it
            has is kept. Each template job must be there with the
            same `uses:`, `needs` (only the repository's own jobs may
            join them: a job of the template the template's job does not
            wait for differs, #757), `if`,
            `permissions`, `secrets` handling and inputs, but the inputs the
            template says to fill in (`repository-owned`). Inputs and jobs of
            the repository's own are never compared. Like `files`, it opens
            an issue (Type Task) and a pull request rewriting each caller
            that differs, only the jobs that differ, keeping the
            repository's values, header and own jobs, and taking the
            template's triggers where it lacks one (#324). A repository
            at an older major migrates first (docs/migrating.md), unless
            repos.yml names that major in `callers: migrates-from`: then it
            moves every call to the current major in the same pull request
            (#320). Each commit ends with `AI-assisted: yes` and the
            Assisted-by line, as dilux-agentic-workflow's check_commits asks
            (#681). Only a repository repos.yml lists: one it does not gets
            its callers with its adoption. The daily drift check runs it
            for every repository (org-drift.yml, #672); one whose callers
            pull request is open is skipped, and one repos.yml lists under
            `no-workflows` gets nothing, nor any call to GitHub (#681). Not in
            `all`: a template change is a pull request in every repository.
            `callers --dry-run --json` (#1175, the release lane's question
            before `v7` moves) writes nothing and prints no diff: one JSON
            list on stdout, {repo, verdict, why} per repository, the verdict
            `in-step`, `behind` (a caller out of step, its pull request still
            open, an older major, a move that waits, what only a person can
            bring in step; a caller of its battery held back until its root
            is ready, #681, is not), `unknown` (a read of GitHub failed) or `skipped`
            (`no-workflows`, this repository, one repos.yml does not list);
            what it says of each goes to stderr, and it exits 0. `--json`
            anywhere else is refused (exit 64).
  merge-queue  the merge queue (#451), from org.yml `merge-queue` (auto, on
            or off; auto when unset) and a repository's exception in
            repos.yml `merge-queue`: where it is on, a ruleset of the
            repository's own named "merge queue" requires it on the default
            branch, and the repository variable DX_MERGE_QUEUE is `on`, which
            the shared workflows read (the slow suites run in the queue's
            group, not on the pull request; the bot queues instead of merging).
            `auto` turns it on where GitHub allows it: a public repository, or
            a private one on GitHub Enterprise Cloud. Off, or not allowed, the
            ruleset is deleted and DX_MERGE_QUEUE is `off`: the repository is
            ready for the day it is allowed. It is turned on only once every
            check the repository's rules require (the organisation's rulesets
            that cover it, and its own) comes from a workflow that runs on
            `merge_group`, each check mapped to its workflow through the runs
            of its latest pull request (#562): one that does not, or that no
            workflow can be found for, keeps it off, and the drift check
            names the check and the workflow; else the queue would wait for
            checks that never run. Nor (#1809) while a workflow that runs on
            `merge_group` can run more jobs at once than org.yml
            `max-jobs-per-run` (100; a repository's exception in repos.yml),
            each file counted whole by scripts/run-jobs.py, or its count
            cannot be told (a matrix computed at run time with no
            `max-parallel`, a called workflow that cannot be read): it names
            the workflow, its count and the limit, keeps the queue off and
            ends normally. A queue already on is never turned off for this.
  environments  the environments of this repository that hold a key
            (#1529, org.yml `environments`: `engine-merge`, dilux-gate's,
            and `release`, dilux-release's): each limited to its branches
            and tags by custom deployment policies, any other policy
            deleted, and never bypassed by an admin. Once, not per
            repository; not in `all`. `check` lists what differs.
  tag-bypass  the rulesets on the engine's moving tags (`vN`, `vN-next`,
            #1529) that apply to this repository: its own let no App but
            dilux-release (org.yml `identities.release`) bypass them, so
            dilux-bot's token cannot move `v7`; an organisation's lets
            dilux-release too and keeps its other Apps. Once; not in `all`.
  all       labels, settings, files, own-checks and merge-queue, in that order.
  adopt     one repository repos.yml lists, brought in the flow with no step
            by hand (#562): labels, settings, security, rulesets (its
            property), files, callers, pre-pr, dependabot, own-checks,
            merge-queue and project, in that order. Needs --repo.
  check     changes nothing: lists, as Markdown, what differs in each
            repository, its callers (and each caller `callers` would add
            to it, #671) and its Dependabot configuration
            included (the daily drift check posts it as an issue), a
            repository whose `design-system` in
            repos.yml names no system of design-systems/, or is `local` with
            no docs/design-system/README.md, and every repository that
            declares no way to reproduce a bug (#377: its kind's pack,
            repos.yml `repro:` or its own .github/review-policy.yml), with
            the way its stack proposes (policy/repro-stacks.yml); not one
            repos.yml says has none by design (`repro: {NAME: false}`).
            And every repository that declares no `test-first:` (#734: its
            kind's pack, repos.yml or its own policy), whose `fix` and
            `feat` pull requests the "Test first" check fails until it
            does (scripts/test-first.py).
            And every repository whose default branch's Makefile has no
            `pre-pr` target, the one check before a pull request (#479,
            scripts/pre-pr.py); not one repos.yml says has none by design
            (`pre-pr: {NAME: false}`), and every one whose dx.mk differs
            from its pack's (`sync-repos.py pre-pr`), or whose Makefile sets
            the image of a tool tools/versions.yml pins to another version
            (#1068, `WP_CLI_IMAGE`: scripts/pre-pr.py tool_drift). And (#562) every
            repository of the organisation repos.yml does not list, an
            adopted one whose custom property, code security configuration
            or Project is missing, a caller still holding a template's
            placeholder, the checks its merge queue would wait for that do
            not run on merge_group, and its own commit rules (commit-msg
            hook, commitlint, AGENTS.md, CONTRIBUTING.md) that match org.yml
            `conventions-contradictions`, and what the coherence check of
            the instructions agents read finds (#1303,
            scripts/agent-instructions.py: a CLAUDE.md missing or not
            pointing to AGENTS.md, an instruction file that matches
            `instruction-contradictions`); for the organisation, a ruleset
            still naming its repositories, and (#748) a `workflows` rule
            still in "org: main", "org: required workflow" covering the test
            repository, an organisation ruleset with no `ref_name`, and a
            required workflow at a ref other than the current major.
            And (#1809), from the rules that apply to the default branch
            (`repos/{repo}/rules/branches/{branch}`, read access alone,
            which the organisation's rulesets' HTTP 403 does not hide): a
            repository that is to have a merge queue and has none, with the
            command that turns it on, and each check its repos.yml
            `required-checks` names that the branch does not require; and
            each workflow that can run more jobs at once than its limit
            (org.yml `max-jobs-per-run`, its repos.yml exception), or whose
            count cannot be told. It only reports.

  retire-labels  the reproduction's retired labels (#801: `bug:unconfirmed`,
            `layer:*`, `could-not-reproduce`, `repro:no-way`) off every
            open issue of each repository repos.yml lists, at most 100 per
            label: what each said goes on the issue's board first, its
            state's `repro` (scripts/receipts.py migrate), and is read back;
            only then `could-not-reproduce` becomes `needs-info` and
            `repro:no-way` `needs-human`, and the retired labels come off,
            one call each. An issue whose board does not take it (edited by
            hand, or a token that cannot write dilux-bot's comment: run it
            with the App's) keeps its labels and is listed. A step the new
            flow already wrote on the board stays. Run again, it changes
            only what still carries one. The label definitions stay. Not in
            `all`.

  i18n      a WordPress plugin's translations in the form that merges
            (#452, scripts/plugin-i18n.sh): languages/*.pot and *.po with
            no source references and sorted, no committed .mo (removed, and
            languages/*.mo in .gitignore); its own issue and pull request,
            which a person accepts. Needs gettext (msgcat) where it runs.
            Not in `all`.

  guard     the drift check's hourly guard (#1200): org-drift.yml runs it
            first, with the file its cache keeps from the last run. Given
            the time the last run finished (epoch seconds in --file), less
            than an hour ago, it writes `go=false` and `next=<time>` to
            $GITHUB_OUTPUT and says when the next may run, so the run reads
            and writes nothing; else `go=true`. A file missing, or not a
            time, never stops the sync: the guard only delays one within
            the hour. `--stamp` writes the time now into --file, at the
            run's end. It calls no API.

  sync-repos.py <labels|settings|security|rulesets|files|dependabot|pre-pr|own-checks|merge-queue|callers|project|i18n|all> [--repo NAME ...] [--dry-run]
  sync-repos.py environments|tag-bypass [--dry-run]
  sync-repos.py retire-labels [--repo NAME ...] [--dry-run]
  sync-repos.py adopt --repo NAME [--dry-run]
  sync-repos.py pending
  sync-repos.py guard --file FILE [--stamp]
  sync-repos.py check [--repo NAME ...] [--report FILE]
  sync-repos.py --test

Run by a maintainer with `gh` signed in as an owner of the organisation.
"""
import base64
import fnmatch
import importlib.util
import json
import os
import re
import subprocess
import sys
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import org  # noqa: E402  the organisation, from org.yml (#191)
import repos_conf  # noqa: E402  repos.yml's one entry per repository (#562)
ORG = os.environ.get("DX_ORG", org.ORG)
CENTRAL = os.path.join(HERE, "..")
START = "<!-- dx:org:start"
END = "<!-- dx:org:end -->"
# The block of a public repository's README.md whose pack names one (#1128).
README_START = "<!-- dx:dev-build:start"
README_END = "<!-- dx:dev-build:end -->"
# The autonomy policy's lane for what this script opens (policy/autonomy.yml).
LANE = "org-sync"
# What a sync reads from this checkout: a local change to any of them is not
# a change merged here, so its issues wait for a person.
SOURCES = ["repos.yml", "labels.yml", "agents-block.md", "workflow-templates", "policy/dependabot.default.yml", "kinds"]

_spec = importlib.util.spec_from_file_location("autonomy", os.path.join(HERE, "autonomy.py"))
autonomy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(autonomy)


def load_yaml(path):
    # yq on the runners, PyYAML on a maintainer's machine, as scripts/policy.py.
    import shutil
    if shutil.which("yq"):
        return json.loads(subprocess.run(["yq", "-o=json", ".", path], check=True, capture_output=True, text=True).stdout or "null") or {}
    import yaml
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def gh(*args, check=True, input_text=None):
    out = subprocess.run(["gh", *args], capture_output=True, text=True, input=input_text)
    if check and out.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)}: {out.stderr.strip()[:300]}")
    return out


def repositories(only, exclude):
    rows = json.loads(gh("repo", "list", ORG, "--no-archived", "--limit", "1000", "--json", "name,visibility,isFork,defaultBranchRef").stdout)
    if len(rows) >= 1000:
        raise SystemExit("more than 1000 repositories: the list would be cut; raise the limit")
    return [r for r in rows if r["name"] not in exclude and not r["isFork"] and (not only or r["name"] in only)]


def with_block(agents, block, start=START, end=END, name="AGENTS.md", marker="dx:org", at_end=False):
    """A file (AGENTS.md by default) with a block kept in step: replaced
    between its markers (START and END, the dx:org block's, by default), or,
    when it has none, put right after the first heading (at its end, with
    AT_END)."""
    block = block.rstrip("\n") + "\n"
    if agents.count(start) > 1 or agents.count(end) > 1 or (start in agents) != (end in agents) \
            or (start in agents and agents.index(end) < agents.index(start)):
        raise ValueError(f"{name} has a broken {marker} block (a marker missing, repeated or out of order); fix it by hand")
    if start in agents and end in agents:
        before = agents[: agents.index(start)]
        after = agents[agents.index(end) + len(end):]
        return before + block.rstrip("\n") + after
    if at_end:
        return agents.rstrip("\n") + "\n\n" + block
    lines = agents.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.startswith("# "):
            return "".join(lines[: i + 1]) + "\n" + block + "".join(lines[i + 1:])
    return block + "\n" + agents


def readme_block(kind):
    """The block the kind's pack names (`readme-block`, #1128) for a public
    repository's README.md, or None when it names none."""
    name = pack_of(kind).get("readme-block") if kind else None
    if not name:
        return None
    with open(os.path.join(CENTRAL, "kinds", kind, name), encoding="utf-8") as fh:
        return fh.read()


def read_labels(path=None):
    """labels.yml (#805) as {"labels", "security-repo", "retired"}, each a
    list: the labels every repository has, those the security repository
    alone has, and the retired ones the sync deletes. A list (the shape
    before #805, an organisation's own file) is its `labels`."""
    data = load_yaml(path or os.path.join(CENTRAL, "labels.yml"))
    if isinstance(data, list):
        data = {"labels": data}
    if not isinstance(data, dict):
        raise ValueError("labels.yml: a mapping of `labels`, `security-repo` and `retired`")
    return {key: list(data.get(key) or []) for key in ("labels", "security-repo", "retired")}


def is_security_repo(name):
    """Whether NAME is org.yml's `security` repository (#805)."""
    return bool(org.SECURITY) and org.SECURITY == f"{ORG}/{name}"


def labels_for(repo, labels):
    """The labels REPO is to have: LABELS, and labels.yml's `security-repo`
    ones when it is the security repository."""
    return list(labels) + (read_labels()["security-repo"] if is_security_repo(repo["name"]) else [])


def is_retired(name, retired):
    """Whether label NAME is in RETIRED (labels.yml's `retired:`): its name,
    or a prefix when the entry's name ends in `*`."""
    for entry in retired:
        r = str(entry["name"])
        if (r.endswith("*") and name.startswith(r[:-1])) or name == r:
            return True
    return False


def retired_drift(names, retired):
    """The drift check's lines (#805): a retired label still in the repository."""
    return [f"label `{n}` is retired and still here (`sync-repos.py labels` deletes it once no open issue or pull request carries it)"
            for n in names if is_retired(n, retired)]


def delete_retired_labels(repo, dry, run=None, retired=None):
    """`labels`, after retire_labels (#805): each label of REPO that
    labels.yml's `retired:` names is deleted, unless an open issue or pull
    request still carries it: then it is kept and the sync says which ones
    (the migrations, or a person, take it off first; the next sync deletes
    it). A call that fails keeps that label, is said and counted; the other
    labels go on. A label the repository added for itself is never touched.
    Returns the number of failures. Idempotent."""
    import urllib.parse
    run = run or gh
    retired = read_labels()["retired"] if retired is None else retired
    full = f"{ORG}/{repo['name']}"
    try:
        have = [str(l["name"]) for l in json.loads(run("label", "list", "--repo", full, "--limit", "1000", "--json", "name").stdout or "[]")]
    except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"  deleting the retired labels failed: the labels could not be listed: {exc}")
        return 1
    failures = deleted = kept = 0
    for name in (n for n in have if is_retired(n, retired)):
        try:
            pages = json.loads(run("api", "--paginate", "--slurp",
                                   f"repos/{full}/issues?state=open&labels={urllib.parse.quote(name, safe='')}&per_page=100").stdout or "[]")
            carriers = sorted({int(i["number"]) for page in pages for i in page})
            if carriers:
                kept += 1
                print(f"  label {name} kept: still on {', '.join(f'#{n}' for n in carriers)} (open)")
                continue
            if dry:
                print(f"  would delete {name}")
                continue
            run("label", "delete", name, "--repo", full, "--yes")
            deleted += 1
            print(f"  label {name} deleted")
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            failures += 1
            print(f"  label {name} kept: it could not be deleted: {str(exc)[:200]}")
    print(f"  retired labels: {deleted} deleted, {kept} kept, {failures} failed" + (" (dry run)" if dry else ""))
    return failures


_sspec = importlib.util.spec_from_file_location("settings_lines", os.path.join(HERE, "settings.py"))
settings_lines = importlib.util.module_from_spec(_sspec)
_sspec.loader.exec_module(settings_lines)

# A label set from a variable (#805), by the file it is set in and the text
# as it is written there: the labels it can take (a name ending in `*` is
# every listed label that starts so; `|` is the "name|colour|description"
# list in the same file, each name checked). A variable not here fails the
# check, so a new label cannot slip in through one.
DYNAMIC_LABELS = {
    (".github/workflows/claude-review.yml", "$l"): ("risk:*", "complexity:*"),
    (".github/workflows/claude-review.yml", "type:$t"): ("type:*",),
    (".github/workflows/claude-review.yml", "$missing"): ("risk:*", "complexity:*", "type:*"),
    (".github/workflows/issue-accepted.yml", "$ln"): ("|",),
    # scripts/issue-schema.py g1-labels, and prd-fit.py outcome (#1347).
    (".github/workflows/issue-accepted.yml", "$add"): ("awaiting-acceptance", "incomplete"),
    (".github/workflows/issue-repro.yml", "$name"): ("|",),
    (".github/workflows/security-patch.yml", "$name"): ("|",),
    # plan()'s ("label", CLAIMED).
    ("scripts/claim.py", "$act[1]"): ("claimed",),
    ("scripts/claim.py", "$LIST"): ("run:claims",),
    # release-issue.py's LANE_LABEL.
    ("scripts/release-lane.py", "$l"): ("lane:release",),
    # tests/release/scenarios.yml, its issues' `labels`.
    ("scripts/release-scenarios.py", "$l"): ("accepted", "bug:confirmed", "claimed", "lane:release", "needs-info", "incomplete", "awaiting-acceptance"),
    ("scripts/revert.py", "$name"): ("revert", "reverted"),
    # labels_for(): the run's kind, the caller's LABELS, needs-human.
    ("scripts/run-issue.sh", "run:$kind"): ("run:*",),
    ("scripts/run-issue.sh", "$labels"): ("run:*", "lane:platform", "needs-human"),
    # labels.yml's own, the list this check reads.
    ("scripts/sync-repos.py", "$name"): ("*",),
    # receipts.migrate()'s, and RETIRED_FOR_LABEL's.
    ("scripts/sync-repos.py", "$label"): ("needs-info", "needs-human"),
    ("scripts/sync-repos.py", "$new"): ("needs-human",),
    ("scripts/triage-act.sh", "$name"): ("|",),
    # act()'s verdicts.
    ("scripts/triage-act.sh", "$label"): ("by-design", "pro-feature", "planned", "exists-in-pro", "question", "duplicate", "security"),
}
# The ways a label is set: added to an issue or pull request, created, or
# opened with one. Removing, listing or searching a label is not setting it.
_TOKEN = r"(\"[^\"]*\"|'[^']*'|[^\s;)|&\"'`]+)"
_SETS = [re.compile(r"--add-label[= ]+" + _TOKEN), re.compile(r"\blabel create +" + _TOKEN), re.compile(r"labels\[\]=" + _TOKEN)]
_CREATE_WITH = re.compile(r"--label[= ]+" + _TOKEN)
_PY_ARG = r"\s*(f?\"[^\"]*\"|f?'[^']*'|[A-Za-z_]\w*(?:\[\d+\])?)"
_PY_SETS = [re.compile(r"[\"']--add-label[\"'],"+ _PY_ARG), re.compile(r"[\"']label[\"'],\s*[\"']create[\"'],"+ _PY_ARG)]
_PY_CREATE_WITH = re.compile(r"[\"']--label[\"'],"+ _PY_ARG)
_TRIPLE = re.compile(r"[\"' ]([a-z][\w:-]*)\|[0-9A-Fa-f]{6}\|")


def label_files(root):
    """The files label_misuse reads: the workflows, the templates and the
    scripts (never their fixtures)."""
    out = []
    for folder, pattern in ((".github/workflows", "*.yml"), ("workflow-templates", "*.yml"), ("scripts", "*")):
        base = os.path.join(root, folder)
        if os.path.isdir(base):
            out += sorted(f"{folder}/{n}" for n in os.listdir(base) if fnmatch.fnmatch(n, pattern) and os.path.isfile(os.path.join(base, n)))
    return out


def label_sets(rel, text):
    """[(line, the label as written)] that the file REL sets, outside its
    comments and its own test (settings.skipped_lines)."""
    skip = settings_lines.skipped_lines(rel, text)
    lines = text.split("\n")
    # The file's own constants: NAME = "value" in Python, NAME=value in shell.
    consts = dict(re.findall(r"(?m)^([A-Z][A-Z0-9_]*) *= *[\"']([^\"'\n]*)[\"'] *$", text) if rel.endswith(".py") else
                  re.findall(r"(?m)^([A-Z][A-Z0-9_]*)=[\"']?([\w:.-]+)[\"']?$", text))
    found = []
    n = 0
    while n < len(lines):
        first, logical = n + 1, lines[n]
        while logical.endswith("\\") and n + 1 < len(lines):
            n += 1
            logical = logical[:-1] + " " + lines[n].strip()
        n += 1
        if first in skip:
            continue
        hits = [m.group(1) for r in _SETS for m in r.finditer(logical)]
        if re.search(r"\b(issue|pr) create\b", logical):
            hits += [m.group(1) for m in _CREATE_WITH.finditer(logical)]
        py = [m.group(1) for r in _PY_SETS for m in r.finditer(logical)]
        if re.search(r"[\"'](issue|pr)[\"'],\s*[\"']create[\"']", logical):
            py += [m.group(1) for m in _PY_CREATE_WITH.finditer(logical)]
        for token in hits:
            token = token[1:-1] if token[:1] in "\"'" and token[-1:] == token[:1] else token
            token = re.sub(r"^\$\{?([A-Z][A-Z0-9_]*)\}?$", lambda m: consts.get(m.group(1), m.group(0)), token)
            found += [(first, t) for t in token.split(",") if t]
        for token in py:
            if token[:1] in "\"'":
                found.append((first, token[1:-1]))
            elif token.startswith("f"):
                filled = re.sub(r"\{([A-Z][A-Z0-9_]*)\}", lambda m: consts.get(m.group(1), m.group(0)), token[2:-1])
                found.append((first, filled if "{" not in filled else "$" + token))
            else:
                found.append((first, consts.get(token, "$" + token)))
        found += [(first, m.group(1)) for m in _TRIPLE.finditer(logical)]
    return found


def label_misuse(root):
    """C2 (#805): every place a workflow, a template or a script sets a label
    that labels.yml does not list (`labels` or `security-repo`), as
    `<file>:<line>: sets label <name>, ...`. A label built from a variable is
    checked through DYNAMIC_LABELS; one it does not know is listed too."""
    lists = read_labels(os.path.join(root, "labels.yml"))
    listed = {str(l["name"]) for l in lists["labels"] + lists["security-repo"]}
    out = []
    for rel in label_files(root):
        try:
            text = open(os.path.join(root, rel), encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        for line, name in label_sets(rel, text):
            if not re.search(r"[$`{]", name):
                if name not in listed:
                    out.append(f"{rel}:{line}: sets label {name}, which labels.yml does not list")
                continue
            can = DYNAMIC_LABELS.get((rel, name))
            if can is None:
                out.append(f"{rel}:{line}: sets label {name}, built from a variable the check does not know (name its values in DYNAMIC_LABELS)")
                continue
            for want in can:
                if want != "|" and not any(fnmatch.fnmatchcase(l, want) for l in listed):
                    out.append(f"{rel}:{line}: sets label {name}, which can be {want}, which labels.yml does not list")
    return out


def sync_labels(repo, labels, dry):
    labels = labels_for(repo, labels)
    if dry:
        print(f"  would set {len(labels)} labels")
        return
    # Read before write (#1200): one list, then a write only for a label
    # that is missing or differs, so a repository in step costs one call.
    full = f"{ORG}/{repo['name']}"
    have = {str(l["name"]).lower(): l for l in json.loads(gh("label", "list", "--repo", full, "--limit", "1000",
                                                               "--json", "name,color,description").stdout or "[]")}
    written = 0
    for label in labels:
        name, color, desc = str(label["name"]), str(label["color"]), str(label.get("description", ""))
        there = have.get(name.lower())
        if there and str(there.get("name")) == name and str(there.get("color", "")).lower() == color.lower() \
                and str(there.get("description") or "") == desc:
            continue
        gh("label", "create", name, "--repo", full, "--color", color, "--description", desc, "--force")
        written += 1
    print(f"  {len(labels)} labels in step" + (f" ({written} written)" if written else " (none written)"))


# The reproduction's retired labels (#801) and how their meaning becomes the
# board's state: scripts/receipts.py, RETIRED and migrate().
_rspec = importlib.util.spec_from_file_location("receipts_retire", os.path.join(HERE, "receipts.py"))
receipts = importlib.util.module_from_spec(_rspec)
_rspec.loader.exec_module(receipts)
RETIRED_LABELS = receipts.RETIRED


def board_state(full, number, *args):
    """receipts.py state ARGS on issue NUMBER of FULL: (exit code, stdout)."""
    out = subprocess.run([sys.executable, os.path.join(HERE, "receipts.py"), "state", *args], capture_output=True, text=True,
                         env=dict(os.environ, GITHUB_REPOSITORY=full, NUMBER=str(number)))
    return out.returncode, out.stdout


def retire_repro_labels(repo, dry, run=None, state=None):
    """C3 (#801): every open issue of REPO that carries a retired label gets
    their meaning on its board first (receipts.py migrate, `state set
    repro=...`), read back from the bot's board; only then `needs-info` or
    `needs-human` is added and each retired label removed, one call per
    label (#267). An issue whose state could not be written or read back
    (its board edited by hand, or a token that cannot write the bot's
    comment) keeps its labels and is listed. The label definitions stay:
    closed issues keep their history. Returns (changed, [(number, why)])."""
    run, state = run or gh, state or board_state
    full = f"{ORG}/{repo['name']}"
    issues = {}
    for label in RETIRED_LABELS:
        rows = json.loads(run("issue", "list", "--repo", full, "--state", "open", "--label", label, "--limit", "100", "--json", "number,labels").stdout or "[]")
        for row in rows:
            issues[int(row["number"])] = [str(l["name"]) for l in row.get("labels") or []]
    changed, skipped = [], []
    for n in sorted(issues):
        rc, now = state(full, n, "get", "repro")
        if rc != 0:
            skipped.append((n, "its board's state could not be read (edited by hand?)"))
            continue
        repro, add, remove = receipts.migrate(issues[n], json.loads(now or "null"))
        if not remove:
            continue
        if dry:
            print(f"  #{n}: would write repro={json.dumps(repro, sort_keys=True)}" + (f", add {', '.join(add)}" if add else "") + f", remove {', '.join(remove)}")
            continue
        rc, _ = state(full, n, "set", "repro=" + json.dumps(repro, ensure_ascii=False))
        back = state(full, n, "get", "repro") if rc == 0 else (rc, "")
        if rc != 0 or back[0] != 0 or json.loads(back[1] or "null") != repro:
            skipped.append((n, "its board did not take the state (edited by hand, or not the bot's board: run it with the App's token)"))
            continue
        try:
            for label in add:
                run("issue", "edit", str(n), "--repo", full, "--add-label", label)
            for label in remove:
                run("issue", "edit", str(n), "--repo", full, "--remove-label", label)
        except RuntimeError as exc:
            skipped.append((n, f"its labels could not change: {str(exc)[:200]}"))
            continue
        changed.append(n)
        print(f"  #{n}: repro {repro.get('step') or '(no step)'} on its board" + (f", {', '.join(add)} added" if add else "") + f", {', '.join(remove)} removed")
    for n, why in skipped:
        print(f"  #{n}: skipped, its labels kept: {why}")
    print(f"  {len(changed)} issues moved to their board, {len(skipped)} skipped" + (" (dry run)" if dry else ""))
    return changed, skipped


# The labels an open issue no longer needs (#803): `enhancement` and `bug`,
# which its native Type says (set from them when it has none), and
# `needs:maintainer`, merged into `needs-human`. Taken off the issues only:
# a repository's label is never deleted, as `labels` never deletes one.
RETIRED_FOR_TYPE = {"enhancement": "Feature", "bug": "Bug"}
RETIRED_FOR_LABEL = {"needs:maintainer": "needs-human"}


def retire_labels(repo, dry):
    """`labels`, after sync_labels (#803): each open issue carrying a
    retired label loses it. With no Type, the label's Type is set, read
    back, and only then the label removed; a Type already set is kept
    (#341) and the label removed; `bug` and `enhancement` together with no
    Type are left alone, and said. `needs:maintainer`: `needs-human` added,
    then `needs:maintainer` removed. A call that fails stops that issue (or,
    for a list, that label), so a PATCH that fails never loses a label; it
    is said and counted, and the other issues and the repository's other
    steps go on (a best-effort cleanup never gates them). Returns the
    number of failures. Idempotent: once no open issue carries them, it
    only reads."""
    import urllib.parse
    full = f"{ORG}/{repo['name']}"
    retired = list(RETIRED_FOR_TYPE) + list(RETIRED_FOR_LABEL)
    if dry:
        print(f"  would retire {', '.join(retired)} from the open issues that carry them")
        return 0
    found = {}
    failures = 0
    for name in retired:
        try:
            pages = json.loads(gh("api", "--paginate", "--slurp",
                                  f"repos/{full}/issues?state=open&labels={urllib.parse.quote(name, safe='')}&per_page=100").stdout or "[]")
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            failures += 1
            print(f"  retiring {name} failed: the open issues could not be listed: {exc}")
            continue
        for issue in (i for page in pages for i in page):
            if "pull_request" in issue:
                continue
            found[int(issue["number"])] = ((issue.get("type") or {}).get("name") or "", [str(l["name"]) for l in issue.get("labels") or []])
    done = 0
    for number, (kind, names) in sorted(found.items()):
        try:
            done += retire_one(full, number, kind, names)
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            failures += 1
            print(f"  #{number}: retiring its labels failed: {exc}")
    print(f"  retired labels: {done} open issues changed, {failures} failed")
    return failures


def retire_one(full, number, kind, names):
    """retire_labels for one open issue; raises on a call that fails.
    1 when it changed the issue, 0 when it left it alone."""
    n = str(number)
    changed = 0
    typed = [l for l in RETIRED_FOR_TYPE if l in names]
    if typed and not kind and len(typed) > 1:
        print(f"  #{number}: carries {' and '.join(typed)} and has no Type; left for a person to type")
        typed = []
    elif typed and not kind:
        want = RETIRED_FOR_TYPE[typed[0]]
        gh("api", "-X", "PATCH", f"repos/{full}/issues/{n}", "-f", f"type={want}")
        got = gh("api", f"repos/{full}/issues/{n}", "--jq", '.type.name // ""').stdout.strip()
        if got != want:
            raise RuntimeError(f"#{number}'s Type reads {got or 'none'} after it was set to {want}: {typed[0]} kept")
        print(f"  #{number}: Type {want}")
    for label in typed:
        gh("issue", "edit", n, "--repo", full, "--remove-label", label)
        print(f"  #{number}: {label} removed")
        changed = 1
    for old, new in RETIRED_FOR_LABEL.items():
        if old in names:
            gh("issue", "edit", n, "--repo", full, "--add-label", new)
            gh("issue", "edit", n, "--repo", full, "--remove-label", old)
            print(f"  #{number}: {old} moved to {new}")
            changed = 1
    return changed


# Who of the outside contributors needs a maintainer's approval before their
# pull request's workflows run (#488): every one, on a public repository.
FORK_APPROVAL = "all_external_contributors"


def fork_approval_drift(public, security, policy):
    """The drift line for the fork pull request approval, or None. `policy`:
    GitHub's approval_policy, None when it could not be read (not drift)."""
    if not public or security.get("fork_pr_approval") not in (True, "public-only") or policy is None or policy == FORK_APPROVAL:
        return None
    return f"outside contributors' workflow runs need approval `{policy}`, not `{FORK_APPROVAL}` (`sync-repos.py settings`)"


def sync_settings(repo, conf, dry):
    full = f"{ORG}/{repo['name']}"
    settings = conf.get("settings") or {}
    security = conf.get("security") or {}
    public = repo["visibility"] == "PUBLIC"
    if dry:
        print(f"  would set {', '.join(sorted(settings))}; security for a {'public' if public else 'private'} repository")
        return
    args = []
    for key, value in settings.items():
        args += ["-F" if isinstance(value, bool) else "-f", f"{key}={str(value).lower() if isinstance(value, bool) else value}"]
    gh("api", "-X", "PATCH", f"repos/{full}", *args)
    if security.get("vulnerability_alerts"):
        gh("api", "-X", "PUT", f"repos/{full}/vulnerability-alerts")
    if security.get("automated_security_fixes"):
        gh("api", "-X", "PUT", f"repos/{full}/automated-security-fixes")
    if public and security.get("private_vulnerability_reporting") in (True, "public-only"):
        gh("api", "-X", "PUT", f"repos/{full}/private-vulnerability-reporting")
    if public and security.get("fork_pr_approval") in (True, "public-only"):
        gh("api", "-X", "PUT", f"repos/{full}/actions/permissions/fork-pr-contributor-approval", "-f", f"approval_policy={FORK_APPROVAL}")
    print("  settings in step")


# Security through the organisation's code security configuration (#562):
# secret scanning and push protection are the configuration's, attached to
# each repository, never a per-repository PATCH (which the enterprise's
# policy refuses with HTTP 422). What a configuration cannot hold stays in
# sync_settings (Dependabot's alerts and fixes, private vulnerability
# reporting, the fork approval).
SECURITY_CONFIGS = {}


def configuration_names(conf):
    """repos.yml `security: configuration` as {visibility: name}: a plain
    name for every visibility (`all`), or a mapping `public` / `private`
    (#603; internal counts as private). Empty when it names none."""
    got = (conf.get("security") or {}).get("configuration")
    if isinstance(got, dict):
        return {k: str(got[k]) for k in ("public", "private") if got.get(k)}
    return {"all": str(got)} if got else {}


def security_configuration(conf, visibility=None):
    """(id, name, default scope) of the organisation's code security
    configuration repos.yml `security: configuration` gives a repository of
    that visibility (any, when None): the default scope is the
    `default_for_new_repos` it keeps (`all` for a plain name or one name
    for both, else `public` or `private_and_internal`). None when the
    mapping names none for that visibility; ValueError when it names none
    at all or one the organisation does not have."""
    names = configuration_names(conf)
    if not names:
        raise ValueError("repos.yml `security: configuration` names no code security configuration")
    if "all" in names or names.get("public") == names.get("private"):
        key, scope = next(iter(names)), "all"
    elif visibility is None:
        key = next(iter(names))
        scope = "public" if key == "public" else "private_and_internal"
    else:
        key = "public" if str(visibility).upper() == "PUBLIC" else "private"
        scope = "public" if key == "public" else "private_and_internal"
        if key not in names:
            return None
    name = names[key]
    if name not in SECURITY_CONFIGS:
        rows = json.loads(gh("api", f"orgs/{ORG}/code-security/configurations?per_page=100").stdout or "[]")
        found = [r for r in rows if r.get("name") == name]
        if not found:
            raise ValueError(f"the organisation has no code security configuration named `{name}` "
                             f"(it has: {', '.join(sorted(str(r.get('name')) for r in rows)) or 'none'})")
        SECURITY_CONFIGS[name] = found[0]["id"]
    return SECURITY_CONFIGS[name], name, scope


def attached_configuration(full):
    """The id of the code security configuration attached to a repository,
    None when it has none."""
    out = gh("api", f"repos/{full}/code-security-configuration", check=False)
    if out.returncode != 0:
        if "404" in out.stderr or "Not Found" in out.stderr:
            return None
        raise RuntimeError(f"could not read its code security configuration: {out.stderr.strip()[:200]}")
    return ((json.loads(out.stdout or "{}") or {}).get("configuration") or {}).get("id")


def sync_security(repo, conf, dry):
    """Attaches the organisation's code security configuration for the
    repository's visibility when it is not, and keeps it the default for
    new ones of that visibility; nothing when there is none for it (#603)."""
    full = f"{ORG}/{repo['name']}"
    got = security_configuration(conf, repo.get("visibility"))
    if got is None:
        print("  no code security configuration for a private repository: none attached")
        return
    cid, name, scope = got
    if attached_configuration(full) == cid:
        print(f"  the code security configuration `{name}` is attached")
    elif dry:
        print(f"  would attach the code security configuration `{name}`")
    else:
        rid = json.loads(gh("api", f"repos/{full}").stdout)["id"]
        out = gh("api", "-X", "POST", f"orgs/{ORG}/code-security/configurations/{cid}/attach", "--input", "-",
                 input_text=json.dumps({"scope": "selected", "selected_repository_ids": [rid]}), check=False)
        if out.returncode != 0:
            held = " (held at the enterprise level: out of the sync's reach, the maintainer changes it once there)" if "422" in out.stderr else ""
            raise RuntimeError(f"could not attach the code security configuration `{name}`{held}: {out.stderr.strip()[:200]}")
        print(f"  the code security configuration `{name}` attached")
    # The default for new repositories is its own state, not a side effect of
    # an attach: an attached configuration may still be the default for every
    # visibility from before #603.
    if configuration_defaults().get(cid) == scope:
        return
    if dry:
        print(f"  would make `{name}` the default for new repositories ({scope})")
        return
    gh("api", "-X", "PUT", f"orgs/{ORG}/code-security/configurations/{cid}/defaults", "-f", f"default_for_new_repos={scope}")
    print(f"  `{name}` made the default for new repositories ({scope})")


def configuration_defaults():
    """{configuration id: the `default_for_new_repos` it is} of the
    organisation's default code security configurations; empty when it
    cannot be read, so the sync writes the default again."""
    out = gh("api", f"orgs/{ORG}/code-security/configurations/defaults", check=False)
    try:
        rows = json.loads(out.stdout or "[]") if out.returncode == 0 else []
    except ValueError:
        rows = []
    if not isinstance(rows, list):
        return {}
    return {(r.get("configuration") or {}).get("id"): r.get("default_for_new_repos")
            for r in rows if isinstance(r, dict)}


# The organisation's rulesets cover the repositories whose custom property
# says they are adopted (#562), never a list of names that each adoption
# has to extend by hand.
ADOPTED = str(sys.modules["org"].load().get("adopted-property") or "dx-adopted")
# The required workflow (#748) is a ruleset of its own, "org: required
# workflow", split out of "org: main": GitHub takes one repository condition
# per org ruleset, so it leaves the test repository out by a second
# property, org.yml `test-property`, true there alone. The test repository
# keeps "org: main"'s other rules, and runs the same pipeline from its own
# caller (workflow-templates/test-pull-request.yml), which the release lane
# moves to `v7-next`.
TEST_PROPERTY = sys.modules["org"].test_property(sys.modules["org"].load())
TEST_REPO = sys.modules["org"].test_repo(sys.modules["org"].load())
TEST_CALLER = ".github/workflows/test-pull-request.yml"
MAIN_RULESET, REQUIRED_RULESET = "org: main", "org: required workflow"
ORG_RULESET_NAMES = (MAIN_RULESET, REQUIRED_RULESET, "org: release tag creation", "org: release tags")


def property_condition(exclude=()):
    return {"repository_property": {"include": [{"name": ADOPTED, "property_values": ["true"], "source": "custom"}], "exclude": list(exclude)}}


def test_exclusion():
    """The repository_property exclusion of the test repository (#748)."""
    return {"name": TEST_PROPERTY, "property_values": ["true"], "source": "custom"}


def excludes_test(ruleset):
    """Whether an org ruleset leaves out the repositories with the test
    property (#748)."""
    cond = (ruleset.get("conditions") or {}).get("repository_property") or {}
    return any(p.get("name") == TEST_PROPERTY and "true" in (p.get("property_values") or []) for p in cond.get("exclude") or [])


def by_property(ruleset):
    """Whether an org ruleset covers the repositories by the property."""
    cond = (ruleset.get("conditions") or {})
    return any(p.get("name") == ADOPTED and p.get("property_values") == ["true"]
               for p in ((cond.get("repository_property") or {}).get("include") or [])) and "repository_name" not in cond


def complete(body, keys=("ref_name", "repository_property")):
    """A ruleset's PUT or POST body, once its conditions are complete
    (#748): both `ref_name` and `repository_property` for an organisation's
    (`keys`; a repository's own has `ref_name` alone, #842), since GitHub
    reads a ruleset with no `ref_name` as covering no branch. Raises naming
    the ruleset, never writes one that would cover nothing."""
    cond = body.get("conditions") or {}
    for key in keys:
        if not cond.get(key):
            raise RuntimeError(f"the ruleset \"{body.get('name')}\" would have no `{key}` condition: nothing was written")
    return body


# What a ruleset's GET gives that its PUT does not take.
READ_ONLY = ("id", "source", "source_type", "node_id", "_links", "created_at", "updated_at", "current_user_can_bypass")


def writable(ruleset):
    """The ruleset as the GET gave it, but what the PUT does not take."""
    return {k: v for k, v in ruleset.items() if k not in READ_ONLY}


def with_property_condition(ruleset, exclude=None):
    """The ruleset as the PUT takes it, its every field as the GET gave it
    but its repositories, now those with the property, less what it
    excluded by property (`exclude`, when given, in its place)."""
    body = writable(ruleset)
    cond = {k: v for k, v in (ruleset.get("conditions") or {}).items() if k not in ("repository_name", "repository_id")}
    kept = ((ruleset.get("conditions") or {}).get("repository_property") or {}).get("exclude") or []
    body["conditions"] = {**cond, **property_condition(kept if exclude is None else exclude)}
    return complete(body)


def workflows_rules(ruleset):
    """The ruleset's `workflows` rules: the required workflow."""
    return [r for r in (ruleset or {}).get("rules") or [] if r.get("type") == "workflows"]


def required_ruleset(main, exclude_test):
    """The body of "org: required workflow" (#748), from "org: main": its
    `workflows` rule unchanged, its target, enforcement, bypass actors and
    `ref_name`, over the repositories with the property, less the test
    repository's when `exclude_test`. Pure."""
    return complete({"name": REQUIRED_RULESET, "target": main.get("target") or "branch", "enforcement": main.get("enforcement") or "active",
                     "bypass_actors": main.get("bypass_actors") or [],
                     "conditions": {"ref_name": (main.get("conditions") or {}).get("ref_name"),
                                    **property_condition([test_exclusion()] if exclude_test else [])},
                     "rules": workflows_rules(main)})


def without_workflows(main):
    """The body of "org: main" with its `workflows` rule taken out (#748):
    its pull request, deletion and signed commits rules stay, on the test
    repository too. Pure."""
    body = with_property_condition(main)
    body["rules"] = [r for r in body.get("rules") or [] if r.get("type") != "workflows"]
    return body


def ref_of(workflow):
    """A required workflow's ref, without refs/tags/ or refs/heads/."""
    return re.sub(r"^refs/(tags|heads)/", "", str((workflow or {}).get("ref") or ""))


def required_drift(org_rs, major):
    """What is wrong with the required workflow's rulesets (#748), as
    lines: a `workflows` rule still in "org: main", "org: required
    workflow" covering the test repository, an organisation ruleset with no
    `ref_name`, and a required workflow at a ref other than `v<major>`.
    Pure."""
    found = []
    for r in org_rs or []:
        if r.get("name") not in ORG_RULESET_NAMES:
            continue
        if r.get("name") == MAIN_RULESET and workflows_rules(r):
            found.append(f"the ruleset \"{MAIN_RULESET}\" still holds the `workflows` rule (the required workflow): it belongs to \"{REQUIRED_RULESET}\", "
                         f"which leaves the test repository {TEST_REPO} out (`sync-repos.py rulesets`)")
        if r.get("name") == REQUIRED_RULESET and not excludes_test(r):
            found.append(f"the ruleset \"{REQUIRED_RULESET}\" covers the test repository {TEST_REPO}: it does not exclude `{TEST_PROPERTY}=true`, so "
                         f"its pull requests run the pipeline at `v{major}`, not the candidate's (`sync-repos.py rulesets`, once it has {TEST_CALLER})")
        if not ((r.get("conditions") or {}).get("ref_name") or {}).get("include"):
            found.append(f"the ruleset \"{r['name']}\" has no `ref_name` condition: it covers no branch or tag (`sync-repos.py rulesets`)")
        for rule in workflows_rules(r):
            for w in (rule.get("parameters") or {}).get("workflows") or []:
                if ref_of(w) != f"v{major}":
                    found.append(f"the ruleset \"{r['name']}\" runs `{w.get('path')}` at `{ref_of(w) or 'no ref'}`, not `v{major}`: every repository but the test "
                                 f"repository keeps the required workflow at `v{major}`")
    return found


def org_repo_names():
    """The names of the organisation's repositories that are not archived,
    forks and those repos.yml excludes included."""
    rows = json.loads(gh("repo", "list", ORG, "--no-archived", "--limit", "1000", "--json", "name").stdout or "[]")
    if len(rows) >= 1000:
        raise RuntimeError("more than 1000 repositories: the list would be cut; raise the limit")
    return {r["name"] for r in rows}


def named_coverage(ruleset, names):
    """Which of these repositories a ruleset's list of names covers: `~ALL`,
    a name or an fnmatch pattern, less its exclusions."""
    cond = (ruleset.get("conditions") or {}).get("repository_name") or {}

    def hit(pats, n):
        return any(p == "~ALL" or fnmatch.fnmatch(n.lower(), str(p).lower()) for p in pats or [])
    return {n for n in names if hit(cond.get("include"), n) and not hit(cond.get("exclude"), n)}


def would_drop(moving, every):
    """{ruleset name: the repositories its list of names covers today that
    would not hold the property once it moves}: those repos.yml does not
    list or excludes (#562). An archived repository takes no push, and is
    not counted."""
    if not moving:
        return {}
    names, adopted = org_repo_names(), {r["name"] for r in every}
    return {r["name"]: sorted(named_coverage(r, names) - adopted) for r in moving if named_coverage(r, names) - adopted}


def property_values(names, prop=None):
    """{repository: its value of the property (`prop`, else the adopted
    one)}, for these names; None when they could not be read."""
    prop = prop or ADOPTED
    got = gh("api", "--paginate", "--slurp", f"orgs/{ORG}/properties/values?per_page=100", check=False)
    if got.returncode != 0:
        return None
    rows = json.loads(got.stdout or "[]")
    out = {}
    for page in rows if rows and isinstance(rows[0], list) else [rows]:
        for r in page:
            if r.get("repository_name") in names:
                out[r["repository_name"]] = next((str(p.get("value")) for p in r.get("properties") or [] if p.get("property_name") == prop), None)
    return out


def sync_rulesets(repos, every, dry):
    """The property (a true_false custom property of the organisation) set to
    true on these repositories; then, once, the org rulesets moved from their
    list of names to the property, after every adopted repository (`every`)
    holds it, so none drops out of them."""
    if gh("api", f"orgs/{ORG}/properties/schema/{ADOPTED}", check=False).returncode != 0:
        if dry:
            print(f"  would create the custom property `{ADOPTED}`")
        else:
            gh("api", "-X", "PUT", f"orgs/{ORG}/properties/schema/{ADOPTED}", "--input", "-", input_text=json.dumps(
                {"value_type": "true_false", "required": False, "description": "Adopted by DiluxOne/.github (repos.yml): the organisation's rulesets cover it."}))
    global ORG_RULESETS
    org_rs = [r for r in (org_rulesets() or []) if r.get("name") in ORG_RULESET_NAMES]
    moving = [r for r in org_rs if not by_property(r)]
    dropped = would_drop(moving, every)
    if dropped:
        raise RuntimeError("moving the org rulesets to the property would leave out repositories they cover today, "
                           "not listed in repos.yml or excluded there: "
                           + "; ".join(f"\"{k}\": {', '.join(v)}" for k, v in sorted(dropped.items()))
                           + ". List them in repos.yml (or take them out of the ruleset by hand) first: nothing was changed")
    names = sorted({r["name"] for r in repos} | ({r["name"] for r in every} if moving else set()))
    have = property_values(set(names)) if names else {}
    if have is None:
        raise RuntimeError(f"the values of {ADOPTED} could not be read")
    unset = [n for n in names if have.get(n) != "true"]
    if unset:
        if dry:
            print(f"  would set {ADOPTED}=true on {', '.join(unset)}")
        else:
            gh("api", "-X", "PATCH", f"orgs/{ORG}/properties/values", "--input", "-", input_text=json.dumps(
                {"repository_names": unset, "properties": [{"property_name": ADOPTED, "value": "true"}]}))
            have = property_values(set(names)) or {}
            missing = [n for n in names if have.get(n) != "true"]
            if missing:
                raise RuntimeError(f"{ADOPTED} is not true on {', '.join(missing)} after writing it: the rulesets are left as they are")
            print(f"  {ADOPTED}=true on {', '.join(unset)}")
    for r in moving:
        if dry:
            print(f"  would make \"{r['name']}\" cover the repositories with {ADOPTED}=true instead of its list of names")
            continue
        gh("api", "-X", "PUT", f"orgs/{ORG}/rulesets/{r['id']}", "--input", "-", input_text=json.dumps(with_property_condition(r)))
        print(f"  \"{r['name']}\" covers the repositories with {ADOPTED}=true")
    if moving and not dry:
        ORG_RULESETS = None
    # The rulesets as read before the move: it changed their repositories
    # alone, which the split writes again.
    split_required(every, dry, org_rs)


def has_test_caller(name):
    """Whether the test repository has its pull-request caller on its
    default branch (#748)."""
    return gh("api", f"repos/{ORG}/{name}/contents/{TEST_CALLER}", check=False).returncode == 0


def sync_test_property(name, dry):
    """The test property (org.yml `test-property`, a true_false custom
    property of the organisation) created, and set to true on the test
    repository (#748)."""
    if gh("api", f"orgs/{ORG}/properties/schema/{TEST_PROPERTY}", check=False).returncode != 0:
        if dry:
            print(f"  would create the custom property `{TEST_PROPERTY}`")
        else:
            gh("api", "-X", "PUT", f"orgs/{ORG}/properties/schema/{TEST_PROPERTY}", "--input", "-", input_text=json.dumps(
                {"value_type": "true_false", "required": False,
                 "description": "The organisation's test repository (DiluxOne/.github org.yml test-repo): the required workflow's ruleset leaves it out."}))
    have = property_values({name}, TEST_PROPERTY)
    if have is None:
        raise RuntimeError(f"the values of {TEST_PROPERTY} could not be read")
    if have.get(name) == "true":
        return
    if dry:
        print(f"  would set {TEST_PROPERTY}=true on {name}")
        return
    gh("api", "-X", "PATCH", f"orgs/{ORG}/properties/values", "--input", "-", input_text=json.dumps(
        {"repository_names": [name], "properties": [{"property_name": TEST_PROPERTY, "value": "true"}]}))
    print(f"  {TEST_PROPERTY}=true on {name}")


REQUIRED_PIPELINE = "required pipeline"


def required_pipeline_ruleset():
    """The test repository's own ruleset "required pipeline" (#748): the
    `pipeline` check of its pull-request caller required on its default
    branch, the gate the required workflow gives everywhere else (a required
    workflow requires its whole run to succeed; `pipeline` is that run as one
    check, on the pull request and in the merge queue). Pure."""
    return {"name": REQUIRED_PIPELINE, "target": "branch", "enforcement": "active", "bypass_actors": [],
            "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
            "rules": [{"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": False, "do_not_enforce_on_create": False,
                "required_status_checks": [{"context": "pipeline"}]}}]}


def sync_required_pipeline(name, dry):
    """"required pipeline" written in the test repository when it has none
    (#748); one that exists is left as it is."""
    full = f"{ORG}/{name}"
    if any(r.get("name") == REQUIRED_PIPELINE for r in rulesets(full)):
        return
    if dry:
        print(f"  would create the ruleset \"{REQUIRED_PIPELINE}\" in {name}, requiring the `pipeline` check")
        return
    gh("api", "-X", "POST", f"repos/{full}/rulesets", "--input", "-", input_text=json.dumps(required_pipeline_ruleset()))
    print(f"  \"{REQUIRED_PIPELINE}\" in {name} requires the `pipeline` check")


def split_required(every, dry, org_rs=None):
    """The required workflow in a ruleset of its own (#748): "org: required
    workflow" created first, with "org: main"'s `workflows` rule as it is,
    and only then that rule taken out of "org: main", so no repository is
    ever without it. It leaves out the test repository (the test property,
    set on it first) once that repository has its pull-request caller on its
    default branch, and its own ruleset "required pipeline" requires that
    caller's `pipeline` check; until then it covers it, and says so, for
    otherwise its pull requests would run no pipeline."""
    global ORG_RULESETS
    org_rs = org_rulesets() or [] if org_rs is None else org_rs
    main = next((r for r in org_rs if r.get("name") == MAIN_RULESET), None)
    required = next((r for r in org_rs if r.get("name") == REQUIRED_RULESET), None)
    rules = workflows_rules(main)
    if required is None and not rules:
        return
    test = TEST_REPO if TEST_REPO in {r["name"] for r in every} else None
    ready = False
    if test:
        sync_test_property(test, dry)
        ready = has_test_caller(test)
        if ready:
            # Its gate first, then the required workflow leaves it.
            sync_required_pipeline(test, dry)
        else:
            print(f"  {test} has no {TEST_CALLER} on its default branch yet: \"{REQUIRED_RULESET}\" still covers it, "
                  "so its pull requests run a pipeline (`sync-repos.py callers` writes it)")
    changed = False
    if required is None:
        body = required_ruleset(main, ready)
        if dry:
            print(f"  would create \"{REQUIRED_RULESET}\" with the `workflows` rule of \"{MAIN_RULESET}\"" + (f", leaving out {test}" if ready else ""))
        else:
            gh("api", "-X", "POST", f"orgs/{ORG}/rulesets", "--input", "-", input_text=json.dumps(body))
            print(f"  \"{REQUIRED_RULESET}\" created" + (f", leaving out {test}" if ready else ""))
            changed = True
        carries = bool(body["rules"])
    else:
        carries = bool(workflows_rules(required))
        if ready and not excludes_test(required):
            if dry:
                print(f"  would make \"{REQUIRED_RULESET}\" leave out {test} ({TEST_PROPERTY}=true)")
            else:
                exclude = [p for p in ((required.get("conditions") or {}).get("repository_property") or {}).get("exclude") or []] + [test_exclusion()]
                gh("api", "-X", "PUT", f"orgs/{ORG}/rulesets/{required['id']}", "--input", "-", input_text=json.dumps(with_property_condition(required, exclude)))
                print(f"  \"{REQUIRED_RULESET}\" leaves out {test}")
                changed = True
    if rules and carries:
        if dry:
            print(f"  would take the `workflows` rule out of \"{MAIN_RULESET}\"")
        else:
            gh("api", "-X", "PUT", f"orgs/{ORG}/rulesets/{main['id']}", "--input", "-", input_text=json.dumps(without_workflows(main)))
            print(f"  \"{MAIN_RULESET}\" keeps its other rules; the required workflow is \"{REQUIRED_RULESET}\"'s")
            changed = True
    elif rules:
        print(f"  \"{REQUIRED_RULESET}\" has no `workflows` rule: \"{MAIN_RULESET}\" keeps it")
    if changed:
        ORG_RULESETS = None


def not_adopted(every):
    """The names of `every` (the repositories repos.yml lists) whose property
    is not true, sorted (#562); None while an org ruleset still covers a
    list of names, as the property then says nothing yet."""
    org_rs = [r for r in (org_rulesets() or []) if r.get("name") in ORG_RULESET_NAMES]
    if not org_rs or not all(by_property(r) for r in org_rs):
        return None
    names = {r["name"] for r in every}
    have = property_values(names) if names else {}
    if have is None:
        raise RuntimeError(f"the values of {ADOPTED} could not be read")
    return sorted(n for n in names if have.get(n) != "true")


def sync_project(repo, conf, dry):
    """The repository linked to its Project (repos.yml `project`); said when
    it has none."""
    number = repos_conf.value(conf, repo["name"], "project")
    if number is None:
        print("  no Project: repos.yml gives it no `project`, so its accepted issues land on none")
        return
    if dry:
        print(f"  would link it to the Project {number}")
        return
    out = gh("project", "link", str(number), "--owner", ORG, "--repo", f"{ORG}/{repo['name']}", check=False)
    if out.returncode != 0 and "already" not in out.stderr.lower():
        raise RuntimeError(f"could not link it to the Project {number}: {out.stderr.strip()[:200]}")
    print(f"  linked to the Project {number}")


# `adopt`: everything a repository repos.yml lists needs to be in the flow,
# in this order (#562).
ADOPT = ("labels", "settings", "security", "rulesets", "files", "callers", "pre-pr", "dependabot", "own-checks", "merge-queue", "project")


def adopt(repo, conf, labels, block, every, dry):
    """`sync-repos.py adopt --repo NAME`: one repository repos.yml lists,
    brought in the flow with no step by hand."""
    if listed(repo["name"]) is None:
        raise ValueError(f"{repo['name']} is not in repos.yml `repos:`: add its entry first (the Adopt issue's pull request)")
    for part in ADOPT:
        {"labels": lambda: (sync_labels(repo, labels, dry), delete_retired_labels(repo, dry)),
         "settings": lambda: sync_settings(repo, conf, dry),
         "security": lambda: sync_security(repo, conf, dry),
         "rulesets": lambda: sync_rulesets([repo], every, dry),
         "files": lambda: sync_files(repo, conf, block, dry),
         "callers": lambda: sync_callers(repo, conf, dry),
         "pre-pr": lambda: sync_files(repo, conf, block, dry, part="pre-pr"),
         "dependabot": lambda: sync_files(repo, conf, block, dry, part="dependabot"),
         "own-checks": lambda: sync_own_checks(repo, dry),
         "merge-queue": lambda: sync_merge_queue(repo, conf, dry),
         "project": lambda: sync_project(repo, conf, dry)}[part]()


def sync_files(repo, conf, block, dry, part="files"):
    """The shared files (part "files": CODEOWNERS, the AGENTS.md block, and
    a public repository's README.md block when its pack names one) or
    the Dependabot file (part "dependabot"), each in its own issue and pull
    request."""
    full = f"{ORG}/{repo['name']}"
    if part == "pre-pr" and repos_conf.value(conf, repo["name"], "pre-pr") is False:
        # repos.yml `pre-pr: false` (#1238): the repository runs no make
        # pre-pr of the organisation's, so nothing is opened there.
        print("  pre-pr: false in repos.yml: no dx.mk; skipped")
        return
    suffix = {"files": "-org-shared-files", "dependabot": "-org-dependabot", "pre-pr": "-org-pre-pr"}[part]
    what = {"files": "shared files", "dependabot": "Dependabot file", "pre-pr": "make pre-pr"}[part]
    # One open: its description written again when it is an older run's
    # (#1643). The shared files' one is judged first against what a run
    # writes now, and replaced when it is stale (#1708).
    pending = open_sync_pr(full, suffix, dry, refresh=part != "files")
    if pending is not None and part != "files":
        print(f"  a pull request for the {what} is already open; skipped")
        return
    default = (repo.get("defaultBranchRef") or {}).get("name") or "main"

    def read(path):
        out = gh("api", f"repos/{full}/contents/{path}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
        if out.returncode == 0:
            return out.stdout
        if "404" in out.stderr or "Not Found" in out.stderr:
            return None
        # A rate limit or a server error is not a missing file: stop rather
        # than propose overwriting what is there.
        raise RuntimeError(f"could not read {path}: {out.stderr.strip()[:200]}")

    wanted = {}
    conflict = False
    if part == "pre-pr":
        pre_pr = _script("pre_pr", "pre-pr.py")
        names = root_names(full, default)
        name = next((n for n in pre_pr.MAKEFILES if n in names), "Makefile")
        have = read(name) if name in names else None
        # The steps it runs itself (#1203), from its own review policy; one
        # that names no step of its pack leaves its dx.mk as it is, saying so.
        try:
            wanted = pre_pr.wanted(repo_kind(full, default), read(pre_pr.FRAGMENT), have, name,
                                   own=pre_pr.own_steps(read(".github/review-policy.yml")),
                                   distignore=read(".distignore") if ".distignore" in names else None)
        except ValueError as e:
            print(f"  ::warning::{full}: dx.mk left as it is: {e}")
            return
        conflict = pre_pr.own_recipe(have)
    elif part == "dependabot":
        _, dependabot = dependabot_wanted(repo, conf, default)
        if read(DEPENDABOT) != dependabot:
            wanted[DEPENDABOT] = dependabot
    else:
        for path, content in repos_conf.files_of(conf, repo["name"]).items():
            if read(path) != content:
                wanted[path] = content
        agents = read("AGENTS.md")
        # #1303: a repository agents work in (all, unless repos.yml says
        # `agents: false`) gets an AGENTS.md of the block alone and a
        # CLAUDE.md that points to it when it has none, so every agent
        # reads the same rules.
        works_in = _script("agent_instructions", "agent-instructions.py").agents_work_in(conf, repo["name"])
        if agents is None and works_in:
            wanted["AGENTS.md"] = with_block("# AGENTS.md\n", block)
        elif agents is None:
            print("  no AGENTS.md, and repos.yml says agents do not work here (`agents: false`)")
        elif with_block(agents, block) != agents:
            wanted["AGENTS.md"] = with_block(agents, block)
        if works_in and read("CLAUDE.md") is None:
            wanted["CLAUDE.md"] = "@AGENTS.md\n"
        # A public repository whose kind's pack names a README block: its
        # README.md says where its development build is (#1128). Its
        # visibility is GitHub's (`gh repo list`), never a list.
        readme = readme_block(repo_kind(full, default)) if repo.get("visibility") == "PUBLIC" else None
        if readme is not None:
            have = read("README.md")
            if have is None:
                print("  no README.md: the development build's block waits until the repository has one")
            else:
                got = with_block(have, readme, README_START, README_END, "README.md", "dx:dev-build", at_end=True)
                if got != have:
                    wanted["README.md"] = got
    if pending is not None:
        replace_shared_files(repo, default, pending, wanted, conf, block, dry)
        return
    if not wanted:
        print(f"  {'files' if part == 'files' else what} in step")
        return
    changed = ", ".join(wanted)
    if dry:
        print(f"  would open an issue and a pull request for: {changed}")
        return
    if part == "pre-pr":
        own = (" Its Makefile has a `pre-pr` recipe of its own, so it does not include dx.mk yet: make that recipe a target "
               "of its own and name it as a prerequisite (`pre-pr: my-check`), then add `include dx.mk` at the end.") if conflict else ""
        # The .distignore (#1255, #1288): the pack's default where there was
        # none, else the repository's own with the dx.mk line added.
        if ".distignore" in wanted:
            own += (" The .distignore keeps dx.mk, the tests and the CI configuration out of the release zip: the kind's default where "
                    "there was none, else this repository's own lines with dx.mk added (DiluxOne/.github#1288).")
        body = prd("`make pre-pr` is the one check before a pull request in every repository (DiluxOne/.github#479): the "
                   "organisation writes it from the pack of the repository's kind (`pre-pr-make`) into dx.mk, which its "
                   f"Makefile includes, so the person, the agents and the autopilot run the same checks. {changed} differ here.{own}", wanted)
        # The run's own sentence; pr_description() writes the rest (#1643).
        pr_body = own
        open_change(repo, default, wanted, "Keep the organisation's make pre-pr in step", body,
                    "chore/{}-org-pre-pr", "chore: keep the organisation's make pre-pr in step", pr_body,
                    "chore: keep {} in step with the organisation", mode="pre-pr")
        return
    if part == "dependabot":
        body = prd("The organisation keeps each repository's Dependabot configuration in step with the template of its kind, "
                   f"because GitHub reads it only from the repository: {DEPENDABOT} differs here from it.", wanted)
        pr_body = ""
        open_change(repo, default, wanted, "Keep the organisation's Dependabot configuration in step", body,
                    "chore/{}-org-dependabot", "chore: keep the organisation's Dependabot configuration in step", pr_body,
                    "chore: keep {} in step with the organisation", mode="dependabot")
        return
    open_shared_files(repo, default, wanted)


def open_shared_files(repo, default, wanted, exclude=()):
    """The shared files' issue and pull request (open_change), reusing no
    open issue numbered in EXCLUDE: (issue number, pull request URL)."""
    body = prd("The organisation keeps some files the same in every repository, because GitHub reads them only from "
               f"the repository: {', '.join(wanted)} differ here from DiluxOne/.github (repos.yml, agents-block.md).", wanted)
    return open_change(repo, default, wanted, SHARED_TITLE, body,
                       "chore/{}-org-shared-files", "chore: keep the organisation's shared files in step", "",
                       "chore: keep {} in step with the organisation", mode="files", exclude=exclude)


SHARED_TITLE = "Keep the organisation's shared files in step"
# The logins of the organisation's App's commits, as GitHub's REST API
# names them (org.yml `bot`, read by org.py).
BOT_LOGINS = (org.BOT, org.APP)


def files_sources(sha):
    """What a files run writes from at DiluxOne/.github's commit SHA:
    {"files": repos.yml's `files`, "agents-block.md": its text}, and
    "repos" with the entries that have CODEOWNERS lines of their own
    (`code-owners`, #2027), where any has. A commit
    this checkout lacks (org-drift.yml's is shallow: HEAD alone) is fetched
    from its origin first (#1708). None when they still do not read: the
    caller cannot tell, and leaves the pull request as it is."""
    def git(*args):
        return subprocess.run(["git", "-C", CENTRAL, *args], capture_output=True, text=True)

    def show(path):
        out = git("show", f"{sha}:{path}")
        return out.stdout if out.returncode == 0 else None
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        return None
    if git("cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        git("fetch", "--quiet", "--no-tags", "--depth=1", "origin", sha)
    conf, block = show("repos.yml"), show("agents-block.md")
    if conf is None or block is None:
        return None
    try:
        data = autonomy.parse_text(conf)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    own = {name: {"code-owners": lines} for name, lines in repos_conf.names_with(data, "code-owners").items()}
    return {"files": data.get("files"), "agents-block.md": block, **({"repos": own} if own else {})}


def sync_issue(view):
    """The number of the issue a sync pull request (VIEW, `gh pr view`)
    closes: its `Closes #<n>` line, else its branch's; None when neither."""
    m = re.search(r"^Closes #([0-9]+)$", (view.get("body") or "").replace("\r", ""), re.M) \
        or re.match(r"^[a-z]+/([0-9]+)-org-", view.get("headRefName") or "")
    return m.group(1) if m else None


def stale_shared_files(full, pr, wanted, conf, block):
    """`keep`, `foreign <why>`, `unsure <why>` or `stale <why>` for the open shared-files
    pull request PR (a row of `gh pr list`, or its `gh pr view`) of FULL
    (#1708). Foreign, judged first, when a commit's author is not
    dilux-bot (BOT_LOGINS). Stale when the paths it changes are not
    exactly WANTED's or a file's text at its head is not WANTED's, or when the marker of the
    issue it closes names a commit whose sources (files_sources) differ
    from CONF and BLOCK, by the lane's own test
    (autonomy.files_sources_differ); an issue with no marker is judged on
    its files alone; unsure when that commit's sources cannot be read
    (left open). A read of GitHub that fails raises."""
    view = pr if "files" in pr else json.loads(gh("pr", "view", str(pr["number"]), "--repo", full,
                                                  "--json", "files,body,headRefName,number").stdout)
    # A person's commit (or a pull request a person opened, which carries
    # theirs): never closed, written again or replaced. The login is
    # GitHub's account, never text of the commit; REST names an App's
    # commits by its login (dilux-bot[bot]), which GraphQL leaves empty.
    rows = gh("api", "--paginate", f"repos/{full}/pulls/{view['number']}/commits",
              "--jq", '.[] | [(.author.login // ""), (.commit.author.name // "")] | @tsv').stdout
    for row in rows.splitlines():
        login, _, name = row.partition("\t")
        if login not in BOT_LOGINS:
            return f"foreign: a commit of @{login}" if login else f"foreign: a commit of {name or 'someone'}, with no GitHub login"
    paths = sorted({f.get("path") for f in view.get("files") or []})
    if paths != sorted(wanted):
        return f"stale: it changes {', '.join(paths) or 'nothing'}, and a run writes {', '.join(wanted) or 'nothing'} now"
    for path in paths:
        if read_at(full, view["headRefName"], path) != wanted[path]:
            return f"stale: its {path} is not what a run writes now"
    number = sync_issue(view)
    if number is not None:
        issue = json.loads(gh("issue", "view", number, "--repo", full, "--json", "body").stdout)
        m = autonomy.SYNC_MARKER.search(issue.get("body") or "")
        if m and m.group(2) == "files":
            then = files_sources(m.group(3))
            if then is None:
                # A read that fails is no verdict: closing a current pull
                # request on it would replace it on every run (#1708).
                return f"unsure: the sources at {m.group(3)[:12]}, which its issue's marker names, could not be read"
            if autonomy.files_sources_differ(then, then["agents-block.md"], conf, block, full.split("/", 1)[1]):
                return f"stale: written from {m.group(3)[:12]}, whose sources (repos.yml `files` and `code-owners`, agents-block.md) differ from now"
    return "keep"


def replace_shared_files(repo, default, pr, wanted, conf, block, dry):
    """The open shared-files pull request PR, judged by stale_shared_files:
    kept as it is (its description written again, as open_sync_pr does),
    or, when stale, replaced: a new issue and pull request with WANTED
    first, then the old pull request and its issue closed, each with a
    comment that links the new one (#1708). One with a person's commit is
    left as it is; one no new pull request could replace (none opened, or
    nothing to write) stays open, saying why."""
    full = f"{ORG}/{repo['name']}"
    view = json.loads(gh("pr", "view", str(pr["number"]), "--repo", full,
                         "--json", "files,body,headRefName,number").stdout)
    verdict = stale_shared_files(full, view, wanted, conf, block)
    if verdict.startswith("foreign"):
        print(f"  #{view['number']}, the open pull request for the shared files, left as it is: {verdict.split(': ', 1)[1]}")
        return
    if verdict.startswith("unsure"):
        print(f"  ::warning::{full}: #{view['number']}, the open pull request for the shared files, left open: {verdict.split(': ', 1)[1]}")
        return
    if verdict == "keep":
        if not dry and not by_git():
            refresh_description(full, pr)
        print("  a pull request for the shared files is already open, with what a run writes now; skipped")
        return
    why = verdict.split(" ", 1)[1].lstrip(": ") if " " in verdict else verdict
    old = sync_issue(view)
    # The old one is closed only once the new one exists: with no new one,
    # it stays open and the run says why (C4).
    left = f"  ::warning::{full}: #{view['number']} left open: the new pull request could not be opened"
    if not wanted:
        print(f"{left} (nothing to write: the default branch already holds what a run writes now; {why})")
        return
    if dry:
        print(f"  would replace #{view['number']} ({why})")
        return
    try:
        number, url = open_shared_files(repo, default, wanted, exclude=(old,) if old else ())
    except RuntimeError as exc:
        # gh's own words close the message, after the command and its body.
        print(f"{left} (…{str(exc)[-200:]})" if len(str(exc)) > 200 else f"{left} ({exc})")
        return
    # Each close on its own: one that fails does not stop the other, and
    # the run names it, so a person closes what is left.
    shut = [gh("pr", "close", str(view["number"]), "--repo", full, "--delete-branch", "--comment",
               f"Replaced by {url}, which holds what DiluxOne/.github's sync writes here now: this one no longer does ({why}).\n\n{AI_LINE}",
               check=False)]
    if old:
        shut.append(gh("issue", "close", old, "--repo", full, "--reason", "not planned", "--comment",
                       f"Replaced by #{number}, https://github.com/{full}/issues/{number}, which holds what DiluxOne/.github writes here now.\n\n{AI_LINE}",
                       check=False))
    print(f"  replaced #{view['number']} ({why}) by {url}")
    for what, out in zip((f"pull request #{view['number']}", f"issue #{old}"), shut):
        if out.returncode != 0:
            print(f"  ::warning::{full}: {what}, replaced by {url}, could not be closed: {(out.stderr or '').strip()[-200:]}")


ORG_COMMIT = None


def org_commit():
    """(commit, None) when this checkout is DiluxOne/.github's main as it is
    now and nothing a sync reads (SOURCES) differs from it locally: what a
    sync run brings repositories in line with. (None, why) otherwise: an
    older commit would roll back what changed since. Asked once per run."""
    global ORG_COMMIT
    if ORG_COMMIT is None:
        ORG_COMMIT = _org_commit()
    return ORG_COMMIT


def _org_commit():
    def git(*args):
        out = subprocess.run(["git", "-C", CENTRAL, *args], capture_output=True, text=True)
        return out.stdout.strip() if out.returncode == 0 else None
    sha = git("rev-parse", "HEAD")
    if not sha or not re.fullmatch(r"[0-9a-f]{40}", sha):
        return None, "this checkout's commit could not be read"
    dirty = git("status", "--porcelain", "--", *SOURCES)
    if dirty is None or dirty:
        return None, f"{', '.join(SOURCES)} have local changes here"
    status = gh("api", f"repos/{ORG}/.github/compare/{sha}...main", "--jq", ".status", check=False)
    if status.returncode != 0 or status.stdout.strip() != "identical":
        return None, f"this checkout ({sha[:12]}) is not main as it is now (pull first)"
    return sha, None


def lane_text(full, mode, wanted):
    """(paragraph, marker) when a run of this kind is the org-sync lane's:
    the paragraph naming the commit, and the run's marker. (None, None)
    otherwise, saying why."""
    if not mode:
        return None, None
    # A file the lane's run of this kind does not cover (the Dependabot
    # file): the lane would refuse its pull request, so the issue claims
    # nothing and a person accepts it.
    paths = lane_paths(mode)
    outside = sorted(p for p in wanted if not any(autonomy.path_matches(p, pat) for pat in paths))
    if outside:
        print(f"  not the {LANE} lane: it writes {', '.join(outside)}, outside what the lane's {mode} run covers; the issue waits for a person to accept it")
        return None, None
    sha, why = org_commit()
    if not sha:
        print(f"  not the {LANE} lane: {why}; the issue waits for a person to accept it")
        return None, None
    text = (f"It brings the repository in line with DiluxOne/.github at {sha} (https://github.com/{ORG}/.github/commit/{sha}). "
            f"The autonomy policy accepts this issue (policy/autonomy.yml, lane {LANE}), and its pull request merges on its own "
            "only while it changes nothing but what that commit holds, and no job's permissions or secrets.")
    return text, autonomy.sync_marker(LANE, full, mode, sha, wanted)


def lane_paths(mode):
    """The paths the org-sync lane lets a run of this kind write."""
    policy = load_yaml(os.path.join(CENTRAL, "policy", "autonomy.yml"))
    return ((((policy.get("lanes") or {}).get(LANE) or {}).get("origin") or {}).get("runs") or {}).get(mode, {}).get("paths") or []


# The issue's closing line: the AI line G1 reads (#432), which names the
# writer and its maker and nothing else, so no "/" in it.
AI_LINE = "🤖 AI-generated · sync-repos.py (DiluxOne)"


def prd(problem, wanted):
    """An issue body that is a PRD (policy/issue-schema.yml), so one that
    waits for a person passes G1 and can be accepted as written (#432): the
    problem, the files it writes as its scope, and one criterion."""
    scope = "\n".join(f"- `{path}`, as DiluxOne/.github keeps it for this repository." for path in wanted)
    return (f"### Problem\n\n{problem}\n\n### Scope\n\n{scope}\n\n### Out of scope\n\n- Any other file.\n\n"
            "### Acceptance criteria\n\n- C1: Given the pull request merged, when `scripts/sync-repos.py` in DiluxOne/.github "
            "runs again for this repository, then it finds these files in step.\n\n"
            f"### Criticality\n\nNormal\n\n{AI_LINE}")


def schema_checker():
    """G1's check (scripts/issue-schema.py), for the self-test: body -> ok."""
    spec = importlib.util.spec_from_file_location("issue_schema", os.path.join(os.path.dirname(os.path.abspath(__file__)), "issue-schema.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return lambda body: mod.check(body)["ok"]


def with_lane(body, text, marker):
    """The issue's body with the run's marker first (it renders as nothing,
    and it is the only text G1 allows before the first section) and the
    lane's paragraph closing its Problem: the AI line stays last."""
    head, sep, rest = body.partition("\n\n### Scope")
    return f"{marker}\n{head}\n\n{text}{sep}{rest}" if sep else f"{marker}\n{text}\n\n{body}"


def by_git(env=None):
    """Whether this run writes a repository's branch as git commits (#327):
    run by a person, whose commits the contents API does not sign and the
    organisation's ruleset refuses; dilux-bot's run, in Actions, uses the
    API, whose commits GitHub signs as the App."""
    return (os.environ if env is None else env).get("GITHUB_ACTIONS") != "true"


def run_git(*args, cwd=None):
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {out.stderr.strip()[:300]}")
    return out.stdout


def commit_message(message_form, path):
    """A commit's message for `path`: message_form with {} the path and
    {name} its file name."""
    return message_form.format(path, name=os.path.basename(path))


def assisted_form(header_form):
    """A message form whose commits say AI took part (#681), as
    dilux-agentic-workflow's check_commits asks: the header, a blank line,
    `AI-assisted: yes` and the Assisted-by line scripts/autopilot.py writes."""
    assisted = _script("autopilot", "autopilot.py").ASSISTED
    return f"{header_form}\n\nAI-assisted: yes\n" + assisted.replace("{", "{{").replace("}", "}}")


def git_branch(full, default, branch, wanted, message_form, git=run_git, workdir=None):
    """`wanted` ({path: content}) on branch, one commit per file signed with
    the person's own key (`git commit -S`), pushed; the branch as it is
    when it exists, else from default (#327)."""
    import shutil
    import tempfile
    work = workdir or tempfile.mkdtemp(prefix="dx-sync-")
    try:
        url = f"https://github.com/{full}.git"
        git("clone", "-q", "--depth", "1", "--branch", default, url, work)
        if git("ls-remote", "--heads", "origin", branch, cwd=work).strip():
            git("fetch", "-q", "--depth", "1", "origin", branch, cwd=work)
            git("checkout", "-q", "-B", branch, "FETCH_HEAD", cwd=work)
        else:
            git("checkout", "-q", "-B", branch, cwd=work)
        for path, content in wanted.items():
            target = os.path.join(work, path)
            if content is None:
                # A file the change removes (#452: a committed .mo).
                git("rm", "-q", "--ignore-unmatch", "--", path, cwd=work)
            else:
                os.makedirs(os.path.dirname(target) or work, exist_ok=True)
                with open(target, "w", encoding="utf-8") as fh:
                    fh.write(content)
                git("add", "--", path, cwd=work)
            # Already so on a branch an earlier run left: nothing to commit.
            if git("status", "--porcelain", "--", path, cwd=work).strip():
                git("commit", "-q", "-S", "-m", commit_message(message_form, path), cwd=work)
        git("push", "-q", "origin", f"HEAD:refs/heads/{branch}", cwd=work)
    finally:
        if not workdir:
            shutil.rmtree(work, ignore_errors=True)


def withdraw_lane(full, number):
    """The lane's decision in force on FULL#NUMBER withdrawn on its receipts
    (#804: scripts/receipts.py lane-decision, never a label); nothing is
    written when none is in force. One that fails is said, never fatal: the
    lane's label is gone, so the pull request's gate refuses it anyway."""
    out = subprocess.run([sys.executable, os.path.join(HERE, "receipts.py"), "lane-decision"], capture_output=True, text=True,
                         env=dict(os.environ, GITHUB_REPOSITORY=full, NUMBER=str(number), LANE="", DECIDED="withdrawn"))
    if out.returncode != 0:
        print(f"::warning::{full}#{number}: its lane decision could not be withdrawn on the receipts ({(out.stderr or out.stdout).strip()[:200]})")


# The description of what a sync run opens (#1643): each kind's sentence
# and reason, keyed by its branch's suffix, so that a rewrite of an open
# pull request (refresh_description) reads them too.
SYNC_KINDS = {
    "-org-shared-files": ("The files below as DiluxOne/.github keeps them for every repository (repos.yml, agents-block.md).",
                          "GitHub reads these only from the repository, so the organisation keeps them in step from one place."),
    "-org-pre-pr": ("The files below as DiluxOne/.github keeps them for a repository of this kind: dx.mk is the `pre-pr` target, "
                    "from the kind's pack; the Makefile includes it.",
                    "`make pre-pr` runs, before a pull request, the checks its pull request and its merge queue run (DiluxOne/.github#479)."),
    "-org-dependabot": ("The Dependabot configuration as DiluxOne/.github keeps it for a repository of this kind.",
                        "GitHub reads it only from the repository, so the organisation keeps it in step from one place."),
    "-org-i18n": ("The translations in the form that merges: the catalogues with no source references and sorted by message, the "
                  "committed .mo removed, and languages/*.mo in .gitignore (scripts/plugin-i18n.sh normalise; the release and the "
                  "suites compile the .mo).",
                  "Two pull requests that add strings then change different lines, and none conflicts on a binary (DiluxOne/.github#452)."),
    "-org-workflow-callers": ("The workflow callers as the organisation's templates (workflow-templates/ in DiluxOne/.github) have "
                              "them, with this repository's own values and jobs kept.",
                              "A job a template gains reaches every repository only through its callers; the daily drift check "
                              "(DiluxOne/.github, scripts/sync-repos.py check) found these out of step."),
}
# Says the description was written from its difference: a body without it
# is an older one, written again once (refresh_description).
DESCRIBED = "<!-- dx:sync-description -->"
# Says the description was written again by refresh_description: with it,
# a pull request whose commits hold no REFRESH_COMMIT still waits on its
# empty commit (a run that failed after the edit), and the next run makes it.
REFRESHED = "<!-- dx:sync-description refreshed -->"
RULE_RE = re.compile(r"^([0-9]+)\. \*\*(.+?)\*\*", re.M)
# The list stays well under GitHub's 65536 characters.
DESCRIBE_MAX_FILES = 50
DESCRIBE_MAX_CHARS = 30000


def quote(text):
    """A repository's text quoted in a description: one line, no backticks,
    cut to 120 characters, in inline code, so a mention, a closing keyword
    or a link in it does nothing on GitHub. Pure."""
    one = " ".join(str(text).replace("`", "").split())
    if len(one) > 120:
        one = one[:119] + "…"
    return f"`{one}`" if one else "(a blank line)"


def org_rules(text):
    """The organisation's block of an AGENTS.md as ({number: (title,
    text)}, the text outside its rules), or None when it has none. Pure."""
    if not text or START not in text or END not in text or text.index(END) < text.index(START):
        return None
    inner = text[text.index(START):text.index(END)]
    found = list(RULE_RE.finditer(inner))
    rules = {}
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(inner)
        rules[int(m.group(1))] = (m.group(2).strip().rstrip("."), inner[m.start():end].strip())
    return rules, inner[:found[0].start()] if found else inner


def span(numbers):
    numbers = sorted(numbers)
    return f"rules {numbers[0]} to {numbers[-1]}" if len(numbers) > 1 else f"rule {numbers[0]}" if numbers else "no numbered rule"


def describe_agents(base, wanted):
    """What changes in AGENTS.md's organisation's block, or None when the
    block says nothing of it. Pure."""
    have, want = org_rules(base), org_rules(wanted)
    if want is None:
        return None
    if have is None:
        return f"the organisation's block added, with {span(want[0])}" if base is not None else f"created, with the organisation's block ({span(want[0])})"
    parts = []
    for verb, numbers in (("adds", sorted(set(want[0]) - set(have[0]))),
                          ("changes", sorted(n for n in set(want[0]) & set(have[0]) if want[0][n] != have[0][n])),
                          ("removes", sorted(set(have[0]) - set(want[0])))):
        rules = want[0] if verb != "removes" else have[0]
        parts += [f"{verb} rule {n}, {quote(rules[n][0])}" for n in numbers]
    if want[1] != have[1]:
        parts.append("changes its text outside the numbered rules")
    return f"in the organisation's block, {'; '.join(parts)}" if parts else None


def describe_readme(base, wanted):
    """What changes in README.md's development build's block (#1128), or
    None when that block does not change. Pure."""
    def block_of(text):
        if not text or README_START not in text or README_END not in text:
            return None
        return text[text.index(README_START):text.index(README_END)]
    have, want = block_of(base), block_of(wanted)
    if want is None or have == want:
        return None
    return "the development build's block added" if have is None else "the development build's block changed"


def describe_workflow(base, wanted):
    """What changes in a workflow: its jobs added, changed or removed, and
    its other keys that change; None when it cannot be read. Pure."""
    try:
        have = parse_yaml(base) if base is not None else {}
        want = parse_yaml(wanted)
    except ValueError:
        return None
    if not isinstance(have, dict) or not isinstance(want, dict):
        return None
    hj, wj = jobs_of(have), jobs_of(want)
    names = lambda jobs: ", ".join(quote(j) for j in jobs)  # noqa: E731
    parts = []
    for what, jobs in (("jobs added", sorted(set(wj) - set(hj))), ("jobs changed", sorted(j for j in set(wj) & set(hj) if wj[j] != hj[j])),
                       ("jobs removed", sorted(set(hj) - set(wj)))):
        if jobs:
            parts.append(f"{what}: {names(jobs)}")
    keys = sorted(("on" if k is True else str(k)) for k in set(have) | set(want) if k != "jobs" and have.get(k) != want.get(k))
    if keys:
        parts.append(f"also changes {names(keys)}")
    if base is None:
        return f"created, with the jobs {names(sorted(wj))}" if wj else "created"
    return "; ".join(parts) or None


def describe_lines(base, wanted):
    """How many lines are added and removed, with up to three of them. Pure."""
    import difflib
    diff = list(difflib.unified_diff((base or "").splitlines(), (wanted or "").splitlines(), lineterm="", n=0))
    # The two header lines go by position, the hunks' by their "@@": a
    # content line that begins with "--" or "++" is still counted.
    body = [l for l in diff[2:] if not l.startswith("@@")]
    added = [l[1:] for l in body if l.startswith("+")]
    removed = [l[1:] for l in body if l.startswith("-")]
    shown = [f"+ {quote(l)}" for l in added[:3]]
    shown += [f"− {quote(l)}" for l in removed[:3 - len(shown)]]
    said = f"{len(added)} line{'s' if len(added) != 1 else ''} added and {len(removed)} removed"
    return f"{said}: {'; '.join(shown)}" if shown else said


def describe_files(base, wanted):
    """One bullet per file of WANTED ({path: text, or None for a file
    removed}) saying what changes in it from BASE ({path: text or None}, the
    default branch's): the rules of AGENTS.md's organisation's block, the
    development build's block of README.md, a workflow's jobs, a file
    created or removed, else its lines (#1643). Capped. Pure."""
    items = []
    paths = list(wanted)
    for i, path in enumerate(paths):
        have, want = base.get(path), wanted[path]
        name = quote(path)
        if want is None:
            said = "removed"
        elif path == "AGENTS.md":
            said = describe_agents(have, want)
        elif path == "README.md":
            said = describe_readme(have, want)
        elif path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
            said = describe_workflow(have, want)
        else:
            said = None
        if said is None:
            if have is None:
                count = len(want.splitlines())
                said = f"created ({count} line{'s' if count != 1 else ''})"
            else:
                said = describe_lines(have, want)
        item = f"- {name}: {said}"
        if i >= DESCRIBE_MAX_FILES or sum(len(x) + 1 for x in items) + len(item) > DESCRIBE_MAX_CHARS:
            items.append(f"- … and {len(paths) - i} more file{'s' if len(paths) - i != 1 else ''}")
            break
        items.append(item)
    return items


# What the conventions check reads (#2043, scripts/openspec.py): the files are
# the organisation's, described where they are kept.
SYNC_BEHAVIOUR = "Behaviour: none, these are the organisation's files, described in DiluxOne/.github: what this repository's product does is as it was"


def pr_description(kind, base, wanted, number, extra=""):
    """The description of a sync run's pull request (#1643): what changes,
    the kind's sentence (SYNC_KINDS, by its branch's suffix) with the run's
    EXTRA and then each file's change (describe_files), why no behaviour of
    the repository's changes (#2043), why, the marker that
    says it was written from its difference, the issue it closes and the AI
    line. Pure."""
    what, why = SYNC_KINDS.get(kind, ("The files below as DiluxOne/.github keeps them.", "The organisation keeps them in step from one place."))
    items = "\n".join(describe_files(base, wanted))
    return (f"## 📝 What changes\n\n{what}{extra}\n\n{items}\n\n{SYNC_BEHAVIOUR}\n\n## 💡 Why\n\n{why}\n\n{DESCRIBED}\n\n"
            f"Closes #{number}\n\n🤖 AI-generated · scripts/sync-repos.py")


def read_at(full, ref, path):
    """PATH's text in FULL at REF, None when it is not there; any other
    failure (a rate limit, a server error) raises: it is not a missing file."""
    out = gh("api", f"repos/{full}/contents/{path}?ref={ref}", "-H", "Accept: application/vnd.github.raw", check=False)
    if out.returncode == 0:
        return out.stdout
    if "404" in out.stderr or "Not Found" in out.stderr:
        return None
    raise RuntimeError(f"could not read {path}: {out.stderr.strip()[:200]}")


REFRESH_COMMIT = "chore: review the description written from its difference"


def review_commit(full, branch):
    """One empty commit on BRANCH of FULL through the API (GitHub signs
    it), so the required workflow reviews the description (#1643). A call
    that fails raises."""
    sha = json.loads(gh("api", f"repos/{full}/git/ref/heads/{branch}").stdout)["object"]["sha"]
    tree = gh("api", f"repos/{full}/git/commits/{sha}", "--jq", ".tree.sha").stdout.strip()
    new = gh("api", "-X", "POST", f"repos/{full}/git/commits", "-f", f"message={REFRESH_COMMIT}", "-f", f"tree={tree}",
             "-f", f"parents[]={sha}", "--jq", ".sha").stdout.strip()
    gh("api", "-X", "PATCH", f"repos/{full}/git/refs/heads/{branch}", "-f", f"sha={new}")


def refresh_description(full, pr):
    """An open sync pull request (PR, a row of `gh pr list`) whose
    description is an older run's fixed text, with no DESCRIBED marker,
    gets its description written again from its difference (#1643): its
    files at its base and at its head, the issue it closes kept from its
    old body (a `Closes #<n>` line) or else its branch's. Then one empty
    commit through the API (GitHub signs it), on the sync run's own branch:
    the organisation's required workflow reviews on a push, and an edit of a
    head already reviewed reuses that verdict with the description
    unchecked, so the push is what gets the new description reviewed. A
    body with the marker is left as it is, so no run pays for a second
    review. The body written again carries REFRESHED too: one with it whose
    commits hold no REFRESH_COMMIT (the commit failed after the edit) gets
    only its empty commit on the next run. True when it wrote it; a read or
    a write that fails is said and changes nothing more, and the next run
    tries again."""
    try:
        view = json.loads(gh("pr", "view", str(pr.get("number") or pr["headRefName"]), "--repo", full,
                             "--json", "files,baseRefName,headRefName,body,number,commits").stdout)
        body = view.get("body") or ""
        branch, default = view["headRefName"], view["baseRefName"]
        if DESCRIBED in body:
            committed = any((c or {}).get("messageHeadline") == REFRESH_COMMIT for c in view.get("commits") or [])
            if REFRESHED not in body or committed:
                return False
            review_commit(full, branch)
            print(f"  the empty commit for its description's review, made again: {full}#{view['number']}")
            return True
        kind = next((k for k in SYNC_KINDS if branch.endswith(k)), None)
        closes = re.search(r"^Closes #([0-9]+)$", body.replace("\r", ""), re.M) or re.match(r"^[a-z]+/([0-9]+)-org-", branch)
        if kind is None or closes is None:
            print(f"  ::warning::{full}#{view.get('number')}: not a sync pull request this script can describe; its description is left as it is")
            return False
        paths = [f["path"] for f in view.get("files") or []]
        head = {p: read_at(full, branch, p) for p in paths}
        # A file removed is described as removed: its base is not read (a
        # binary .mo, #452, is no text).
        base = {p: read_at(full, default, p) for p in paths if head[p] is not None}
        text = pr_description(kind, base, head, closes.group(1)).replace(DESCRIBED, f"{DESCRIBED}\n{REFRESHED}", 1)
        gh("pr", "edit", str(view["number"]), "--repo", full, "--body", text)
        review_commit(full, branch)
    except (RuntimeError, ValueError, KeyError, TypeError) as exc:
        print(f"  ::warning::{full}: the open sync pull request's description could not be written again ({str(exc)[:200]}); the next run tries again")
        return False
    print(f"  its description written again from its difference, and one empty commit for its review: {full}#{view['number']}")
    return True


def open_sync_pr(full, suffix, dry, refresh=True):
    """The open pull request of a sync run whose branch ends with SUFFIX,
    its description written again when it is an older one's
    (refresh_description, not on a dry run nor a person's, nor with
    REFRESH false); None when there is none."""
    open_prs = json.loads(gh("pr", "list", "--repo", full, "--state", "open", "--limit", "500", "--json", "headRefName,number").stdout)
    pr = next((p for p in open_prs if p["headRefName"].endswith(suffix)), None)
    # Only dilux-bot's run (by_git() false) writes it again: a person's
    # empty commit through the API is not signed, the ruleset refuses it,
    # and the description would then never be reviewed.
    if pr is not None and refresh and not dry and not by_git():
        refresh_description(full, pr)
    return pr


def open_change(repo, default, wanted, title, body, branch_form, pr_title, pr_body, message_form, mode=None, exclude=()):
    """An issue (Type Task) and a pull request that closes it, writing
    `wanted` ({path: content}) on the branch branch_form.format(<issue>),
    one commit per file (commit_message(message_form, <path>)). A run that failed
    half way left its issue (and maybe its branch): they are reused instead
    of opening a second one. With `mode` (a kind of run of the org-sync
    lane: files, callers), a new issue carries the run's marker and, once
    its Type is Task, the lane's label (lane_text()). The pull request's
    description is written from its difference (pr_description(), #1643):
    PR_BODY is the run's own sentence, which goes before each file's
    change; a PR_BODY that starts with a `## ` heading is a caller's whole
    description (scripts/family-proposal.py), used as it is with the issue
    it closes and the AI line. An open issue numbered in EXCLUDE is never
    reused: the one of a pull request this one replaces (#1708)."""
    full = f"{ORG}/{repo['name']}"
    # Read before anything is opened: a read that fails opens nothing.
    base = {path: read_at(full, default, path) for path, content in wanted.items() if content is not None}
    found = json.loads(gh("issue", "list", "--repo", full, "--state", "open", "--search", f"in:title \"{title}\"", "--json", "number,title,body").stdout)
    found = [i for i in found if i["title"] == title and str(i["number"]) not in {str(e) for e in exclude}]
    text, marker = lane_text(full, mode, wanted)
    lane = False
    if found:
        number = str(found[0]["number"])
        print(f"  reusing the open issue #{number}")
        # Its marker is another run's (other files, another commit): the lane
        # would refuse it, so it says so now and a person accepts it.
        if marker is None or marker not in (found[0].get("body") or ""):
            gh("issue", "edit", number, "--repo", full, "--remove-label", f"lane:{LANE}", check=False)
            withdraw_lane(full, number)
        else:
            lane = True
    else:
        url = gh("issue", "create", "--repo", full, "--title", title, "--body", with_lane(body, text, marker) if marker else body).stdout.strip()
        number = url.rsplit("/", 1)[-1]
        lane = marker is not None
    if gh("api", "-X", "PATCH", f"repos/{full}/issues/{number}", "-f", "type=Task", check=False).returncode != 0:
        print(f"  warning: could not set #{number}'s Type to Task; set it by hand")
        lane = False
    # The label last, once the issue is as the lane reads it: adding it is
    # what asks the policy (issue-accepted.yml).
    if lane and gh("issue", "edit", number, "--repo", full, "--add-label", f"lane:{LANE}", check=False).returncode != 0:
        print(f"  warning: could not add lane:{LANE} to #{number} (labels.yml not synced there yet?); a person accepts it")
        lane = False
    branch = branch_form.format(number)
    if by_git():
        git_branch(full, default, branch, wanted, message_form)
    else:
        api_branch(full, default, branch, wanted, message_form)
    if pr_body.startswith("## "):
        # A caller's whole body (scripts/family-proposal.py: its own
        # sections, a branch no SYNC_KINDS names) is used as it was.
        pr_body = f"{pr_body}\n\nCloses #{number}\n\n🤖 AI-generated · scripts/sync-repos.py"
    else:
        pr_body = pr_description(branch_form.split("{}", 1)[1], base, wanted, number, pr_body)
    pr = gh("pr", "create", "--repo", full, "--base", default, "--head", branch,
            "--title", pr_title, "--body", pr_body).stdout.strip()
    print(f"  issue #{number} ({f'lane {LANE}: the policy accepts it' if lane else 'accept it'}) and {pr}")
    return number, pr


def api_branch(full, default, branch, wanted, message_form):
    """`wanted` on branch through the contents API, one commit per file:
    dilux-bot's run, whose commits GitHub signs."""
    if gh("api", f"repos/{full}/git/ref/heads/{branch}", check=False).returncode != 0:
        base = json.loads(gh("api", f"repos/{full}/git/ref/heads/{default}").stdout)["object"]["sha"]
        gh("api", "-X", "POST", f"repos/{full}/git/refs", "-f", f"ref=refs/heads/{branch}", "-f", f"sha={base}")
    for path, content in wanted.items():
        current = gh("api", f"repos/{full}/contents/{path}?ref={branch}", "--jq", ".sha", check=False)
        if content is None:
            # A file the change removes (#452), when it is still there.
            if current.returncode == 0 and current.stdout.strip():
                gh("api", "-X", "DELETE", f"repos/{full}/contents/{path}", "--input", "-",
                   input_text=json.dumps({"message": commit_message(message_form, path), "branch": branch, "sha": current.stdout.strip()}))
            continue
        payload = {"message": commit_message(message_form, path), "branch": branch,
                   "content": base64.b64encode(content.encode()).decode()}
        if current.returncode == 0 and current.stdout.strip():
            payload["sha"] = current.stdout.strip()
        gh("api", "-X", "PUT", f"repos/{full}/contents/{path}", "--input", "-", input_text=json.dumps(payload))


I18N_IGNORE = "languages/*.mo"


def i18n_form(text):
    """A .pot or .po in the form that merges (#452), as
    scripts/plugin-i18n.sh writes it: the form lives there alone."""
    out = subprocess.run(["bash", os.path.join(HERE, "plugin-i18n.sh"), "form"],
                         input=text, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"plugin-i18n.sh form: {out.stderr.strip()[:200]}")
    return out.stdout


def i18n_wanted(catalogues, mos, gitignore, form=i18n_form):
    """What a plugin's languages/ needs to merge (#452): {path: content} for
    each .pot/.po not in form (`catalogues`: {path: text}), None for each
    committed .mo (removed), and .gitignore with languages/*.mo. Pure."""
    wanted = {path: form(text) for path, text in sorted(catalogues.items()) if form(text) != text}
    wanted.update({path: None for path in sorted(mos)})
    lines = (gitignore or "").splitlines()
    if I18N_IGNORE not in (line.strip() for line in lines):
        wanted[".gitignore"] = "\n".join([*lines, I18N_IGNORE]).lstrip("\n") + "\n"
    return wanted


def sync_i18n(repo, dry):
    """A WordPress plugin's translations in the form that merges (#452), in
    one issue and pull request of their own, which a person accepts."""
    full = f"{ORG}/{repo['name']}"
    default = (repo.get("defaultBranchRef") or {}).get("name") or "main"
    if repo_kind(full, default) != "wordpress-plugin":
        print("  not a WordPress plugin: no translations to bring in step")
        return
    if open_sync_pr(full, "-org-i18n", dry) is not None:
        print("  a pull request for the translations is already open; skipped")
        return

    def raw(path):
        out = gh("api", f"repos/{full}/contents/{path}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
        if out.returncode == 0:
            return out.stdout
        if "404" in out.stderr or "Not Found" in out.stderr:
            return None
        raise RuntimeError(f"could not read {path}: {out.stderr.strip()[:200]}")

    listing = gh("api", f"repos/{full}/contents/languages?ref={default}", "--jq", ".[] | select(.type == \"file\") | .name", check=False)
    if listing.returncode != 0 and "404" not in listing.stderr and "Not Found" not in listing.stderr:
        # A rate limit or a server error is not an empty languages/.
        raise RuntimeError(f"could not list languages/: {listing.stderr.strip()[:200]}")
    names = listing.stdout.split() if listing.returncode == 0 else []
    catalogues = {f"languages/{n}": raw(f"languages/{n}") or "" for n in names if n.endswith((".po", ".pot"))}
    mos = [f"languages/{n}" for n in names if n.endswith(".mo")]
    wanted = i18n_wanted(catalogues, mos, raw(".gitignore"))
    if not wanted:
        print("  translations in step")
        return
    changed = ", ".join(wanted)
    if dry:
        print(f"  would open an issue and a pull request for: {changed}")
        return
    body = prd("A plugin's pull requests conflict on its translations: every one regenerates the whole languages/*.pot and *.po, "
               "whose source references move with any code, and the binary .mo. In the form that merges (DiluxOne/.github#452) "
               "they carry no references, are sorted by message, and no .mo is committed: it is built when the plugin is packaged.", wanted)
    pr_body = ""
    open_change(repo, default, wanted, "Keep the translations in the form that merges", body,
                "chore/{}-org-i18n", "chore: keep the translations in the form that merges", pr_body,
                "chore: {} in the form that merges")


# The callers run's commit headers (#681): the file's name, not its path,
# so that every one stays within 72 characters.
CALLERS_KEEP = "ci: keep {name} in step with its template"
CALLERS_MOVE = "ci: move {{name}} to {to}"


def callers_verdict(repo, verdict, why):
    """What sync_callers() found (#1175), as the release lane reads it:
    `in-step`, `behind`, `unknown` (a read of GitHub failed, said by main)
    or `skipped`, with the line it printed. Pure."""
    print(f"  {why}")
    return {"repo": repo["name"], "verdict": verdict, "why": why}


def sync_callers(repo, conf, dry, diffs=True):
    """Opens an issue and a pull request that bring the repository's callers
    in step with their templates (callers_drift(), rewrite_caller()). A
    repository at an older major migrates first (docs/migrating.md), unless
    that major is in `callers: migrates-from` (#320): then every call moves
    to the current major in the same pull request, or nothing does while a
    caller it has cannot be brought in step (a template it has no caller
    of is said, and added by hand). DiluxOne/.github changes its own
    callers by hand. Returns its verdict (callers_verdict(), #1175): every
    exit with something out of step, or a pull request for it still open,
    is `behind`. A dry run with `diffs` false prints no diff."""
    full = f"{ORG}/{repo['name']}"
    # One with no workflows by design gets none (#681): before any call to gh.
    if repo["name"] in (conf.get("no-workflows") or []):
        return callers_verdict(repo, "skipped", "repos.yml `no-workflows`: no workflows by design; skipped")
    if repo["name"] == ".github":
        return callers_verdict(repo, "skipped", "this repository's own callers change in a pull request here, by hand")
    # The daily drift check runs this for every repository (#672): one not
    # adopted gets its callers with its adoption ("Adopt <repository>", #562).
    if listed(repo["name"]) is None:
        return callers_verdict(repo, "skipped", "repos.yml does not list it: its callers come with its adoption (docs/adopting.md); skipped")
    # #1445: compared and rewritten at `@vN`, as the templates are; a
    # canary's go out at `@vN-canary` (`raw`: as they are there).
    raw = workflow_files(full)
    files = {p: from_canary(t) for p, t in raw.items()}
    branch = (repo.get("defaultBranchRef") or {}).get("name") or "main"
    # The callers it lacks, written whole from their templates (#552): those
    # every repository has, and those of its kind's battery.
    held = []
    kind = repo_kind(full, branch)
    added = new_callers(files, conf, kind, branch, name=repo["name"], notes=held, root=root_of(full, branch) if kind_battery(kind) else None)
    values = repos_conf.caller_values(conf, repo["name"])
    if not any(CALLS_RE.search(t) for t in files.values()) and not added:
        for note in held:
            print(f"  {note}")
        return callers_verdict(repo, "in-step", "calls none of the shared workflows: nothing to compare (docs/adopting.md)")
    current = current_major()
    old = old_versions(files.values(), current)
    # A major whose migration is only the callers (repos.yml, callers:
    # migrates-from, #320) moves here: every call at the current major, the
    # repository's own jobs too, then the callers in step.
    movable = set((conf.get("callers") or {}).get("migrates-from") or [])
    if old and not set(old) <= movable:
        return callers_verdict(repo, "behind", "calls the shared workflows at an older major: migrate it first (docs/migrating.md)")
    moved = {p: to_major(t, old, current) for p, t in files.items()} if old else dict(files)
    major = (old, current) if old else None
    # The templates call the major they were written at; a new caller calls the current one.
    behind = old_versions(added.values(), current)
    added = {p: to_major(t, behind, current) for p, t in added.items()} if behind else added
    parsed_moved = {p: (t, parse_yaml(t)) for p, t in moved.items()}
    shared = shared_callers([(n, d, caller_for(dict(d, _name=n), parsed_moved, False)) for n, (_, d) in templates_for(kind, conf, major).items()])
    if open_sync_pr(full, "-org-workflow-callers", dry) is not None:
        return callers_verdict(repo, "behind", "a pull request for the workflow callers is already open; skipped")
    owned = (conf.get("callers") or {}).get("repository-owned") or {}
    wanted, notes, stuck = {}, list(held), set()
    for name, path, found in callers_drift(moved, conf, major=major, default=branch, kind=kind):
        if not path:
            if f".github/workflows/{name}" not in added:
                notes.append(f"no caller of workflow-templates/{name}: add it from the template by hand (docs/adopting.md)")
            continue
        # The template at the major the repository moves to (it already is,
        # once that major is released).
        text = to_major(open(os.path.join(TEMPLATES, name), encoding="utf-8").read(), old, current)
        # A file that is the caller of two templates takes both rewrites.
        new, missing = rewrite_caller(wanted.get(path, moved[path]), text, set(owned.get(name) or []))
        # And the template's triggers (#324), unless the file has its own.
        triggered = (new if path in shared else with_triggers(new, text, branch, RETIRED_TRIGGERS.get(name, ()))) if new is not None else None
        if new is not None and triggered is None:
            notes.append(f"{path}: has triggers of its own that workflow-templates/{name} lacks; bring them in step by hand")
            stuck.add(path)
            continue
        new = triggered if new is not None else new
        # And the values a template's placeholder still stands for (#562).
        if new is not None:
            new = fill_inputs(new, set(owned.get(name) or []), values, placeholders(new, text, set(owned.get(name) or []), values))
        # And the permissions it grants that the caller lacks (#329).
        if new is not None and path not in shared:
            granted = with_permissions(new, text)
            if granted is None:
                notes.append(f"{path}: lacks permissions its template grants, in a form this script does not add to; bring them in step by hand")
                stuck.add(path)
                continue
            new = granted
        left = [f for n, p, f in callers_drift({**moved, path: new}, conf, major=major, default=branch, kind=kind) if p == path and n == name] if new else []
        if new is None:
            notes.append(f"{path}: no job of the repository gives {', '.join(missing)}; bring it in step by hand")
            stuck.add(path)
        elif left:
            notes.append(f"{path}: still differs after the rewrite ({'; '.join(left[0])}); bring it in step by hand")
            stuck.add(path)
        else:
            wanted[path] = new
    if old and stuck:
        # A move that leaves a caller out of step is no move: it waits until
        # that caller is brought in step by hand.
        for note in notes:
            print(f"  {note}")
        return callers_verdict(repo, "behind", f"the move to @v{current} waits: {', '.join(sorted(stuck))} must be brought in step by hand first")
    # A file the move changed and the callers did not still goes in.
    for path, text in moved.items():
        if text != files[path] and path not in wanted:
            wanted[path] = text
    # A caller in step but for a template's placeholder (#562): the value
    # repos.yml gives it, its entry's or the organisation's default.
    for tname, (ttext, data) in templates_for(kind, conf, major).items():
        path = caller_for(dict(data, _name=tname), parsed_moved, False)
        if path is None or path in stuck:
            continue
        have = wanted.get(path, moved[path])
        left = placeholders(have, ttext, set(owned.get(tname) or []), values)
        if set(left) & set(values):
            wanted[path] = fill_inputs(have, set(owned.get(tname) or []), values, left)
        for key in sorted(set(left) - set(values)):
            notes.append(f"{path}: `{key}` is still the template's placeholder and repos.yml gives no value: set it in its entry's `callers`")
    # The callers it lacked, whole, with the values repos.yml gives them.
    for path, text in added.items():
        wanted[path] = text
    for note in notes:
        print(f"  {note}")
    # Nothing still holding a template's placeholder is written (#671): that
    # file stays out, the others go in.
    refused = refuse_placeholders(full, wanted, added, parsed_moved, owned, values, major, kind, conf)
    # #1445: a canary's callers call the engine at `@vN-canary`, once a
    # release made that tag; any other repository's at `@vN`. A file only
    # that differs goes in too.
    ref = (lambda t: t)
    if repo["name"] in repos_conf.canaries(conf):
        if canary_tag_ready(current):
            ref = to_canary
        else:
            print(f"  a canary (repos.yml): its callers move to @v{current}-canary once a release made that tag")
    wanted = {p: ref(t) for p, t in wanted.items()}
    for path, text in files.items():
        if path not in wanted and path not in refused and ref(text) != raw[path] and CALLS_RE.search(text):
            wanted[path] = ref(text)
    if old and refused:
        return callers_verdict(repo, "behind", f"the move to @v{current} waits: {', '.join(refused)} must be brought in step first")
    if not wanted:
        if not notes and not refused:
            return callers_verdict(repo, "in-step", "callers in step")
        # A caller of its battery held back until its root is ready (#681)
        # is no caller behind: the ones it has are in step.
        if not refused and notes == held:
            print("  nothing this script can bring in step")
            return {"repo": repo["name"], "verdict": "in-step", "why": f"callers in step; held back until its root is ready: {held[0]}"}
        # Out of step in what no pull request of this script brings in.
        first = next((n for n in notes if n not in held), None) or (notes[0] if notes else f"{', '.join(refused)} not written")
        return dict(callers_verdict(repo, "behind", "nothing this script can bring in step"), why=f"nothing this script can bring in step: {first}")
    changed = ", ".join(wanted)
    if dry:
        import difflib
        verdict = callers_verdict(repo, "behind", f"would open an issue and a pull request for: {changed}")
        for path, new in (wanted.items() if diffs else ()):
            sys.stdout.writelines("    " + l for l in difflib.unified_diff(raw.get(path, "").splitlines(True), new.splitlines(True), path, path))
        return verdict
    default = (repo.get("defaultBranchRef") or {}).get("name") or "main"
    templates_named = ", ".join(sorted({f"workflow-templates/{n}" for n, p, _ in callers_drift(moved, conf, major=major, default=branch, kind=kind) if p in wanted})) or "the templates"
    to = f"@v{current}"
    move = (f" It also moves every call of the shared workflows from {', '.join('@v' + str(v) for v in old)} to {to}, the repository's own jobs too: "
            f"that major asks a repository for nothing but its callers (docs/migrating.md)." if old else "")
    body = prd(f"The organisation's workflow templates ({templates_named} in DiluxOne/.github) have jobs or settings "
               f"that {changed} here lack. Each caller is brought in step job by job, keeping the values that are "
               f"this repository's (its support URL, slug, version constant, profile) and its own jobs and inputs.{move}", wanted)
    # The run's own sentence; pr_description() writes the rest (#1643).
    pr_body = f" Their templates: {templates_named}.{move}"
    if old:
        open_change(repo, default, wanted, f"Move the workflow callers to {to} of the shared workflows", body,
                    "ci/{}-org-workflow-callers", f"ci: move the workflow callers to {to}", pr_body,
                    assisted_form(CALLERS_MOVE.format(to=to)), mode="callers")
    else:
        open_change(repo, default, wanted, "Keep the workflow callers in step with the organisation's templates", body,
                    "ci/{}-org-workflow-callers", "ci: keep the workflow callers in step with the templates", pr_body,
                    assisted_form(CALLERS_KEEP), mode="callers")
    return {"repo": repo["name"], "verdict": "behind", "why": f"behind its templates in {changed}: its pull request is opened"}


def refuse_placeholders(full, wanted, added, parsed, owned, values, major, kind=None, conf=None):
    """Takes out of `wanted` each caller placeholder_problems() refuses,
    saying the repository, the path and why (#671): a file in `added` is
    new, from its template; any other, the caller (in `parsed`) of the
    templates it calls. The paths it took out, sorted."""
    tpls = templates_for(kind, conf, major) if conf is not None else templates(major)
    of = {}
    for tname, (_, data) in tpls.items():
        path = caller_for(dict(data, _name=tname), parsed, False)
        if path:
            of.setdefault(path, []).append(tname)
    refused = []
    for path in list(wanted):
        whole = path in added
        names = [os.path.basename(path)] if whole else of.get(path, [])
        reasons = [r for n in names if n in tpls
                   for r in placeholder_problems(path, wanted[path], tpls[n][0], set(owned.get(n) or []), values, whole)]
        if reasons:
            del wanted[path]
            refused.append(path)
            for reason in dict.fromkeys(reasons):
                print(f"  {full}: {path} not written: {reason}")
    return sorted(refused)


USES_RE = re.compile(r"DiluxOne/\.github/\.github/workflows/[\w.-]+@v(\d+)\b")
# Any call of a shared workflow, a version tag or a pinned commit alike.
CALLS_RE = re.compile(r"DiluxOne/\.github/\.github/workflows/[\w.-]+@\S+")


def current_major():
    """The newest major of the shared workflows: the highest vN tag here."""
    tags = json.loads(gh("api", "--paginate", "--slurp", f"repos/{ORG}/.github/git/matching-refs/tags/v").stdout)
    tags = [t for page in tags for t in page] if tags and isinstance(tags[0], list) else tags
    majors = [int(m.group(1)) for t in tags if (m := re.fullmatch(r"refs/tags/v(\d+)", t["ref"]))]
    return max(majors) if majors else 0


def to_major(text, olds, current):
    """text with every call of a shared workflow at one of the majors olds
    moved to the current one (#320). Pure."""
    return USES_RE.sub(lambda m: m.group(0)[: m.start(1) - m.start(0)] + str(current) if int(m.group(1)) in olds else m.group(0), text)


def old_versions(texts, current):
    """The majors older than the current one that these workflow files call."""
    return sorted({int(v) for t in texts for v in USES_RE.findall(t) if int(v) < current})


# A call of a shared workflow at anything but a version tag vN: a commit, a
# branch, a tag of another shape. Nothing is pinned in any repository (#136).
# `v5-foo` is not a version tag; a comment (`# …@<sha>` in an example) is
# not a call.
PINNED_RE = re.compile(r"DiluxOne/\.github/\.github/workflows/([\w.-]+)@(?!v\d+(?:-canary)?(?:[\s\"'#]|$))([^\s\"']+)")
COMMENT_RE = re.compile(r"(^|\s)#.*$", re.M)


# #1445: the canaries' callers (repos.yml `canary: true`) call the engine
# at `@vN-canary`, the tag a release moves before `vN`; every other
# repository's at `@vN`. `vN-canary` is no pin (PINNED_RE).
CANARY_CALL_RE = re.compile(r"(DiluxOne/\.github/\.github/workflows/[\w.-]+@v\d+)-canary(?=[\s\"'#]|$)", re.M)
PLAIN_CALL_RE = re.compile(r"(DiluxOne/\.github/\.github/workflows/[\w.-]+@v\d+)(?=[\s\"'#]|$)", re.M)


def from_canary(text):
    """`text` with every call of the engine at `@vN-canary` back at `@vN`,
    as the templates have it (#1445). Pure."""
    return CANARY_CALL_RE.sub(r"\1", text)


def to_canary(text):
    """`text` with every call of the engine at `@vN` at `@vN-canary`, as a
    canary's callers have it (#1445). Pure."""
    return PLAIN_CALL_RE.sub(r"\1-canary", from_canary(text))


def canary_lines(files, canary):
    """The drift check's lines for the engine's ref in a repository's
    workflow files `files` ({path: text}, #1445): a canary's file that
    calls it at `@vN`, or another's at `@vN-canary`. Pure."""
    out = []
    for path, text in sorted(files.items()):
        code = COMMENT_RE.sub("", text)
        if canary and PLAIN_CALL_RE.search(code):
            out.append(f"`{path}` calls the engine at `@vN`, not `@vN-canary`: repos.yml names this repository a canary (#1445; `sync-repos.py callers`)")
        elif not canary and CANARY_CALL_RE.search(code):
            out.append(f"`{path}` calls the engine at `@vN-canary`, but repos.yml names it no canary (#1445; `sync-repos.py callers`)")
    return out


def canary_tag_ready(major, run=None):
    """Whether the central repository has `v<major>-canary` yet (#1445): a
    canary's callers move to it only once a release made it, never before,
    when every run there would fail to find it. Only a 404 is "not yet":
    any other failed read (a 5xx, a rate limit, a token refused) raises a
    RuntimeError, never taken for an absent tag, which would move a
    canary's callers back to `@vN`."""
    got = (run or gh)("api", f"repos/{org.CENTRAL}/git/ref/tags/v{major}-canary", check=False)
    if getattr(got, "returncode", 1) == 0:
        return True
    err = str(getattr(got, "stderr", "") or "")
    if "HTTP 404" in err or "Not Found" in err:
        return False
    raise RuntimeError(f"v{major}-canary could not be read, so whether a canary's callers call it is not known: {err.strip()[:200]}")


def pinned_calls(texts):
    """[(workflow, ref)] for every call of a shared workflow at a ref that is
    not a version tag, in these workflow files; comments are not read."""
    return sorted({(w, r) for t in texts for w, r in PINNED_RE.findall(COMMENT_RE.sub("", t))})


OWN = "own checks"


def workflow_files(full):
    """{path: text} of each workflow file of a repository (none: empty)."""
    listing = gh("api", f"repos/{full}/contents/.github/workflows", check=False)
    if listing.returncode != 0 and "404" not in listing.stderr:
        raise RuntimeError(f"could not list its workflows: {listing.stderr.strip()[:200]}")
    files = {}
    if listing.returncode == 0:
        for entry in json.loads(listing.stdout):
            if entry.get("name", "").endswith((".yml", ".yaml")):
                files[entry["path"]] = gh("api", f"repos/{full}/contents/{entry['path']}", "-H", "Accept: application/vnd.github.raw").stdout
    return files


def workflow_texts(full):
    """The text of each workflow file of a repository (none: an empty list)."""
    return list(workflow_files(full).values())


# The callers: each repository's workflows that call the shared ones, held
# job for job, trigger for trigger (#324) and permission for permission (#329), to the templates in workflow-templates/ (repos.yml `callers`).

TEMPLATES = os.path.join(CENTRAL, "workflow-templates")
SHARED_PREFIX = "DiluxOne/.github/.github/workflows/"
LOCAL_PREFIX = "./.github/workflows/"


def parse_yaml(text):
    """A YAML text as data, through yq or PyYAML like load_yaml(); a text
    that does not parse raises ValueError."""
    import shutil
    if shutil.which("yq"):
        out = subprocess.run(["yq", "-o=json", ".", "-"], input=text, capture_output=True, text=True)
        if out.returncode != 0:
            raise ValueError(f"not YAML: {out.stderr.strip()[:200]}")
        return json.loads(out.stdout or "null") or {}
    import yaml
    try:
        return yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ValueError(f"not YAML: {exc}") from exc


def templates(major=None):
    """{name: (text, data)} of every workflow template; major (olds,
    current) moves their calls from those majors to the current one."""
    found = {}
    for name in sorted(os.listdir(TEMPLATES)):
        if name.endswith(".yml"):
            text = open(os.path.join(TEMPLATES, name), encoding="utf-8").read()
            text = to_major(text, *major) if major else text
            found[name] = (text, parse_yaml(text))
    return found


def kinds_only(conf, root=None):
    """{template: the kinds whose packs list it}, for the templates a pack's
    `callers` lists that `callers: every-repository` does not (#748): those
    belong to the repositories of those kinds alone (test-pull-request.yml to
    the test repository), and are never compared with, nor written to, any
    other."""
    every = set((conf.get("callers") or {}).get("every-repository") or [])
    root = root or CENTRAL
    out = {}
    for kind in sorted(os.listdir(os.path.join(root, "kinds"))):
        for name in pack_of(kind, root).get("callers") or []:
            if name not in every:
                out.setdefault(str(name), set()).add(kind)
    return out


# Templates whose caller is the file of their own name alone, as a kind's
# own (#748): issues-fork.yml calls the same shared workflows as issues.yml
# (#1043), so the file calling most of them would be issues.yml, which the
# sync would then rewrite with the fork's jobs.
OWN_FILE = {"issues-fork.yml"}


def templates_for(kind, conf, major=None):
    """templates(major), less those of other kinds alone (kinds_only()). One
    of this kind alone is marked `_own`: its caller is the file of its name,
    never another that calls some of the same workflows, and no other
    template's caller is that file (`_skip`, caller_for())."""
    only = kinds_only(conf)
    own = set(only) | OWN_FILE
    return {n: (t, dict(d, _own=True) if n in own else dict(d, _skip=own)) for n, (t, d) in templates(major).items()
            if n not in only or kind in only[n]}


def split_uses(uses, central=False):
    """(shared workflow, ref) for a call of a shared workflow, else None. In
    DiluxOne/.github itself a local call (./.github/workflows/x.yml) is the
    same workflow, at whatever the template calls (ref None)."""
    uses = str(uses or "")
    if uses.startswith(SHARED_PREFIX) and "@" in uses:
        name, ref = uses[len(SHARED_PREFIX):].split("@", 1)
        return name, ref
    if central and uses.startswith(LOCAL_PREFIX):
        return uses[len(LOCAL_PREFIX):], None
    return None


def jobs_of(data):
    jobs = (data or {}).get("jobs") or {}
    return jobs if isinstance(jobs, dict) else {}


def shared_calls(data, central=False):
    """The shared workflows a workflow's jobs call."""
    return {s[0] for job in jobs_of(data).values() if isinstance(job, dict) and (s := split_uses(job.get("uses"), central))}


def caller_for(template, files, central=False):
    """The repository's workflow file that calls this template's shared
    workflows: the one calling most of them, the template's own name first
    on a tie. None when no file calls any. A template of some kinds alone
    (`_own`, templates_for()) has only the file of its own name (#748)."""
    if template.get("_own"):
        return next((p for p in sorted(files) if os.path.basename(p) == template.get("_name")), None)
    wanted = shared_calls(template)
    best = None
    for path in sorted(p for p in files if os.path.basename(p) not in template.get("_skip", ())):
        overlap = len(shared_calls(files[path][1], central) & wanted)
        if overlap:
            key = (overlap, os.path.basename(path) == template.get("_name"))
            if best is None or key > best[0]:
                best = (key, path)
    return best[1] if best else None


def synced_paths(files, conf, kind=None):
    """The workflow files of a repository that the organisation's sync
    writes (#1202): each template's caller there (caller_for(), as
    callers_drift() and sync_callers() find it), sorted, from {path: text}
    and repos.yml's conf; kind, the repository's (templates_for()). A file
    that does not parse, or is no mapping, is no caller. The autopilot drops
    its change to one of these: the sync would write over it."""
    parsed = {}
    for path, text in files.items():
        try:
            data = parse_yaml(text)
        except ValueError:
            continue
        if isinstance(data, dict):
            parsed[path] = (text, data)
    found = {caller_for(dict(data, _name=name), parsed) for name, (_, data) in templates_for(kind, conf).items()}
    return sorted(p for p in found if p)


def plain(value):
    """A value as the text a comparison reads: booleans as YAML writes them,
    an expression without its ${{ }} and its spacing."""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = " ".join(str(value if value is not None else "").split())
    m = re.fullmatch(r"\$\{\{\s*(.*?)\s*\}\}", text)
    return m.group(1) if m else text


def needs_of(job):
    needs = job.get("needs") or []
    return sorted([needs] if isinstance(needs, str) else needs)


def own_needs(have, template_jobs):
    """The jobs a caller's job waits for that its template does not define
    (the repository's own), in the caller's order. Pure."""
    needs = have.get("needs") or []
    return [n for n in ([needs] if isinstance(needs, str) else needs) if n not in template_jobs]


def job_differences(name, want, have, owned, central=False, template_jobs=None):
    """What a caller's job does other than its template's, as phrases.
    template_jobs, the template's job ids: what the caller waits for that
    is none of them is its own; None reads as the template job's `needs`."""
    found = []
    w, h = split_uses(want.get("uses")), split_uses(have.get("uses"), central)
    if (not w or not h) and want.get("uses") != have.get("uses") or \
            w and h and (h[0] != w[0] or (h[1] is not None and h[1] != w[1])):
        found.append(f"calls `{have.get('uses')}`, not `{want.get('uses')}`")
    # A job of the repository's own may join what a template's job waits
    # for (a suite of its own whose failure the weekly issue reports too);
    # a job of the template's that the template's job does not wait for
    # may not (#757: a narrower `needs` would never reach the callers).
    template_jobs = set(needs_of(want)) if template_jobs is None else set(template_jobs)
    if set(needs_of(have)) & template_jobs != set(needs_of(want)):
        found.append(f"needs `{', '.join(needs_of(have)) or 'nothing'}`, not `{', '.join(needs_of(want)) or 'nothing'}`")
    if plain(want.get("if", "")) != plain(have.get("if", "")):
        found.append(f"runs `if: {plain(have.get('if', '')) or 'always'}`, not `if: {plain(want.get('if', '')) or 'always'}`")
    if (want.get("permissions") or {}) != (have.get("permissions") or {}):
        found.append("has other permissions")
    ws, hs = want.get("secrets"), have.get("secrets")
    if ws == "inherit" and hs != "inherit":
        found.append("passes its secrets by name, not `secrets: inherit`")
    elif isinstance(ws, dict) and hs != "inherit" and not set(ws) <= set(hs or {}):
        found.append(f"does not pass `{', '.join(sorted(set(ws) - set(hs or {})))}`")
    given = have.get("with") or {}
    for key, value in (want.get("with") or {}).items():
        if key in owned:
            continue
        if key not in given:
            found.append(f"does not pass `{key}: {plain(value)}`")
        elif plain(given[key]) != plain(value):
            found.append(f"passes `{key}: {plain(given[key])}`, not `{plain(value)}`")
    return [f"job `{name}` {f}" for f in found]


def shared_callers(found_for):
    """The paths that are the caller of more than one template, from
    [(template, data, path)]: their triggers are the union of those
    templates', so they are never compared with one (#324). Pure."""
    paths = [p for _, _, p in found_for if p]
    return {p for p in paths if paths.count(p) > 1}


def callers_drift(files, conf, central=False, major=None, default="main", kind=None):
    """What differs in a repository's callers from the templates that apply
    to it, as [(template, caller path or None, [phrases])], only those that
    differ. `files` is {path: text}; major, as templates() takes it; default,
    the repository's default branch (a template's `$default-branch`); kind,
    the repository's (a template of a kind alone applies to that kind only,
    kinds_only())."""
    spec = conf.get("callers") or {}
    every, owned = set(spec.get("every-repository") or []), spec.get("repository-owned") or {}
    # #1445: a canary's calls at `@vN-canary` compare as the templates' `@vN`
    # (canary_lines says which ref each repository's should be at).
    files = {p: from_canary(t) for p, t in files.items()}
    parsed = {p: (t, parse_yaml(t)) for p, t in files.items()}
    out = []
    found_for = [(name, data, caller_for(dict(data, _name=name), parsed, central)) for name, (_, data) in templates_for(kind, conf, major).items()]
    shared = shared_callers(found_for)
    for name, data, path in found_for:
        data = dict(data, _name=name)
        if path is None:
            if name in every:
                out.append((name, None, [f"has no caller of `workflow-templates/{name}`"]))
            continue
        mine = jobs_of(parsed[path][1])
        ids = set(jobs_of(data))
        found = []
        # Its triggers too (#324), unless the file is the caller of two
        # templates: then they are the union of both.
        if path not in shared and not central:
            missing, extra, _own = trigger_gaps(triggers(parsed[path][1]), triggers(data), default, RETIRED_TRIGGERS.get(name, ()))
            found += missing + [f"{e}, which the template does not (bring it in step by hand)" for e in extra]
            # And the permissions the template grants (#329).
            found += [f"lacks the permission `{k}`" for k in permission_gaps(parsed[path][1], data)]
        for job, want in jobs_of(data).items():
            if job not in mine:
                found.append(f"lacks the job `{job}`")
            else:
                found += job_differences(job, want, mine[job] or {}, set(owned.get(name) or []), central, ids)
        if found:
            out.append((name, path, found))
    return out


def kind_battery(kind):
    """The shared workflows of a kind's battery (kinds/<kind>/pack.yml
    `workflows`); empty for no kind, or one with no pack."""
    if not kind or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(kind)):
        return set()
    pack = os.path.join(CENTRAL, "kinds", kind, "pack.yml")
    return set(load_yaml(pack).get("workflows") or []) if os.path.isfile(pack) else set()


def battery_unready(kind, root):
    """What a repository's root lacks for its kind's battery to run (#681),
    one phrase each ("no composer.json"); [] when it lacks nothing, when
    its kind's pack has no `battery-needs`, or when `root` is None (not
    read). `root` is (names, head(name)), as scripts/detect.py remote()
    reads it. Read from the pack: its `detect` (detect.matches()) and
    `battery-needs`, files at the root."""
    if not kind or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(kind)) or root is None:
        return []
    path = os.path.join(CENTRAL, "kinds", kind, "pack.yml")
    pack = load_yaml(path) if os.path.isfile(path) else {}
    if "battery-needs" not in pack:
        return []
    names, head = root
    rule = pack.get("detect") or {}
    missing = []
    if rule:
        matches = _script("detect", "detect.py").matches
        if not matches(rule, names, head):
            missing += [f"no {f}" for f in rule.get("files") or [] if not matches({"files": [f]}, names, head)]
            header = rule.get("header")
            if header and not matches({"header": header}, names, head):
                missing.append(f"no main file (a root {header['glob']} with the header of kinds/{kind}/pack.yml `detect`)")
            if rule.get("any-files") and not matches({"any-files": rule["any-files"]}, names, head):
                missing.append(f"none of {', '.join(rule['any-files'])}")
    return missing + [f"no {f}" for f in pack.get("battery-needs") or [] if f not in names]


def root_of(full, default):
    """(names, head(name)) of a repository's root on `default`, as
    scripts/detect.py remote() reads it (#681): the names of its files,
    and the first bytes of one, read once. An empty repository has none."""
    out = gh("api", f"repos/{full}/contents/?ref={default}", check=False)
    if out.returncode != 0:
        if "404" in out.stderr:
            return set(), lambda name: ""
        raise RuntimeError(f"could not list its root: {out.stderr.strip()[:200]}")
    names = {e["name"] for e in json.loads(out.stdout or "[]") if isinstance(e, dict) and e.get("type", "file") == "file"}
    read, size = {}, _script("detect", "detect.py").HEAD_BYTES

    def head(name):
        if name not in read:
            got = gh("api", f"repos/{full}/contents/{name}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
            read[name] = got.stdout[:size] if got.returncode == 0 else ""
        return read[name]
    return names, head


def yaml_scalar(value):
    """A value as a caller's input line writes it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    return text if re.fullmatch(r"[A-Za-z0-9_./-][A-Za-z0-9_./:+-]*", text) and text.lower() not in ("true", "false", "yes", "no", "on", "off", "null", "~") else json.dumps(text)


def owned_lines(text, owned):
    """{input: (line index, its value)} of the inputs in OWNED a caller's
    `with:` blocks set, the last of each."""
    return {key: (i, value) for key, i, value in every_owned_line(text, owned)}


def every_owned_line(text, owned):
    """[(input, line index, its value)] of each line of a caller's `with:`
    blocks that sets an input in OWNED, in order: one per job that sets it."""
    lines, out, inside = text.splitlines(keepends=True), [], False
    for i, line in enumerate(lines):
        if re.match(r"^    with:\s*(#.*)?$", line):
            inside = True
            continue
        if inside and line.strip() and not line.startswith("      "):
            inside = False
        m = INPUT_RE.match(line) if inside else None
        if m and m.group(1) in owned:
            raw = line.split(":", 1)[1]
            value = parse_yaml(f"v: {raw.strip()}" if raw.strip() else "v:") or {}
            out.append((m.group(1), i, value.get("v")))
    return out


def fill_inputs(text, owned, values, only=None):
    """The caller's text with each input in OWNED that VALUES gives written
    with that value in every job that sets it (#671), its comment dropped
    (it said to fill it in); with `only`, those inputs alone, and only where
    they hold the value the last job sets (the placeholder placeholders()
    found), never another job's own value."""
    lines, last = text.splitlines(keepends=True), owned_lines(text, owned)
    for key, i, have in every_owned_line(text, owned):
        if key in values and (only is None or (key in only and plain(have) == plain(last[key][1]))):
            lines[i] = f"      {key}: {yaml_scalar(values[key])}\n"
    return "".join(lines)


def placeholders(text, template_text, owned, values):
    """{input: the template's placeholder} of the inputs in OWNED a caller
    still holds at its template's value, where repos.yml gives another, or
    none (#562): a value nobody filled in."""
    theirs = {k: v for k, (_, v) in owned_lines(template_text, owned).items()}
    out = {}
    for key, (_, have) in owned_lines(text, owned).items():
        if key in theirs and plain(have) == plain(theirs[key]) and (key not in values or plain(values[key]) != plain(have)):
            out[key] = theirs[key]
    return out


FILL_IN = "Fill in"


def placeholder_problems(path, text, template_text, owned, values, whole):
    """Why the caller at `path` must not be written as `text` (#671), as
    reasons, none when it may: an input in OWNED still at its template's
    value with no other in repos.yml (placeholders()); and, for a file new
    (`whole`, written from its template), a placeholder of its template
    anywhere in it, or the template's "Fill in". Pure."""
    found = placeholders(text, template_text, owned, values)
    if whole:
        for key, _, value in every_owned_line(template_text, owned):
            given = key in values and plain(values[key]) == plain(value)
            if not given and value not in (None, "") and str(value) in text and key not in found:
                found[key] = value
    reasons = [f"repos.yml gives no `{key}` (it would hold `{yaml_scalar(value)}`)" if key not in values
               else f"it still holds `{yaml_scalar(value)}`, the template's `{key}`" for key, value in sorted(found.items())]
    if whole and FILL_IN in text:
        reasons.append(f"it still says \"{FILL_IN}\"")
    return reasons


def placeholder_lines(files, conf, name, central=False, major=None, kind=None):
    """The drift lines of the callers that hold a template's placeholder."""
    owned, values = (conf.get("callers") or {}).get("repository-owned") or {}, repos_conf.caller_values(conf, name)
    parsed = {p: (t, parse_yaml(t)) for p, t in files.items()}
    out = []
    for tname, (ttext, data) in templates_for(kind, conf, major).items():
        path = caller_for(dict(data, _name=tname), parsed, central)
        if path is None:
            continue
        for key, value in sorted(placeholders(files[path], ttext, set(owned.get(tname) or []), values).items()):
            give = f"repos.yml gives `{yaml_scalar(values[key])}` (`sync-repos.py callers` writes it)" if key in values else "set it in its entry's `callers` in repos.yml"
            out.append(f"`{path}` still holds `{key}: {yaml_scalar(value)}`, the template's placeholder: {give}")
    return out


# What reads a kind's `release.stable` place (#671): urllib's when None, a
# stand-in in --test.
STABLE_OPENER = None


def release_caller_wanted(data, kind, conf, name, opener=None):
    """(whether to write it, a note or None) for a new caller of the
    template `data` (#671). A caller of the kind's release (its pack's
    `release.workflow` or `release.publish`, when the pack has
    `release.stable`) is written only when the repository's entry in
    repos.yml gives its `slug`, or when that place says it is published at
    its default slug (production-version.py fetch_stable()): not published
    (a 404, "not found") writes none; an answer it cannot read writes none
    and says why, never a guess. Any other caller is written."""
    release = (pack_of(kind).get("release") or {}) if kind and re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(kind)) else {}
    release = release if isinstance(release, dict) else {}
    ends = {release.get("workflow"), release.get("publish")} - {None}
    if not release.get("stable") or not (shared_calls(data) & ends):
        return True, None
    own = repos_conf.value(conf, name or "", "callers")
    if isinstance(own, dict) and own.get("slug"):
        return True, None
    slug, where = repos_conf.slug_of(name or ""), release.get("publishes-to") or "its kind's place"
    opener = opener or STABLE_OPENER
    try:
        got = _script("production_version", "production-version.py").fetch_stable(release["stable"], slug, *([opener] if opener else []))
    except (OSError, ValueError) as exc:
        return False, (f"could not tell whether it is published on {where} as `{slug}` ({str(exc)[:120]}): no release caller written; "
                       "set `callers: {slug: …}` in its entry in repos.yml to add it")
    if got is None:
        return False, None
    if got == "":
        return False, (f"{where} answers for `{slug}` with no version: no release caller written; "
                       "set `callers: {slug: …}` in its entry in repos.yml to add it")
    return True, None


def new_callers(files, conf, kind, default="main", major=None, name=None, notes=None, opener=None, root=None):
    """{path: text} of the callers a repository lacks, written whole from their
    templates (#552): those of `every-repository` (the triage and the
    autopilot start from issues.yml) and those that call a workflow of its
    kind's battery, and those its kind's pack lists in `callers` (#748), each
    at .github/workflows/<template>, unless a file of its
    already calls that template's shared workflows or has that name. A
    repository that calls none of them yet (one being adopted) gets them all
    this way, but the caller of its kind's release when it gives no slug and
    is not published (release_caller_wanted(), #671; why it cannot tell is
    appended to `notes`). Nor, when `root` (its root, as root_of() reads
    it) lacks what its kind's battery needs (battery_unready(), #681), any
    caller of that battery but those of `every-repository`: the note says
    what it lacks. None for one repos.yml lists under `no-workflows`. Pure
    but for reading the templates and the pack, `root`, and the place its
    kind publishes to."""
    if name is not None and name in (conf.get("no-workflows") or []):
        return {}
    spec = conf.get("callers") or {}
    every, battery = set(spec.get("every-repository") or []), kind_battery(kind)
    # And the callers its kind's pack lists (#748: test-pull-request.yml, the
    # test repository's alone).
    own = {n for n, kinds in kinds_only(conf).items() if kind in kinds}
    unready = battery_unready(kind, root) if battery else []
    owned, values = spec.get("repository-owned") or {}, repos_conf.caller_values(conf, name or "")
    parsed = {p: (t, parse_yaml(t)) for p, t in files.items()}
    out = {}
    for tname, (text, data) in templates_for(kind, conf, major).items():
        if tname not in every and tname not in own and not (shared_calls(data) & battery):
            continue
        path = f".github/workflows/{tname}"
        if path in files or caller_for(dict(data, _name=tname), parsed) is not None:
            continue
        if unready and tname not in every and tname not in own:
            if notes is not None:
                lacks = ", ".join(unready[:-1]) + " and " + unready[-1] if len(unready) > 1 else unready[0]
                notes.append(f"{path}: not written: the repository has {lacks}, which {tname} needs; "
                             f"add {'them' if len(unready) > 1 else 'it'} first")
            continue
        wanted, why = release_caller_wanted(data, kind, conf, name, opener)
        if why and notes is not None:
            notes.append(f"{path}: {why}")
        if not wanted:
            continue
        text = text.replace("$default-branch", default)
        # Written with the repository's values (#562): never a placeholder.
        out[path] = fill_inputs(text, set(owned.get(tname) or []), values) if name is not None else text
    return out


def caller_lines(drifted, central=False):
    """The drift check's lines for callers_drift()'s result. DiluxOne/.github
    brings its own callers in step by hand (sync_callers() skips it)."""
    lines = []
    fix = "by hand, in a pull request here" if central else "`sync-repos.py callers`"
    for name, path, found in drifted:
        for f in found:
            if path:
                lines.append(f"`{path}` {f} of `workflow-templates/{name}` ({fix})")
            else:
                lines.append(f"{f}: add it from the template (docs/adopting.md)")
    return lines


# Rewriting a caller: job by job, on the text, so that the repository's
# header, triggers and jobs of its own stay as they are; a job it rewrites
# takes the template's text, comments included.

JOB_RE = re.compile(r"^  ([A-Za-z0-9_-]+):\s*(#.*)?$")
KEY_RE = re.compile(r"^    ([A-Za-z0-9_-]+):")
INPUT_RE = re.compile(r"^      ([A-Za-z0-9_-]+):")
# What job_differences() compares: a rewrite takes these from the template.
COMPARED = ("uses", "needs", "if", "permissions", "with", "secrets")


# Triggers a template no longer declares that a caller's copy must not keep
# (#1043): the sync drops them, and the drift check reports a caller that
# still declares one, instead of taking it for a trigger of the
# repository's own. An (event, value) pair is a value the template once
# had (#1146: the weekly schedule, now nightly): a caller that still has it
# takes the template's, where any other value stays the repository's own.
RETIRED_TRIGGERS = {"issues.yml": ["pull_request_target"],
                    "plugin-checks-wp.yml": [("schedule", [{"cron": "17 6 * * 1"}])]}


def triggers(data):
    """A workflow's `on:` as {event: settings} (#324): a string or a list of
    events reads as events with no settings. YAML 1.1 reads `on` as true."""
    on = (data or {}).get("on", (data or {}).get(True)) if isinstance(data, dict) else None
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {e: None for e in on}
    return dict(on or {})


def _as_list(v):
    return [v] if isinstance(v, str) else list(v or [])


def trigger_gaps(have, want, default, retired=()):
    """([what the caller lacks], [what it has that the template does not],
    [events it sets its own way]) between two triggers(), the template's
    `$default-branch` read as the repository's default branch. An event set
    its own way (a schedule's crons) is the repository's: never drift, but
    a rewrite would lose it. A `retired` event the caller still has
    (RETIRED_TRIGGERS, #1043) counts with what it lacks: the rewrite drops
    it. Pure."""
    missing, extra, own = [], [], []
    old_values = [r for r in retired if isinstance(r, tuple)]
    retired = [r for r in retired if isinstance(r, str)]
    sub = lambda x: default if x == "$default-branch" else x
    for event in want:
        if event not in have:
            missing.append(f"lacks the trigger `{event}`")
            continue
        w, h = want[event] or {}, have[event] or {}
        if not isinstance(w, dict) or not isinstance(h, dict):
            # A schedule's crons, or an event written otherwise: the
            # repository's own when they differ, so never overwritten.
            if w != h and (event, have[event]) in old_values:
                missing.append(f"`{event}` is a value its template no longer has")
            elif w != h:
                own.append(f"sets `{event}` its own way")
            continue
        for key in set(w) | set(h):
            if key == "inputs":
                wi, hi = set(w.get(key) or {}), set(h.get(key) or {})
                missing += [f"`{event}` lacks the input `{i}`" for i in sorted(wi - hi)]
                extra += [f"`{event}` has the input `{i}`" for i in sorted(hi - wi)]
                continue
            wl, hl = [sub(x) for x in _as_list(w.get(key))], [sub(x) for x in _as_list(h.get(key))]
            missing += [f"`{event}.{key}` lacks `{x}`" for x in wl if x not in hl]
            extra += [f"`{event}.{key}` has `{x}`" for x in hl if x not in wl]
    missing += [f"has the retired trigger `{e}`, which the sync drops" for e in have if e not in want and e in retired]
    extra += [f"has the trigger `{e}`" for e in have if e not in want and e not in retired]
    return missing, extra, own


def on_block(lines):
    """(start, end) of the `on:` block in a workflow's lines: its key and
    every line under it, up to the next line at column 0 that is not blank,
    trailing blank lines left out; None when there is none."""
    start = next((i for i, l in enumerate(lines) if re.match(r"^(on|\"on\"|'on'):", l)), None)
    if start is None:
        return None
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t"):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return start, end


def with_triggers(text, template_text, default, retired=()):
    """The caller's text with its template's triggers (#324), the default
    branch for `$default-branch`, and without its `retired` ones (#1043);
    the text itself when they are in step; None when the caller has a
    trigger of its own the template lacks (a person brings those in
    step)."""
    missing, extra, own = trigger_gaps(triggers(parse_yaml(text)), triggers(parse_yaml(template_text)), default, retired)
    if not missing:
        return text
    if extra or own:
        return None
    mine, theirs = text.splitlines(keepends=True), template_text.splitlines(keepends=True)
    a, b = on_block(mine), on_block(theirs)
    if not a or not b:
        return None
    block = "".join(theirs[b[0]:b[1]]).replace("$default-branch", default)
    return "".join(mine[:a[0]]) + block + "".join(mine[a[1]:])


def permission_gaps(have, want):
    """The top-level permissions the template grants that the caller does
    not name, in the template's order (#329); a caller's own extra ones and
    its levels are its own. Pure."""
    h, w = (have or {}).get("permissions"), (want or {}).get("permissions")
    if not isinstance(w, dict):
        return []
    if not isinstance(h, dict):
        return list(w) if h is None else []
    return [k for k in w if k not in h]


def with_permissions(text, template_text):
    """The caller's text with the top-level permissions its template grants
    and it lacks, each the template's line (#329); the text itself when none
    is missing or the caller writes them its own way (`read-all`); None
    when its block cannot be found, for a person."""
    have, want = parse_yaml(text), parse_yaml(template_text)
    missing = permission_gaps(have, want)
    if not missing:
        return text
    if not isinstance((have or {}).get("permissions"), dict):
        return None
    mine, theirs = text.splitlines(keepends=True), template_text.splitlines(keepends=True)
    a = next((i for i, l in enumerate(mine) if re.match(r"^permissions:\s*(#.*)?$", l)), None)
    b = next((i for i, l in enumerate(theirs) if re.match(r"^permissions:\s*(#.*)?$", l)), None)
    if a is None or b is None:
        return None
    end = a + 1
    while end < len(mine) and mine[end].startswith("  "):
        # Another indent than the template's: a person adds them.
        if not re.match(r"^  [\w#-]", mine[end]):
            return None
        end += 1
    lines = {m.group(1): l for l in theirs[b + 1:] if (m := re.match(r"^  ([\w-]+):", l))}
    return "".join(mine[:end]) + "".join(lines[k] for k in missing if k in lines) + "".join(mine[end:])


def job_blocks(text):
    """(head, [(job, lines)]) of a workflow's text: everything up to its
    first job, then each job with the comments and the blank line before it."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, l in enumerate(lines) if re.match(r"^jobs:\s*(#.*)?$", l)), None)
    if start is None:
        raise ValueError("no jobs: section")
    start += 1
    heads = [i for i in range(start, len(lines)) if JOB_RE.match(lines[i])]
    bounds = []
    for k, h in enumerate(heads):
        s = h
        floor = heads[k - 1] + 1 if k else start
        while s > floor and (not lines[s - 1].strip() or lines[s - 1].startswith("  #")):
            s -= 1
        bounds.append(s)
    blocks = [(JOB_RE.match(lines[h]).group(1), lines[s:(bounds[k + 1] if k + 1 < len(bounds) else len(lines))])
              for k, (h, s) in enumerate(zip(heads, bounds))]
    return "".join(lines[:bounds[0] if bounds else len(lines)]), blocks


def keyed(lines, key_re, indent):
    """{key: (first, end)} of the keys at this indent in a job's lines: a key
    runs to the next line at its indent or less that is not a comment."""
    keys, current = {}, None
    for i, line in enumerate(lines):
        m = key_re.match(line)
        if m:
            current = m.group(1)
            keys[current] = [i, i + 1]
        elif current and line.strip() and (len(line) - len(line.lstrip(" ")) > indent or line.lstrip().startswith("#")):
            if not line.lstrip().startswith("#"):
                keys[current][1] = i + 1
        elif current and line.strip():
            current = None
    return {k: tuple(v) for k, v in keys.items()}


def merged_job(template_lines, have_lines, owned, fallback, own=()):
    """The template's job with the repository's values: its inputs the
    template says to fill in (from this job, else `fallback`, {input: lines}
    from its other jobs), the inputs and keys it adds, its secrets where the
    template passes none or names them while it inherits, and the jobs of
    its own it waits for (own, #757) after the template's `needs`. None when
    an input to fill in has no value of the repository's."""
    out = list(template_lines)
    have_keys = keyed(have_lines, KEY_RE, 4)
    keys = keyed(out, KEY_RE, 4)
    if own:
        theirs = []
        if "needs" in keys:
            s, e = keys["needs"]
            theirs = (parse_yaml(textwrap.dedent("".join(out[s:e]))) or {}).get("needs") or []
            theirs = [theirs] if isinstance(theirs, str) else list(theirs)
        else:  # the template's job waits for nothing: the repository's own go right under its name
            s = e = next(i for i, l in enumerate(out) if JOB_RE.match(l)) + 1
        out[s:e] = [f"    needs: [{', '.join(theirs + [n for n in own if n not in theirs])}]\n"]
    have_inputs = {}
    if "with" in have_keys:
        a, b = have_keys["with"]
        sub = have_lines[a:b]
        have_inputs = {k: sub[s:e] for k, (s, e) in keyed(sub, INPUT_RE, 6).items()}
    keys = keyed(out, KEY_RE, 4)
    if "with" in keys:
        a, b = keys["with"]
        sub = out[a:b]
        inputs = keyed(sub, INPUT_RE, 6)
        for key, (s, e) in sorted(inputs.items(), key=lambda kv: -kv[1][0]):
            if key in owned:
                value = have_inputs.get(key) or fallback.get(key)
                if value is None:
                    return None
                sub[s:e] = value
        extra = [l for k, v in have_inputs.items() if k not in inputs for l in v]
        last = max((e for _, e in keyed(sub, INPUT_RE, 6).values()), default=1)
        sub[last:last] = extra
        out[a:b] = sub
    elif have_inputs:
        a, b = keys["uses"]
        out[b:b] = ["    with:\n"] + [l for v in have_inputs.values() for l in v]
    keys = keyed(out, KEY_RE, 4)
    if "secrets" in have_keys:
        a, b = have_keys["secrets"]
        theirs = have_lines[a:b]
        if "secrets" not in keys:
            out += theirs
        elif theirs[0].split(":", 1)[1].strip().startswith("inherit"):
            s, e = keys["secrets"]
            out[s:e] = theirs
    for key, (a, b) in have_keys.items():
        if key not in keys and key not in COMPARED:
            out += have_lines[a:b]
    return out


def rewrite_caller(text, template_text, owned):
    """The caller's text with each job of its template that is missing or
    differs taken from the template, with the repository's values kept.
    (new text, [inputs no job of the repository fills in]); the text is None
    when one of those stops it."""
    head, mine = job_blocks(text)
    _, theirs = job_blocks(template_text)
    have = dict(mine)
    data_mine, data_theirs = jobs_of(parse_yaml(text)), jobs_of(parse_yaml(template_text))
    fallback = {}
    for _, lines in mine:
        keys = keyed(lines, KEY_RE, 4)
        if "with" in keys:
            a, b = keys["with"]
            sub = lines[a:b]
            for k, (s, e) in keyed(sub, INPUT_RE, 6).items():
                fallback.setdefault(k, sub[s:e])
    replaced, missing = {}, []
    for job, lines in theirs:
        if job in have and not job_differences(job, data_theirs[job], data_mine.get(job) or {}, owned, template_jobs=set(data_theirs)):
            continue
        own = own_needs(data_mine.get(job) or {}, set(data_theirs)) if job in have else []
        new = merged_job(lines, have.get(job, []), owned, fallback, own)
        if new is None:
            given = (data_mine.get(job) or {}).get("with") or {}
            missing += [k for k in owned if k in (data_theirs[job].get("with") or {}) and k not in given and k not in fallback]
            continue
        while new and not new[0].strip():
            new.pop(0)
        replaced[job] = new
    if missing:
        return None, sorted(set(missing))
    order = [j for j, _ in theirs]
    blocks = []
    for job, lines in mine:
        blocks.append((job, replaced.pop(job) if job in replaced else lines))
    for job in order:
        if job in replaced:
            before = [j for j in order[:order.index(job)] if any(b[0] == j for b in blocks)]
            at = max((i for i, b in enumerate(blocks) if before and b[0] == before[-1]), default=-1) + 1
            blocks.insert(at, (job, replaced.pop(job)))
    body = []
    for i, (_, lines) in enumerate(blocks):
        lines = list(lines)
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        body += (["\n"] if i else []) + lines
    while body and not body[-1].strip():
        body.pop()
    return head + "".join(body), []


def policy_kind(text):
    """The kind a repository's .github/review-policy.yml names, quoted or not."""
    m = re.search(r"""^kind:\s*["']?([A-Za-z0-9_-]+)["']?\s*(#.*)?$""", text or "", re.M)
    return m.group(1) if m else None


def detected(full, default):
    """The kinds scripts/detect.py recognises in a repository."""
    spec = importlib.util.spec_from_file_location("detect", os.path.join(CENTRAL, "scripts", "detect.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    def run(*args):
        out = gh(*args, check=False)
        return out.returncode, out.stdout, out.stderr
    return mod.remote(full, default, run)


def listed(name):
    """A repository's entry in repos.yml `repos:` (#191), or None."""
    return ((load_yaml(os.path.join(CENTRAL, "repos.yml")).get("repos") or {}).get(name))


def repo_kind(full, default):
    """The repository's kind: the one repos.yml `repos:` gives it (#191),
    when it lists exactly one, or None. The kind is declared there only
    (#562): its .github/review-policy.yml `kind` is not read."""
    kinds = (listed(full.split("/", 1)[1]) or {}).get("kinds") or []
    return kinds[0].get("kind") if len(kinds) == 1 else None


def policy_text_of(full, default):
    """The repository's .github/review-policy.yml, or "" when it has none."""
    out = gh("api", f"repos/{full}/contents/.github/review-policy.yml?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
    if out.returncode != 0 and "404" not in out.stderr:
        raise RuntimeError(f"could not read its review policy: {out.stderr.strip()[:200]}")
    return out.stdout if out.returncode == 0 else ""


def policy_kind_of(full, default):
    """The kind the repository's .github/review-policy.yml names, or None."""
    return policy_kind(policy_text_of(full, default))


def _script(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(CENTRAL, "scripts", file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def repro_gap(conf, name, own, propose):
    """#377: what the audit says of a repository that declares no way to
    reproduce a bug (its kind's pack, repos.yml `repro:`, its own policy
    `own`, as scripts/repro-ways.py declares merges them), with what its
    stack proposes (`propose()`, detect.stack_way); None when it declares
    one."""
    ways = _script("repro_ways", "repro-ways.py")
    if ways.by_design(conf, name) or ways.declares(conf, name, own or {}, os.path.join(CENTRAL, "kinds")):
        return None
    found = propose()
    how = (f"its stack ({found[0]}) proposes the `{found[1]}` way, which `install.py plan` adds to repos.yml `repro:`" if found
           else "no stack of policy/repro-stacks.yml is recognised in it: declare one by hand")
    return ("declares no way to reproduce a bug (repos.yml `repro:`, or `repro.ways` in its .github/review-policy.yml): "
            f"its bugs stay unconfirmed and the autopilot does not start on them; {how}")


def test_first_gap(conf, name, own):
    """#734: what the audit says of a repository that declares no
    `test-first:` (its kind's pack, repos.yml, its own policy `own`, as
    scripts/test-first.py merges them); None when it declares one."""
    tf = _script("test_first", "test-first.py")
    if tf.declared(conf, name, own or {}, os.path.join(CENTRAL, "kinds")):
        return None
    return ("declares no `test-first:` (repos.yml, or its .github/review-policy.yml): the \"Test first\" check fails its `fix` and "
            "`feat` pull requests until it says where its tests are and which reproduction way runs them (scripts/test-first.py)")


def pre_pr_gap(conf, name, makefile):
    """#479: what the audit says of a repository whose Makefile (`makefile`,
    its text, None for none) has no `pre-pr` target; None when it has one or
    repos.yml says it has none by design (`pre-pr: {NAME: false}`)."""
    pre_pr = _script("pre_pr", "pre-pr.py")
    if repos_conf.value(conf, name, "pre-pr") is False or pre_pr.has_target(makefile):
        return None
    where = "its Makefile has no `pre-pr` target" if makefile is not None else "it has no Makefile"
    return (f"{where}: `make pre-pr` is the one check before a pull request (#479), every check its pull request and its "
            "merge queue run, as its kind's pack (`pre-pr`) or its .github/review-policy.yml says; "
            "or repos.yml `pre-pr` says it has none by design")


def makefile_of(full, default):
    """The text of a repository's Makefile on its default branch, as make
    picks it (GNUmakefile, makefile, Makefile), or None."""
    names = root_names(full, default)
    for name in _script("pre_pr", "pre-pr.py").MAKEFILES:
        if name in names:
            out = gh("api", f"repos/{full}/contents/{name}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
            if out.returncode != 0:
                raise RuntimeError(f"could not read its {name}: {out.stderr.strip()[:200]}")
            return out.stdout
    return None


def own_checks_spec(full, default, texts):
    """The pack's `own-checks` when the repository needs the ruleset: its kind
    (kind: in its .github/review-policy.yml) asks for one and a workflow of
    its calls one of the pack's `callers-of`. None otherwise."""
    kind = repo_kind(full, default)
    pack = os.path.join(CENTRAL, "kinds", kind, "pack.yml") if kind else ""
    spec = (load_yaml(pack).get("own-checks") or None) if pack and os.path.isfile(pack) else None
    return spec if spec and calls_any(texts, spec.get("callers-of") or []) else None


PHP_RUN_RE = re.compile(r"^[^/]+ / PHP (\d+)\.(\d+) (?:syntax|unit tests)$")


def below_php_floor(contexts, minimum, jobs=None):
    """The checks of CONTEXTS that run on a PHP release below MINIMUM (the
    pack's `settings.php.minimum`): "<job> / PHP X.Y syntax" and "... unit
    tests", jobs of the matrix that no longer runs them once the floor
    rises, so a ruleset requiring them waits forever; with JOBS, only the
    checks of those jobs (the pack's own-checks `jobs`). Pure."""
    m = re.fullmatch(r"(\d+)\.(\d+)", str(minimum or ""))
    if not m:
        return []
    floor = (int(m.group(1)), int(m.group(2)))
    return [c for c in contexts if (v := PHP_RUN_RE.match(c)) and (int(v.group(1)), int(v.group(2))) < floor
            and (jobs is None or c.split(" / ", 1)[0] in jobs)]


PHP_LAST_MINOR = {5: 6, 7: 4}


def below_floor_restored(contexts, declared, minimum, jobs=None):
    """The PHP checks a plugin that declares a lower PHP than the pack's
    minimum runs again (#1130): for each "<job> / PHP X.Y syntax|unit
    tests" of CONTEXTS at the minimum, the same check on every release from
    DECLARED up to the minimum, not yet in CONTEXTS. Pure."""
    d = re.fullmatch(r"(\d+)\.(\d+)", str(declared or ""))
    m = re.fullmatch(r"(\d+)\.(\d+)", str(minimum or ""))
    if not d or not m:
        return []
    low, floor = (int(d.group(1)), int(d.group(2))), (int(m.group(1)), int(m.group(2)))
    versions, (major, minor) = [], low
    while (major, minor) < floor:
        versions.append(f"{major}.{minor}")
        if major < floor[0] and minor >= PHP_LAST_MINOR.get(major, 99):
            major, minor = major + 1, 0
        else:
            minor += 1
    have, out = set(contexts), []
    for c in contexts:
        v = PHP_RUN_RE.match(c)
        if v and (int(v.group(1)), int(v.group(2))) == floor and (jobs is None or c.split(" / ", 1)[0] in jobs):
            for ver in versions:
                n = c.replace(f" / PHP {floor[0]}.{floor[1]} ", f" / PHP {ver} ", 1)
                if n not in have and n not in out:
                    out.append(n)
    return sorted(out)


def with_contexts_back(body, back):
    """BODY (a ruleset as the PUT takes it) with BACK added to its required
    status checks, every other parameter as it was (#1130). Pure."""
    for r in body.get("rules") or []:
        if r.get("type") == "required_status_checks":
            checks = (r.get("parameters") or {}).setdefault("required_status_checks", [])
            have = {c.get("context") for c in checks}
            checks.extend({"context": c} for c in back if c not in have)
    return body


def without_contexts(ruleset, drop):
    """The existing ruleset as the PUT takes it, its conditions whole, its
    required checks without DROP, every other parameter as it was. Pure."""
    body = writable(ruleset)
    rules = []
    for r in ruleset.get("rules") or []:
        if r.get("type") == "required_status_checks":
            params = dict(r.get("parameters") or {})
            params["required_status_checks"] = [c for c in params.get("required_status_checks") or [] if c.get("context") not in drop]
            r = {**r, "parameters": params}
        rules.append(r)
    body["rules"] = rules
    return complete(body, keys=("ref_name",))


def pack_php_minimum(full, default):
    """The pack's `settings.php.minimum` for the repository's kind; None
    when its kind has none."""
    kind = repo_kind(full, default)
    pack = os.path.join(CENTRAL, "kinds", kind, "pack.yml") if kind else ""
    settings = (load_yaml(pack).get("settings") or {}) if pack and os.path.isfile(pack) else {}
    return ((settings.get("php") or {}).get("minimum")) if isinstance(settings, dict) else None


def php_floor_of(full, default):
    """The PHP a plugin's checks start at (#1130): the pack's minimum, or
    the `Requires PHP` its readme.txt declares when that is lower (a plugin
    is checked on the PHP it declares). None when readme.txt cannot be
    read: then nothing is dropped."""
    floor = pack_php_minimum(full, default)
    if floor is None:
        return None
    try:
        text = gh("api", f"repos/{full}/contents/readme.txt?ref={default}", "-H", "Accept: application/vnd.github.raw").stdout
    except Exception:
        return None
    m = re.search(r"^[ \t]*Requires PHP:[ \t]*(\d+)\.(\d+)", text or "", re.IGNORECASE | re.MULTILINE)
    f = re.fullmatch(r"(\d+)\.(\d+)", str(floor))
    if m and f and (int(m.group(1)), int(m.group(2))) < (int(f.group(1)), int(f.group(2))):
        return f"{m.group(1)}.{m.group(2)}"
    return floor


def calls_any(texts, workflows):
    """Whether these workflow files call one of these shared workflows."""
    return any(re.search(r"DiluxOne/\.github/\.github/workflows/" + re.escape(w) + r"@", t) for t in texts for w in workflows)


def pipeline_jobs():
    """The jobs of the organisation's required pipeline (org-pull-request.yml):
    their checks are the organisation's to require, not "own checks"'."""
    text = open(os.path.join(CENTRAL, ".github", "workflows", "org-pull-request.yml"), encoding="utf-8").read()
    jobs = text[text.index("\njobs:"):]
    return set(re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", jobs, re.M))


def pipeline_gates():
    """The jobs of that pipeline that decide on a pull request (#754):
    org.yml `pipeline-gates`, read by org.py."""
    return org.pipeline_gates(org.load())


def own_contexts(names, spec):
    """The check names "own checks" requires: those of the pack's jobs, but
    the ones it skips, once each, sorted."""
    jobs, skip = set(spec.get("jobs") or []), set(spec.get("skip") or [])
    # #1179: a suite's shard is never required, its aggregator "E2E (<name>)" is.
    picked = {n for n in names if " / " in n and n.split(" / ", 1)[0] in jobs and n.split(" / ", 1)[1] not in skip
              and not re.search(r" shard [0-9]+/[0-9]+$", n)}
    return sorted(picked)


def required_checks(ruleset):
    return [c["context"] for r in ruleset.get("rules") or [] if r.get("type") == "required_status_checks"
            for c in (r.get("parameters") or {}).get("required_status_checks") or []]


def covers(org_rs, name, adopted=None):
    """Whether an organisation ruleset applies to this repository. One that
    covers the repositories by the property (#562) covers an adopted one:
    `adopted`, else whether repos.yml lists it."""
    if org_rs.get("enforcement") != "active":
        return False
    if by_property(org_rs):
        if name == TEST_REPO and excludes_test(org_rs):
            return False
        return listed(name) is not None if adopted is None else adopted
    cond = ((org_rs.get("conditions") or {}).get("repository_name") or {})
    include, exclude = cond.get("include") or [], cond.get("exclude") or []
    return ("~ALL" in include or name in include) and name not in exclude


def same_rules(a, b):
    """Two rulesets that do the same: target, refs, rules and bypass."""
    def key(r):
        refs = (r.get("conditions") or {}).get("ref_name") or {}
        rules = sorted(json.dumps(x, sort_keys=True) for x in r.get("rules") or [])
        bypass = sorted(json.dumps(x, sort_keys=True) for x in r.get("bypass_actors") or [])
        return r.get("target"), sorted(refs.get("include") or []), sorted(refs.get("exclude") or []), rules, bypass
    return key(a) == key(b)


MAIN_REFS = {"~DEFAULT_BRANCH", "refs/heads/main"}


def superseded(name, mine, org, pipeline, gone=()):
    """The repository's own rulesets the organisation's cover, each as
    (id, name): on tags, one that does exactly what an organisation tag
    ruleset that applies does; on the default branch, one whose every rule
    an organisation branch ruleset on the default branch has too, but its
    required checks, and whose every required check is either the
    organisation pipeline's or already in "own checks", or in GONE: checks
    that no longer run (below the PHP floor, #1118). Anything else stays."""
    org = [r for r in org if covers(r, name)]
    org_branch = [r for r in org if r.get("target") == "branch"
                  and set(((r.get("conditions") or {}).get("ref_name") or {}).get("include") or []) & MAIN_REFS]
    org_rules = {json.dumps(x, sort_keys=True) for r in org_branch for x in r.get("rules") or []}
    own = {c for r in mine if r.get("name") == OWN and r.get("enforcement", "active") == "active" for c in required_checks(r)}
    org_bypass = {json.dumps(x, sort_keys=True) for r in org_branch for x in r.get("bypass_actors") or []}
    found = []
    for r in mine:
        refs = set(((r.get("conditions") or {}).get("ref_name") or {}).get("include") or [])
        if r.get("target") == "tag":
            if any(o.get("target") == "tag" and same_rules(r, o) for o in org):
                found.append((r["id"], r["name"]))
        elif r.get("target") == "branch" and r.get("name") != OWN and org_branch and refs and refs <= MAIN_REFS:
            rules = {json.dumps(x, sort_keys=True) for x in r.get("rules") or [] if x.get("type") != "required_status_checks"}
            checks = required_checks(r)
            bypass = {json.dumps(x, sort_keys=True) for x in r.get("bypass_actors") or []}
            if rules <= org_rules and bypass <= org_bypass and all(c in own or c in gone or c.split(" / ", 1)[0] in pipeline for c in checks):
                found.append((r["id"], r["name"]))
    return found


def rulesets(full):
    """The repository's own rulesets (not the organisation's), whole."""
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{full}/rulesets?includes_parents=false&per_page=100").stdout)
    rows = [r for page in pages for r in page]
    return [json.loads(gh("api", f"repos/{full}/rulesets/{r['id']}").stdout) for r in rows if r.get("source_type") == "Repository"]


ORG_RULESETS = None


def org_rulesets():
    global ORG_RULESETS
    if ORG_RULESETS is None:
        pages = json.loads(gh("api", "--paginate", "--slurp", f"orgs/{ORG}/rulesets?per_page=100").stdout)
        ORG_RULESETS = [json.loads(gh("api", f"orgs/{ORG}/rulesets/{r['id']}").stdout) for page in pages for r in page]
    return ORG_RULESETS


def recent_check_names(full, count=5):
    """The check names on the heads of the last merged pull requests: more
    than one, so a docs-only one that skipped the suites does not decide."""
    merged = json.loads(gh("pr", "list", "--repo", full, "--state", "merged", "--limit", str(count), "--json", "headRefOid").stdout)
    names = set()
    for pr in merged:
        pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{full}/commits/{pr['headRefOid']}/check-runs?per_page=100").stdout)
        names |= {c["name"] for page in pages for c in page.get("check_runs", [])}
    return names


def required_checks_of(name):
    """repos.yml `required-checks` of repository NAME (#842): the check names
    its default branch requires, exactly; None when it sets none."""
    got = (listed(name) or {}).get("required-checks")
    return list(got) if got else None


def required_verdict(name, conf=None):
    """The merge verdict repository NAME's "own checks" requires (#1529 C6),
    as {"context", "integration_id"}: dilux-gate's check, by its App's id
    (org.yml `identities.gate`), so a check of the same name another App
    creates (a pull request's own YAML, GitHub Actions) does not count. The
    central repository alone for now (the maintainer's answer on #1529: the
    other repositories wait for their own issue, which first publishes the
    verdict there); None elsewhere, or when org.yml names no gate."""
    gate = identity("gate", conf)
    if name != org.CENTRAL.split("/", 1)[1] or not gate.get("check") or not gate.get("id"):
        return None
    return {"context": str(gate["check"]), "integration_id": int(gate["id"])}


def required_status_rule(contexts, verdict=None):
    """The rule requiring exactly these checks (#842), not strict: the merge
    queue is off where repos.yml names them; and VERDICT (#1529), the merge
    verdict pinned to its App's integration id, when given."""
    return {"type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": False, "do_not_enforce_on_create": False,
        "required_status_checks": [{"context": c} for c in contexts] + ([dict(verdict)] if verdict else [])}}


def own_checks_body(contexts, verdict=None):
    """The body of a new "own checks" requiring exactly CONTEXTS (#842), and
    VERDICT when given (#1529), on the default branch, its conditions
    complete. Pure."""
    return complete({"name": OWN, "target": "branch", "enforcement": "active", "bypass_actors": [],
                     "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
                     "rules": [required_status_rule(contexts, verdict)]}, keys=("ref_name",))


def with_required_checks(ruleset, contexts, verdict=None):
    """The existing "own checks" as the PUT takes it (#842): every field as
    the GET gave it, its conditions whole, but its `required_status_checks`
    rule, now requiring exactly CONTEXTS (and VERDICT, #1529). Raises rather
    than send a ruleset with no `ref_name`. Pure."""
    body = writable(ruleset)
    rules = [r for r in ruleset.get("rules") or [] if r.get("type") != "required_status_checks"]
    body["rules"] = rules + [required_status_rule(contexts, verdict)]
    return complete(body, keys=("ref_name",))


def required_checks_drift(ruleset, contexts, verdict=None):
    """Whether "own checks" (None: there is none) requires other than
    exactly CONTEXTS (and VERDICT, from its App alone, #1529), or strictly,
    or not on the default branch."""
    if ruleset is None:
        return True
    rules = [r for r in ruleset.get("rules") or [] if r.get("type") == "required_status_checks"]
    params = (rules[0].get("parameters") or {}) if len(rules) == 1 else {}
    refs = ((ruleset.get("conditions") or {}).get("ref_name") or {}).get("include") or []
    wanted = list(contexts) + ([verdict["context"]] if verdict else [])
    # The contexts alone: GitHub may give each its `integration_id`; the
    # verdict's must be its App's (#1529 C1), never any App's.
    pinned = not verdict or any(c.get("context") == verdict["context"] and c.get("integration_id") == verdict["integration_id"]
                                for c in params.get("required_status_checks") or [])
    return (len(rules) != 1 or sorted(required_checks(ruleset)) != sorted(wanted) or not pinned
            or params.get("strict_required_status_checks_policy") is not False
            or ruleset.get("enforcement") != "active" or not set(refs) & MAIN_REFS)


def sync_required_checks(full, contexts, mine, dry, verdict=None):
    """Writes "own checks" for a repository whose repos.yml entry names its
    `required-checks` (#842), with VERDICT, the merge verdict by its App's
    id, when given (#1529): a POST when it has none, else a PUT of the
    whole ruleset with only its required checks replaced; nothing when in
    step. The body is complete before anything is written."""
    own = next((r for r in mine if r.get("name") == OWN), None)
    names = ", ".join(list(contexts) + ([f"{verdict['context']} (App {verdict['integration_id']})"] if verdict else []))
    if not required_checks_drift(own, contexts, verdict):
        print(f"  \"{OWN}\" requires {names}: in step")
        return
    if own is None:
        body, call = own_checks_body(contexts, verdict), ("api", "-X", "POST", f"repos/{full}/rulesets", "--input", "-")
    else:
        body, call = with_required_checks(own, contexts, verdict), ("api", "-X", "PUT", f"repos/{full}/rulesets/{own['id']}", "--input", "-")
    if dry:
        print(f"  would {'create' if own is None else 'update'} \"{OWN}\" to require {names}")
        return
    gh(*call, input_text=json.dumps(body))
    print(f"  \"{OWN}\" {'created' if own is None else 'updated'}: it requires {names}")


_AUTOPILOT = []


def autopilot_mod():
    """scripts/autopilot.py, loaded once: its `test-first:` declaration and
    its resolution of a `check:` against the required checks (#1545)."""
    if not _AUTOPILOT:
        here = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, here)
        ap = importlib.util.module_from_spec(importlib.util.spec_from_file_location("autopilot_checks", os.path.join(here, "autopilot.py")))
        ap.__spec__.loader.exec_module(ap)
        _AUTOPILOT.append(ap)
    return _AUTOPILOT[0]


def pack_checks_unrequired(decl, required):
    """The `check:` names of a `test-first:` declaration DECL (its pack's,
    repos.yml's and the repository's) that are not one of REQUIRED, the
    repository's required checks (#1391 C9): a test such a check runs
    meets G7 only by "Test first", in a `fix` or `feat` (#1899). An entry
    whose `check:` lists alternatives (#1545) is reported, by its first
    name, only when none of them is required. Sorted, each once. Pure."""
    ap = autopilot_mod()
    required = sorted(set(required or []))
    want = set()
    for e in (decl or {}).get("tests") or []:
        alts = ap.check_alternatives(e) if isinstance(e, dict) else []
        if alts and not any(ap.check_matches(a, n) for a in alts for n in required):
            want.add(alts[0])
    return sorted(want)


def caller_of(texts, workflow):
    """(job id, its `with:`) of the first job of these workflow TEXTS that
    calls WORKFLOW, a reusable workflow of the organisation (#1517); None
    when none does. A text that does not parse is passed over. Pure."""
    for text in texts or []:
        try:
            data = parse_yaml(text)
        except ValueError:
            continue
        jobs = data.get("jobs") if isinstance(data, dict) else None
        for job_id, job in (jobs or {}).items() if isinstance(jobs, dict) else []:
            uses = str((job or {}).get("uses") or "") if isinstance(job, dict) else ""
            if re.match(r"DiluxOne/\.github/\.github/workflows/" + re.escape(workflow) + r"@", uses):
                given = job.get("with")
                return str(job_id), (given if isinstance(given, dict) else {})
    return None


def integration_checks_of(texts):
    """The integration checks the repository's caller of plugin-tests-wp.yml
    runs (#1517, scripts/pre-pr.py integration_checks, from the plan CI
    reads), single site first; [] when no workflow calls it, its
    `integration` is false, or its inputs are ones CI refuses (CI then
    fails them itself, and nothing would report the names)."""
    pre_pr = _script("pre_pr", "pre-pr.py")
    found = caller_of(texts, pre_pr.TESTS_WORKFLOW)
    if found is None:
        return []
    try:
        return pre_pr.integration_checks(found[1], found[0])
    except ValueError:
        return []


def integration_checks_missing(mine, texts):
    """The integration checks (integration_checks_of) the repository's "own
    checks" (in MINE, its rulesets) does not require (#1517); [] when it
    has no "own checks", which the sync creates with them."""
    own = next((r for r in mine or [] if r.get("name") == OWN), None)
    if own is None:
        return []
    have = set(required_checks(own))
    return [c for c in integration_checks_of(texts) if c not in have]


def report_pack_checks(full, name, mine):
    """Prints the pack's `check:` names that are not a required check of
    the repository under any of their names (#1391 C9, #1545): it fails
    nothing and changes no ruleset."""
    try:
        decl = autopilot_mod().test_declaration(full, {})
    except Exception as err:  # noqa: BLE001  a report, never a failure
        print(f"  the pack's test checks could not be read ({str(err)[:200]})")
        return
    required = {c for r in mine if r.get("enforcement") == "active" for c in required_checks(r)}
    for check in pack_checks_unrequired(decl, required):
        print(f"  the pack's test check \"{check}\" is not a required check of {name}: a test it runs meets G7 only by \"Test first\", in a `fix` or `feat`")


def sync_own_checks(repo, dry):
    """Creates "own checks" where the kind asks for it and there is none: the
    pack's jobs' checks on the last merged pull requests, plus every check
    the repository's old default-branch rulesets required that is not the
    organisation pipeline's, so none is lost, and the integration checks its
    caller of plugin-tests-wp.yml runs (#1517), which one that exists gains
    too. Then deletes what superseded() finds; a ruleset with a rule or a
    check nothing else carries stays."""
    full = f"{ORG}/{repo['name']}"
    default = (repo.get("defaultBranchRef") or {}).get("name") or "main"
    contexts = required_checks_of(repo["name"])
    if contexts:
        # #842: repos.yml says exactly what it requires; the pack's pick
        # and its deletions are not this repository's. Its integration
        # checks it leaves out (#1517) are said, never added: a report,
        # so workflows that cannot be read hold nothing up.
        try:
            texts = workflow_texts(full)
        except RuntimeError as err:
            print(f"  its integration checks could not be read ({str(err)[:200]})")
            texts = []
        for check in integration_checks_of(texts):
            if check not in contexts:
                print(f"  \"{check}\" runs its integration tests and is not in its repos.yml `required-checks`: "
                      "add it there for G7 to count them")
        sync_required_checks(full, contexts, rulesets(full), dry, required_verdict(repo["name"]))
        return
    texts = workflow_texts(full)
    spec = own_checks_spec(full, default, texts)
    mine = rulesets(full)
    pipeline = pipeline_jobs()
    own = next((r for r in mine if r.get("name") == OWN), None)
    if spec and own is not None:
        # The PHP floor rose (#1108): the matrix no longer runs below it;
        # a plugin that declares less runs its own releases again (#1130).
        # One PUT: what it requires, without the stale, with what comes back.
        floor, have = php_floor_of(full, default), required_checks(own)
        jobs = set(spec.get("jobs") or [])
        stale = set(below_php_floor(have, floor, jobs))
        back = below_floor_restored(have, floor, pack_php_minimum(full, default), jobs)
        # #1517: the integration jobs it runs, which G7 counts, are
        # required too; added in the same PUT, never removed.
        added = integration_checks_missing([own], texts)
        if stale or back or added:
            said = f"; requires {', '.join(added)}" if added else ""
            if dry:
                print(f"  would set \"{OWN}\": drop {', '.join(sorted(stale)) or 'nothing'}; require again {', '.join(back) or 'nothing'}"
                      + (f"; require {', '.join(added)}" if added else ""))
            else:
                gh("api", "-X", "PUT", f"repos/{full}/rulesets/{own['id']}", "--input", "-",
                   input_text=json.dumps(with_contexts_back(without_contexts(own, stale), back + added)))
                print(f"  \"{OWN}\": dropped {', '.join(sorted(stale)) or 'nothing'}; requires again {', '.join(back) or 'nothing'}{said}")
    if spec and not any(r.get("name") == OWN for r in mine):
        # Only what an active ruleset required on the default branch: a
        # release branch's checks, or a disabled ruleset's, may never run there.
        old = {c for r in mine if r.get("target") == "branch" and r.get("enforcement") == "active"
               and set(((r.get("conditions") or {}).get("ref_name") or {}).get("include") or ["none"]) <= MAIN_REFS
               for c in required_checks(r) if c.split(" / ", 1)[0] not in pipeline}
        contexts = sorted(set(own_contexts(recent_check_names(full), spec)) | old | set(integration_checks_of(texts)))
        # Checks the last pull requests ran before the PHP floor rose.
        stale = set(below_php_floor(contexts, php_floor_of(full, default), set(spec.get("jobs") or [])))
        contexts = [c for c in contexts if c not in stale]
        if not contexts:
            print(f"  no checks of its jobs ({', '.join(spec.get('jobs') or [])}) on its last merged pull requests: \"{OWN}\" waits, and nothing is deleted")
            return
        body = {"name": OWN, "target": "branch", "enforcement": "active", "bypass_actors": [],
                "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
                "rules": [{"type": "required_status_checks", "parameters": {
                    "strict_required_status_checks_policy": True, "do_not_enforce_on_create": False,
                    "required_status_checks": [{"context": c} for c in contexts]}}]}
        if dry:
            print(f"  would create \"{OWN}\" with {len(contexts)} checks")
        else:
            gh("api", "-X", "POST", f"repos/{full}/rulesets", "--input", "-", input_text=json.dumps(body))
            print(f"  \"{OWN}\" created with {len(contexts)} checks")
        mine = mine + [{"id": None, **body}]
    if spec:
        report_pack_checks(full, repo["name"], mine)
    gone = set(below_php_floor([c for r in mine for c in required_checks(r)], php_floor_of(full, default),
                               set(spec.get("jobs") or []))) if spec else set()
    for rid, rname in superseded(repo["name"], mine, org_rulesets(), pipeline, gone):
        if dry:
            print(f"  would delete the ruleset \"{rname}\" (the organisation's and \"{OWN}\" cover it)")
        else:
            gh("api", "-X", "DELETE", f"repos/{full}/rulesets/{rid}")
            print(f"  deleted the ruleset \"{rname}\" (the organisation's and \"{OWN}\" cover it)")


# The merge queue (#451): on where GitHub allows it and the organisation
# wants it, through a ruleset of the repository's own (an organisation
# ruleset cannot hold the rule) and the variable the shared workflows read.

QUEUE = "merge queue"
QUEUE_RULE = {"type": "merge_queue", "parameters": {
    "check_response_timeout_minutes": 60, "grouping_strategy": "ALLGREEN", "max_entries_to_build": 3,
    "max_entries_to_merge": 3, "merge_method": "SQUASH", "min_entries_to_merge": 1,
    "min_entries_to_merge_wait_minutes": 0}}


def queue_mode(name, conf, org_conf):
    """auto, on or off for a repository: its repos.yml exception, else
    org.yml's, else auto."""
    mode = repos_conf.value(conf, name, "merge-queue")
    mode = org_conf.get("merge-queue") if mode is None else mode
    # A bare on or off reads as YAML's true or false.
    mode = {True: "on", False: "off", None: "auto"}.get(mode, mode) if isinstance(mode, (bool, type(None))) else str(mode)
    if mode not in ("auto", "on", "off"):
        raise ValueError(f"merge-queue `{mode}` for {name}: auto, on or off")
    return mode


def queue_allowed(visibility, plan):
    """Whether GitHub gives a repository a merge queue: any public one of an
    organisation, and a private one only on Enterprise Cloud (a private
    repository on Team gets `Invalid rule 'merge_queue'`, #451). None when
    the plan could not be read and the repository is private: unknown."""
    if str(visibility).upper() == "PUBLIC":
        return True
    return None if plan is None else "enterprise" in str(plan).lower()


def runs_on_merge_group(text):
    """Whether a workflow's text runs on `merge_group`; None when it does
    not parse."""
    try:
        data = yaml_text(text) or {}
    except Exception:  # noqa: BLE001 - an unreadable workflow is not ready
        return None
    on = data.get("on", data.get(True)) if isinstance(data, dict) else None
    events = set(on) if isinstance(on, (dict, list)) else {on}
    return "merge_group" in events


def queue_blockers(contexts, workflow_of, files):
    """#562: [(context, workflow or None, why)] of the checks a repository's
    rules require that would never report in the merge queue: no workflow
    that produces a context (`workflow_of`, a path or a list of them, from
    a recent pull request's runs) runs on `merge_group`, or no workflow
    could be found for it. One that does is enough (#1080: DiluxOne/.github
    reports the conventions' checks from pull-request-edited.yml too, on an
    edit). Empty: every required check runs in the queue. Pure."""
    out = []
    for context in sorted(set(contexts)):
        paths = workflow_of.get(context) or []
        paths = [paths] if isinstance(paths, str) else list(paths)
        unread = [p for p in paths if p not in files]
        if not paths:
            out.append((context, None, "no workflow of a recent pull request produces it"))
        elif any(p in files and runs_on_merge_group(files[p]) for p in paths):
            continue
        elif unread:
            out.append((context, unread[0], "its workflow could not be read"))
        else:
            out.append((context, paths[0], "does not run on merge_group"))
    return out


def queue_lines(blockers):
    """The drift check's lines for queue_blockers()."""
    return [f"the merge queue waits: `{c}` from `{w}` {why}" if w else f"the merge queue waits: `{c}`: {why}" for c, w, why in blockers]


def required_contexts(name, mine, org):
    """The checks the rules on a repository's default branch require: the
    organisation's rulesets that cover it and its own, the queue's aside."""
    rules = [r for r in org if covers(r, name)] + [r for r in mine if r.get("name") != QUEUE]
    return {c for r in rules if r.get("target", "branch") == "branch" for c in required_checks(r)}


def context_workflows(full, contexts=None, recent=5):
    """{check name: [workflow path]} from the runs of the heads of the
    repository's recent pull requests (up to `recent`, newest first, until
    every one of `contexts` is found): each check run's suite, its workflow
    run. One pull request alone may be a draft, closed before its checks
    ran, from a fork, or skipped by a path filter."""
    pulls = json.loads(gh("pr", "list", "--repo", full, "--state", "all", "--limit", str(recent), "--json", "headRefOid").stdout or "[]")
    found = {}
    for sha in dict.fromkeys(p["headRefOid"] for p in pulls if p.get("headRefOid")):
        pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{full}/actions/runs?head_sha={sha}&per_page=100").stdout or "[]")
        suites = {r.get("check_suite_id"): r.get("path") for page in pages for r in (page.get("workflow_runs") or [])}
        pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{full}/commits/{sha}/check-runs?per_page=100").stdout or "[]")
        for page in pages:
            for c in page.get("check_runs", []):
                path = suites.get((c.get("check_suite") or {}).get("id"))
                if path and path not in found.setdefault(c["name"], []):
                    found[c["name"]].append(path)
        if contexts and set(contexts) <= set(found):
            break
    return found


def blockers_of(repo, files, mine=None):
    """queue_blockers() for a repository, read from GitHub."""
    full = f"{ORG}/{repo['name']}"
    contexts = required_contexts(repo["name"], rulesets(full) if mine is None else mine, org_rulesets() or [])
    return queue_blockers(contexts, context_workflows(full, contexts) if contexts else {}, files)


def unknown_blocker(blocker):
    """Whether a queue_blockers() entry is "could not tell" (no workflow
    found for the context, or its workflow unread) rather than a workflow
    that definitely does not run on merge_group."""
    return blocker[2] != "does not run on merge_group"


def yaml_text(text):
    import yaml
    return yaml.safe_load(text)


ORG_PLAN = None


def org_plan():
    global ORG_PLAN
    if ORG_PLAN is None:
        out = gh("api", f"orgs/{ORG}", "--jq", ".plan.name // \"\"", check=False)
        # Unread (an API error, or no admin to see it) is not "no plan".
        ORG_PLAN = out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else False
    return ORG_PLAN or None


def queue_wanted(repo, conf):
    """Whether the repository is to have a merge queue, by its mode and
    what GitHub allows (sync_merge_queue's decision before its checks)."""
    mode = queue_mode(repo["name"], conf, sys.modules["org"].load())
    allowed = queue_allowed(repo.get("visibility"), org_plan())
    return mode == "on" or (mode == "auto" and bool(allowed))


def branch_rules(full, branch):
    """#1809: the rules that apply to a branch, the organisation's rulesets
    included, read with the repository read access the drift token has
    (never `orgs/{org}/rulesets`, which answers it HTTP 403). Raises
    RuntimeError when it cannot be read."""
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{full}/rules/branches/{branch}?per_page=100").stdout or "[]")
    return [r for page in pages for r in (page if isinstance(page, list) else [page]) if isinstance(r, dict)]


def has_queue(rules):
    """Whether the rules of a branch (branch_rules()) hold a merge queue."""
    return any(r.get("type") == "merge_queue" for r in rules)


def required_from_rules(rules):
    """The check contexts every `required_status_checks` rule of a branch
    (branch_rules()) requires."""
    return {c.get("context") for r in rules if r.get("type") == "required_status_checks"
            for c in (r.get("parameters") or {}).get("required_status_checks") or [] if isinstance(c, dict) and c.get("context")}


def branch_drift(repo, conf, default):
    """#1809: the drift check's lines for the standard read from the rules
    of the default branch: a repository repos.yml lists that is to have a
    merge queue (queue_wanted()) and has none, and each check its entry's
    `required-checks` names that the branch does not require (none for an
    entry with none). A read that fails is said, never taken for missing.
    Nothing read for what is not asked."""
    if listed(repo["name"]) is None:
        return []
    queue = queue_wanted(repo, conf)
    wanted = required_checks_of(repo["name"]) or []
    if not queue and not wanted:
        return []
    full = f"{ORG}/{repo['name']}"
    try:
        rules = branch_rules(full, default)
    except (RuntimeError, ValueError) as exc:
        what = " and ".join(w for w, on in (("its merge queue", queue), ("its required checks", wanted)) if on)
        return [f"the rules of its default branch `{default}` could not be read, so {what} could not be checked: {str(exc)[:160]}"]
    found = []
    if queue and not has_queue(rules):
        found.append(f"has no merge queue on `{default}`: turn it on with `python3 scripts/sync-repos.py merge-queue --repo {repo['name']}` (org.yml `merge-queue`)")
    have = required_from_rules(rules)
    lacking = [c for c in wanted if c not in have]
    if lacking:
        found.append(f"its default branch `{default}` does not require {', '.join(f'`{c}`' for c in lacking)} (repos.yml `required-checks`; `sync-repos.py own-checks`)")
    return found


_RUN_JOBS = []


def run_jobs():
    """scripts/run-jobs.py, loaded once: how many jobs a workflow run can
    have at once (#1809)."""
    if not _RUN_JOBS:
        spec = importlib.util.spec_from_file_location("run_jobs", os.path.join(HERE, "run-jobs.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _RUN_JOBS.append(mod)
    return _RUN_JOBS[0]


def job_limit(name, conf, org_conf):
    """#1809: the most jobs one workflow run of repository NAME may have at
    once: its repos.yml `max-jobs-per-run`, else org.yml's; None when
    neither says one (nothing is held to a limit)."""
    got = repos_conf.value(conf, name, "max-jobs-per-run")
    got = org_conf.get("max-jobs-per-run") if got is None else got
    return got if isinstance(got, int) and not isinstance(got, bool) and got > 0 else None


CALLED = {}


def workflow_reader(files):
    """read(repo, path, ref) for run-jobs.py's count(): a workflow of the
    repository itself from FILES (its default branch's, already read), one
    of another repository at the ref it names through the API, with the
    token the run has, each read once a run; None when it cannot be."""
    def read(repo, path, ref):
        if repo is None:
            return files.get(path)
        key = (repo, path, ref)
        if key not in CALLED:
            out = gh("api", f"repos/{repo}/contents/{path}?ref={ref}", "-H", "Accept: application/vnd.github.raw", check=False)
            CALLED[key] = out.stdout if out.returncode == 0 else None
        return CALLED[key]
    return read


def job_lines(files, read, limit):
    """#1809: the drift check's lines for the workflows (FILES, {path:
    text}) that can run more jobs at once than LIMIT, or whose count cannot
    be told. It only reports: no pull request fails on it."""
    out = []
    for path in sorted(files):
        n, why = run_jobs().count(files[path], read)
        if n is None:
            out.append(f"`{path}`: how many jobs it can run at once cannot be told ({why}), so it cannot be held to the limit of {limit} (`max-jobs-per-run`)")
        elif n > limit:
            out.append(f"`{path}` can run {n} jobs at once, over the limit of {limit} (`max-jobs-per-run`)")
    return out


def queue_job_blockers(files, read, limit):
    """#1809: [(path, n or None, why)] of the workflows (FILES, {path:
    text}) that run on `merge_group` and can run more jobs at once than
    LIMIT, each counted whole, or whose count cannot be told: while any is
    there, the merge queue is not turned on. Pure but for READ."""
    out = []
    for path in sorted(files):
        if runs_on_merge_group(files[path]) is False:
            continue
        n, why = run_jobs().count(files[path], read)
        if n is None or n > limit:
            out.append((path, n, why))
    return out


def sync_merge_queue(repo, conf, dry):
    """Turns the merge queue on or off for one repository (see `merge-queue`
    above): its ruleset and DX_MERGE_QUEUE."""
    full = f"{ORG}/{repo['name']}"
    mode = queue_mode(repo["name"], conf, sys.modules["org"].load())
    allowed = queue_allowed(repo.get("visibility"), org_plan())
    if allowed is None and mode != "off":
        # A transient error must not turn a working queue off: nothing changes.
        print("  the organisation's plan could not be read: the merge queue is left as it is")
        return
    if mode == "on" and not allowed:
        raise ValueError(f"merge-queue is `on` but GitHub gives a {str(repo.get('visibility')).lower()} repository on this plan ({org_plan() or 'unknown'}) no merge queue")
    want = mode == "on" or (mode == "auto" and allowed)
    own = rulesets(full)
    files = workflow_files(full) if want else {}
    late = blockers_of(repo, files, own) if want else []
    mine = [r for r in own if r.get("name") == QUEUE]
    if late:
        # Every check the rules require must report in the queue, or it
        # waits forever (#562): it stays off, and says why.
        for line in queue_lines(late):
            print(f"  {line}")
        if mine and all(unknown_blocker(b) for b in late):
            # Could not tell is not "does not run there": a queue that
            # exists is left as it is, never switched off on a guess.
            print(f"  \"{QUEUE}\" exists and nothing shows it cannot work: left as it is")
            return
        want = False
    limit = job_limit(repo["name"], conf, sys.modules["org"].load())
    if want and not mine and limit:
        # #1809: a run in the queue takes no more jobs at once than the
        # limit; a queue already on is never turned off for this.
        held = queue_job_blockers(files, workflow_reader(files), limit)
        for path, n, why in held:
            if n is None:
                print(f"  the merge queue stays off: how many jobs `{path}` can run at once in it cannot be told ({why}), against the limit of {limit} (`max-jobs-per-run`)")
            else:
                print(f"  the merge queue stays off: `{path}` can run {n} jobs at once in it, over the limit of {limit} (`max-jobs-per-run`)")
        want = want and not held
    value = "on" if want else "off"
    # The variable is never `on` without the queue: when turning it on the
    # ruleset comes first, when turning it off the variable does, so a write
    # that fails half way leaves pull requests running the slow suites.
    if not want:
        set_queue_variable(full, value, dry)
    if want and not mine:
        body = {"name": QUEUE, "target": "branch", "enforcement": "active", "bypass_actors": [],
                "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}, "rules": [QUEUE_RULE]}
        if dry:
            print(f"  would create \"{QUEUE}\"")
        else:
            gh("api", "-X", "POST", f"repos/{full}/rulesets", "--input", "-", input_text=json.dumps(body))
            print(f"  \"{QUEUE}\" created")
    if not want:
        for r in mine:
            if dry:
                print(f"  would delete \"{QUEUE}\" ({mode}{', not allowed here' if not allowed else ''})")
            else:
                gh("api", "-X", "DELETE", f"repos/{full}/rulesets/{r['id']}")
                print(f"  deleted \"{QUEUE}\"")
    if want:
        set_queue_variable(full, value, dry)


def set_queue_variable(full, value, dry):
    """DX_MERGE_QUEUE, the shared workflows' answer to "does this repository
    have a merge queue" (#451)."""
    have = gh("api", f"repos/{full}/actions/variables/DX_MERGE_QUEUE", "--jq", ".value", check=False)
    if have.returncode != 0 or have.stdout.strip() != value:
        if dry:
            print(f"  would set DX_MERGE_QUEUE={value}")
        elif have.returncode == 0:
            gh("api", "-X", "PATCH", f"repos/{full}/actions/variables/DX_MERGE_QUEUE", "-f", f"value={value}")
            print(f"  DX_MERGE_QUEUE={value}")
        else:
            gh("api", "-X", "POST", f"repos/{full}/actions/variables", "-f", "name=DX_MERGE_QUEUE", "-f", f"value={value}")
            print(f"  DX_MERGE_QUEUE={value}")
    else:
        print(f"  DX_MERGE_QUEUE={value}, in step")


def design_systems():
    """The organisation's design systems: each directory of design-systems/
    with its tokens.json."""
    base = os.path.join(CENTRAL, "design-systems")
    return sorted(d for d in os.listdir(base) if os.path.isfile(os.path.join(base, d, "tokens.json"))) if os.path.isdir(base) else []


def design_system_problems(conf, known):
    """What is wrong with repos.yml's `design-system`, as lines."""
    mapping = conf.get("design-system") if "design-system" in conf else repos_conf.names_with(conf, "design-system")
    if not isinstance(mapping, dict):
        return ["`design-system` is a map of repository to system"]
    found = []
    for repo, system in mapping.items():
        if not re.fullmatch(r"[A-Za-z0-9._-]+", str(repo)):
            found.append(f"`design-system`: `{repo}` is not a repository's name")
        if system != "local" and system not in known:
            found.append(f"`design-system`: {repo} names `{system}`, which is neither a system of design-systems/ ({', '.join(known) or 'none'}) nor `local`")
    return found


# Dependabot: every repository's .github/dependabot.yml is written from its
# kind's template (kinds/<kind>/dependabot.yml; without one, the
# organisation's default), keeping only the ecosystems the repository has.

DEPENDABOT = ".github/dependabot.yml"
DEPENDABOT_DEFAULT = "policy/dependabot.default.yml"
ECOSYSTEM_RE = re.compile(r"""^  - package-ecosystem:\s*["']?([A-Za-z0-9_-]+)["']?\s*(#.*)?$""")
DIRECTORIES_RE = re.compile(r"^    directories:.*$")
# What at a repository's root says it has an ecosystem; github-actions always.
MANIFESTS = {"package.json": "npm", "composer.json": "composer", "Dockerfile": "docker"}
# What repos.yml `dependabot` may add to an ecosystem of a repository.
DEPENDABOT_KEYS = {"directories", "ignore"}


def dependabot_template(kind):
    """The Dependabot template of a kind, as a path from this repository's
    root: the pack's dependabot.yml, else the organisation's default."""
    if kind and re.fullmatch(r"[A-Za-z0-9_-]+", kind) and os.path.isfile(os.path.join(CENTRAL, "kinds", kind, "dependabot.yml")):
        return f"kinds/{kind}/dependabot.yml"
    return DEPENDABOT_DEFAULT


def dependabot_entries(text):
    """(head, [(ecosystem, lines)]) of a Dependabot template: everything up
    to its first entry of `updates`, then each entry with the comments right
    above it, blank lines around them left out."""
    lines = text.splitlines(keepends=True)
    heads = [i for i, l in enumerate(lines) if ECOSYSTEM_RE.match(l)]
    if not heads:
        raise ValueError("no `- package-ecosystem:` entry under `updates:`")
    starts = []
    for k, h in enumerate(heads):
        s = h
        while s > (heads[k - 1] + 1 if k else 0) and lines[s - 1].startswith("  #"):
            s -= 1
        starts.append(s)

    def trimmed(part):
        part = list(part)
        while part and not part[-1].strip():
            part.pop()
        if part and not part[-1].endswith("\n"):
            part[-1] += "\n"
        return part
    entries = [(ECOSYSTEM_RE.match(lines[h]).group(1), trimmed(lines[s:(starts[k + 1] if k + 1 < len(starts) else len(lines))]))
               for k, (h, s) in enumerate(zip(heads, starts))]
    return "".join(trimmed(lines[:starts[0]])), entries


def dependabot_ecosystems(root, extra):
    """{ecosystem: [directories]} a repository has: github-actions always,
    the others by their manifest at its root (`root`, the names there), plus
    the directories repos.yml adds (`extra`, its `dependabot` entry)."""
    found = {"github-actions": ["/"]}
    for name, eco in MANIFESTS.items():
        if name in root:
            found[eco] = ["/"]
    for eco, spec in extra.items():
        for d in (spec or {}).get("directories") or []:
            if d not in found.setdefault(eco, []):
                found[eco].append(d)
    return {eco: dirs for eco, dirs in found.items() if dirs}


def render_dependabot(template, ecosystems, extra, default_text=None):
    """The template's text with only these ecosystems' entries, each with its
    directories and the repository's `ignore` (repos.yml) added. A kind's
    template may keep fewer ecosystems than the organisation's default
    (ai-agent-plugin's: its actions only, #552): one the repository has and
    the template does not keep is left out, unless repos.yml adds to it."""
    head, entries = dependabot_entries(template)
    kept = {e for e, _ in entries}
    if default_text is None:  # the organisation's default here, unless the caller read it at a commit
        with open(os.path.join(CENTRAL, DEPENDABOT_DEFAULT), encoding="utf-8") as fh:
            default_text = fh.read()
    known = {e for e, _ in dependabot_entries(default_text)[1]}
    unknown = sorted(e for e in set(ecosystems) - kept if e not in known or e in extra)
    if unknown:
        raise ValueError(f"the template has no entry for {', '.join(unknown)}")
    blocks = []
    for eco, lines in entries:
        if eco not in ecosystems:
            continue
        lines = [f"    directories: {json.dumps(ecosystems[eco])}\n" if DIRECTORIES_RE.match(l) else l for l in lines]
        ignore = (extra.get(eco) or {}).get("ignore") or []
        if ignore:
            lines += ["    # This repository's own, from DiluxOne/.github repos.yml (`dependabot`).\n", "    ignore:\n"]
            for entry in ignore:  # block YAML, like the template around it (#1246)
                for n, (key, value) in enumerate(entry.items()):
                    lines.append(f"      {'- ' if n == 0 else '  '}{key}: {json.dumps(value)}\n")
        blocks.append("".join(lines))
    return head + "\n".join(blocks)


def dependabot_problems(conf):
    """What is wrong with repos.yml's `dependabot`, as lines."""
    mapping = conf.get("dependabot") if "dependabot" in conf else repos_conf.names_with(conf, "dependabot")
    if not isinstance(mapping, dict):
        return ["`dependabot` is a map of repository to its ecosystems"]
    known = {e for e, _ in dependabot_entries(open(os.path.join(CENTRAL, DEPENDABOT_DEFAULT), encoding="utf-8").read())[1]}
    found = []
    for repo, ecos in mapping.items():
        if not re.fullmatch(r"[A-Za-z0-9._-]+", str(repo)):
            found.append(f"`dependabot`: `{repo}` is not a repository's name")
        if not isinstance(ecos, dict):
            found.append(f"`dependabot`: {repo} is a map of ecosystem to what it adds")
            continue
        for eco, spec in ecos.items():
            if eco not in known:
                found.append(f"`dependabot`: {repo} names `{eco}`, not an ecosystem of the templates ({', '.join(sorted(known))})")
            elif not isinstance(spec, dict) or set(spec) - DEPENDABOT_KEYS:
                found.append(f"`dependabot`: {repo}'s `{eco}` may hold only {' and '.join(sorted(DEPENDABOT_KEYS))}")
            elif not all(isinstance(d, str) and d.startswith("/") for d in spec.get("directories") or []) \
                    or not all(isinstance(i, dict) and i.get("dependency-name") for i in spec.get("ignore") or []):
                found.append(f"`dependabot`: {repo}'s `{eco}`: each directory starts with `/`, each `ignore` names a `dependency-name`")
    return found


def root_names(full, default):
    """The names at a repository's root (an empty repository: none)."""
    out = gh("api", f"repos/{full}/contents/?ref={default}", check=False)
    if out.returncode != 0:
        if "404" in out.stderr:
            return set()
        raise RuntimeError(f"could not list its root: {out.stderr.strip()[:200]}")
    rows = json.loads(out.stdout or "[]")
    return {r.get("name") for r in rows if isinstance(r, dict)} if isinstance(rows, list) else set()


def dependabot_wanted(repo, conf, default):
    """(template, text): the Dependabot configuration a repository should
    carry, and the template it comes from."""
    full = f"{ORG}/{repo['name']}"
    extra = repos_conf.value(conf, repo["name"], "dependabot") or {}
    template = dependabot_template(repo_kind(full, default))
    text = open(os.path.join(CENTRAL, template), encoding="utf-8").read()
    return template, render_dependabot(text, dependabot_ecosystems(root_names(full, default), extra), extra)


# #562 C4: a repository's own commit rules that contradict the
# organisation's (org.yml `conventions-contradictions`).
CONVENTION_FILES = ("AGENTS.md", "CONTRIBUTING.md", "commitlint.config.js", "commitlint.config.cjs", "commitlint.config.mjs",
                    "commitlint.config.ts", ".commitlintrc", ".commitlintrc.json", ".commitlintrc.yml", ".commitlintrc.yaml",
                    ".commitlintrc.js", ".commitlintrc.cjs")
HOOK_DIRS = (".githooks", ".husky")
PROSE = ("AGENTS.md", "CONTRIBUTING.md")
COMMIT_WORDS = re.compile(r"(?i)commit|trailer|co-author|assisted|generated|footer")
NEGATION = re.compile(r"(?i)\b(never|not|no longer|instead of|don't|do not)\b")


def contradictions(texts, rules):
    """The drift lines of a repository's commit rules (`texts`, {path:
    text}: its hooks, commitlint configuration, AGENTS.md, CONTRIBUTING.md)
    that match a rule of org.yml `conventions-contradictions`: in the prose,
    only the lines that speak of commits or trailers, the dx:org block aside;
    a line that says "never" or "not" before it is no contradiction. Pure."""
    out = []
    for path, text in sorted(texts.items()):
        if os.path.basename(path) == "AGENTS.md" and START in text and END in text and text.index(START) < text.index(END):
            a, b = text.index(START), text.index(END) + len(END)
            text = text[:a] + "\n" * text[a:b].count("\n") + text[b:]
        for n, line in enumerate(text.splitlines(), 1):
            if os.path.basename(path) in PROSE and not COMMIT_WORDS.search(line):
                continue
            for rule in rules:
                m = re.search(str(rule.get("pattern") or "(?!)"), line)
                if m and not NEGATION.search(line[:m.start()]):
                    out.append(f"its `{path}` asks for {rule.get('says')} (line {n}): a commit rule that contradicts the organisation's (org.yml `conventions-contradictions`)")
                    break
    return out


def conventions_texts(full, default):
    """{path: text} of a repository's own commit rules on its default
    branch: those of CONVENTION_FILES at its root and the commit-msg hooks
    of HOOK_DIRS."""
    names = root_names(full, default)

    def read(path):
        out = gh("api", f"repos/{full}/contents/{path}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
        if out.returncode != 0 and "404" not in out.stderr:
            raise RuntimeError(f"could not read {path}: {out.stderr.strip()[:200]}")
        return out.stdout if out.returncode == 0 else None
    paths = [n for n in CONVENTION_FILES if n in names]
    for d in HOOK_DIRS:
        if d in names:
            listing = gh("api", f"repos/{full}/contents/{d}?ref={default}", check=False)
            rows = json.loads(listing.stdout or "[]") if listing.returncode == 0 else []
            paths += [r["path"] for r in rows if isinstance(r, dict) and "commit-msg" in str(r.get("name"))]
    texts = {p: read(p) for p in paths}
    return {p: t for p, t in texts.items() if t is not None}


def org_drift(conf):
    """What differs in the organisation itself, as lines: an org ruleset
    still naming its repositories, a code security configuration missing."""
    found = []
    rulesets = org_rulesets() or []
    for r in rulesets:
        if r.get("name") in ORG_RULESET_NAMES and not by_property(r):
            found.append(f"the ruleset \"{r['name']}\" names its repositories instead of covering those with `{ADOPTED}=true` (`sync-repos.py rulesets`)")
    # The required workflow, out of the test repository (#748): the major
    # is asked of GitHub only when there is a ruleset to hold it against.
    if rulesets:
        found += required_drift(rulesets, current_major())
    # The test repository and the test identity (#563).
    packs = {k: pack_of(k) for k in os.listdir(os.path.join(HERE, "..", "kinds")) if os.path.isfile(os.path.join(HERE, "..", "kinds", k, "pack.yml"))}
    login = org.test_identity()
    names = sorted(((conf or {}).get("repos") or {}))
    found += test_repo_drift(conf, org.CATALOGS, packs, login, test_identity_permissions(names, login) if login else {})
    found += org_drift_security(conf)
    found += environments_drift(environments_conf(org.load()))
    found += tag_bypass_drift(central_rulesets(), release_app_id())
    return found


# The environments of the central repository that hold a key (#1529):
# org.yml `environments`, each limited to its branches and tags by custom
# deployment policies and never bypassed by an admin. A key lives only
# where main opens it, so a pull request's code, or a run from any other
# branch or from a tag, never reaches it: a tag's run takes its workflows
# from the tag's commit, which whoever may create the tag chose.
def _raises(fn):
    try:
        fn()
    except (ValueError, TypeError):
        return True
    return False


def environments_conf(conf):
    """org.yml `environments` as {name: {branches, tags}}. Raises on one
    that names no branch (any branch could deploy), opens to a tag (a tag's
    run takes its workflows from the tag's commit) or asks for an admin
    bypass: the sync never writes any of them."""
    out = {}
    for name, spec in sorted(((conf or {}).get("environments") or {}).items()):
        spec = spec or {}
        if spec.get("admin-bypass"):
            raise ValueError(f"org.yml environments.{name}: an admin may never bypass it (#1529)")
        branches = [str(b) for b in spec.get("branches") or []]
        tags = [str(t) for t in spec.get("tags") or []]
        if tags:
            raise ValueError(f"org.yml environments.{name}: a tag's run takes its workflows from the tag's commit, so no tag may open a key's environment (#1529)")
        if not branches:
            raise ValueError(f"org.yml environments.{name}: no branch, so any branch could deploy to it (#1529)")
        out[str(name)] = {"branches": branches, "tags": tags}
    return out


def environment_body(spec):
    """The environment's PUT body: custom policies alone, no admin bypass."""
    return {"can_admins_bypass": False, "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}


def wanted_policies(spec):
    return {(b, "branch") for b in spec.get("branches") or []} | {(t, "tag") for t in spec.get("tags") or []}


def environment_drift(name, spec, got, policies):
    """What differs between the environment GitHub holds (`got`, its GET, None
    when it has none; `policies`, its deployment branch policies) and the
    data, as lines. Pure."""
    fix = "(`sync-repos.py environments`)"
    if got is None:
        return [f"the environment `{name}` of {org.CENTRAL} does not exist {fix}"]
    found = []
    if got.get("can_admins_bypass", True):
        found.append(f"the environment `{name}` lets an admin bypass it {fix}")
    policy = got.get("deployment_branch_policy") or {}
    if not policy.get("custom_branch_policies") or policy.get("protected_branches"):
        found.append(f"the environment `{name}` is not limited to its branches and tags, {', '.join(sorted(p for p, _ in wanted_policies(spec)))} {fix}")
        return found
    have = {(p.get("name"), p.get("type") or "branch") for p in policies or []}
    want = wanted_policies(spec)
    for pat, kind in sorted(have - want):
        found.append(f"the environment `{name}` may be deployed to from the {kind} `{pat}`, which org.yml does not name {fix}")
    for pat, kind in sorted(want - have):
        found.append(f"the environment `{name}` lacks its {kind} `{pat}` {fix}")
    return found


def environment_policies(full, name, run=None):
    run = run or gh
    out = run("api", f"repos/{full}/environments/{name}/deployment-branch-policies?per_page=100", check=False)
    if out.returncode != 0:
        return []
    return (json.loads(out.stdout or "{}") or {}).get("branch_policies") or []


def sync_environments(envs, dry, run=None, repo=None):
    """Each environment of org.yml `environments` in the central repository,
    as the data says (#1529): no admin bypass, custom policies alone, its
    branches and tags added and any other policy deleted."""
    run = run or gh
    full = repo or org.CENTRAL
    for name, spec in sorted(envs.items()):
        if dry:
            print(f"  would set the environment `{name}` of {full}: no admin bypass, {', '.join(sorted(p for p, _ in wanted_policies(spec)))} alone")
            continue
        run("api", "-X", "PUT", f"repos/{full}/environments/{name}", "--input", "-", input_text=json.dumps(environment_body(spec)))
        have = environment_policies(full, name, run)
        want = wanted_policies(spec)
        for p in have:
            if (p.get("name"), p.get("type") or "branch") not in want:
                run("api", "-X", "DELETE", f"repos/{full}/environments/{name}/deployment-branch-policies/{p['id']}")
        known = {(p.get("name"), p.get("type") or "branch") for p in have}
        for pat, kind in sorted(want - known):
            run("api", "-X", "POST", f"repos/{full}/environments/{name}/deployment-branch-policies", "--input", "-",
                input_text=json.dumps({"name": pat, "type": kind}))
        print(f"  the environment `{name}`: no admin bypass, {', '.join(sorted(p for p, _ in want))} alone")


def environments_drift(envs, run=None):
    """environment_drift of each, read from GitHub."""
    run = run or gh
    found = []
    for name, spec in sorted(envs.items()):
        out = run("api", f"repos/{org.CENTRAL}/environments/{name}", check=False)
        got = json.loads(out.stdout or "{}") if out.returncode == 0 else None
        found += environment_drift(name, spec, got, environment_policies(org.CENTRAL, name, run) if got else [])
    return found


def identity(role, conf=None):
    """org.yml `identities.<role>` (#1529): the App of the role and its
    environment; {} when org.yml names none."""
    return dict(((conf if conf is not None else org.load()).get("identities") or {}).get(role) or {})


# The engine's moving tags (#1529): `vN` and `vN-next`, whichever the major.
ENGINE_TAG_PROBES = [f"refs/tags/v{n}{s}" for n in range(1, 100) for s in ("", "-next")]


def _ref_matches(pattern, ref):
    return pattern in ("~ALL",) or fnmatch.fnmatchcase(ref, pattern)


def covers_engine_tags(ruleset):
    """Whether a tag ruleset covers the engine's moving tags. Pure."""
    if ruleset.get("target") != "tag":
        return False
    cond = (ruleset.get("conditions") or {}).get("ref_name") or {}
    inc, exc = cond.get("include") or [], cond.get("exclude") or []
    return any(any(_ref_matches(p, ref) for p in inc) and not any(_ref_matches(p, ref) for p in exc) for ref in ENGINE_TAG_PROBES)


def engine_tag_bypass(ruleset, release_id):
    """The bypass list a ruleset on the engine's tags should hold (#1529):
    dilux-release's App in it; in the central repository's own ruleset, no
    other App (dilux-bot leaves). An organisation's keeps its other Apps,
    the products' releases (a follow-up). Pure."""
    own = ruleset.get("source_type") != "Organization"
    kept = [a for a in ruleset.get("bypass_actors") or []
            if not (a.get("actor_type") == "Integration" and (own or a.get("actor_id") == release_id))]
    return kept + [{"actor_id": release_id, "actor_type": "Integration", "bypass_mode": "always"}]


def _bypass_key(actors):
    return sorted((a.get("actor_type"), a.get("actor_id"), a.get("bypass_mode")) for a in actors or [])


def tag_bypass_drift(rulesets, release_id):
    """Of the rulesets that apply to the central repository, those on the
    engine's moving tags whose bypass differs from engine_tag_bypass, as
    lines; and none of the repository's own on them. Pure."""
    app = identity("release").get("app") or "the release App"
    fix = "(`sync-repos.py tag-bypass`)"
    found, own = [], False
    for r in rulesets:
        if not covers_engine_tags(r):
            continue
        own = own or r.get("source_type") != "Organization"
        actors = r.get("bypass_actors") or []
        if _bypass_key(actors) == _bypass_key(engine_tag_bypass(r, release_id)):
            continue
        others = [str(a.get("actor_id")) for a in actors if a.get("actor_type") == "Integration" and a.get("actor_id") != release_id]
        if r.get("source_type") != "Organization" and others:
            found.append(f"the ruleset \"{r.get('name')}\" on the engine's tags lets the App {', '.join(others)} bypass it: only {app} moves them {fix}")
        if not any(a.get("actor_type") == "Integration" and a.get("actor_id") == release_id for a in actors):
            found.append(f"the ruleset \"{r.get('name')}\" on the engine's tags does not let {app} bypass it, so the release cannot move them {fix}")
    if not own:
        found.append(f"{org.CENTRAL} has no tag ruleset of its own on the engine's tags (`vN`, `vN-next`): the writing App (org.yml `bot`) is not refused there; create one, which `sync-repos.py tag-bypass` then keeps")
    return found


def release_app_id(run=None):
    """dilux-release's App id, from org.yml `identities.release.id`, else GitHub."""
    rel = identity("release")
    if rel.get("id"):
        return int(rel["id"])
    if not rel.get("app"):
        raise ValueError("org.yml names no `identities.release.app` (#1529)")
    out = (run or gh)("api", f"apps/{rel['app']}", "--jq", ".id")
    return int(out.stdout.strip())


def central_rulesets():
    """Every ruleset that applies to the central repository: its own and
    the organisation's."""
    return rulesets(org.CENTRAL) + [r for r in (org_rulesets() or []) if r.get("target") == "tag"]


def sync_tag_bypass(dry, run=None, every=None, release_id=None):
    """Each ruleset on the engine's moving tags written with
    engine_tag_bypass (#1529)."""
    run = run or gh
    release_id = release_id or release_app_id(run)
    for r in every if every is not None else central_rulesets():
        if not covers_engine_tags(r):
            continue
        want = engine_tag_bypass(r, release_id)
        if _bypass_key(want) == _bypass_key(r.get("bypass_actors")):
            continue
        where = f"orgs/{ORG}" if r.get("source_type") == "Organization" else f"repos/{org.CENTRAL}"
        if dry:
            print(f"  would let only dilux-release's App ({release_id}) bypass \"{r['name']}\" among Apps")
            continue
        run("api", "-X", "PUT", f"{where}/rulesets/{r['id']}", "--input", "-", input_text=json.dumps(dict(writable(r), bypass_actors=want)))
        print(f"  \"{r['name']}\": dilux-release's App ({release_id}) bypasses it")


def org_drift_security(conf):
    """The organisation's code security configurations repos.yml names that
    it lacks, every name the mapping gives, and each named one that is not
    the default for new repositories of its visibility, as lines (#603)."""
    found, wanted = [], {}
    for visibility in ("PUBLIC", "PRIVATE"):
        try:
            got = security_configuration(conf, visibility)
        except ValueError as exc:
            line = f"{exc}: secret scanning and push protection are the configuration's, which GitHub may hold at the enterprise level only (HTTP 422 on a repository), out of the sync's reach: the maintainer sets it once there"
            if line not in found:
                found.append(line)
            continue
        if got is not None:
            wanted[got[0]] = got[1:]
    if wanted:
        defaults = configuration_defaults()
        for cid, (name, scope) in wanted.items():
            if defaults.get(cid) != scope:
                found.append(f"the code security configuration `{name}` is the default for new repositories `{defaults.get(cid) or 'none'}`, not `{scope}` (`sync-repos.py security`)")
    return found


def pack_of(kind, root=os.path.join(HERE, "..")):
    path = os.path.join(root, "kinds", kind, "pack.yml")
    return (org.load(path) if os.path.exists(path) else {}) or {}


def test_repo_drift(conf, catalogs, packs, login, permissions):
    """#563: what makes the test repository other than a test, as lines.
    A repository of kind `engine-test` that is also of a kind that
    publishes (any whose pack does not say `publishes: never`) or is a
    catalog of org.yml `catalogs`; and the test identity (`login`) with
    more than read on any repository of another kind (`permissions`, the
    repository's name to its permission for that login): it may accept
    there only. With no `login` (DX_TEST_LOGIN unset, #739) and a test
    repository, it says the test identity is unknown, so the check of its
    permissions is not skipped in silence. Pure."""
    found = []
    tests = set()
    for name, entry in sorted(((conf or {}).get("repos") or {}).items()):
        kinds = [k.get("kind") for k in (entry or {}).get("kinds") or [] if isinstance(k, dict)]
        if org.TEST_KIND not in kinds:
            continue
        tests.add(name)
        products = [k for k in kinds if k != org.TEST_KIND and (packs.get(k) or {}).get("publishes") != "never"]
        if products:
            found.append(f"{name} is of kind `{org.TEST_KIND}` and also of {', '.join(f'`{k}`' for k in products)}: the test repository is no product (repos.yml)")
        if name in set((catalogs or {}).values()):
            found.append(f"{name} is of kind `{org.TEST_KIND}` and a catalog in org.yml `catalogs`: the test repository publishes nothing")
    if tests and not login:
        found.append("the test identity is unknown: DX_TEST_LOGIN, its token's owner as the release lane reads it (`org.py test-identity --from-token`), is unset, so where it has more than read is not checked")
    for name, level in sorted((permissions or {}).items()):
        if name not in tests and level in ("write", "maintain", "admin", "triage"):
            found.append(f"the test identity {login} has `{level}` on {name}: it may accept only in the test repository; take it back to read")
    return found


def test_identity_permissions(names, login):
    """The test identity's permission on each repository, from GitHub."""
    out = {}
    for name in names:
        got = gh("api", f"repos/{ORG}/{name}/collaborators/{login}/permission", "--jq", ".role_name // .permission", check=False)
        out[name] = (got.stdout or "").strip() if got.returncode == 0 else "none"
    return out


def adoption_drift(repo, conf):
    """#562: an adopted repository's property, code security configuration
    and Project, as lines; nothing for one repos.yml does not list."""
    full = f"{ORG}/{repo['name']}"
    if listed(repo["name"]) is None:
        return []
    found = []
    values = property_values({repo["name"]})
    # A token that cannot read the values says nothing about them: not drift.
    value = None if values is None else values.get(repo["name"])
    if values is not None and value != "true":
        found.append(f"its custom property `{ADOPTED}` is `{value or 'unset'}`, not `true`: the organisation's rulesets do not cover it (`sync-repos.py rulesets`)")
    try:
        # A private repository with no private configuration is in step (#603).
        got = security_configuration(conf, repo.get("visibility"))
        if got is not None and attached_configuration(full) != got[0]:
            found.append(f"the code security configuration `{got[1]}` is not attached (`sync-repos.py security`)")
    except ValueError:
        pass  # said once, for the organisation
    if repos_conf.value(conf, repo["name"], "project") is None:
        found.append("repos.yml gives it no `project`: its accepted issues land on no Project")
    return found


def drift(repo, conf, labels, block, current=0):
    """What differs in a repository from what this repository keeps, as lines."""
    full = f"{ORG}/{repo['name']}"
    found = []
    default = (repo.get("defaultBranchRef") or {}).get("name") or "main"
    # What it is lives in repos.yml (#191): a repository missing there is new,
    # and its own review policy may not say another kind.
    entry = listed(repo["name"])
    seen, proposal = [], ""
    if entry is None or not entry.get("kinds"):
        # What it looks like, from the packs (scripts/detect.py): a proposal.
        try:
            seen = detected(full, default)
            proposal = f"; detection proposes {', '.join(seen)}" if seen else "; detection recognises no kind"
        except RuntimeError as exc:
            proposal = f"; detection failed ({str(exc)[:120]})"
    text = ""
    if entry is None:
        found.append(f"is not in repos.yml `repos:`: add it with its kinds, paths and roles (an empty list leaves it unclassified){proposal}")
    else:
        if not entry.get("kinds") and seen:
            found.append(f"is unclassified in repos.yml{proposal}")
        kinds = [k.get("kind") for k in entry.get("kinds") or []]
        text = policy_text_of(full, default)
        own = policy_kind(text)
        if own and own not in kinds:
            found.append(f"its .github/review-policy.yml says `kind: {own}`, but repos.yml gives it {', '.join(kinds) or 'no kind'}: "
                         "the kind is declared in repos.yml only (#562), so the sync reads none from it; set it there and drop it here")
    # #377: how its bugs are reproduced, said when it declares nothing.
    policy = parse_yaml(text) if text else {}
    policy = policy if isinstance(policy, dict) else {}

    def propose():
        def run(*args):
            out = gh(*args, check=False)
            return out.returncode, out.stdout, out.stderr
        try:
            return _script("detect", "detect.py").remote_way(full, default, run)
        except RuntimeError as exc:  # what it proposes is a help, not the finding
            print(f"::warning::{full}: no stack proposal ({str(exc)[:120]})", file=sys.stderr)
            return None
    # One repos.yml does not list is said above; its way, once it is.
    gap = repro_gap(conf, repo["name"], policy, propose) if entry is not None else None
    if gap:
        found.append(gap)
    # #734: where its tests are, for the "Test first" check.
    gap = test_first_gap(conf, repo["name"], policy) if entry is not None else None
    if gap:
        found.append(gap)
    # #479: the one check before a pull request, `make pre-pr`.
    if entry is not None and repos_conf.value(conf, repo["name"], "pre-pr") is not False:
        have_makefile = makefile_of(full, default)
        gap = pre_pr_gap(conf, repo["name"], have_makefile)
        if gap:
            found.append(gap)
        pre_pr = _script("pre_pr", "pre-pr.py")
        # #1068: a tool's image of its own, not tools/versions.yml's version.
        found.extend(pre_pr.tool_drift(have_makefile))
        # #1203: less the steps its review policy says it runs itself.
        try:
            fragment = pre_pr.render_kind(repo_kind(full, default), own=pre_pr.own_steps(policy))
        except ValueError as e:
            found.append(f"its .github/review-policy.yml `pre-pr-own` is refused: {e}")
            fragment = None
        if fragment is not None:
            out = gh("api", f"repos/{full}/contents/{pre_pr.FRAGMENT}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
            if out.returncode != 0 and "404" not in out.stderr:
                raise RuntimeError(f"could not read {pre_pr.FRAGMENT}: {out.stderr.strip()[:200]}")
            if out.returncode != 0 or out.stdout != fragment:
                found.append(f"`{pre_pr.FRAGMENT}` {'is missing' if out.returncode != 0 else 'differs'}: it is its kind's `pre-pr-make`, the `make pre-pr` its Makefile includes (`sync-repos.py pre-pr`)")
    # #1809: its merge queue and the checks its entry names, from the rules
    # of its default branch, which the token reads even where the
    # organisation's rulesets answer it HTTP 403 (below).
    found += branch_drift(repo, conf, default)
    if current:
        files = workflow_files(full)
        texts = list(files.values())
        old = old_versions(texts, current)
        adopted = any(CALLS_RE.search(t) for t in texts)
        if not adopted and repo["name"] not in (conf.get("no-workflows") or []):
            found.append("calls none of the shared workflows (docs/adopting.md)")
        if old:
            movable = set((conf.get("callers") or {}).get("migrates-from") or [])
            how = "`sync-repos.py callers` moves it (#320)" if set(old) <= movable else "docs/migrating.md"
            found.append(f"calls the shared workflows at {', '.join('@v' + str(v) for v in old)}; the current is @v{current} ({how})")
        elif adopted:
            # At an older major the migration rewrites every caller; compared
            # once it is on the current one.
            try:
                central = repo["name"] == ".github"
                kind = repo_kind(full, default)
                drifted = callers_drift(files, conf, central, default=default or "main", kind=kind)
                if not central:
                    # A caller it lacks is listed as `callers` adds it, from
                    # the same rule (new_callers(), #671), once; one whose
                    # file name a workflow of its own takes, which `callers`
                    # does not write, is still listed here.
                    drifted = [d for d in drifted if d[1] or f".github/workflows/{d[0]}" in files]
                    found += [f"lacks `{p}` (workflow-templates/{os.path.basename(p)}): `sync-repos.py callers` adds it"
                              for p in new_callers(files, conf, kind, default or "main", name=repo["name"],
                                                   root=root_of(full, default or "main") if kind_battery(kind) else None)]
                found += caller_lines(drifted, central)
                if not central:
                    # #1445: a canary's callers at `@vN-canary` (once a
                    # release made it), any other's at `@vN`.
                    canary = repo["name"] in repos_conf.canaries(conf)
                    try:
                        found += canary_lines(files, canary and canary_tag_ready(current))
                    except RuntimeError as exc:
                        found.append(f"its callers' engine ref could not be checked: {exc}")
                found += placeholder_lines(files, conf, repo["name"], central, kind=kind)
            except ValueError as exc:  # a workflow that does not parse is reported, not skipped
                found.append(f"its workflow callers could not be compared: {str(exc)[:200]}")
        for w, r in pinned_calls(texts):
            found.append(f"calls `{w}` at `@{r}` instead of `@v{current}`: nothing is pinned to a commit in any repository (docs/workflows.md, #136)")
        # #1809: the most jobs one of its workflow runs may have at once.
        limit = job_limit(repo["name"], conf, sys.modules["org"].load())
        if limit:
            found += job_lines(files, workflow_reader(files), limit)
        # Said, never guessed: a ruleset that cannot be read is reported as
        # such, not as nothing to report.
        try:
            mine = rulesets(full)
            org = org_rulesets()
        except RuntimeError as exc:
            found.append(f"its rulesets could not be checked: {exc}")
            mine, org = None, []
        wanted, verdict = required_checks_of(repo["name"]), required_verdict(repo["name"])
        if mine is not None and wanted and required_checks_drift(next((r for r in mine if r.get("name") == OWN), None), wanted, verdict):
            also = f", and {verdict['context']} from the App {verdict['integration_id']} alone (org.yml `identities.gate`, #1529)" if verdict else ""
            found.append(f"its \"{OWN}\" ruleset does not require exactly {', '.join(wanted)}{also} (repos.yml `required-checks`, `sync-repos.py own-checks`)")
        elif mine is not None and own_checks_spec(full, default, texts) and not any(r.get("name") == OWN for r in mine):
            found.append(f"no \"{OWN}\" ruleset: nothing requires its own jobs' checks (`sync-repos.py own-checks`)")
        elif mine is not None and not wanted and own_checks_spec(full, default, texts):
            # #1517: its integration jobs, which G7 counts, required on main.
            lacking = integration_checks_missing(mine, texts)
            if lacking:
                found.append(f"its \"{OWN}\" ruleset does not require {', '.join(lacking)}: a criterion its integration tests prove "
                             "meets G7 only by \"Test first\", in a `fix` or `feat` (`sync-repos.py own-checks` adds them)")
        for _, rname in superseded(repo["name"], mine or [], org, pipeline_jobs()):
            found.append(f"the ruleset \"{rname}\" is covered by the organisation's (`sync-repos.py own-checks` deletes it)")
        # #562 C3: a merge queue it is to have waits for every check its
        # rules require to run on merge_group.
        if mine is not None and queue_wanted(repo, conf):
            try:
                found += queue_lines(blockers_of(repo, files, mine))
            except (RuntimeError, ValueError) as exc:
                found.append(f"the checks its merge queue waits for could not be read: {str(exc)[:160]}")
    have = {l["name"]: l for l in json.loads(gh("label", "list", "--repo", full, "--limit", "1000", "--json", "name,color,description").stdout)}
    for label in labels_for(repo, labels):
        name = str(label["name"])
        mine = have.get(name)
        if mine is None:
            found.append(f"label `{name}` is missing")
        elif mine["color"].upper() != str(label["color"]).upper() or (mine.get("description") or "") != str(label.get("description", "")):
            found.append(f"label `{name}` has another colour or description")
    found += retired_drift(sorted(have), read_labels()["retired"])
    data = json.loads(gh("api", f"repos/{full}").stdout)
    for key, value in (conf.get("settings") or {}).items():
        # A token that cannot see a setting says nothing about it: not drift.
        if key in data and data[key] != value:
            found.append(f"setting `{key}` is `{data[key]}`, not `{value}`")
    for path, content in repos_conf.files_of(conf, repo["name"]).items():
        out = gh("api", f"repos/{full}/contents/{path}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
        if out.returncode != 0 and "404" not in out.stderr:
            raise RuntimeError(f"could not read {path}: {out.stderr.strip()[:200]}")
        if out.returncode != 0:
            found.append(f"`{path}` is missing")
        elif out.stdout != content:
            found.append(f"`{path}` differs")
    template, dependabot = dependabot_wanted(repo, conf, default)
    out = gh("api", f"repos/{full}/contents/{DEPENDABOT}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
    if out.returncode != 0 and "404" not in out.stderr:
        raise RuntimeError(f"could not read {DEPENDABOT}: {out.stderr.strip()[:200]}")
    if out.returncode != 0:
        found.append(f"`{DEPENDABOT}` is missing (its template: `{template}`; `sync-repos.py dependabot`)")
    elif out.stdout != dependabot:
        found.append(f"`{DEPENDABOT}` differs from its template, `{template}` (`sync-repos.py dependabot`)")
    out = gh("api", f"repos/{full}/actions/permissions/fork-pr-contributor-approval", "--jq", ".approval_policy", check=False)
    line = fork_approval_drift(repo.get("visibility") == "PUBLIC", conf.get("security") or {}, out.stdout.strip() if out.returncode == 0 else None)
    if line:
        found.append(line)
    if (conf.get("security") or {}).get("automated_security_fixes"):
        out = gh("api", f"repos/{full}/automated-security-fixes", check=False)
        # Said only when GitHub answers that they are off.
        if out.returncode == 0 and json.loads(out.stdout or "{}").get("enabled") is False:
            found.append("Dependabot security updates are off (`sync-repos.py settings`)")
    out = gh("api", f"repos/{full}/contents/AGENTS.md?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
    if out.returncode == 0:
        try:
            if with_block(out.stdout, block) != out.stdout:
                found.append("`AGENTS.md` does not carry the organisation's current block")
        except ValueError:
            found.append("`AGENTS.md` has a broken dx:org block")
    else:
        found.append("no `AGENTS.md`")
    system = repos_conf.value(conf, repo["name"], "design-system")
    if system == "local":
        out = gh("api", f"repos/{full}/contents/docs/design-system/README.md?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
        if out.returncode != 0 and "404" not in out.stderr:
            raise RuntimeError(f"could not read docs/design-system/README.md: {out.stderr.strip()[:200]}")
        if out.returncode != 0:
            found.append("its design system is `local` (repos.yml), but it has no `docs/design-system/README.md`")
    elif system is not None and system not in design_systems():
        found.append(f"its design system `{system}` (repos.yml) is not one of design-systems/")
    found += adoption_drift(repo, conf)
    if listed(repo["name"]) is not None:
        found += contradictions(conventions_texts(full, default), sys.modules["org"].load().get("conventions-contradictions") or [])
    found += coherence_drift(repo, conf, block)
    return found


def coherence_drift(repo, conf, block):
    """#1303: what the coherence check (scripts/agent-instructions.py) finds
    on a repository's default branch, read through the API: its instruction
    files that contradict the organisation's block, and a CLAUDE.md missing
    or not pointing to AGENTS.md (an AGENTS.md without the block the drift
    says already). Nothing for a repository agents do not work in."""
    coherence = _script("agent_instructions", "agent-instructions.py")
    if not coherence.agents_work_in(conf, repo["name"]):
        return []
    full = f"{ORG}/{repo['name']}"
    default = (repo.get("defaultBranchRef") or {}).get("name") or "main"
    out = gh("api", f"repos/{full}/git/trees/{default}?recursive=1", check=False)
    if out.returncode != 0 and "404" not in out.stderr and "409" not in out.stderr:
        raise RuntimeError(f"could not list its files: {out.stderr.strip()[:200]}")
    tree = (json.loads(out.stdout or "{}") or {}).get("tree") or [] if out.returncode == 0 else []
    paths = [t.get("path") for t in tree if isinstance(t, dict) and t.get("type") == "blob" and str(t.get("path", "")).endswith(".md")]

    def read(path):
        got = gh("api", f"repos/{full}/contents/{path}?ref={default}", "-H", "Accept: application/vnd.github.raw", check=False)
        if got.returncode == 0:
            return got.stdout
        if "404" in got.stderr or "Not Found" in got.stderr:
            return None
        raise RuntimeError(f"could not read {path}: {got.stderr.strip()[:200]}")
    texts = coherence.gather(paths, read, f"https://github.com/{ORG}/{repo['name']}/blob/")
    rules = coherence.rules_of(sys.modules["org"].load())
    lines = [coherence.message(f) for f in coherence.contradictions(texts, rules)]
    lines = [line for line in coherence.required_files(read, block) if line.startswith("CLAUDE.md:")] + lines
    return [f"its instructions: {line} (scripts/agent-instructions.py)" for line in lines]


def signed_test(check):
    """#327: a person's run writes signed git commits; the bot's, the API."""
    check("#327: in Actions (dilux-bot) the contents API writes, run by a person git does",
          (by_git({"GITHUB_ACTIONS": "true"}), by_git({})) == (False, True), "")
    ran = []

    exists, same = [False], [False]

    def fake_git(*args, cwd=None):
        ran.append(args)
        if args[:1] == ("ls-remote",):
            return "abc\trefs/heads/ci/7-x\n" if exists[0] else ""
        if args[:1] == ("status",):
            return "" if same[0] else " M x\n"
        return ""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        git_branch("o/r", "main", "ci/7-x", {".github/workflows/a.yml": "A\n", "b.txt": "B\n"}, "ci: keep {} in step", fake_git, d)
    commits = [a for a in ran if a[:1] == ("commit",)]
    check("#327: one signed commit per file, then one push of the branch",
          (len(commits), all("-S" in a for a in commits), [a for a in ran if a[:1] == ("push",)]) == (2, True, [("push", "-q", "origin", "HEAD:refs/heads/ci/7-x")]), ran)
    ran.clear()
    exists[0], same[0] = True, True
    with tempfile.TemporaryDirectory() as d:
        git_branch("o/r", "main", "ci/7-x", {"b.txt": "B\n"}, "ci: keep {} in step", fake_git, d)
    check("#327: a branch an earlier run left is built on, and a file already so there is not committed again",
          (("checkout", "-q", "-B", "ci/7-x", "FETCH_HEAD") in ran, [a for a in ran if a[:1] == ("commit",)]) == (True, []), ran)


def permissions_test(check):
    """#329: a caller's top-level permissions against its template's."""
    tpl = open(os.path.join(TEMPLATES, "release-wp.yml"), encoding="utf-8").read()
    old = ("name: Release\non:\n  push:\n    branches: [main]\n\npermissions:\n  contents: write\n"
           "  pull-requests: read # mine\n  statuses: read\n\njobs:\n  release:\n    uses: x\n")
    check("#329 permissions: the ones a caller lacks are found", permission_gaps(parse_yaml(old), parse_yaml(tpl)) == ["issues", "actions"],
          permission_gaps(parse_yaml(old), parse_yaml(tpl)))
    new = with_permissions(old, tpl)
    got = (parse_yaml(new) or {}).get("permissions") or {}
    check("#329 permissions: added from the template with its comments, the caller's own kept, nothing else touched",
          got == {"contents": "write", "pull-requests": "read", "statuses": "read", "issues": "read", "actions": "read"}
          and "  pull-requests: read # mine\n" in new and "  issues: read # the release issue" in new and new.endswith("jobs:\n  release:\n    uses: x\n"), new)
    check("#329 permissions: a caller in step is left as it is", with_permissions(new, tpl) == new, "")
    readall = old.replace("permissions:\n  contents: write\n  pull-requests: read # mine\n  statuses: read\n", "permissions: read-all\n")
    check("#329 permissions: one written its own way (read-all) is the caller's, left as it is", with_permissions(readall, tpl) == readall, "")


def triggers_test(check):
    """#324: a caller's triggers against its template's."""
    tpl = open(os.path.join(TEMPLATES, "release-wp.yml"), encoding="utf-8").read()
    old_on = "on:\n  push:\n    branches: [main]\n    # X.Y.Z tags only.\n    tags: ['[0-9]+.[0-9]+.[0-9]+']\n"
    caller = "name: Release\n\n" + old_on + "\n# Mine: this header stays.\n\npermissions:\n  contents: read\n\njobs:\n  release:\n    uses: x\n"
    missing, extra, _ = trigger_gaps(triggers(parse_yaml(caller)), triggers(parse_yaml(tpl)), "main")
    check("#324 triggers: the ones a caller lacks are found, its own extra none",
          extra == [] and any("security/" in m for m in missing) and any("`release`" in m for m in missing) and any("`workflow_dispatch`" in m for m in missing), (missing, extra))
    new = with_triggers(caller, tpl, "main")
    got = triggers(parse_yaml(new or ""))
    check("#324 triggers: written from the template, its default branch for $default-branch, the rest of the head kept",
          new is not None and "$default-branch" not in new and got.get("push", {}).get("branches") == ["main", "security/[0-9]+.[0-9]+.[0-9]+"]
          and "release" in got and "# Mine: this header stays." in new and new.startswith("name: Release\n") and "jobs:\n  release:\n    uses: x\n" in new, new)
    check("#324 triggers: a caller already in step is left as it is", with_triggers(new or "", tpl, "main") == new, new)
    trunk = caller.replace("branches: [main]", "branches: [trunk]")
    check("#324 triggers: the repository's default branch, not main", "branches: [trunk, " in (with_triggers(trunk, tpl, "trunk") or ""), with_triggers(trunk, tpl, "trunk"))
    own = caller.replace("    tags:", "    paths: ['src/**']\n    tags:")
    m2, e2, _ = trigger_gaps(triggers(parse_yaml(own)), triggers(parse_yaml(tpl)), "main")
    check("#324 triggers: a trigger of the repository's own the template lacks stops the rewrite, and is said",
          (with_triggers(own, tpl, "main"), bool(e2)) == (None, True), e2)
    cron = lambda c: {"schedule": [{"cron": c}]}
    mine_cron = "on:\n  schedule:\n    - cron: '0 1 * * *'\n  push:\n    branches: [main]\njobs:\n  x:\n    uses: y\n"
    their_cron = "on:\n  schedule:\n    - cron: '0 2 * * *'\n  push:\n    branches: [$default-branch]\njobs:\n  x:\n    uses: y\n"
    check("#324 triggers: a schedule of its own is the repository's: no drift, kept when nothing else is missing, never overwritten",
          (trigger_gaps(cron("0 1 * * *"), cron("0 2 * * *"), "main")[:2], with_triggers(mine_cron, their_cron, "main") == mine_cron,
           with_triggers(mine_cron, their_cron.replace("  push:", "  release:\n    types: [published]\n  push:"), "main")) == (([], []), True, None),
          trigger_gaps(cron("0 1 * * *"), cron("0 2 * * *"), "main"))
    weekly = "on:\n  schedule:\n    - cron: '17 6 * * 1'\n  push:\n    branches: [main]\njobs:\n  x:\n    uses: y\n"
    nightly = "on:\n  schedule:\n    - cron: '17 6 * * *'\n  push:\n    branches: [$default-branch]\njobs:\n  x:\n    uses: y\n"
    old = RETIRED_TRIGGERS["plugin-checks-wp.yml"]
    check("#1146 triggers: the template's old weekly schedule is drift, rewritten to its nightly one",
          (bool(trigger_gaps(triggers(parse_yaml(weekly)), triggers(parse_yaml(nightly)), "main", old)[0]),
           triggers(parse_yaml(with_triggers(weekly, nightly, "main", old) or "")).get("schedule")),
          (True, [{"cron": "17 6 * * *"}]))
    check("#1146 triggers: any other schedule stays the repository's own",
          with_triggers(mine_cron, their_cron, "main", old) == mine_cron, "")
    conf = {"callers": {"every-repository": [], "repository-owned": {"release-wp.yml": ["slug", "version-constant", "dry-run"]}}}
    rel = tpl.replace("$default-branch, 'security/[0-9]+.[0-9]+.[0-9]+'", "main")
    got = [f for n, p, f in callers_drift({".github/workflows/release.yml": rel}, conf) if n == "release-wp.yml"]
    check("#324 drift: a caller lacking a trigger of its template is reported", bool(got) and any("security/" in x for x in got[0]), got)
    both = rel.rstrip("\n") + "\n\n  auth:\n    uses: DiluxOne/.github/.github/workflows/svn-auth-check.yml@v7\n"
    got2 = [f for n, p, f in callers_drift({".github/workflows/all.yml": both}, conf) if any("trigger" in x or "lacks `" in x for x in f)]
    check("#324 drift: a file that is the caller of two templates is held to neither's triggers", got2 == [], got2)
    # #1043: a retired trigger is dropped by the rewrite and reported as drift, never left to a person.
    issues_tpl = open(os.path.join(TEMPLATES, "issues.yml"), encoding="utf-8").read()
    old = issues_tpl.replace("\n  pull_request:\n", "\n  pull_request_target:\n")
    new = with_triggers(old, issues_tpl, "main", RETIRED_TRIGGERS["issues.yml"])
    check("#1043 triggers: an adopted issues.yml loses pull_request_target and gets pull_request",
          new is not None and "pull_request_target" not in triggers(parse_yaml(new)) and "pull_request" in triggers(parse_yaml(new)), new)
    check("#1043 triggers: without the retired list, the same caller is a person's", with_triggers(old, issues_tpl, "main") is None, "rewritten")
    conf3 = {"callers": {"every-repository": ["issues.yml"], "repository-owned": {"issues.yml": ["support-url"]}}}
    got3 = [x for n, p, f in callers_drift({".github/workflows/issues.yml": old}, conf3) if n == "issues.yml" for x in f]
    check("#1043 drift: a caller that still declares pull_request_target is reported, for the sync",
          any("retired trigger `pull_request_target`" in x for x in got3) and not any("by hand" in x for x in got3), got3)


def callers_test(check, conf):
    """The callers' comparison and rewrite (#150), against the templates."""
    spec = conf.get("callers") or {}
    owned = spec.get("repository-owned") or {}
    tpl = {name: text for name, (text, _) in templates().items()}
    # #1445: a canary's callers at @vN-canary, compared as the templates' @vN.
    issues = tpl["issues.yml"]
    canary = to_canary(issues)
    check("#1445: a canary's callers call the engine at @vN-canary, and compare as the template's",
          ("@v7-canary" in canary, from_canary(canary) == issues, callers_drift({".github/workflows/issues.yml": canary}, conf)
           == callers_drift({".github/workflows/issues.yml": issues}, conf), pinned_calls([canary])), (True, True, True, []))
    check("#1445: the drift check names a canary at @vN and another at @vN-canary",
          (len(canary_lines({"a.yml": issues}, True)), canary_lines({"a.yml": canary}, True), len(canary_lines({"a.yml": canary}, False)),
           canary_lines({"a.yml": issues}, False)), (1, [], 1, []))
    for name in spec.get("every-repository") or []:
        check(f"callers: every-repository names a template ({name})", name in tpl, sorted(tpl))
    for name, keys in owned.items():
        given = {k for job in jobs_of(parse_yaml(tpl.get(name, ""))).values() for k in (job.get("with") or {})}
        check(f"callers: every input repository-owned in {name} is one its template sets", name in tpl and set(keys) <= given, (keys, given))
    issues = tpl["issues.yml"]
    comments = tpl["pull-request-comments.yml"]
    # The support-url line, and what follows its value (a comment, #170).
    url_line = re.search(r"^      support-url: https://example\.com/support.*\n", issues, re.M).group(0)
    note = url_line[len("      support-url: https://example.com/support"):]
    # The fixture of C1: an issues.yml from before #120, without repro-triaged,
    # with its own support URL, an input and a job of its own.
    start = issues.index("  repro-triaged:")
    old = issues[:start] + issues[issues.index("  # When a person accepts"):]
    old = old.replace("https://example.com/support", "https://wordpress.org/support/plugin/mine/")
    old = old.replace("name: Issues\n", "name: Issues\n\n# Mine: this header stays.\n")
    # The input on the `accepted` job, as this repository's own mirror has
    # it: never on whatever job comes last, which may pass a `with:` of its
    # own (autopilot-sweep's `repo`, #669).
    accepted = old.index("    uses: DiluxOne/.github/.github/workflows/issue-accepted.yml@v7\n") + len("    uses: DiluxOne/.github/.github/workflows/issue-accepted.yml@v7\n")
    old = old[:accepted] + "    with:\n      workflow: Pull request\n" + old[accepted:]
    old += "\n  mine:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo mine\n"
    # Every repository's fork caller (#1043), in step: these fixtures are about the others.
    fork = {".github/workflows/issues-fork.yml": tpl["issues-fork.yml"]}
    files = {".github/workflows/issues.yml": old, ".github/workflows/pull-request-comments.yml": comments, **fork}
    got = callers_drift(files, conf)
    check("C1 (#150): a caller without the template's repro-triaged is out of step, with the job",
          got == [("issues.yml", ".github/workflows/issues.yml", ["lacks the job `repro-triaged`"])], got)
    lines = caller_lines(got)
    check("C1 (#150): the report names the caller, the job and the template's path",
          len(lines) == 1 and "`.github/workflows/issues.yml`" in lines[0] and "`repro-triaged`" in lines[0] and "`workflow-templates/issues.yml`" in lines[0], lines)
    # The fixture of C2: the template but its support URL, the profile, an
    # input and a job of the repository's own, an own job in a `needs`.
    same = issues.replace("https://example.com/support", "https://diluxone.com/support/") + "\n  mine:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo mine\n"
    checks = tpl["plugin-checks-wp.yml"].replace("slug: my-plugin", "slug: mine\n      main-file: mine.php\n      php-versions: '[\"8.3\"]'")
    checks = checks.replace("needs: [checks, tests]", "needs: [checks, tests, coverage]")
    c2 = {".github/workflows/issues.yml": same, ".github/workflows/pull-request-comments.yml": comments.replace("profile: general", "profile: plugin-wp"),
          ".github/workflows/plugin-checks.yml": checks, **fork}
    check("C2 (#150): a caller that differs only in what is the repository's own is in step", callers_drift(c2, conf) == [], callers_drift(c2, conf))
    mine = {".github/workflows/mine.yml": "on: push\njobs:\n  t:\n    runs-on: ubuntu-latest\n", ".github/workflows/broken.yml": "jobs: [\n"}
    got = synced_paths({**c2, **mine}, conf, "wordpress-plugin")
    check("#1202 C2: the synced callers are the templates' callers, whatever their names; the repository's own workflows and one that does not parse are not",
          got == sorted(c2), got)
    # C2 (#170): comments are not compared. A caller copied before the
    # templates' comments changed, or with comments of its own, is in step.
    before = same.replace("# with the label repro:run.\n", "# with the label repro:run. Fill in support-url.\n").replace(note, "\n")
    before = before.replace("  repro:\n", "  # Mine: a note on a job.\n  repro:\n").replace("      trigger: triage\n", "      trigger: triage # mine\n")
    old_profile = re.sub(r"(      profile: general) #.*", r"\1 # or plugin-wp for a WordPress plugin; with general, the kind in .github/review-policy.yml adds its own", comments)
    commented = {**c2, ".github/workflows/issues.yml": before, ".github/workflows/pull-request-comments.yml": old_profile}
    check("C2 (#170): a caller whose comments differ from the template's is in step",
          before != same and old_profile != comments and callers_drift(commented, conf) == [], callers_drift(commented, conf))
    tpr = tpl["test-pull-request.yml"]
    got = ({k: sorted(new_callers({}, conf, k)) for k in ("engine-test", "wordpress-plugin", None)},
           new_callers({}, conf, "engine-test").get(".github/workflows/test-pull-request.yml"),
           sorted(new_callers({".github/workflows/test-pull-request.yml": tpr}, conf, "engine-test")))
    check("#748 C3: new_callers writes test-pull-request.yml, whole, to the engine-test repository only, and not twice",
          got == ({"engine-test": [".github/workflows/issues-fork.yml", ".github/workflows/issues.yml", ".github/workflows/pull-request-comments.yml", ".github/workflows/test-pull-request.yml"],
                   "wordpress-plugin": sorted(new_callers({}, conf, "wordpress-plugin")), None: [".github/workflows/issues-fork.yml", ".github/workflows/issues.yml", ".github/workflows/pull-request-comments.yml"]},
                  tpr, [".github/workflows/issues-fork.yml", ".github/workflows/issues.yml", ".github/workflows/pull-request-comments.yml"])
          and ".github/workflows/test-pull-request.yml" not in new_callers({}, conf, "wordpress-plugin"), got)
    got = (kinds_only(conf), [n for n, _, _ in callers_drift(c2, conf)], [n for n, _, _ in callers_drift({**c2, ".github/workflows/test-pull-request.yml": tpr}, conf, kind="wordpress-plugin")])
    check("#748: test-pull-request.yml, a template of the test repository's kind alone, is compared nowhere else, not even with a caller that calls its workflows",
          got == ({"test-pull-request.yml": {"engine-test"}}, [], []), got)
    got = ([n for n, _, _ in callers_drift(c2, conf, kind="engine-test")],
           callers_drift({**c2, ".github/workflows/test-pull-request.yml": tpr}, conf, kind="engine-test"),
           callers_drift({**c2, ".github/workflows/test-pull-request.yml": tpr.replace("    needs: [conventions, review, auto-merge]", "    needs: [review, auto-merge]")}, conf, kind="engine-test"))
    check("#748: in the test repository its caller is the file of its name alone: none is compared with issues.yml, and the template is held job for job",
          got[:2] == ([], []) and [(n, p) for n, p, _ in got[2]] == [("test-pull-request.yml", ".github/workflows/test-pull-request.yml")]
          and got[2][0][2][0].startswith("job `pipeline` needs"), got)
    # #757 C1: a `needs` that waits on a job of the template the template's
    # job does not wait for differs, with an own job of the repository's
    # or without, and the rewrite takes the template's, the own job kept.
    mine_job = "\n  mine:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo mine\n"
    stale = {n: tpr.replace("    needs: [review, test-first]\n", f"    needs: {n}\n") + mine_job
             for n in ("[review, test-first, conventions]", "[review, test-first, conventions, mine]")}
    got = {n: callers_drift({**c2, ".github/workflows/test-pull-request.yml": t}, conf, kind="engine-test") for n, t in stale.items()}
    check("#757 C1: a caller job waiting on a job of the template its template's job does not wait for differs, own job or not",
          all(g and [(x, y) for x, y, _ in g] == [("test-pull-request.yml", ".github/workflows/test-pull-request.yml")]
              and g[0][2] == [f"job `auto-merge` needs `{', '.join(sorted(n.strip('[]').split(', ')))}`, not `review, test-first`"] for n, g in got.items()), got)
    fixed = {n: rewrite_caller(t, tpr, set(owned.get("test-pull-request.yml") or []))[0] for n, t in stale.items()}
    check("#757 C1: the rewrite gives the template's `needs`, the repository's own job after it, and comes out in step",
          all(f is not None for f in fixed.values())
          and "    needs: [review, test-first]\n" in fixed["[review, test-first, conventions]"]
          and "    needs: [review, test-first, mine]\n" in fixed["[review, test-first, conventions, mine]"]
          and all(callers_drift({**c2, ".github/workflows/test-pull-request.yml": f}, conf, kind="engine-test") == [] for f in fixed.values()), fixed)
    fix_own = tpr.replace("    needs: [conventions, security-gate, review, test-first, autopilot-key]\n    # Only", "    needs: [conventions, security-gate, review, test-first, autopilot-key, mine]\n    # Only").replace("      mode: fix\n      pr: ${{ format('{0}', github.event.pull_request.number) }}\n      # #1373", "      mode: other\n      pr: ${{ format('{0}', github.event.pull_request.number) }}\n      # #1373", 1) + mine_job
    fixed, _ = rewrite_caller(fix_own, tpr, set(owned.get("test-pull-request.yml") or []))
    check("#757 C1: the rewrite keeps the template's comments under its `needs` when it adds the repository's own",
          "mode: other" in fix_own and fixed is not None and "mode: other" not in fixed
          and "    needs: [conventions, security-gate, review, test-first, autopilot-key, mine]\n    # Only dilux-bot's own pull requests" in fixed
          and callers_drift({**c2, ".github/workflows/test-pull-request.yml": fixed}, conf, kind="engine-test") == [], fixed)
    # #757 C3: diluxone-test's caller as it is today, the template with the
    # `pipeline` job still waiting on every other job, as before #755.
    before_755 = tpr.replace("    needs: [conventions, review, auto-merge]\n",
                             "    needs: [conventions, assignee, wake-vm, review, auto-merge, waiting, screenshots, autopilot-fix, autopilot-queue, queue]\n")
    got = callers_drift({**c2, ".github/workflows/test-pull-request.yml": before_755}, conf, kind="engine-test")
    fixed, _ = rewrite_caller(before_755, tpr, set(owned.get("test-pull-request.yml") or []))
    check("#757 C3: diluxone-test's caller of today differs in the `pipeline` job's `needs`, and the rewrite gives the template's",
          before_755 != tpr and [(n, p) for n, p, _ in got] == [("test-pull-request.yml", ".github/workflows/test-pull-request.yml")]
          and [f for f in got[0][2] if f.startswith("job `pipeline` needs ")] == got[0][2] == [
              "job `pipeline` needs `assignee, auto-merge, autopilot-fix, autopilot-queue, conventions, queue, review, screenshots, waiting, wake-vm`, not `auto-merge, conventions, review`"]
          and fixed is not None and "  pipeline:\n    needs: [conventions, review, auto-merge]\n" in fixed
          and callers_drift({**c2, ".github/workflows/test-pull-request.yml": fixed}, conf, kind="engine-test") == [], (got, fixed))
    check("callers: a template whose workflows the repository does not call does not apply",
          not any(n == "release-wp.yml" for n, _, _ in callers_drift(files, conf)), callers_drift(files, conf))
    check("callers: a repository with no caller of an every-repository template is told so",
          callers_drift({".github/workflows/issues.yml": same}, conf) == [("issues-fork.yml", None, ["has no caller of `workflow-templates/issues-fork.yml`"]),
                                                                          ("pull-request-comments.yml", None, ["has no caller of `workflow-templates/pull-request-comments.yml`"])],
          callers_drift({".github/workflows/issues.yml": same}, conf))
    named = same.replace(f"    with:\n      support-url: https://diluxone.com/support/{note}    secrets: inherit",
                         f"    with:\n      support-url: https://diluxone.com/support/{note}    secrets:\n      DILUX_BOT_PRIVATE_KEY: ${{{{ secrets.DILUX_BOT_PRIVATE_KEY }}}}")
    named = named.replace("      trigger: triage", "      trigger: label").replace("      actions: write\n", "      actions: read\n")
    named = named.replace("uses: DiluxOne/.github/.github/workflows/issue-accepted.yml@v7", "uses: DiluxOne/.github/.github/workflows/issue-accepted.yml@v6")
    got = callers_drift({**c2, ".github/workflows/issues.yml": named}, conf)
    text = "\n".join(got[0][2]) if got else ""
    check("callers: secrets by name where the template inherits, an input, permissions and a major that differ",
          all(s in text for s in ("job `triage` passes its secrets by name", "job `repro-triaged` passes `trigger: label`, not `triage`",
                                  "job `accepted` has other permissions", "job `accepted` calls `DiluxOne/.github/.github/workflows/issue-accepted.yml@v6`")), got)
    weekly = checks.replace("needs: [checks, tests, coverage]", "needs: [checks]")
    got = callers_drift({**c2, ".github/workflows/plugin-checks.yml": weekly}, conf)
    check("callers: a `needs` without one of the template's jobs differs", got and "job `weekly-failure` needs `checks`, not `checks, tests`" in got[0][2], got)
    # #757 C2: what joins the template's `needs` and is no job of the
    # template is the repository's own: in step, one or two of them.
    two = checks.replace("needs: [checks, tests, coverage]", "needs: [checks, tests, coverage, lint]")
    waits_two = comments.replace("  reply:\n", "  reply:\n    needs: [mine, lint]\n")
    got = (callers_drift(c2, conf), callers_drift({**c2, ".github/workflows/plugin-checks.yml": two}, conf),
           callers_drift({**c2, ".github/workflows/pull-request-comments.yml": waits_two}, conf))
    check("#757 C2: a caller job whose `needs` adds only jobs of the repository's own, one or two, is in step",
          two != checks and waits_two != comments and got == ([], [], []), got)
    local = comments.replace("DiluxOne/.github/.github/workflows/review-reply.yml@v7", "./.github/workflows/review-reply.yml")
    check("callers: in DiluxOne/.github a local call is the same workflow",
          callers_drift({**c2, ".github/workflows/pull-request-comments.yml": local}, conf, central=True) == [], "")
    check("callers: DiluxOne/.github's own lines say by hand, not `callers` (which skips it)",
          "by hand" in caller_lines(callers_drift(files, conf, True), True)[0] and "`sync-repos.py callers`" not in caller_lines(callers_drift(files, conf, True), True)[0], "")
    odd = dict(jobs_of(parse_yaml(issues))["triage"], uses="./local.yml")
    check("callers: a template job with no shared `uses:` is compared as text, not a crash",
          job_differences("x", odd, dict(odd, uses="./other.yml"), set()) == ["job `x` calls `./other.yml`, not `./local.yml`"] and job_differences("x", odd, odd, set()) == [], "")
    check("callers: elsewhere a local call is not", callers_drift({**c2, ".github/workflows/pull-request-comments.yml": local}, conf) != [], "")
    # The rewrite: only what differs, the repository's values and jobs kept.
    new, missing = rewrite_caller(old, issues, set(owned["issues.yml"]))
    check("rewrite: the caller comes out in step", new is not None and callers_drift({**files, ".github/workflows/issues.yml": new}, conf) == [], (missing, new))
    new = new or ""
    check("rewrite: its support URL, header, own input and own job are kept",
          all(s in new for s in ("support-url: https://wordpress.org/support/plugin/mine/", "# Mine: this header stays.", "workflow: Pull request", "  mine:\n")) and "example.com" not in new, new)
    check("rewrite: repro-triaged goes after repro, before accepted",
          new.index("  repro:\n") < new.index("  repro-triaged:\n") < new.index("  accepted:\n"), new)
    check("rewrite: a caller in step is left as it is", rewrite_caller(same, issues, set(owned["issues.yml"]))[0] == same.rstrip("\n") + "\n", "")
    fixed, _ = rewrite_caller(named, issues, set(owned["issues.yml"]))
    check("rewrite: secrets, inputs, permissions and the major back to the template's",
          fixed is not None and callers_drift({**c2, ".github/workflows/issues.yml": fixed}, conf) == [], fixed)
    perms = checks.replace("      checks: read # and the checks of its head\n", "")
    fixed, _ = rewrite_caller(perms, tpl["plugin-checks-wp.yml"], set(owned["plugin-checks-wp.yml"]))
    check("rewrite: a job's own inputs and its own `needs` survive the template's job",
          fixed is not None and callers_drift({**c2, ".github/workflows/plugin-checks.yml": fixed}, conf) == []
          and "main-file: mine.php" in fixed and "slug: mine" in fixed and "coverage" in fixed, fixed)
    waits = comments.replace("  reply:\n", "  reply:\n    needs: [mine]\n").replace("    secrets: inherit", "    secrets:\n      DILUX_BOT_PRIVATE_KEY: ${{ secrets.DILUX_BOT_PRIVATE_KEY }}")
    fixed, _ = rewrite_caller(waits, comments, set(owned["pull-request-comments.yml"]))
    check("rewrite: a job's own `needs` stays where the template's job waits for nothing",
          fixed is not None and "    needs: [mine]\n" in fixed and "secrets: inherit" in fixed, fixed)
    bare = old.replace(f"    with:\n      support-url: https://wordpress.org/support/plugin/mine/{note}", "")
    check("rewrite: an input to fill in that the repository never gives stops it",
          rewrite_caller(bare.replace("  triage:", "  triaged:"), issues, set(owned["issues.yml"])) == (None, ["support-url"]),
          rewrite_caller(bare.replace("  triage:", "  triaged:"), issues, set(owned["issues.yml"])))
    two = issues.replace("    with:\n" + url_line, "")
    named_only = two.replace("  repro-triaged:", "  repro-mine:")
    got = rewrite_caller(named_only.replace("  triage:", "  triaged:"), two.replace("trigger: triage", "trigger: triage\n      support-url: x"), {"support-url", "trigger"})
    check("rewrite: the inputs it says are missing are only those no job gives", got == (None, ["support-url"]), got)
    # C3: `callers` against a stand-in for gh: one issue (Task), one pull
    # request closing it, the caller in it with the repository's support URL.
    calls, written = [], {}

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        calls.append(args)
        if joined == "api repos/o/r/contents/.github/workflows":
            return Out(json.dumps([{"name": p.rsplit("/", 1)[1], "path": p} for p in files]))
        for p in files:
            if joined.startswith(f"api repos/o/r/contents/{p} "):
                return Out(files[p])
        if "matching-refs/tags/v" in joined:
            return Out(json.dumps([[{"ref": "refs/tags/v5"}]]))
        if args[:2] in (("pr", "list"), ("issue", "list")):
            return Out("[]")
        if args[:2] == ("issue", "create"):
            return Out("https://github.com/o/r/issues/7\n")
        if args[:2] == ("pr", "create"):
            return Out("https://github.com/o/r/pull/8\n")
        if "ref/heads/main" in joined:
            return Out(json.dumps({"object": {"sha": "abc"}}))
        if joined.startswith("api -X PUT repos/o/r/contents/"):
            payload = json.loads(input_text)
            written[args[3].split("/contents/", 1)[1]] = (payload["branch"], base64.b64decode(payload["content"]).decode())
            return Out("{}")
        if joined.startswith("api -X"):
            return Out("{}")
        return Out("", 1, "HTTP 404")
    global ORG
    saved_gh, saved_org = globals()["gh"], ORG
    globals()["gh"], ORG = fake, "o"
    try:
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            sync_callers({"name": "r", "defaultBranchRef": {"name": "main"}}, conf, False)
    finally:
        globals()["gh"], ORG = saved_gh, saved_org
    issues_opened = [a for a in calls if a[:2] == ("issue", "create")]
    prs = [a for a in calls if a[:2] == ("pr", "create")]
    check("C3 (#150): one issue, set to Task", len(issues_opened) == 1 and any(a[:3] == ("api", "-X", "PATCH") and "type=Task" in a for a in calls), calls)
    body = prs[0][prs[0].index("--body") + 1] if len(prs) == 1 else ""
    title = prs[0][prs[0].index("--title") + 1] if len(prs) == 1 else ""
    check("C3 (#150): one pull request that closes it, from ci/7-…, its title a short Conventional Commit",
          len(prs) == 1 and "Closes #7" in body and prs[0][prs[0].index("--head") + 1] == "ci/7-org-workflow-callers"
          and re.fullmatch(r"ci: .{1,68}", title) is not None, prs)
    branch, content = written.get(".github/workflows/issues.yml", ("", ""))
    check("C3 (#150): the caller in it has repro-triaged and keeps the repository's support URL",
          branch == "ci/7-org-workflow-callers" and "  repro-triaged:" in content and "support-url: https://wordpress.org/support/plugin/mine/" in content, written)
    check("C3 (#150): a caller in step is not rewritten", ".github/workflows/pull-request-comments.yml" not in written, sorted(written))
    # One file that is the caller of two templates gets both rewrites.
    reply = comments[comments.index("\njobs:\n") + len("\njobs:\n"):].replace("    secrets: inherit", "    secrets:\n      DILUX_BOT_PRIVATE_KEY: ${{ secrets.DILUX_BOT_PRIVATE_KEY }}")
    files.clear()
    files[".github/workflows/all.yml"] = old.rstrip("\n") + "\n\n" + reply
    calls.clear()
    written.clear()
    globals()["gh"], ORG = fake, "o"
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            sync_callers({"name": "r", "defaultBranchRef": {"name": "main"}}, conf, False)
    finally:
        globals()["gh"], ORG = saved_gh, saved_org
    both = written.get(".github/workflows/all.yml", ("", ""))[1]
    check("callers: a file that is the caller of two templates takes both rewrites",
          "  repro-triaged:" in both and "  reply:" in both and [d for d in callers_drift({".github/workflows/all.yml": both}, conf) if d[0] != "issues-fork.yml"] == [], both)
    # #552, C3: a repository of the ai-agent-plugin kind being adopted, with
    # no caller at all, gets those every repository has (issues.yml starts
    # the triage, and the autopilot once an issue is accepted;
    # pull-request-comments.yml) and its kind's battery, whole, in step with
    # their templates; one that has them gets nothing new.
    added = new_callers({}, conf, "ai-agent-plugin", "trunk")
    check("C3 (#552): a plugin for coding agents with no caller gets the triage's, the comments' and its kind's",
          {".github/workflows/issues.yml", ".github/workflows/pull-request-comments.yml", ".github/workflows/plugin-checks-ai.yml"} <= set(added), sorted(added))
    triage = jobs_of(parse_yaml(added.get(".github/workflows/issues.yml", "")))
    check("C3 (#552): its issues.yml triages every issue and hands an accepted one on",
          split_uses(triage.get("triage", {}).get("uses"))[0] == "issue-triage.yml" and split_uses(triage.get("accepted", {}).get("uses"))[0] == "issue-accepted.yml", sorted(triage))
    check("C3 (#552): the new callers are in step with their templates, on its default branch",
          callers_drift(added, conf, default="trunk") == [] and "$default-branch" not in "".join(added.values()) and "[trunk]" in added[".github/workflows/plugin-checks-ai.yml"],
          callers_drift(added, conf, default="trunk"))
    check("C3 (#552): not the battery of another kind", not any("-wp" in p for p in added), sorted(added))
    check("C3 (#552): one that has them gets nothing new", new_callers(added, conf, "ai-agent-plugin", "trunk") == {}, new_callers(added, conf, "ai-agent-plugin", "trunk"))
    check("C3 (#552): a repository of no kind gets those every repository has",
          sorted(new_callers({}, conf, None)), [".github/workflows/issues.yml", ".github/workflows/pull-request-comments.yml"])
    renamed = {".github/workflows/triage.yml": added[".github/workflows/issues.yml"]}
    check("C3 (#552): a caller under another name counts", ".github/workflows/issues.yml" not in new_callers(renamed, conf, "ai-agent-plugin"), "")
    # And through `callers` against the stand-in: a repository repos.yml says
    # is of the kind (DAW), with no workflow, gets one pull request with them.
    files.clear()
    calls.clear()
    written.clear()
    daw_fake = lambda *a, **k: fake(*[x.replace("repos/o/dilux-agentic-workflow/", "repos/o/r/") for x in a], **k)  # noqa: E731
    globals()["gh"], ORG = daw_fake, "o"
    try:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sync_callers({"name": "dilux-agentic-workflow", "defaultBranchRef": {"name": "main"}}, conf, False)
    finally:
        globals()["gh"], ORG = saved_gh, saved_org
    check("C3 (#552): `callers` writes DAW's issues.yml, pull-request-comments.yml and plugin-checks-ai.yml in one pull request",
          {".github/workflows/issues.yml", ".github/workflows/pull-request-comments.yml", ".github/workflows/plugin-checks-ai.yml"} <= set(written)
          and len([a for a in calls if a[:2] == ("pr", "create")]) == 1 and "uses: DiluxOne/.github/.github/workflows/issue-triage.yml@v" in written[".github/workflows/issues.yml"][1],
          (sorted(written), out.getvalue()))
    check("#562 C2: and writes each input of its own with repos.yml's value, never the template's placeholder",
          ("support-url: https://github.com/DiluxOne/.github/blob/main/SUPPORT.md\n" in written[".github/workflows/issues.yml"][1],
           "example.com" in written[".github/workflows/issues.yml"][1], "fill in" in out.getvalue()) == (True, False, False), out.getvalue())
    # #562 C2: the callers' values come from the entry or the defaults.
    owned_all = (conf.get("callers") or {}).get("repository-owned") or {}
    plugin_conf = {**conf, "repos": {**conf["repos"], "diluxone-new-wordpress": {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}], "callers": {"slug": "new-one"}}}}
    fresh = new_callers({}, plugin_conf, "wordpress-plugin", "main", name="diluxone-new-wordpress")
    left = {p: placeholders(t, templates()[os.path.basename(p)][0], set(owned_all.get(os.path.basename(p)) or []), repos_conf.caller_values(plugin_conf, "diluxone-new-wordpress"))
            for p, t in fresh.items()}
    check("#562 C2: every new caller of a plugin holds no template placeholder", {p: v for p, v in left.items() if v} == {}, left)
    release = fresh.get(".github/workflows/release-wp.yml", "")
    check("#562 C2: the entry's value wins over the default, and the default fills the rest",
          ("slug: new-one\n" in release, "version-constant: DILUXONE_NEW_VERSION\n" in release, "dry-run: true\n" in release, "my-plugin" in release) == (True, True, True, False), release)
    # A release that rehearses is left rehearsing: nothing merged by policy makes it publish.
    rehearsing = templates()["release-wp.yml"][0].replace("my-plugin", "new-one").replace("MY_PLUGIN_VERSION", "DILUXONE_NEW_VERSION")
    check("#562 C2: a caller holding the template's `dry-run: true` is no placeholder, and is never rewritten to publish",
          ("dry-run" in placeholders(rehearsing, templates()["release-wp.yml"][0], {"dry-run"}, repos_conf.caller_values(plugin_conf, "diluxone-new-wordpress")),
           "dry-run: false" in fill_inputs(rehearsing, {"dry-run"}, repos_conf.caller_values(plugin_conf, "diluxone-new-wordpress"))) == (False, False), "")
    raw_issues = templates()["issues.yml"][0].replace("$default-branch", "main")
    lines = placeholder_lines({".github/workflows/issues.yml": raw_issues}, conf, "diluxone-new-wordpress")
    check("#562 C2: the drift check lists a caller that still holds a template placeholder, with the value repos.yml gives",
          lines == ["`.github/workflows/issues.yml` still holds `support-url: https://example.com/support`, the template's placeholder: "
                    "repos.yml gives `https://github.com/DiluxOne/.github/blob/main/SUPPORT.md` (`sync-repos.py callers` writes it)"], lines)
    filled = fill_inputs(raw_issues, {"support-url"}, repos_conf.caller_values(conf, "x"))
    check("#562 C2: and none once it holds the value, nor one holding the repository's own",
          (placeholder_lines({".github/workflows/issues.yml": filled}, conf, "x"),
           placeholder_lines({".github/workflows/issues.yml": raw_issues.replace("https://example.com/support", "https://mine.example")}, conf, "x")) == ([], []), filled)
    # Its labels: every label of labels.yml, those the triage, the acceptance
    # and the autopilot set among them.
    labels = read_labels()["labels"]
    made = []
    globals()["gh"], ORG = (lambda *a, **k: made.append(a) or Out("")), "o"
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            sync_labels({"name": "dilux-agentic-workflow"}, labels, False)
    finally:
        globals()["gh"], ORG = saved_gh, saved_org
    names = {a[2] for a in made if a[:2] == ("label", "create") and "o/dilux-agentic-workflow" in a}
    check("C3 (#552): `labels` gives DAW every label, the triage's, the acceptance's and the autopilot's among them",
          names == {str(l["name"]) for l in labels} and {"needs-info", "needs-human", "awaiting-acceptance", "accepted", "autopilot", "autopilot:continue"} <= names
          and "needs-triage" not in names and not set(RETIRED_LABELS) & names, sorted(names))
    # #320: a repository at a major whose migration is only the callers
    # moves to the current one in the same issue and pull request.
    files.clear()
    mine_job = "\n  mine:\n    uses: DiluxOne/.github/.github/workflows/svn-auth-check.yml@v6\n"
    files[".github/workflows/issues.yml"] = old.rstrip("\n") + "\n" + mine_job
    files[".github/workflows/pull-request-comments.yml"] = comments.replace("@v7", "@v6")
    current_tag = "refs/tags/v7"

    def at_major(cfg):
        global ORG
        calls.clear()
        written.clear()
        out = io.StringIO()
        globals()["gh"], ORG = fake, "o"
        globals()["current_major"] = lambda: int(current_tag.rsplit("v", 1)[1])
        try:
            with contextlib.redirect_stdout(out):
                sync_callers({"name": "r", "defaultBranchRef": {"name": "main"}}, cfg, False)
        finally:
            globals()["gh"], ORG = saved_gh, saved_org
            globals()["current_major"] = saved_major
        return out.getvalue()
    saved_major = globals()["current_major"]
    plain = {**conf, "callers": {k: v for k, v in (conf.get("callers") or {}).items() if k != "migrates-from"}}
    said = at_major({**plain, "callers": {**plain["callers"], "migrates-from": [6]}})
    moved = {p: t for p, (b, t) in written.items()}
    prs = [a for a in calls if a[:2] == ("pr", "create")]
    title = prs[0][prs[0].index("--title") + 1] if len(prs) == 1 else ""
    got = (sorted(moved), any("@v6" in t for t in moved.values()), "svn-auth-check.yml@v7" in moved.get(".github/workflows/issues.yml", ""),
           "  repro-triaged:" in moved.get(".github/workflows/issues.yml", ""), "@v7" in title)
    check("#320 migrates-from: one pull request moves every call to the current major, the repository's own jobs too, and brings the callers in step",
          got == ([".github/workflows/issues-fork.yml", ".github/workflows/issues.yml", ".github/workflows/pull-request-comments.yml"], False, True, True, True), (got, said))
    saved_rewrite = globals()["rewrite_caller"]
    globals()["rewrite_caller"] = lambda *a: (None, ["support-url"])
    try:
        said = at_major({**plain, "callers": {**plain["callers"], "migrates-from": [6]}})
    finally:
        globals()["rewrite_caller"] = saved_rewrite
    opened = [a for a in calls if a[:2] in (("issue", "create"), ("pr", "create"))]
    check("#320 migrates-from: a caller the rewrite cannot bring in step stops the move, nothing half done is opened", "by hand" in said and not opened, (said, opened))
    said = at_major(plain)
    opened = [a for a in calls if a[:2] in (("issue", "create"), ("pr", "create"))]
    check("#320 migrates-from: a major not named there migrates by hand first, and nothing is opened", "migrate it first" in said and not opened, (said, opened))


def daily_callers_test(check, conf):
    """#672: the daily drift check's `callers` run, from a merged commit,
    against a stand-in for gh: an org-sync issue and pull request for a
    listed repository behind its templates, nothing for one repos.yml does
    not list."""
    import contextlib
    import io

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr

    current = max(int(v) for t in templates().values() for v in USES_RE.findall(t[0]))
    sha = "f" * 40

    def run(name, files, open_prs=(), dry=False):
        calls = []

        def fake(*args, check=True, input_text=None):
            joined = " ".join(args)
            calls.append(args)
            if joined == f"api repos/o/{name}/contents/.github/workflows":
                return Out(json.dumps([{"name": p.rsplit("/", 1)[1], "path": p} for p in files]))
            for p in files:
                if joined.startswith(f"api repos/o/{name}/contents/{p} "):
                    return Out(files[p])
            if "matching-refs/tags/v" in joined:
                return Out(json.dumps([[{"ref": f"refs/tags/v{current}"}]]))
            if args[:2] == ("pr", "list"):
                return Out(json.dumps([{"headRefName": b} for b in open_prs]))
            if args[:2] == ("issue", "list"):
                return Out("[]")
            if args[:2] == ("issue", "create"):
                return Out(f"https://github.com/o/{name}/issues/9\n")
            if args[:2] == ("pr", "create"):
                return Out(f"https://github.com/o/{name}/pull/10\n")
            if "ref/heads/main" in joined:
                return Out(json.dumps({"object": {"sha": "abc"}}))
            if joined.startswith("api -X"):
                return Out("{}")
            return Out("", 1, "HTTP 404")
        saved = {n: globals()[n] for n in ("gh", "ORG", "listed", "org_commit")}
        out = io.StringIO()
        try:
            globals().update(gh=fake, ORG="o", listed=lambda n: {} if n == "mine" else None, org_commit=lambda: (sha, None))
            with contextlib.redirect_stdout(out):
                run.verdict = sync_callers({"name": name, "defaultBranchRef": {"name": "main"}}, conf, dry, diffs=False)
        finally:
            globals().update(saved)
        return calls, out.getvalue()

    def opened(calls):
        """The issues, pull requests and contents writes a run made."""
        return [a for a in calls if a[:2] in (("issue", "create"), ("pr", "create"))
                or (a[:2] == ("api", "-X") and a[2] in ("PUT", "POST", "DELETE"))]

    # A repository in step: the callers it would be given whole.
    in_step = new_callers({}, conf, None, "main", name="mine")
    issues = in_step[".github/workflows/issues.yml"]
    start = issues.index("  repro-triaged:")
    behind = {**in_step, ".github/workflows/issues.yml": issues[:start] + issues[issues.index("\n  ", start + 1) + 1:]}
    check("#672: the fixture's issues.yml lacks a job of its template",
          any(p == ".github/workflows/issues.yml" for _, p, _ in callers_drift(behind, conf)), callers_drift(behind, conf))
    calls, said = run("mine", behind)
    created = [a for a in calls if a[:2] == ("issue", "create")]
    prs = [a for a in calls if a[:2] == ("pr", "create")]
    issue_body = created[0][created[0].index("--body") + 1] if len(created) == 1 else ""
    pr_body = prs[0][prs[0].index("--body") + 1] if len(prs) == 1 else ""
    check("#672 C1: a listed repository behind its templates gets one issue, with the org-sync marker",
          len(created) == 1 and issue_body.startswith(f"<!-- dx-lane: {LANE} sync: callers org: {sha} files: "), (created, said))
    check("#672 C1: its Type is Task and it carries the lane's label",
          ("api", "-X", "PATCH", "repos/o/mine/issues/9", "-f", "type=Task") in calls
          and ("issue", "edit", "9", "--repo", "o/mine", "--add-label", f"lane:{LANE}") in calls, calls)
    check("#672 C1: one pull request from ci/9-org-workflow-callers that closes it",
          len(prs) == 1 and prs[0][prs[0].index("--head") + 1] == "ci/9-org-workflow-callers" and "Closes #9" in pr_body, prs)
    check("#672 C1: the pull request writes the issues.yml its template has",
          any(a[:4] == ("api", "-X", "PUT", "repos/o/mine/contents/.github/workflows/issues.yml") for a in calls), calls)
    calls, said = run("other", behind)
    check("#672 C1: a repository repos.yml does not list gets nothing, and is told so",
          opened(calls) == [] and "does not list it" in said, (opened(calls), said))
    calls, said = run("mine", behind, open_prs=["ci/9-org-workflow-callers"])
    check("#672 C2: one with its callers pull request open gets no issue, no pull request and no write",
          opened(calls) == [] and "already open" in said, (opened(calls), said))
    check("#672 C3: the fixture's callers all match their templates", callers_drift(in_step, conf) == [], callers_drift(in_step, conf))
    calls, said = run("mine", in_step)
    check("#672 C3: a listed repository in step gets no issue, no pull request and no write",
          opened(calls) == [] and "callers in step" in said, (opened(calls), said))
    # #1175: the verdict the release lane reads, from the same exits.
    check("#1175: in step, its verdict says so", run.verdict == {"repo": "mine", "verdict": "in-step", "why": "callers in step"}, run.verdict)
    calls, said = run("mine", behind, dry=True)
    check("#1175: behind, a dry run's verdict is behind, with no write and no diff",
          (run.verdict["verdict"], run.verdict["why"].startswith("would open an issue and a pull request for:"), opened(calls), "@@" in said)
          == ("behind", True, [], False), (run.verdict, opened(calls), said))
    run("mine", in_step, open_prs=["ci/9-org-workflow-callers"], dry=True)
    check("#1175 C4: its callers pull request still open is behind", run.verdict["verdict"] == "behind", run.verdict)
    run("other", in_step, dry=True)
    check("#1175: one repos.yml does not list is skipped", run.verdict["verdict"] == "skipped", run.verdict)


def drift_or_reason(repo, conf, labels, block, current=0):
    """drift(), or why the repository could not be checked: one repository
    that cannot be read, or whose template cannot be written, does not stop
    the report."""
    try:
        return drift(repo, conf, labels, block, current)
    except (RuntimeError, ValueError) as exc:
        return [f"could not be checked: {exc}"]


def dependabot_test(check, conf, labels, block):
    """The Dependabot templates and what `files` and `check` do with them (#178)."""
    templates_found = [DEPENDABOT_DEFAULT] + sorted(f"kinds/{k}/dependabot.yml" for k in os.listdir(os.path.join(CENTRAL, "kinds"))
                                                    if os.path.isfile(os.path.join(CENTRAL, "kinds", k, "dependabot.yml")))
    check("dependabot: the wordpress-plugin kind has its template", "kinds/wordpress-plugin/dependabot.yml" in templates_found, templates_found)
    names = {str(l["name"]) for l in labels}
    every = {"github-actions": ["/"], "npm": ["/"], "composer": ["/"], "docker": ["/"]}
    for path in templates_found:
        text = open(os.path.join(CENTRAL, path), encoding="utf-8").read()
        data = parse_yaml(text)
        updates = data.get("updates") or []
        ecos = sorted(u.get("package-ecosystem") for u in updates)
        if path == DEPENDABOT_DEFAULT or path == "kinds/wordpress-plugin/dependabot.yml":
            check(f"dependabot {path}: version 2, one entry per ecosystem the organisation's repositories use",
                  data.get("version") == 2 and ecos == sorted(every), updates)
        else:
            check(f"dependabot {path}: version 2, one entry for each ecosystem the kind keeps, github-actions among them",
                  data.get("version") == 2 and "github-actions" in ecos and set(ecos) <= set(every) and len(set(ecos)) == len(ecos), updates)
        # C2: daily, no cooldown, majors included, one pull request per ecosystem.
        check(f"C2 (#178) {path}: every ecosystem checked daily, with no cooldown and nothing ignored",
              all((u.get("schedule") or {}).get("interval") == "daily" and "cooldown" not in u and "ignore" not in u for u in updates), updates)
        groups = [g for u in updates for g in (u.get("groups") or {}).values()]
        check(f"C2 (#178) {path}: every group takes every dependency and every kind of update, majors included",
              groups and all(g.get("patterns") == ["*"] and not set(g) - {"patterns", "applies-to"} for g in groups), groups)
        check(f"C2 (#178) {path}: one group for the version updates and one for the security updates per ecosystem",
              all(sorted((g.get("applies-to") or "version-updates") for g in (u.get("groups") or {}).values()) == ["security-updates", "version-updates"] for u in updates), updates)
        check(f"dependabot {path}: labels the organisation has, Conventional Commit prefixes with their scope",
              all(set(u.get("labels") or []) <= names and (u.get("labels") or []) and (u.get("commit-message") or {}).get("prefix") in ("ci", "build")
                  and (u.get("commit-message") or {}).get("include") == "scope" for u in updates), (updates, sorted(names)))
        check(f"dependabot {path}: every entry has one `directories:` line to fill in",
              all(sum(1 for l in lines if DIRECTORIES_RE.match(l)) == 1 for _, lines in dependabot_entries(text)[1]), "")
        check(f"dependabot {path}: written with every ecosystem at the root, it is the template itself", render_dependabot(text, every, {}) == text, render_dependabot(text, every, {}))
    agent = open(os.path.join(CENTRAL, "kinds/ai-agent-plugin/dependabot.yml"), encoding="utf-8").read()
    got = parse_yaml(render_dependabot(agent, dependabot_ecosystems({"package.json", ".claude-plugin"}, {}), {}))
    check("dependabot (#552): a plugin for coding agents with a package.json gets its actions alone (what it bundles is its own to pin)",
          [u["package-ecosystem"] for u in got["updates"]] == ["github-actions"], got)
    try:
        render_dependabot(agent, dependabot_ecosystems({"package.json"}, {"npm": {"directories": ["/web"]}}), {"npm": {"directories": ["/web"]}})
        check("dependabot (#552): repos.yml adding to an ecosystem the kind does not keep stops it", False, "no error")
    except ValueError:
        check("dependabot (#552): repos.yml adding to an ecosystem the kind does not keep stops it", True)
    plugin = open(os.path.join(CENTRAL, "kinds/wordpress-plugin/dependabot.yml"), encoding="utf-8").read()
    check("dependabot: a kind's template, else the default", [dependabot_template(k) for k in ("wordpress-plugin", None, "nope", "../kinds/wordpress-plugin")]
          == ["kinds/wordpress-plugin/dependabot.yml", DEPENDABOT_DEFAULT, DEPENDABOT_DEFAULT, DEPENDABOT_DEFAULT], "")
    got = parse_yaml(render_dependabot(plugin, dependabot_ecosystems({"package.json", "composer.json", "readme.txt"}, {}), {}))
    check("C1 (#178): a plugin with a package.json and a composer.json gets github-actions, npm and composer, no docker",
          [u["package-ecosystem"] for u in got["updates"]] == ["github-actions", "npm", "composer"], got)
    got = parse_yaml(render_dependabot(plugin, dependabot_ecosystems({"readme.txt"}, {}), {}))
    check("C1 (#178): a plugin with no manifest gets github-actions alone", [u["package-ecosystem"] for u in got["updates"]] == ["github-actions"], got)
    extra = repos_conf.value(conf, ".github", "dependabot") or {}
    default = open(os.path.join(CENTRAL, DEPENDABOT_DEFAULT), encoding="utf-8").read()
    mine = render_dependabot(default, dependabot_ecosystems({"README.md", "runner"}, extra), extra)
    got = parse_yaml(mine)
    docker = [u for u in got["updates"] if u["package-ecosystem"] == "docker"]
    check("C1 (#178): an addition repos.yml allows (directories, ignore) is kept",
          docker and docker[0]["directories"] == ["/runner"] and docker[0]["ignore"][0]["dependency-name"] == "ubuntu", got)
    here = open(os.path.join(CENTRAL, DEPENDABOT), encoding="utf-8").read()
    check("C1 (#178): this repository's own .github/dependabot.yml is in step with its template", here == mine, mine)
    try:
        render_dependabot(default, {"pip": ["/"]}, {})
        check("dependabot: an ecosystem the template lacks stops it", False, "no error")
    except ValueError:
        check("dependabot: an ecosystem the template lacks stops it", True)
    check("repos.yml: `dependabot` names repositories, ecosystems of the templates, directories and ignore only", dependabot_problems(conf) == [], dependabot_problems(conf))
    bad = dependabot_problems({"dependabot": {"r": {"pip": {}, "npm": {"versioning-strategy": "auto"}, "docker": {"directories": ["runner"]}}, "s": ["npm"]}})
    check("repos.yml: an unknown ecosystem, a key it may not add, a relative directory and a list are refused", len(bad) == 4, bad)

    # C1 and C3 against a stand-in for gh: a plugin (package.json at its root)
    # whose dependabot.yml is the weekly one of before.
    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr
    weekly = plugin.replace("interval: daily", "interval: weekly")
    # The plugin's .distignore lists dx.mk already (#1255, #1288): None, one it has not.
    state = {"dependabot": weekly, "fixes": True, "policy": "kind: wordpress-plugin\n", "distignore": "/dx.mk\n"}
    calls, written = [], {}

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        calls.append(args)
        if joined.startswith("api repos/o/r/contents/.github/review-policy.yml"):
            return Out(state["policy"]) if state["policy"] else Out("", 1, "HTTP 404")
        if joined.startswith("api repos/o/r/contents/?ref="):
            root = [{"name": "package.json"}, {"name": "plugin.php"}, {"name": "readme.txt"}]
            root += [{"name": ".distignore"}] if state.get("distignore") is not None else []
            return Out(json.dumps(root + ([{"name": "Makefile"}] if state.get("makefile") is not None else [])))
        if joined.startswith("api repos/o/r/contents/.distignore?ref=main"):
            return Out(state["distignore"]) if state.get("distignore") is not None else Out("", 1, "HTTP 404")
        if joined.startswith("api repos/o/r/contents/Makefile?ref=main"):
            return Out(state["makefile"]) if state.get("makefile") is not None else Out("", 1, "HTTP 404")
        if joined.startswith("api repos/o/r/contents/plugin.php"):
            return Out("<?php\n/**\n * Plugin Name: R\n */\n")
        if joined.startswith(f"api repos/o/r/contents/{DEPENDABOT}?ref=main"):
            return Out(state["dependabot"]) if state["dependabot"] is not None else Out("", 1, "HTTP 404")
        if joined.startswith("api repos/o/r/contents/.github/CODEOWNERS"):
            return Out(conf["files"][".github/CODEOWNERS"])
        if joined.startswith("api repos/o/r/contents/AGENTS.md"):
            return Out(with_block("# AGENTS.md\n", block))
        if joined.startswith("api repos/o/r/contents/CLAUDE.md"):
            return Out("@AGENTS.md\n")
        if joined == "api repos/o/r/automated-security-fixes":
            return Out(json.dumps({"enabled": state["fixes"], "paused": False}))
        if args[:2] == ("label", "list"):
            return Out("[]")
        if args[:2] in (("pr", "list"), ("issue", "list")):
            return Out("[]")
        if args[:2] == ("issue", "create"):
            return Out("https://github.com/o/r/issues/7\n")
        if args[:2] == ("pr", "create"):
            return Out("https://github.com/o/r/pull/8\n")
        if "ref/heads/main" in joined:
            return Out(json.dumps({"object": {"sha": "abc"}}))
        if joined.startswith("api -X PUT repos/o/r/contents/"):
            payload = json.loads(input_text)
            written[args[3].split("/contents/", 1)[1]] = (payload["branch"], base64.b64decode(payload["content"]).decode())
            return Out("{}")
        if joined.startswith("api -X"):
            return Out("{}")
        if joined == "api repos/o/r":
            return Out("{}")
        return Out("", 1, "HTTP 404")
    global ORG
    saved_gh, saved_org = globals()["gh"], ORG
    repo = {"name": "r", "defaultBranchRef": {"name": "main"}}
    want = render_dependabot(plugin, {"github-actions": ["/"], "npm": ["/"]}, {})
    globals()["gh"], ORG = fake, "o"
    saved_listed = globals()["listed"]
    try:
        import contextlib
        import io
        new = drift(repo, conf, [], block)
        # The kind is repos.yml's only (#562): the plugin is listed there.
        globals()["listed"] = lambda name: {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}]}
        lines = drift(repo, conf, [], block)
        state["dependabot"], state["fixes"] = want, False
        in_step = drift(repo, conf, [], block)
        state["dependabot"] = None
        missing = drift(repo, conf, [], block)
        state["dependabot"] = weekly
        with contextlib.redirect_stdout(io.StringIO()):
            sync_files(repo, conf, block, False)
            files_wrote = dict(written)
            sync_files(repo, conf, block, False, part="dependabot")
    finally:
        globals()["gh"], ORG, globals()["listed"] = saved_gh, saved_org, saved_listed
    check("C3 (#178): the drift check names a dependabot.yml that differs, and its template",
          any(f"`{DEPENDABOT}` differs from its template, `kinds/wordpress-plugin/dependabot.yml`" in l for l in lines), lines)
    check("C3 (#178): one in step is not reported", not any("dependabot.yml" in l for l in in_step), in_step)
    check("#191: a repository repos.yml does not list is reported as new, with what detection proposes",
          any("is not in repos.yml `repos:`" in l and "detection proposes wordpress-plugin" in l for l in new), new)
    globals()["gh"], ORG = fake, "o"
    try:
        globals()["listed"] = lambda name: {"kinds": [{"kind": "web-api", "paths": ["**"]}]}
        check("#191: repos.yml's kind wins over the review policy's", repo_kind("o/r", "main") == "web-api", repo_kind("o/r", "main"))
        globals()["listed"] = lambda name: {"kinds": [{"kind": "web-api", "paths": ["**"]}]}
        check("#191: a review policy that names another kind is reported", any("says `kind: wordpress-plugin`, but repos.yml gives it web-api" in l for l in drift(repo, conf, [], block)), True)
        globals()["listed"] = lambda name: {"kinds": []}
        check("#191: an unclassified repository has no kind", repo_kind("o/r", "main") is None, repo_kind("o/r", "main"))
        lines_u = drift(repo, conf, [], block)
        check("#191: an unclassified one whose review policy names a kind, and that looks like one, is reported",
              (any("is unclassified in repos.yml; detection proposes wordpress-plugin" in l for l in lines_u), any("says `kind: wordpress-plugin`, but repos.yml gives it no kind" in l for l in lines_u)), (True, True))
        check("#377 C3: drift() does not list one whose review policy's kind brings its pack's ways",
              not any("declares no way to reproduce a bug" in l for l in lines_u), lines_u)
        state["policy"] = ""
        lines_n = drift(repo, conf, [], block)
        state["policy"] = "kind: wordpress-plugin\n"
        check("#377 C3: drift() lists a repository that declares no way (no kind, no repro:), and says what to declare",
              any("declares no way to reproduce a bug" in l for l in lines_n), lines_n)
        check("#734 B1: drift() lists a repository that declares no test-first, and not one whose kind's pack does",
              (any("declares no `test-first:`" in l for l in lines_n), any("declares no `test-first:`" in l for l in lines_u)), (True, False))
        # #479 C1: the one check before a pull request.
        globals()["listed"] = lambda name: {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}]}
        pre_pr_lines = {}
        for label, makefile in (("none", None), ("without", "check:\n\tphpunit\n"), ("with", ".PHONY: pre-pr\npre-pr: check\n")):
            state["makefile"] = makefile
            pre_pr_lines[label] = [l for l in drift(repo, conf, [], block) if "pre-pr" in l]
        state["makefile"] = None
        exempt = [l for l in drift(repo, dict(conf, **{"pre-pr": {"r": False}}), [], block) if "pre-pr" in l]
        check("#479 C1: drift() lists a repository with no Makefile, and one whose Makefile has no pre-pr target",
              (any("it has no Makefile" in l for l in pre_pr_lines["none"]), any("its Makefile has no `pre-pr` target" in l for l in pre_pr_lines["without"])), (True, True))
        check("#479 C1: one with a pre-pr target is not listed, nor one repos.yml says has none by design",
              (pre_pr_lines["with"], exempt), ([], []))
        check("#479 C1: drift() lists a plugin whose dx.mk is missing, the pack's `make pre-pr`",
              any("`dx.mk` is missing" in l for l in pre_pr_lines["with"]), pre_pr_lines["with"])
        state["makefile"] = ".PHONY: pre-pr\npre-pr: check\nWP_CLI_IMAGE ?= wordpress:cli\n"
        cli_lines = [l for l in drift(repo, conf, [], block) if "WP_CLI_IMAGE" in l]
        state["makefile"] = None
        check("#1068: drift() lists a Makefile that runs an unpinned wordpress:cli, not tools/versions.yml's WP-CLI",
              len(cli_lines) == 1 and "tools/versions.yml" in cli_lines[0], cli_lines)
        # #479 C1: `sync-repos.py pre-pr` writes the pack's `make pre-pr`.
        pre_pr_mod = _script("pre_pr", "pre-pr.py")
        fragment = pre_pr_mod.render_kind("wordpress-plugin")
        wrote, seen_calls, seen_written = {}, len(calls), dict(written)
        for label, makefile in (("none", None), ("own", "check:\n\tphpunit\n"), ("recipe", "pre-pr:\n\tnpm test\n"), ("no distignore", None), ("no kind", None)):
            state["distignore"] = None if label == "no distignore" else "/dx.mk\n"
            if label == "no kind":
                globals()["listed"] = lambda name: {"kinds": []}
                state["policy"] = ""
            state["makefile"] = makefile
            written.clear()
            with contextlib.redirect_stdout(io.StringIO()):
                sync_files(repo, conf, block, False, part="pre-pr")
            wrote[label] = {k: v[1] for k, v in written.items()}
        state["makefile"], state["policy"], state["distignore"] = None, "kind: wordpress-plugin\n", "/dx.mk\n"
        written.clear()
        written.update(seen_written)
        del calls[seen_calls:]
        got = (wrote["none"].get("dx.mk") == fragment, wrote["none"].get("Makefile"), pre_pr_mod.has_target(wrote["none"].get("dx.mk")))
        check("#479 C1: a plugin with no Makefile gets dx.mk, the pack's pre-pr, and a Makefile that includes it", got == (True, "include dx.mk\n", True), got)
        check("#479 C1: one with a Makefile keeps its own rules, the include last (its default goal kept)",
              wrote["own"].get("Makefile") == "check:\n\tphpunit\n\ninclude dx.mk\n", wrote["own"].get("Makefile"))
        check("#479 C1: one whose own pre-pr has a recipe gets dx.mk, its Makefile left as it is", sorted(wrote["recipe"]) == ["dx.mk"], wrote["recipe"])
        check("#1288 C1: a plugin with no .distignore gets the pack's default in the same pull request; one that lists dx.mk, none",
              (wrote["no distignore"].get(".distignore") == pre_pr_mod.default_distignore("wordpress-plugin"), ".distignore" in wrote["none"]), (True, False))
        check("#956: a repository of no kind gets dx.mk, the security gate's, and the include",
              (wrote["no kind"].get("dx.mk") == pre_pr_mod.render_kind(None), wrote["no kind"].get("Makefile")) == (True, "include dx.mk\n"), wrote["no kind"])
    finally:
        globals()["gh"], ORG, globals()["listed"] = saved_gh, saved_org, saved_listed
    check("C3 (#178): a missing one is", any(f"`{DEPENDABOT}` is missing" in l for l in missing), missing)
    check("#377: a plugin, whose pack declares its ways, is not said to lack one", not any("no way to reproduce" in l for l in lines), lines)
    # #377 C3: the audit lists every repository that declares no way.
    way = {"layer": "logic", "test": "tests/repro/test_issue_{n}.py", "run": "pytest {test}", "junit": "build/repro.xml"}
    org_conf = {"repos": {"plugin": {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}]}}, "repro": {"api": {"ways": {"pytest": way}}, "scratch": False}}
    trees = {"api": None, "plugin": None, "own": None, "py": ("python-pytest", "pytest", way), "site": None, "scratch": None}
    owns = {"own": {"repro": {"ways": {"pytest": way}}}}
    gaps = {n: repro_gap(org_conf, n, owns.get(n, {}), lambda n=n: trees[n]) for n in trees}
    check("#377 C3: the audit lists every repository with no way, and only those", sorted(n for n, g in gaps.items() if g) == ["py", "site"], gaps)
    check("#377 C3: with the way its stack proposes, or that none is recognised",
          ("proposes the `pytest` way" in gaps["py"], "declare one by hand" in gaps["site"]), (gaps["py"], gaps["site"]))
    check("drift: Dependabot security updates off are reported, on are not",
          any("security updates are off" in l for l in in_step) and not any("security updates" in l for l in lines), (lines, in_step))
    prs = [a for a in calls if a[:2] == ("pr", "create")]
    check("#187: `files` leaves the Dependabot file to its own run (with the shared files in step, it writes nothing)", files_wrote == {}, sorted(files_wrote))
    check("C1 (#178): `dependabot` writes the template's dependabot.yml, with the plugin's ecosystems, in a pull request that closes its issue",
          written.get(DEPENDABOT) == ("chore/7-org-dependabot", want) and len(prs) == 1 and "Closes #7" in prs[0][prs[0].index("--body") + 1], (sorted(written), prs))
    check("C1 (#178): the files in step are not rewritten", sorted(written) == [DEPENDABOT], sorted(written))
    saved_drift = globals()["drift"]
    for exc in (ValueError("the template has no entry for pip"), RuntimeError("could not read x")):
        def failing(*a, exc=exc, **k):
            raise exc
        globals()["drift"] = failing
        try:
            got = drift_or_reason(repo, conf, [], block)
        finally:
            globals()["drift"] = saved_drift
        check(f"check: a repository whose drift raises {type(exc).__name__} is reported as not checked, not a stop",
              got == [f"could not be checked: {exc}"], got)


def security_visibility_test(check):
    """#603: repos.yml `security: configuration` by visibility. A public
    repository gets the public one, the default for new public ones only;
    a private one with no private entry gets nothing, with no write, and is
    in step; a private one with one gets it, the default for new private
    and internal ones."""
    import contextlib
    import io

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr

    def run(mapping, visibility, attached=None, defaults=(), sync=True):
        calls = []

        def fake(*args, check=True, input_text=None):
            joined = " ".join(args)
            calls.append(joined)
            if joined == "api orgs/o/code-security/configurations?per_page=100":
                return Out(json.dumps([{"id": 5, "name": "Pub"}, {"id": 6, "name": "Priv"}]))
            if joined == "api repos/o/r/code-security-configuration":
                return Out(json.dumps({"configuration": {"id": attached}})) if attached else Out("", 1, "HTTP 404 Not Found")
            if joined == "api orgs/o/code-security/configurations/defaults":
                return Out(json.dumps([{"default_for_new_repos": scope, "configuration": {"id": cid}} for cid, scope in defaults]))
            if joined == "api repos/o/r":
                return Out(json.dumps({"id": 99}))
            return Out("{}")
        saved = {n: globals()[n] for n in ("gh", "ORG", "SECURITY_CONFIGS", "listed", "property_values")}
        repo = {"name": "r", "visibility": visibility}
        conf = {"security": {"configuration": mapping}, "repos": {"r": {"project": 1}}}
        try:
            globals().update(gh=fake, ORG="o", SECURITY_CONFIGS={}, listed=lambda n: {}, property_values=lambda names: {"r": "true"})
            with contextlib.redirect_stdout(io.StringIO()) as out:
                if sync:
                    sync_security(repo, conf, False)
            lines = adoption_drift(repo, conf)
            org_lines = org_drift_security(conf)
        finally:
            globals().update(saved)
        return [c for c in calls if " -X " in c], out.getvalue(), lines, org_lines

    writes, said, lines, _ = run({"public": "Pub"}, "PUBLIC")
    check("#603: a public repository gets the public configuration, the default for new public ones only",
          writes == ["api -X POST orgs/o/code-security/configurations/5/attach --input -",
                     "api -X PUT orgs/o/code-security/configurations/5/defaults -f default_for_new_repos=public"], writes)
    check("#603: a public repository without it is drift", any("`Pub` is not attached" in l for l in lines), lines)
    for vis in ("PRIVATE", "INTERNAL"):
        writes, said, lines, _ = run({"public": "Pub"}, vis)
        check(f"#603: a {vis.lower()} repository with no private configuration gets nothing, says so, and is not drift",
              (writes, "none attached" in said, [l for l in lines if "security configuration" in l]), ([], True, []))
    writes, said, lines, _ = run({"public": "Pub", "private": "Priv"}, "PRIVATE")
    check("#603: a private repository with a private configuration gets it, the default for new private and internal ones",
          writes == ["api -X POST orgs/o/code-security/configurations/6/attach --input -",
                     "api -X PUT orgs/o/code-security/configurations/6/defaults -f default_for_new_repos=private_and_internal"], writes)
    writes, _, _, _ = run({"public": "Pub", "private": "Pub"}, "PRIVATE")
    check("#603: one configuration named for both visibilities is the default for all", writes[-1:] == ["api -X PUT orgs/o/code-security/configurations/5/defaults -f default_for_new_repos=all"], writes)
    _, _, _, org_lines = run({"public": "Pub", "private": "Missing"}, "PUBLIC")
    check("#603: the organisation's drift names a mapped configuration it does not have", any("`Missing`" in l for l in org_lines), org_lines)
    _, _, _, org_lines = run({"public": "Pub"}, "PUBLIC", defaults=[(5, "public")])
    check("#603: and nothing when every mapped one exists and is the default for its visibility", org_lines == [], org_lines)
    # PR #605 review: an attached configuration still the default for every
    # visibility (#562's `all`) is narrowed, and is drift until it is.
    writes, said, lines, org_lines = run({"public": "Pub"}, "PUBLIC", attached=5, defaults=[(5, "all")])
    check("#603: an attached configuration still the default for all is narrowed to public, with no attach",
          writes == ["api -X PUT orgs/o/code-security/configurations/5/defaults -f default_for_new_repos=public"], writes)
    check("#603: and the organisation's drift says its default is `all`, not `public`",
          any("`Pub` is the default for new repositories `all`, not `public`" in l for l in org_lines), org_lines)
    check("#603: an attached configuration is not repository drift", [l for l in lines if "security configuration" in l] == [], lines)
    writes, _, _, _ = run({"public": "Pub"}, "PUBLIC", attached=5, defaults=[(5, "public")])
    check("#603: an attached configuration that is already the default for its visibility gets no write", writes == [], writes)
    _, _, _, org_lines = run({"public": "Missing", "private": "Gone"}, "PUBLIC", sync=False)
    check("#603: the organisation's drift names every mapped configuration it does not have, not the first alone",
          any("`Missing`" in l for l in org_lines) and any("`Gone`" in l for l in org_lines), org_lines)


def adopt_test(check, conf, labels, block):
    """#562, C1: `adopt --repo NAME` against a stand-in for gh: the property
    written (and the rulesets moved to it once every adopted repository
    holds it), the code security configuration attached, the org-sync pull
    requests opened for the callers, pre-pr and dependabot, the Project
    linked, and no other call."""
    def eq(name, got, want):
        check(name, got == want, got)

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr
    entry = {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"], "roles": ["back", "front"]}], "project": 14}
    # A plain name: every visibility, the default for all new repositories.
    cfg = {**conf, "security": {**(conf.get("security") or {}), "configuration": "DiluxOne"}, "repos": {**(conf.get("repos") or {}), "new": entry}}
    repo = {"name": "new", "visibility": "PUBLIC", "defaultBranchRef": {"name": "main"}}
    every = [repo, {"name": "old", "visibility": "PUBLIC", "defaultBranchRef": {"name": "main"}}]
    named = {"id": 3, "name": "org: main", "target": "branch", "enforcement": "active", "source_type": "Organization",
             "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}, "repository_name": {"include": ["old"], "exclude": []}},
             "rules": [{"type": "pull_request"}], "bypass_actors": []}
    moved = with_property_condition(named)
    state = {"values": {"old": None, "new": None}, "attached": None, "default": None, "org": ["old", "new"]}
    calls, opened = [], []

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        calls.append(joined)
        if joined == "api orgs/o/code-security/configurations?per_page=100":
            return Out(json.dumps([{"id": 5, "name": cfg["security"]["configuration"]}, {"id": 1, "name": "GitHub recommended"}]))
        if joined == "api repos/o/new/code-security-configuration":
            return Out(json.dumps({"configuration": {"id": state["attached"]}})) if state["attached"] else Out("", 1, "HTTP 404")
        if joined == "api repos/o/new":
            return Out(json.dumps({"id": 99}))
        if joined == "api -X POST orgs/o/code-security/configurations/5/attach --input -":
            if json.loads(input_text) == {"scope": "selected", "selected_repository_ids": [99]}:
                state["attached"] = 5
            return Out("{}")
        if joined == "api orgs/o/code-security/configurations/defaults":
            return Out(json.dumps([{"default_for_new_repos": state["default"], "configuration": {"id": 5}}] if state["default"] else []))
        if joined == "api -X PUT orgs/o/code-security/configurations/5/defaults -f default_for_new_repos=all":
            state["default"] = "all"
            return Out("{}")
        if joined.startswith("api orgs/o/properties/schema/"):
            return Out("{}")
        if joined == "repo list o --no-archived --limit 1000 --json name":
            return Out(json.dumps([{"name": n} for n in state["org"]]))
        if joined.startswith("api --paginate --slurp orgs/o/properties/values"):
            return Out(json.dumps([[{"repository_name": n, "properties": [{"property_name": ADOPTED, "value": v}]} for n, v in state["values"].items()]]))
        if joined == "api -X PATCH orgs/o/properties/values --input -":
            body = json.loads(input_text)
            for n in body["repository_names"]:
                state["values"][n] = body["properties"][0]["value"]
            return Out("")
        return Out("{}")
    ran = []
    stubs = {"sync_labels": "labels", "sync_settings": "settings", "sync_own_checks": "own-checks", "sync_merge_queue": "merge-queue"}
    saved = {n: globals()[n] for n in list(stubs) + ["gh", "listed", "open_change", "sync_callers", "sync_files", "ORG", "ORG_RULESETS", "org_commit", "delete_retired_labels"]}
    real_files = globals()["sync_files"]
    retired_deleted = []
    try:
        for n, part in stubs.items():
            globals()[n] = (lambda part: lambda *a, **k: ran.append(part))(part)
        globals()["delete_retired_labels"] = lambda r, dry, **k: retired_deleted.append((r["name"], ran[-1:])) or 0
        globals()["sync_callers"] = lambda r, c, dry: ran.append("callers") or opened.append("callers")
        globals()["sync_files"] = lambda r, c, b, dry, part="files": ran.append(part) or opened.append(part)
        globals().update(gh=fake, ORG="o", ORG_RULESETS=[named], listed=lambda n: cfg["repos"].get(n))
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()) as out:
            adopt(repo, cfg, labels, block, every, False)
    finally:
        globals().update(saved)
    eq("#562 C1: adopt runs every part, in order", ran, ["labels", "settings", "files", "callers", "pre-pr", "dependabot", "own-checks", "merge-queue"])
    eq("#805 C1: adopt deletes the retired labels right after creating labels.yml's", retired_deleted, [("new", ["labels"])])
    eq("#562 C1: it writes the property, on every adopted repository before the rulesets move to it", state["values"], {"old": "true", "new": "true"})
    want_calls = [
        "api orgs/o/code-security/configurations?per_page=100", "api repos/o/new/code-security-configuration", "api repos/o/new",
        "api -X POST orgs/o/code-security/configurations/5/attach --input -",
        "api orgs/o/code-security/configurations/defaults",
        "api -X PUT orgs/o/code-security/configurations/5/defaults -f default_for_new_repos=all",
        f"api orgs/o/properties/schema/{ADOPTED}", "repo list o --no-archived --limit 1000 --json name",
        "api --paginate --slurp orgs/o/properties/values?per_page=100", "api -X PATCH orgs/o/properties/values --input -",
        "api --paginate --slurp orgs/o/properties/values?per_page=100", "api -X PUT orgs/o/rulesets/3 --input -",
        "project link 14 --owner o --repo o/new"]
    eq("#562 C1: it attaches the configuration, writes the property, moves the ruleset and links the Project, with no other call", calls, want_calls)
    eq("#562 C1: the ruleset keeps every field but its repositories, now those with the property",
          (moved["rules"], moved["conditions"]["ref_name"], "repository_name" in moved["conditions"], moved["conditions"]["repository_property"]["include"][0]["name"], "id" in moved),
          (named["rules"], named["conditions"]["ref_name"], False, ADOPTED, False))
    eq("#562 C1: a ruleset covering by the property covers an adopted repository, and only one", (covers(moved, "x", True), covers(moved, "x", False)), (True, False))
    # What org-adopt.yml adopts comes from the property, not from the push.
    try:
        globals().update(gh=fake, ORG="o", ORG_RULESETS=[named], listed=lambda n: cfg["repos"].get(n))
        before_move = not_adopted(every)
        globals()["ORG_RULESETS"] = [dict(named, conditions=moved["conditions"])]
        state["values"] = {"old": "true", "new": None}
        after_move = not_adopted(every)
        state["values"] = {"old": "true", "new": "true"}
        none_left = not_adopted(every)
    finally:
        globals().update(saved)
    eq("#562 C5: `pending` names a listed repository without the property, nothing before the rulesets move, and none once all hold it",
       (before_move, after_move, none_left), (None, ["new"], []))
    # Again, in step: nothing is written.
    calls.clear()
    try:
        globals().update(gh=fake, ORG="o", ORG_RULESETS=[dict(named, conditions=moved["conditions"])], listed=lambda n: cfg["repos"].get(n))
        with contextlib.redirect_stdout(io.StringIO()):
            sync_security(repo, cfg, False)
            sync_rulesets([repo], every, False)
    finally:
        globals().update(saved)
    eq("#562 C1: run again, in step, it only reads", [c for c in calls if " -X " in c], [])
    # A ruleset whose list of names covers a repository repos.yml does not
    # list (or excludes) is not moved: that repository would lose it.
    for label, include, exclude, org_names, want in (
            ("names an unlisted repository", ["old", "stray"], [], ["old", "new", "stray"], ["stray"]),
            ("uses ~ALL over an unlisted repository", ["~ALL"], [], ["old", "new", "other"], ["other"]),
            ("uses a pattern over an unlisted repository", ["o*"], [], ["old", "new", "other"], ["other"]),
            ("uses ~ALL, the unlisted one excluded", ["~ALL"], ["other"], ["old", "new", "other"], []),
            ("names a repository that no longer exists (or is archived)", ["old", "gone"], [], ["old", "new"], [])):
        calls.clear()
        state.update(values={"old": None, "new": None}, org=org_names)
        wide = dict(named, conditions={**named["conditions"], "repository_name": {"include": include, "exclude": exclude}})
        err = None
        try:
            globals().update(gh=fake, ORG="o", ORG_RULESETS=[wide], listed=lambda n: cfg["repos"].get(n))
            with contextlib.redirect_stdout(io.StringIO()):
                sync_rulesets([repo], every, False)
        except RuntimeError as exc:
            err = str(exc)
        finally:
            globals().update(saved)
        writes = [c for c in calls if " -X " in c]
        if want:
            check(f"#562: a ruleset that {label} is not moved, and the error names {want}",
                  err is not None and all(n in err for n in want) and not writes, (err, writes))
        else:
            check(f"#562: a ruleset that {label} is moved", err is None and "api -X PUT orgs/o/rulesets/3 --input -" in writes, (err, writes))
    state["org"] = ["old", "new"]
    # The pull requests it opens are the org-sync lane's runs.
    modes = []
    root = [{"name": "composer.json"}, {"name": "plugin.php"}, {"name": ".distignore"}]
    current = max(int(v) for t in templates().values() for v in USES_RE.findall(t[0]))

    def repo_gh(*args, check=True, input_text=None):
        joined = " ".join(args)
        if args[:2] == ("pr", "list"):
            return Out("[]")
        if joined.startswith("api repos/o/new/contents/?ref="):
            return Out(json.dumps(root))
        if joined.startswith("api repos/o/new/contents/.github/workflows"):
            return Out("[]")
        if joined.startswith("api repos/o/new/contents/.distignore"):
            return Out("/dx.mk\n")
        if "git/matching-refs/tags/v" in joined:
            return Out(json.dumps([[{"ref": f"refs/tags/v{current}"}]]))
        return Out("", 1, "HTTP 404")
    try:
        globals().update(gh=repo_gh, ORG="o", listed=lambda n: cfg["repos"].get(n),
                         open_change=lambda *a, mode=None, **k: modes.append((mode, sorted(a[2]))))
        with contextlib.redirect_stdout(io.StringIO()):
            real_files(repo, cfg, block, False, part="pre-pr")
            real_files(repo, cfg, block, False, part="dependabot")
            saved["sync_callers"](repo, cfg, False)
    finally:
        globals().update(saved)
    eq("#562 C1: the pre-pr, dependabot and callers pull requests are the org-sync lane's runs",
          [m for m, _ in modes], ["pre-pr", "dependabot", "callers"])
    check("#562 C1: each writes only the paths its run covers",
          all(files and all(any(autonomy.path_matches(p, pat) for pat in lane_paths(m)) for p in files) for m, files in modes), modes)
    check("#562 C1: one with no project is said, never left silent",
          "no Project" in _said(lambda: sync_project({"name": "x"}, {"repos": {"x": {"kinds": []}}}, False)))


def environments_test(check):
    """#1529 C3: the environments of the central repository that hold a key
    (`engine-merge`, `release`) are data, org.yml `environments`: each limited
    to its branches (`main`) and tags, by custom policies, never protected
    branches, and never bypassed by an admin. What GitHub holds otherwise is
    drift, and `sync-repos.py environments` writes it back, against a
    stand-in for gh."""
    data = environments_conf(org.load())
    check("#1529 C3: org.yml names engine-merge and release", {"engine-merge", "release"} <= set(data), sorted(data))
    check("#1529 C3: each is limited to main", all(spec["branches"] == ["main"] for spec in data.values()), data)
    check("#1529 C3: no environment that holds a key opens to a tag", all(spec["tags"] == [] for spec in data.values()), data)
    check("#1529 C3: an environment open to a tag is refused, never written",
          _raises(lambda: environments_conf({"environments": {"x": {"branches": ["main"], "tags": ["v*.*.*"]}}})), "")
    body = environment_body(data["release"])
    check("#1529 C3: no admin bypasses it, and custom policies alone deploy",
          body == {"can_admins_bypass": False, "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}, body)
    check("#1529 C3: an admin bypass in org.yml is refused, never written",
          _raises(lambda: environments_conf({"environments": {"x": {"branches": ["main"], "admin-bypass": True}}})), "")
    check("#1529 C3: an environment open to every branch is refused",
          _raises(lambda: environments_conf({"environments": {"x": {"branches": []}}})), "")
    good = {"can_admins_bypass": False, "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}}
    pols = [{"id": 1, "name": "main", "type": "branch"}]
    spec = {"branches": ["main"], "tags": []}
    check("#1529 C3: an environment as the data says has no drift", environment_drift("engine-merge", spec, good, pols) == [], environment_drift("engine-merge", spec, good, pols))
    lines = environment_drift("engine-merge", spec, dict(good, can_admins_bypass=True), pols + [{"id": 2, "name": "*", "type": "branch"}])
    check("#1529 C3: an admin bypass and a branch beyond main are drift",
          len(lines) == 2 and any("admin" in ln for ln in lines) and any("`*`" in ln for ln in lines), lines)
    check("#1529 C3: an environment GitHub lacks is drift", environment_drift("release", spec, None, []) != [], "")
    check("#1529 C3: an environment any branch may deploy to is drift",
          environment_drift("engine-merge", spec, {"can_admins_bypass": False, "deployment_branch_policy": None}, []) != [], "")

    class Out:
        def __init__(self, stdout="", returncode=0):
            self.stdout, self.returncode, self.stderr = stdout, returncode, ""
    calls = []

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        calls.append((joined, json.loads(input_text) if input_text else None))
        if joined.endswith("/deployment-branch-policies?per_page=100"):
            return Out(json.dumps({"branch_policies": [{"id": 7, "name": "*", "type": "branch"}, {"id": 8, "name": "main", "type": "branch"}]}))
        return Out("{}")
    sync_environments({"engine-merge": spec}, False, run=fake, repo="o/.github")
    said = [c for c, _ in calls]
    check("#1529 C3: the sync writes no admin bypass and custom policies",
          calls[0] == ("api -X PUT repos/o/.github/environments/engine-merge --input -", good), calls[:1])
    check("#1529 C3: the sync deletes a policy beyond the data and keeps main",
          "api -X DELETE repos/o/.github/environments/engine-merge/deployment-branch-policies/7" in said
          and not any(c.startswith("api -X POST") for c in said)
          and not any(c.endswith("/8") for c in said), said)
    calls.clear()
    sync_environments({"engine-merge": spec}, True, run=fake, repo="o/.github")
    check("#1529 C3: a dry run writes nothing", all(" -X " not in c for c, _ in calls), calls)


def verdict_sync_test(check):
    """#1529 C6: the central repository's "own checks" requires the merge
    verdict by dilux-gate's integration id (org.yml `identities.gate`), and
    no other repository's does yet (the maintainer's answer: its own issue
    first publishes the verdict there). A second run of the sync, once the
    first wrote, finds no drift: in the required verdict, the tag bypass and
    the environments' policies."""
    gate = identity("gate")
    want = {"context": "Merge verdict", "integration_id": 6345823}
    check("#1529 C6: org.yml names dilux-gate, its check and its environment",
          (gate.get("app"), gate.get("id"), gate.get("check"), gate.get("environment")) == ("dilux-gate", 6345823, "Merge verdict", "engine-merge"), gate)
    check("#1529 C6: the central repository requires the verdict by dilux-gate's id", required_verdict(".github") == want, required_verdict(".github"))
    check("#1529 C6: another repository does not, yet", required_verdict("other") is None, required_verdict("other"))
    two = ["Scripts (self-tests)", "test-first / Test first"]
    body = own_checks_body(two, want)
    got = body["rules"][0]["parameters"]["required_status_checks"]
    check("#1529 C6: \"own checks\" requires the contexts, and the verdict from dilux-gate alone",
          got == [{"context": c} for c in two] + [want], got)
    ruleset = dict(body, id=5, source_type="Repository")
    check("#1529 C6: once written, no drift", not required_checks_drift(ruleset, two, want), "")
    anyapp = dict(ruleset, rules=[required_status_rule(two + ["Merge verdict"])])
    check("#1529 C1/C6: the verdict from any App is drift", required_checks_drift(anyapp, two, want), "")
    actions = dict(ruleset, rules=[required_status_rule(two, dict(want, integration_id=15368))])
    check("#1529 C1/C6: the verdict from GitHub Actions is drift", required_checks_drift(actions, two, want), "")
    check("#1529 C6: without the verdict is drift", required_checks_drift(dict(ruleset, rules=[required_status_rule(two)]), two, want), "")
    check("#1529 C6: elsewhere, the contexts alone are in step", not required_checks_drift(dict(ruleset, rules=[required_status_rule(two)]), two), "")
    put = with_required_checks(dict(ruleset, rules=[{"type": "deletion"}, required_status_rule(two)]), two, want)
    check("#1529 C6: the update adds the verdict by dilux-gate's id and keeps the other rules",
          put["rules"] == [{"type": "deletion"}, required_status_rule(two, want)] and not required_checks_drift(put, two, want), put["rules"])

    # The environments: a stand-in for GitHub that keeps what the sync writes.
    class Out:
        def __init__(self, stdout="", returncode=0):
            self.stdout, self.returncode, self.stderr = stdout, returncode, ""
    state = {"engine-merge": {"env": {"can_admins_bypass": True, "deployment_branch_policy": None},
                              "pols": [{"id": 1, "name": "*", "type": "branch"}]}}
    ids = [10]

    def fake(*args, check=True, input_text=None):
        path = next(a for a in args if a.startswith("repos/")).split("?")[0]
        name = path.split("/environments/", 1)[1].split("/")[0]
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        env = state.get(name)
        if method == "PUT":
            state.setdefault(name, {"pols": []})["env"] = json.loads(input_text)
            return Out("{}")
        if method == "DELETE":
            env["pols"] = [p for p in env["pols"] if str(p["id"]) != path.rsplit("/", 1)[1]]
            return Out("")
        if method == "POST":
            ids[0] += 1
            env["pols"].append(dict(json.loads(input_text), id=ids[0]))
            return Out("{}")
        if env is None:
            return Out("", 1)
        if path.endswith("/deployment-branch-policies"):
            return Out(json.dumps({"branch_policies": env["pols"]}))
        return Out(json.dumps(env["env"]))
    envs = environments_conf(org.load())
    check("#1529 C6: before the sync, the environments drift", environments_drift(envs, run=fake) != [], "")
    sync_environments(envs, False, run=fake)
    check("#1529 C6: run again after the sync, the environments do not drift",
          environments_drift(envs, run=fake) == [], environments_drift(envs, run=fake))


def tag_bypass_test(check):
    """#1529 C4: the engine's moving tags (`v7`, `v7-next`) are moved by
    dilux-release alone. The central repository's own tag rulesets that
    cover them let no App but dilux-release bypass them (dilux-bot leaves);
    an organisation's tag ruleset that covers them lets dilux-release too,
    and keeps the others (the products' releases are a follow-up)."""
    rel, bot = 777, 5055857
    tags = {"include": ["refs/tags/v7", "refs/tags/v7-next"], "exclude": []}
    own = {"id": 26336770, "name": "version tag creation", "target": "tag", "source_type": "Repository", "enforcement": "active",
           "conditions": {"ref_name": tags}, "rules": [{"type": "update"}],
           "bypass_actors": [{"actor_id": bot, "actor_type": "Integration", "bypass_mode": "always"},
                             {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}]}
    orgr = {"id": 9, "name": "org: release tags", "target": "tag", "source_type": "Organization", "enforcement": "active",
            "conditions": {"ref_name": {"include": ["~ALL"], "exclude": []}}, "rules": [{"type": "deletion"}],
            "bypass_actors": [{"actor_id": bot, "actor_type": "Integration", "bypass_mode": "always"}]}
    branch = {"id": 3, "name": "org: main", "target": "branch", "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"]}}, "bypass_actors": []}
    other = {"id": 4, "name": "plugin tags", "target": "tag", "source_type": "Repository", "conditions": {"ref_name": {"include": ["refs/tags/1.*"]}},
             "bypass_actors": [{"actor_id": bot, "actor_type": "Integration", "bypass_mode": "always"}]}
    check("#1529 C4: a tag ruleset on v7 covers the engine's tags", covers_engine_tags(own) and covers_engine_tags(orgr), "")
    check("#1529 C4: a branch ruleset or one on other tags does not", not covers_engine_tags(branch) and not covers_engine_tags(other), "")
    got = engine_tag_bypass(own, rel)
    check("#1529 C4: dilux-bot leaves the central repository's tag ruleset, dilux-release joins, a role stays",
          sorted((a["actor_type"], a["actor_id"]) for a in got) == [("Integration", rel), ("RepositoryRole", 5)], got)
    got = engine_tag_bypass(orgr, rel)
    check("#1529 C4: an organisation's tag ruleset keeps its Apps and lets dilux-release too",
          sorted(a["actor_id"] for a in got) == sorted([bot, rel]), got)
    lines = tag_bypass_drift([own, orgr, branch, other], rel)
    check("#1529 C4: dilux-bot in the bypass of v7 is drift, and dilux-release missing",
          any("version tag creation" in ln and "5055857" in ln for ln in lines) and any("org: release tags" in ln and "dilux-release" in ln for ln in lines)
          and not any("plugin tags" in ln or "org: main" in ln for ln in lines), lines)
    fixed = [dict(own, bypass_actors=engine_tag_bypass(own, rel)), dict(orgr, bypass_actors=engine_tag_bypass(orgr, rel)), branch, other]
    check("#1529 C4: once written, no drift", tag_bypass_drift(fixed, rel) == [], tag_bypass_drift(fixed, rel))
    check("#1529 C4: no ruleset of the central repository on v7 is drift",
          any("no tag ruleset" in ln for ln in tag_bypass_drift([orgr], rel)), tag_bypass_drift([orgr], rel))
    check("#1529 C4: org.yml names dilux-release, its environment `release`",
          identity("release") == {"app": "dilux-release", "environment": "release"}, identity("release"))


def required_split_test(check):
    """#748 C2: the required workflow split out of "org: main" into "org:
    required workflow", which leaves the test repository out by the test
    property once it has its own pull-request caller, against a stand-in for
    gh; and the drift check's four findings."""
    def eq(name, got, want):
        check(name, got == want, got)

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr
    flow = {"type": "workflows", "parameters": {"do_not_enforce_on_create": True, "workflows": [
        {"path": ".github/workflows/org-pull-request.yml", "repository_id": 1, "ref": "refs/tags/v7"}]}}
    refs = {"include": ["~DEFAULT_BRANCH"], "exclude": []}
    bypass = [{"actor_id": 333187390, "actor_type": "Integration", "bypass_mode": "always"}]
    main = {"id": 3, "name": MAIN_RULESET, "target": "branch", "enforcement": "active", "source_type": "Organization", "bypass_actors": bypass,
            "conditions": {"ref_name": refs, **property_condition()},
            "rules": [{"type": "pull_request"}, {"type": "deletion"}, {"type": "required_signatures"}, flow]}
    every = [{"name": "old"}, {"name": TEST_REPO}]

    gate = {"id": 4, "name": REQUIRED_PIPELINE, "source_type": "Repository"}

    def run(rulesets, caller=True, values=None, own=(gate,)):
        state = {"values": dict(values or {}), "calls": [], "bodies": []}

        def fake(*args, check=True, input_text=None):
            joined = " ".join(args)
            state["calls"].append(joined)
            if input_text is not None:
                state["bodies"].append((joined, json.loads(input_text)))
            if joined == f"api --paginate --slurp repos/o/{TEST_REPO}/rulesets?includes_parents=false&per_page=100":
                return Out(json.dumps([list(own)]))
            if joined == f"api repos/o/{TEST_REPO}/rulesets/4":
                return Out(json.dumps(gate))
            if joined.startswith("api orgs/o/properties/schema/"):
                return Out("{}")
            if joined.startswith("api --paginate --slurp orgs/o/properties/values"):
                return Out(json.dumps([[{"repository_name": n, "properties": [{"property_name": ADOPTED, "value": "true"}]
                                         + ([{"property_name": TEST_PROPERTY, "value": state["values"][n]}] if n in state["values"] else [])} for n in ("old", TEST_REPO)]]))
            if joined == "api -X PATCH orgs/o/properties/values --input -":
                body = json.loads(input_text)
                for n in body["repository_names"]:
                    state["values"][n] = body["properties"][0]["value"]
                return Out("")
            if joined == f"api repos/o/{TEST_REPO}/contents/{TEST_CALLER}":
                return Out("{}") if caller else Out("", 1, "HTTP 404")
            return Out("{}")
        saved = {n: globals()[n] for n in ("gh", "ORG", "ORG_RULESETS", "listed")}
        import contextlib
        import io
        try:
            globals().update(gh=fake, ORG="o", ORG_RULESETS=rulesets, listed=lambda n: {"kinds": []})
            with contextlib.redirect_stdout(io.StringIO()) as out:
                sync_rulesets(every, every, False)
        finally:
            globals().update(saved)
        state["out"] = out.getvalue()
        return state
    st = run([main])
    posts = [b for c, b in st["bodies"] if c == "api -X POST orgs/o/rulesets --input -"]
    puts = [b for c, b in st["bodies"] if c == "api -X PUT orgs/o/rulesets/3 --input -"]
    eq("#748 C2: the required workflow's ruleset is created with ref_name and repository_property, the test property excluded",
       [(b["name"], b["conditions"]["ref_name"], b["conditions"]["repository_property"]) for b in posts],
       [(REQUIRED_RULESET, refs, {"include": [{"name": ADOPTED, "property_values": ["true"], "source": "custom"}], "exclude": [test_exclusion()]})])
    eq("#748 C2: it carries \"org: main\"'s workflows rule unchanged, at v7, with its target, enforcement and bypass actors",
       [(b["rules"], b["target"], b["enforcement"], b["bypass_actors"]) for b in posts], [([flow], "branch", "active", bypass)])
    eq("#748 C2: \"org: main\" keeps its other rules, complete conditions and all, for the test repository too",
       [([r["type"] for r in b["rules"]], b["conditions"]["ref_name"], b["conditions"]["repository_property"]["exclude"]) for b in puts],
       [(["pull_request", "deletion", "required_signatures"], refs, [])])
    eq("#748 C2: it is created before the rule is taken out of \"org: main\"",
       st["calls"].index("api -X POST orgs/o/rulesets --input -") < st["calls"].index("api -X PUT orgs/o/rulesets/3 --input -"), True)
    eq("#748 C2: the test property is set to true on the test repository alone, before the ruleset excludes it",
       (st["values"], [b["repository_names"] for c, b in st["bodies"] if "PATCH" in c],
        st["calls"].index("api -X PATCH orgs/o/properties/values --input -") < st["calls"].index("api -X POST orgs/o/rulesets --input -")),
       ({TEST_REPO: "true"}, [[TEST_REPO]], True))
    required = dict(posts[0], id=8, source_type="Organization")
    kept = dict(main, rules=puts[0]["rules"])
    eq("#748 C2: the required workflow covers every adopted repository but the test repository, which \"org: main\" still covers",
       (covers(required, "old", True), covers(required, TEST_REPO, True), covers(kept, TEST_REPO, True)), (True, False, True))
    st = run([main], caller=False)
    posts = [b for c, b in st["bodies"] if c == "api -X POST orgs/o/rulesets --input -"]
    eq("#748 C2: with no pull-request caller in the test repository yet, the ruleset still covers it, and the sync says so",
       ([b["conditions"]["repository_property"]["exclude"] for b in posts], TEST_CALLER in st["out"], any("rulesets/3" in c for c in st["calls"])), ([[]], True, True))
    st = run([dict(posts[0], id=8), kept], values={TEST_REPO: "true"})
    eq("#748 C2: once it has its caller, a later run excludes it, conditions complete, the rest unchanged, and nothing else is written",
       ([(c, b["conditions"]["ref_name"], b["conditions"]["repository_property"]["exclude"], b["rules"]) for c, b in st["bodies"]], [c for c in st["calls"] if " -X " in c]),
       ([("api -X PUT orgs/o/rulesets/8 --input -", refs, [test_exclusion()], [flow])], ["api -X PUT orgs/o/rulesets/8 --input -"]))
    st = run([required, kept], values={TEST_REPO: "true"})
    eq("#748 C2: in step, it only reads", [c for c in st["calls"] if " -X " in c], [])
    st = run([dict(posts[0], id=8), kept], values={TEST_REPO: "true"}, own=())
    writes = [c for c in st["calls"] if " -X " in c]
    eq("#748 C3: the test repository gets \"required pipeline\", which requires its caller's `pipeline` check on its default branch, before the required workflow leaves it",
       (writes, [b for c, b in st["bodies"] if c.startswith(f"api -X POST repos/o/{TEST_REPO}/")]),
       ([f"api -X POST repos/o/{TEST_REPO}/rulesets --input -", "api -X PUT orgs/o/rulesets/8 --input -"],
        [{"name": REQUIRED_PIPELINE, "target": "branch", "enforcement": "active", "bypass_actors": [],
          "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
          "rules": [{"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": False, "do_not_enforce_on_create": False,
                                                                       "required_status_checks": [{"context": "pipeline"}]}}]}]))
    st = run([main], caller=False, own=())
    eq("#748 C3: with no caller there, no \"required pipeline\": its check would never come", [c for c in st["calls"] if f"repos/o/{TEST_REPO}/rulesets" in c], [])
    eq("#748 C3: \"required pipeline\" is the test repository's own, never superseded by the organisation's rulesets",
       superseded(TEST_REPO, [dict(required_pipeline_ruleset(), id=4)], [required, kept], pipeline_jobs()), [])
    st = run([dict(required, rules=[]), main], values={TEST_REPO: "true"})
    eq("#748 C2: a required-workflow ruleset with no workflows rule leaves \"org: main\" its own", [c for c in st["calls"] if "rulesets/3" in c], [])
    no_ref = dict(main, conditions=property_condition())
    try:
        with_property_condition(no_ref)
        eq("#748 C2: a ruleset with no ref_name is never written", "written", "RuntimeError")
    except RuntimeError as exc:
        eq("#748 C2: a ruleset with no ref_name is never written", "`ref_name`" in str(exc), True)
    seen = []
    try:
        seen.append(run([no_ref]))
    except RuntimeError as exc:
        seen.append(str(exc))
    eq("#748 C2: nor split: the sync stops, naming it", seen, [f"the ruleset \"{REQUIRED_RULESET}\" would have no `ref_name` condition: nothing was written"])
    got = required_drift([main, dict(required, conditions={"ref_name": refs, **property_condition()}),
                          dict(required, name="org: release tags", conditions=property_condition(), rules=[]),
                          dict(required, rules=[{"type": "workflows", "parameters": {"workflows": [dict(flow["parameters"]["workflows"][0], ref="refs/tags/v7-next")]}}])], 7)
    eq("#748 C2: the drift check names a workflows rule left in \"org: main\", the test repository covered, a ruleset with no ref_name, and a ref other than v7",
       [next(k for k in ("still holds the `workflows` rule", "covers the test repository", "no `ref_name`", "at `v7-next`, not `v7`") if k in line) for line in got],
       ["still holds the `workflows` rule", "covers the test repository", "no `ref_name`", "at `v7-next`, not `v7`"])
    eq("#748 C2: the split rulesets are in step", required_drift([required, kept], 7), [])


def conventions_test(check, block):
    """#562, C4: a repository whose own commit rules contradict the
    organisation's is listed by the drift check; one in step is not."""
    rules = sys.modules["org"].load().get("conventions-contradictions") or []
    check("#562 C4: org.yml lists the contradictions, each with its fixtures",
          len(rules) >= 3 and all(r.get("pattern") and r.get("says") and r.get("listed") and r.get("kept") for r in rules), rules)
    for r in rules:
        for line in r.get("listed") or []:
            got = contradictions({".githooks/commit-msg": line + "\n"}, [r])
            check(f"#562 C4: {r['pattern']} finds {line[:50]!r}", len(got) == 1, got)
        for line in r.get("kept") or []:
            got = contradictions({"AGENTS.md": line + "\n"}, rules)
            check(f"#562 C4: nothing of org.yml finds {line[:50]!r}", got == [], got)

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr
    agents_daw = with_block("# AGENTS.md\n\nEvery commit an agent wrote ends with the trailer `AI-assisted: yes`.\n", block)
    agents_ok = with_block("# AGENTS.md\n\nA commit an agent helped with ends with `Assisted-by: <model> (<maker>)`.\n", block)
    hook_daw = "#!/bin/sh\ngrep -q '^AI-assisted: yes$' \"$1\" || { echo 'add the AI-assisted: yes trailer'; exit 1; }\n"
    hook_ok = "#!/bin/sh\ngrep -q '^Assisted-by: ' \"$1\" || true\n"
    state = {}

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        if joined.startswith("api repos/o/r/contents/?ref="):
            return Out(json.dumps([{"name": n} for n in state]))
        if joined.startswith("api repos/o/r/contents/.githooks?ref="):
            return Out(json.dumps([{"name": "commit-msg", "path": ".githooks/commit-msg"}, {"name": "pre-push", "path": ".githooks/pre-push"}]))
        for path, text in state.items():
            if joined.startswith(f"api repos/o/r/contents/{path}?ref="):
                return Out(text)
        if joined.startswith("api repos/o/r/contents/.githooks/commit-msg?ref="):
            return Out(state.get("hook", ""))
        return Out("", 1, "HTTP 404")
    global ORG
    saved = (globals()["gh"], ORG)
    try:
        globals()["gh"], ORG = fake, "o"
        found = {}
        for label, files in (("hook", {".githooks": "", "hook": hook_daw, "AGENTS.md": agents_ok}), ("agents", {"AGENTS.md": agents_daw}),
                             ("in step", {".githooks": "", "hook": hook_ok, "AGENTS.md": agents_ok})):
            state.clear()
            state.update(files)
            found[label] = contradictions(conventions_texts("o/r", "main"), rules)
    finally:
        globals()["gh"], ORG = saved
    check("#562 C4: a repository whose commit-msg hook asks for `AI-assisted: yes` is listed, naming the hook and its line",
          [l.split(" asks for")[0] for l in found["hook"]] == ["its `.githooks/commit-msg`"] and "(line 2)" in found["hook"][0], found["hook"])
    check("#562 C4: one whose AGENTS.md asks for it is listed, the organisation's block aside",
          [l.split(" asks for")[0] for l in found["agents"]] == ["its `AGENTS.md`"], found["agents"])
    check("#562 C4: one asking for `Assisted-by:` is not", found["in step"] == [], found["in step"])
    check("#562 C4: the organisation's own block, which says what never to write, is no contradiction", contradictions({"AGENTS.md": with_block("# AGENTS.md\n", block)}, rules) == [], "")


def _said(fn):
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()) as out:
        fn()
    return out.getvalue()


def central_workflow(joined):
    """A stand-in's answer (an Out, or None when JOINED is another call) to
    a read of one of the shared workflows at a ref (#1809, run-jobs.py
    follows a caller into them): this checkout's file."""
    prefix = f"api repos/{org.CENTRAL}/contents/.github/workflows/"
    if not joined.startswith(prefix):
        return None
    path = os.path.join(CENTRAL, ".github", "workflows", joined[len(prefix):].split("?", 1)[0])
    out = type("Out", (), {})()
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            out.stdout, out.returncode, out.stderr = fh.read(), 0, ""
    else:
        out.stdout, out.returncode, out.stderr = "", 1, "HTTP 404"
    return out


def ai_plugin_drift_test(check, conf, labels, block):
    """#552, C9: the daily drift check against a stand-in for gh lists
    nothing for the three repositories #552 adopts once they are in step:
    DAW and diluxone-mermaid (the ai-agent-plugin kind, whose pack declares
    no way to reproduce a bug: each one's is in repos.yml `repro:`) with
    their callers, dx.mk and a Makefile with pre-pr, and the catalog
    (no kind, no way by design) with the callers every repository has."""
    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr
    pre_pr = _script("pre_pr", "pre-pr.py")
    current = max(int(v) for t in templates().values() for v in USES_RE.findall(t[0]))
    way = {"layer": "logic", "test": "tests/repro/test_issue_{n}.py", "run": "pytest {test}", "junit": "build/repro.xml"}
    makefile = "verify:\n\ttrue\n\n.PHONY: pre-pr\npre-pr: verify\n\ninclude dx.mk\n"
    trees = {
        "dilux-agentic-workflow": {"kind": "ai-agent-plugin", "root": ["Makefile", "dx.mk", "README.md", "gemini-extension.json"]},
        "diluxone-mermaid": {"kind": "ai-agent-plugin", "root": ["Makefile", "dx.mk", "README.md"]},
        "diluxone-plugins-ai": {"kind": None, "root": ["Makefile", "README.md"]},
    }
    owned = {"name": OWN, "id": 1, "target": "branch", "enforcement": "active", "rules": []}
    settings = dict(conf.get("settings") or {})
    state = {}

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        name, tree = state["name"], trees[state["name"]]
        base = f"api repos/o/{name}"
        files = state["files"]
        if joined == f"{base}/contents/.github/workflows":
            return Out(json.dumps([{"name": p.rsplit("/", 1)[1], "path": p} for p in files]))
        for p in files:
            if joined.startswith(f"{base}/contents/{p} "):
                return Out(files[p])
        if joined.startswith(f"{base}/contents/?ref="):
            return Out(json.dumps([{"name": n, "type": "file"} for n in tree["root"]]))
        if joined.startswith(f"{base}/contents/Makefile?ref="):
            return Out(state["makefile"])
        if joined.startswith(f"{base}/contents/.github/review-policy.yml?ref=") and state["policy"] is not None:
            return Out(state["policy"])
        if joined.startswith(f"{base}/contents/{pre_pr.FRAGMENT}?ref=") and state["dx.mk"] is not None:
            return Out(state["dx.mk"])
        if joined.startswith(f"{base}/contents/{DEPENDABOT}?ref="):
            return Out(state["dependabot"])
        for path, content in (conf.get("files") or {}).items():
            if joined.startswith(f"{base}/contents/{path}?ref="):
                return Out(content)
        if joined.startswith(f"{base}/contents/AGENTS.md?ref="):
            return Out(with_block("# AGENTS.md\n", block))
        if joined.startswith(f"{base}/contents/CLAUDE.md?ref="):
            return Out("@AGENTS.md\n")
        if joined.startswith(f"api --paginate --slurp repos/o/{name}/rulesets"):
            return Out(json.dumps([[{"id": 1, "source_type": "Repository"}]]))
        if joined == f"{base}/rulesets/1":
            # #1809: one whose entry names `required-checks` requires them.
            wanted = required_checks_of(name)
            return Out(json.dumps({**owned, **own_checks_body(wanted, required_verdict(name)), "id": 1} if wanted else owned))
        if joined.startswith("api --paginate --slurp orgs/o/rulesets"):
            return Out("[[]]")
        if joined.startswith(f"api --paginate --slurp repos/o/{name}/rules/branches/main"):
            # #1809: in step, its queue and the checks its entry names.
            need = [{"context": c} for c in repos_conf.value(conf, name, "required-checks") or []]
            return Out(json.dumps([[{"type": "merge_queue", "parameters": {}},
                                    {"type": "required_status_checks", "parameters": {"required_status_checks": need}}]]))
        if joined.startswith(f"{base}/actions/permissions/fork-pr-contributor-approval"):
            return Out(FORK_APPROVAL + "\n")
        if joined == f"{base}/automated-security-fixes":
            return Out(json.dumps({"enabled": True, "paused": False}))
        if args[:2] == ("label", "list"):
            return Out(json.dumps([{"name": str(l["name"]), "color": str(l["color"]), "description": str(l.get("description", ""))} for l in labels]))
        if joined == base:
            return Out(json.dumps(settings))
        central = central_workflow(joined)
        if central is not None:
            return central
        # #1809: its required checks come from a workflow that runs in the
        # queue, seen on its last pull request.
        wanted = required_checks_of(name) or []
        if args[:2] == ("pr", "list") and wanted:
            return Out(json.dumps([{"headRefOid": "s"}]))
        if joined.startswith(f"api --paginate --slurp repos/o/{name}/actions/runs?head_sha=s") and wanted:
            return Out(json.dumps([{"workflow_runs": [{"check_suite_id": 9, "path": OWN_SUITE}]}]))
        if joined.startswith(f"api --paginate --slurp repos/o/{name}/commits/s/check-runs") and wanted:
            return Out(json.dumps([{"check_runs": [{"name": c, "check_suite": {"id": 9}} for c in wanted]}]))
        return Out("", 1, "HTTP 404")

    OWN_SUITE = ".github/workflows/own-suite.yml"

    def lines_for(name, cfg, dx=True, drop=None, policy=None, edit=None):
        global ORG, ORG_RULESETS
        tree = trees[name]
        repo = {"name": name, "defaultBranchRef": {"name": "main"}, "visibility": "PUBLIC"}
        callers = {p: t for p, t in new_callers({}, cfg, tree["kind"], "main", name=name).items() if p != drop}
        callers.update(edit(callers) if edit else {})
        if required_checks_of(name):
            callers[OWN_SUITE] = "on: [pull_request, merge_group]\njobs:\n  suite:\n    runs-on: ubuntu-latest\n    steps: [{run: 'true'}]\n"
        state.update(name=name, files=callers, policy=policy, makefile=makefile if tree["kind"] else ".PHONY: pre-pr\npre-pr:\n\ttrue\n",
                     **{"dx.mk": pre_pr.render_kind(tree["kind"]) if dx else None})
        saved_gh, saved_org, saved_rs = globals()["gh"], ORG, ORG_RULESETS
        globals()["gh"], ORG, ORG_RULESETS = fake, "o", None
        CALLED.clear()
        try:
            state["dependabot"] = dependabot_wanted(repo, cfg, "main")[1]
            import contextlib
            import io
            with contextlib.redirect_stderr(io.StringIO()):  # the stack proposal's warning
                got = drift_or_reason(repo, cfg, labels, block, current)
            # #1809: the job limit's lines, checked on their own below (the
            # shared workflows' matrices computed at run time say "cannot
            # be told" in every repository whose callers reach them).
            state["jobs"] = [l for l in got if l.endswith("(`max-jobs-per-run`)")]
            return [l for l in got if l not in state["jobs"]]
        finally:
            globals()["gh"], ORG, ORG_RULESETS = saved_gh, saved_org, saved_rs
    adopted = {**conf, "repro": {"dilux-agentic-workflow": {"ways": {"pytest": way}}, "diluxone-mermaid": {"ways": {"pytest": way}}},
               "projects": {"dilux-agentic-workflow": 14, "diluxone-mermaid": 15, "diluxone-plugins-ai": 15}}
    # #734: the catalog has no kind, so no pack declares its tests: in step
    # once repos.yml declares a `test-first:` for it, and listed until then.
    got = lines_for("diluxone-plugins-ai", adopted)
    check("#734 B1: the catalog, of no kind, with no `test-first:` in repos.yml, is listed",
          any("declares no `test-first:`" in l for l in got), got)
    catalog = {**adopted["repos"]["diluxone-plugins-ai"], "test-first": {"tests": [{"paths": ["tests/**/test_*.py"], "way": "pytest"}]}}
    adopted = {**adopted, "repos": {**adopted["repos"], "diluxone-plugins-ai": catalog}}
    for name in trees:
        got = lines_for(name, adopted)
        check(f"C9 (#552): the drift check lists nothing for {name}, in step", got == [], got)
        # #1809: none of its callers goes over the limit; only those that
        # reach a shared workflow's matrix computed at run time cannot be told.
        check(f"#1809: {name}'s callers go over no limit, and cannot be told only through a shared workflow",
              all("cannot be told (job `" in l and "calls `DiluxOne/.github/" in l for l in state["jobs"]), state["jobs"])
    check("C9 (#552): repos.yml keeps the catalog's no way by design, and needs no pre-pr exception for it",
          (repos_conf.value(conf, "diluxone-plugins-ai", "repro"), "pre-pr" in repos_conf.entry(conf, "diluxone-plugins-ai")), (False, False))
    got = lines_for("diluxone-mermaid", {**adopted, "repro": {}})
    check("#653: a plugin of the kind with no way in repos.yml `repro:` is not listed (its pack declares one)",
          not any("declares no way to reproduce a bug" in l for l in got), got)
    got = lines_for("diluxone-mermaid", {**adopted, "repro": {}}, policy="repro:\n  ways:\n    unit: false\n")
    check("C9 (#552): a plugin of the kind that switches its pack's way off and declares none is listed",
          any("declares no way to reproduce a bug" in l for l in got), got)
    got = lines_for("dilux-agentic-workflow", adopted, drop=".github/workflows/issues.yml")
    check("C9 (#552): one without the triage's caller is listed", any("workflow-templates/issues.yml" in l for l in got), got)
    check("#671: once, as `callers` adds it", [l for l in got if "issues.yml" in l]
          == ["lacks `.github/workflows/issues.yml` (workflow-templates/issues.yml): `sync-repos.py callers` adds it"], got)
    own = "name: Issues\non: issues\njobs:\n  mine:\n    runs-on: ubuntu-latest\n    steps:\n      - run: true\n"
    got = lines_for("dilux-agentic-workflow", adopted, edit=lambda files: {".github/workflows/issues.yml": own})
    check("#671: one whose issues.yml calls no shared workflow is still listed as lacking the triage's caller",
          [l for l in got if "issues.yml" in l] == ["has no caller of `workflow-templates/issues.yml`: add it from the template (docs/adopting.md)"], got)
    got = lines_for("dilux-agentic-workflow", adopted, drop=".github/workflows/plugin-checks-ai.yml")
    check("#671: and so is one without its kind's battery caller", any("lacks `.github/workflows/plugin-checks-ai.yml`" in l for l in got), got)
    # #671 C3: a plugin repos.yml gives no slug, not on wordpress.org (the
    # stand-in's 404), whose issues.yml is out of step and which lacks only
    # its release caller: the drift check lists issues.yml and no missing caller.
    trees["diluxone-help-wordpress"] = {"kind": "wordpress-plugin", "root": ["Makefile", "dx.mk", "composer.json"]}
    unstep = lambda files: {p: t[:t.index("  repro-triaged:")] + t[t.index("  # When a person accepts"):] for p, t in files.items() if p.endswith("/issues.yml")}  # noqa: E731
    got = lines_for("diluxone-help-wordpress", adopted, edit=unstep)
    check("#671 C3: the drift check lists the old issues.yml and nothing about a missing caller",
          ([l for l in got if "workflows/" in l or "workflow-templates/" in l]
           == ["`.github/workflows/issues.yml` lacks the job `repro-triaged` of `workflow-templates/issues.yml` (`sync-repos.py callers`)"]
           and not any("lacks `" in l or "has no caller" in l or "release-wp" in l for l in got)), got)
    got = lines_for("dilux-agentic-workflow", adopted, dx=False)
    check("C9 (#552): one with no dx.mk, the kind's `make pre-pr`, is listed", got == [f"`{pre_pr.FRAGMENT}` is missing: it is its kind's `pre-pr-make`, the `make pre-pr` its Makefile includes (`sync-repos.py pre-pr`)"], got)


def stand_in_place(answer):
    """An opener for production-version.py fetch_stable() (#671) that
    answers `answer`: an int, that HTTP error; an exception, raised; else
    that answer, as JSON."""
    import io
    import urllib.error

    def opener(url, timeout=None):
        if isinstance(answer, int):
            raise urllib.error.HTTPError(url, answer, "stand-in", {}, None)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps(answer).encode())
    return opener


PLUGIN_ROOT = {"readme.txt": "=== Mine ===\n", "mine.php": "<?php\n/**\n * Plugin Name: Mine\n */\n", "composer.json": "{}\n"}


def callers_run(conf, name, files, kind, answer, root=None):
    """sync_callers() for repository `name` (of `kind`, with the workflow
    files `files` and the root files `root`, {name: text}, a plugin's that
    is ready for its battery by default) against a stand-in for gh and for
    its kind's place answering `answer`: ({path: text} written, [the pull
    requests' gh arguments], what it printed)."""
    root = PLUGIN_ROOT if root is None else root
    callers_run.messages = []  # the commits' messages, for #681 C3
    import contextlib
    import io

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr
    calls, written = [], {}
    current = max(int(v) for t in templates().values() for v in USES_RE.findall(t[0]))
    base = f"api repos/o/{name}"

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        calls.append(args)
        if joined == f"{base}/contents/.github/workflows":
            return Out(json.dumps([{"name": p.rsplit("/", 1)[1], "path": p} for p in files]))
        for p in files:
            if joined.startswith(f"{base}/contents/{p} "):
                return Out(files[p])
        if joined == f"{base}/contents/?ref=main":
            return Out(json.dumps([{"name": n, "type": "file"} for n in root]))
        for n in root:
            if joined.startswith(f"{base}/contents/{n}?ref=main "):
                return Out(root[n])
        if "matching-refs/tags/v" in joined:
            return Out(json.dumps([[{"ref": f"refs/tags/v{current}"}]]))
        if args[:2] in (("pr", "list"), ("issue", "list")):
            return Out("[]")
        if args[:2] == ("issue", "create"):
            return Out(f"https://github.com/o/{name}/issues/7\n")
        if args[:2] == ("pr", "create"):
            return Out(f"https://github.com/o/{name}/pull/8\n")
        if "ref/heads/main" in joined:
            return Out(json.dumps({"object": {"sha": "abc"}}))
        if joined.startswith(f"api -X PUT repos/o/{name}/contents/"):
            written[args[3].split("/contents/", 1)[1]] = base64.b64decode(json.loads(input_text)["content"]).decode()
            callers_run.messages.append(json.loads(input_text)["message"])
            return Out("{}")
        if joined.startswith("api -X"):
            return Out("{}")
        return Out("", 1, "HTTP 404")
    global ORG
    saved = {n: globals()[n] for n in ("gh", "ORG", "listed", "STABLE_OPENER")}
    globals().update(gh=fake, ORG="o", STABLE_OPENER=stand_in_place(answer),
                     listed=lambda n: {"kinds": [{"kind": kind, "paths": ["**"]}]} if n == name else None)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            callers_run.verdict = sync_callers({"name": name, "defaultBranchRef": {"name": "main"}}, conf, False)
    finally:
        globals().update(saved)
    return written, [a for a in calls if a[:2] == ("pr", "create")], out.getvalue()


def release_caller_test(check, conf):
    """#671: the caller of a kind's release is added only to a repository
    whose entry gives its slug or that its kind's place publishes."""
    name, release = "diluxone-new-wordpress", ".github/workflows/release-wp.yml"
    bare = {**conf, "repos": {**(conf.get("repos") or {}), name: {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}]}}}
    slugged = {**bare, "repos": {**bare["repos"], name: {**bare["repos"][name], "callers": {"slug": "new-one"}}}}
    for label, answer in (("a 404", 404), ("\"Plugin not found.\"", {"error": "Plugin not found."})):
        notes = []
        got = new_callers({}, bare, "wordpress-plugin", "main", name=name, notes=notes, opener=stand_in_place(answer))
        check(f"#671 C1: new_callers() writes no release-wp.yml for a plugin with no slug that wordpress.org answers {label}",
              release not in got and ".github/workflows/plugin-checks-wp.yml" in got and notes == [], (sorted(got), notes))
    got = new_callers({}, slugged, "wordpress-plugin", "main", name=name, opener=stand_in_place(404))
    check("#671 C1: one when its entry gives a slug", "slug: new-one\n" in got.get(release, ""), sorted(got))
    got = new_callers({}, bare, "wordpress-plugin", "main", name=name, opener=stand_in_place({"version": "1.2.0"}))
    check("#671 C1: one when wordpress.org answers a version", release in got, sorted(got))
    for label, answer in (("an error", 500), ("another error answer", {"error": "Plugin closed."}), ("no answer", OSError("timed out"))):
        notes = []
        got = new_callers({}, bare, "wordpress-plugin", "main", name=name, notes=notes, opener=stand_in_place(answer))
        check(f"#671 C1: none on {label}, and a note saying why",
              release not in got and len(notes) == 1 and notes[0].startswith(release) and "repos.yml" in notes[0], (sorted(got), notes))
    got = new_callers({}, conf, "ai-agent-plugin", "main", name="dilux-agentic-workflow", opener=stand_in_place(OSError("never asked")))
    check("#671 C1: a kind with no `stable` gets its release caller as before", ".github/workflows/release-ai.yml" in got, sorted(got))
    written, prs, said = callers_run(bare, name, {}, "wordpress-plugin", 404)
    check("#671 C1: sync_callers() writes no release-wp.yml for an unpublished plugin with no slug, the others it lacks still",
          release not in written and ".github/workflows/plugin-checks-wp.yml" in written and len(prs) == 1, (sorted(written), said))
    written, prs, said = callers_run(bare, name, {}, "wordpress-plugin", {"version": "1.2.0"})
    check("#671 C1: and one for a published plugin", release in written, (sorted(written), said))
    written, prs, said = callers_run(bare, name, {}, "wordpress-plugin", 503)
    check("#671 C1: and none, with the note, when wordpress.org cannot be read", release not in written and f"{release}: could not tell" in said, (sorted(written), said))
    # C3: an old issues.yml, every other caller in step, only the release
    # caller lacking, with no slug and not published: issues.yml alone.
    have = new_callers({}, bare, "wordpress-plugin", "main", name=name, opener=stand_in_place(404))
    t = have[".github/workflows/issues.yml"]
    have[".github/workflows/issues.yml"] = t[:t.index("  repro-triaged:")] + t[t.index("  # When a person accepts"):]
    written, prs, said = callers_run(bare, name, have, "wordpress-plugin", 404)
    check("#671 C3: an old issues.yml alone out of step: one pull request that writes issues.yml alone",
          (sorted(written), len(prs)) == ([".github/workflows/issues.yml"], 1) and "  repro-triaged:" in written[".github/workflows/issues.yml"], (sorted(written), said))


def battery_ready_test(check, conf):
    """#681 C1: a wordpress-plugin repository whose root lacks readme.txt,
    its main plugin file or composer.json gets no plugin-checks-wp.yml (nor
    another caller of the battery), the callers every repository has still,
    and a note naming what it lacks; one with all three gets it."""
    name, checks = "diluxone-new-wordpress", ".github/workflows/plugin-checks-wp.yml"
    every = {".github/workflows/issues.yml", ".github/workflows/pull-request-comments.yml"}
    slugged = {**conf, "repos": {**(conf.get("repos") or {}), name: {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}], "callers": {"slug": "new-one"}}}}

    def stub(files):
        return set(files), lambda n: files.get(n, "")

    def run(files):
        notes = []
        return new_callers({}, slugged, "wordpress-plugin", "main", name=name, notes=notes, opener=stand_in_place(404), root=stub(files)), notes
    got, notes = run({"README.md": "# Mine\n"})
    said = [n for n in notes if n.startswith(f"{checks}: not written")]
    check("#681 C1: new_callers() writes no plugin-checks-wp.yml for a plugin with no readme.txt, main plugin file or composer.json",
          checks not in got and every <= set(got), sorted(got))
    check("#681 C1: nor another caller of the battery", not any(p.endswith("-wp.yml") for p in got), sorted(got))
    check("#681 C1: and a note names the three",
          len(said) == 1 and all(w in said[0] for w in ("no readme.txt", "no main file", "*.php", "no composer.json", "add them first")), notes)
    without = lambda gone: {n: t for n, t in PLUGIN_ROOT.items() if n != gone}  # noqa: E731
    for gone, root, words in (("readme.txt", without("readme.txt"), "no readme.txt"),
                              ("the plugin header", {**PLUGIN_ROOT, "mine.php": "<?php\n// No header.\n"}, "no main file"),
                              ("composer.json", without("composer.json"), "no composer.json")):
        got, notes = run(root)
        said = [n for n in notes if n.startswith(f"{checks}: not written")]
        check(f"#681 C1: none either with only {gone} missing, and the note names it alone",
              checks not in got and every <= set(got) and len(said) == 1 and words in said[0] and "add it first" in said[0]
              and [w for w in ("no readme.txt", "no main file", "no composer.json") if w in said[0]] == [words], (sorted(got), notes))
    got, notes = run(PLUGIN_ROOT)
    check("#681 C1: a plugin with all three gets plugin-checks-wp.yml, and no note on it",
          checks in got and every <= set(got) and not any("not written" in n for n in notes), (sorted(got), notes))
    got, notes = run({})
    check("#681 C1: an empty root lacks all three", checks not in got and any("no readme.txt" in n and "no composer.json" in n for n in notes), notes)
    check("#681 C1: a root not read (None) is not checked",
          checks in new_callers({}, slugged, "wordpress-plugin", "main", name=name, opener=stand_in_place(404)), "")
    check("#681 C1: a kind with no `battery-needs` gets its battery whatever its root holds",
          ".github/workflows/plugin-checks-ai.yml" in new_callers({}, conf, "ai-agent-plugin", "main", root=stub({})), "")
    have = new_callers({}, slugged, "wordpress-plugin", "main", name=name, opener=stand_in_place(404))
    check("#681 C1: a caller the repository has is never taken out", new_callers(have, slugged, "wordpress-plugin", "main", name=name, root=stub({})) == {}, "")
    written, prs, said = callers_run(slugged, name, {}, "wordpress-plugin", 404, root={"README.md": "# Mine\n"})
    check("#681 C1: sync_callers() reads the root, writes the callers every repository has, not plugin-checks-wp.yml, and says why",
          checks not in written and every <= set(written) and len(prs) == 1 and f"{checks}: not written: the repository has no readme.txt" in said, (sorted(written), said))
    again, prs, said = callers_run(slugged, name, written, "wordpress-plugin", 404, root={"README.md": "# Mine\n"})
    check("#1175: with those callers, its battery held back until its root is ready is in step, nothing written",
          (callers_run.verdict["verdict"], again, prs) == ("in-step", {}, []), (callers_run.verdict, sorted(again), said))
    written, prs, said = callers_run(slugged, name, {}, "wordpress-plugin", 404)
    check("#681 C1: and writes it for a plugin that has all three", checks in written, (sorted(written), said))
    check("#681 C3: sync_callers() writes each commit with the trailers",
          len(callers_run.messages) == len(written) and all(m == assisted_form(CALLERS_KEEP).format(name=os.path.basename(p)) and m.endswith("\nAI-assisted: yes\n" + _script("autopilot", "autopilot.py").ASSISTED)
                                                            for m, p in zip(callers_run.messages, written)), callers_run.messages[:2])


def no_workflows_test(check, conf):
    """#681 C2: a repository repos.yml lists under `no-workflows` gets no
    issue or pull request from the callers run: no call to gh at all."""
    import contextlib
    import io
    name = "diluxone-wp-test"
    cfg = {**conf, "no-workflows": [name], "repos": {**(conf.get("repos") or {}), name: {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}]}}}
    calls = []

    def fake(*args, check=True, input_text=None):
        calls.append(args)
        raise AssertionError("no call to gh")
    saved = {n: globals()[n] for n in ("gh", "ORG", "listed")}
    globals().update(gh=fake, ORG="o", listed=lambda n: cfg["repos"].get(n))
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            sync_callers({"name": name, "defaultBranchRef": {"name": "main"}}, cfg, False)
    except AssertionError:
        pass
    finally:
        globals().update(saved)
    check("#681 C2: sync_callers() makes no gh call (no issue, no pull request) for a repository in `no-workflows`", calls == [], calls)
    check("#681 C2: and says why", "repos.yml `no-workflows`: no workflows by design; skipped" in out.getvalue(), out.getvalue())
    check("#681 C2: the check lists no caller to add there", new_callers({}, cfg, "wordpress-plugin", "main", name=name) == {}, "")
    check("#681 C2: another repository still gets its callers", bool(new_callers({}, cfg, "wordpress-plugin", "main", name="another")), "")
    check("#681 C2: repos.yml lists diluxone-wp-test under `no-workflows`", name in (conf.get("no-workflows") or []), conf.get("no-workflows"))


def callers_commits_test(check):
    """#681 C3: every commit the callers run writes, through git
    (git_branch()) or the API (api_branch()), has a Conventional Commit
    header of 72 characters or fewer and ends with `AI-assisted: yes` and
    the Assisted-by line; credits.py finds no model named as a co-author."""
    import tempfile
    credits = _script("credits", "credits.py")
    assisted = _script("autopilot", "autopilot.py").ASSISTED
    wanted = {f".github/workflows/{n}": "on: push\n" for n in templates()}
    forms = (assisted_form(CALLERS_KEEP), assisted_form(CALLERS_MOVE.format(to="@v12")))
    messages = []

    def git(*args, cwd=None):
        if args[0] == "commit":
            messages.append(args[args.index("-m") + 1])
        return " M x\n" if args[0] == "status" else ""

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr

    def fake(*args, check=True, input_text=None):
        if args[:3] == ("api", "-X", "PUT"):
            messages.append(json.loads(input_text)["message"])
        if "ref/heads/main" in " ".join(args):
            return Out(json.dumps({"object": {"sha": "abc"}}))
        return Out("", 1, "HTTP 404") if "contents/" in " ".join(args) or "ref/heads/" in " ".join(args) else Out("{}")
    saved = globals()["gh"]
    globals()["gh"] = fake
    try:
        for form in forms:
            with tempfile.TemporaryDirectory() as work:
                git_branch("o/r", "main", "ci/7-org-workflow-callers", wanted, form, git=git, workdir=work)
            api_branch("o/r", "main", "ci/7-org-workflow-callers", wanted, form)
    finally:
        globals()["gh"] = saved
    header = re.compile(r"(feat|fix|docs|chore|refactor|perf|test|build|ci|style|revert)(\([^)]+\))?!?: \S.*")
    bad = [m for m in messages if not header.fullmatch(m.split("\n", 1)[0]) or len(m.split("\n", 1)[0]) > 72
           or m.split("\n")[1] != "" or m.rstrip("\n").split("\n")[-2:] != ["AI-assisted: yes", assisted]]
    check("#681 C3: every commit of the callers run, by git and by the API, for every template, keep or move",
          len(messages) == 4 * len(wanted) and not bad, bad[:3] or len(messages))
    check("#681 C3: ends with `AI-assisted: yes` and `Assisted-by: Claude Opus 5.6 (Anthropic)`",
          messages[:1] and messages[0].endswith("\n\nAI-assisted: yes\nAssisted-by: Claude Opus 5.6 (Anthropic)"), messages[:1])
    check("#681 C3: names the file, not its path", "ci: keep pull-request-comments.yml in step with its template" in [m.split("\n")[0] for m in messages], "")
    check("#681 C3: credits.py models() finds no model named as a co-author (C8's reference)", not any(credits.models(m) for m in messages), "")


def placeholder_guard_test(check, conf):
    """#671 C2: a caller that would still hold a template's placeholder, or
    a new one saying "Fill in", is not written; the others still are."""
    name, release = "diluxone-new-wordpress", ".github/workflows/release-wp.yml"
    issues, checks = ".github/workflows/issues.yml", ".github/workflows/plugin-checks-wp.yml"
    owned = (conf.get("callers") or {}).get("repository-owned") or {}
    tpl = {n: t for n, (t, _) in templates().items()}
    check("#671 C2: no template under workflow-templates/ says \"Fill in\"", [n for n, t in tpl.items() if FILL_IN in t] == [], "")
    got = placeholder_problems(release, tpl["release-wp.yml"], tpl["release-wp.yml"], set(owned["release-wp.yml"]), {"dry-run": True}, True)
    check("#671 C2: a new release caller with no slug nor version-constant names both, not dry-run",
          got == ["repos.yml gives no `slug` (it would hold `my-plugin`)", "repos.yml gives no `version-constant` (it would hold `MY_PLUGIN_VERSION`)"], got)
    half = fill_inputs(tpl["release-wp.yml"], {"slug", "version-constant"}, {"slug": "mine", "version-constant": "MINE_VERSION"}).replace("slug: mine", "slug: my-plugin", 1)
    got = placeholder_problems(release, half, tpl["release-wp.yml"], set(owned["release-wp.yml"]), {"slug": "mine", "version-constant": "MINE_VERSION", "dry-run": True}, True)
    check("#671 C2: a new one holding the placeholder in one job of two is refused", got == ["it still holds `my-plugin`, the template's `slug`"], got)
    filled = fill_inputs(tpl["release-wp.yml"], set(owned["release-wp.yml"]), {"slug": "mine", "version-constant": "MINE_VERSION", "dry-run": True})
    check("#671 C2: every job of a new caller gets repos.yml's value, and then it passes",
          ("my-plugin" in filled, placeholder_problems(release, filled, tpl["release-wp.yml"], set(owned["release-wp.yml"]), {"slug": "mine", "version-constant": "MINE_VERSION", "dry-run": True}, True)) == (False, []), filled)
    got = placeholder_problems(issues, tpl["issues.yml"], tpl["issues.yml"], {"support-url"}, {}, False)
    check("#671 C2: a caller it has that would hold example.com/support with no value is refused", got == ["repos.yml gives no `support-url` (it would hold `https://example.com/support`)"], got)
    said = "# Fill in the profile.\n" + fill_inputs(tpl["pull-request-comments.yml"], {"profile"}, {"profile": "general"})
    check("#671 C2: a new one saying \"Fill in\" is refused, one it has is not judged by its comments",
          (placeholder_problems(".github/workflows/pull-request-comments.yml", said, tpl["pull-request-comments.yml"], {"profile"}, {"profile": "general"}, True),
           placeholder_problems(".github/workflows/pull-request-comments.yml", said, tpl["pull-request-comments.yml"], {"profile"}, {"profile": "general"}, False))
          == (["it still says \"Fill in\""], []), said)
    # Through `callers`: no value for the plugin's slug, version constant nor
    # support URL, published (so its release caller is wanted).
    spec = conf.get("callers") or {}
    bare = {**conf, "callers": {**spec, "defaults": {k: v for k, v in (spec.get("defaults") or {}).items() if k not in ("slug", "version-constant", "support-url")}},
            "repos": {**(conf.get("repos") or {}), name: {"kinds": [{"kind": "wordpress-plugin", "paths": ["**"]}]}}}
    written, prs, said = callers_run(bare, name, {}, "wordpress-plugin", {"version": "1.2.0"})
    check("#671 C2: `callers` writes none of the callers that would hold a placeholder", not {release, checks, issues} & set(written), sorted(written))
    check("#671 C2: and the others still go in, in one pull request", ".github/workflows/pull-request-comments.yml" in written and len(prs) == 1, (sorted(written), said))
    check("#671 C2: its output names the repository, the path and the input",
          all(line in said for line in (f"o/{name}: {release} not written: repos.yml gives no `slug` (it would hold `my-plugin`)",
                                       f"o/{name}: {release} not written: repos.yml gives no `version-constant` (it would hold `MY_PLUGIN_VERSION`)",
                                       f"o/{name}: {issues} not written: repos.yml gives no `support-url` (it would hold `https://example.com/support`)")), said)
    real = globals()["new_callers"]
    globals()["new_callers"] = lambda *a, **k: {p: ("# Fill in the profile.\n" + t if p.endswith(("pull-request-comments.yml", "issues-fork.yml")) else t) for p, t in real(*a, **k).items()}
    try:
        written, prs, said = callers_run(bare, name, {}, "wordpress-plugin", {"version": "1.2.0"})
    finally:
        globals()["new_callers"] = real
    check("#671 C2: a new caller saying \"Fill in\" is not written, and with nothing left no pull request is opened",
          (written, prs, f"o/{name}: .github/workflows/pull-request-comments.yml not written: it still says \"Fill in\"" in said) == ({}, [], True), said)


def retire_labels_test(check):
    """C3 (#801): `retire-labels` against a stand-in for gh and for
    receipts.py's state, every call logged in order."""
    import contextlib
    import io

    class Out:
        def __init__(self, stdout="", returncode=0):
            self.stdout, self.returncode = stdout, returncode

    def run(issues, boards=None, refuse=(), echo_wrong=(), dry=False, refuse_set=()):
        calls, boards = [], dict(boards or {})

        def fake_gh(*args, **kwargs):
            calls.append(("gh",) + args)
            if args[:2] == ("issue", "list"):
                label = args[args.index("--label") + 1]
                return Out(json.dumps([{"number": n, "labels": [{"name": l} for l in ls]} for n, ls in issues.items() if label in ls]))
            if args[:2] == ("issue", "edit"):
                n, flag, label = int(args[2]), args[5], args[6]
                issues[n] = [l for l in issues[n] if l != label] if flag == "--remove-label" else issues[n] + [label]
            return Out("")

        def fake_state(full, n, *args):
            calls.append(("state", n) + args)
            if n in refuse or (n in refuse_set and args[0] == "set"):
                return 3, ""
            if args[0] == "set":
                boards[n] = json.loads(args[1].split("=", 1)[1]) if n not in echo_wrong else None
                return 0, ""
            return 0, json.dumps(boards.get(n))
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            got = retire_repro_labels({"name": "r"}, dry, run=fake_gh, state=fake_state)
        return calls, issues, boards, got, said.getvalue()

    issues = {1: ["bug:unconfirmed", "layer:browser"], 2: ["could-not-reproduce", "layer:cli", "bug:unconfirmed"], 3: ["repro:no-way"], 4: ["needs-info"]}
    calls, after, boards, (changed, skipped), said = run({k: list(v) for k, v in issues.items()})
    check("C3 (#801): every retired label is looked for, open issues only, at most 100 each",
          sorted(c[c.index("--label") + 1] for c in calls if c[1:3] == ("issue", "list")) == sorted(RETIRED_LABELS)
          and all("--state" in c and c[c.index("--state") + 1] == "open" and c[c.index("--limit") + 1] == "100" for c in calls if c[1:3] == ("issue", "list")), calls)
    first = lambda n, pred: next((i for i, c in enumerate(calls) if pred(c) and str(n) in map(str, c)), None)
    order_ok = all(first(n, lambda c: c[:1] == ("state",) and c[2] == "set") is not None
                   and first(n, lambda c: c[:1] == ("state",) and c[2] == "set") < min(i for i, c in enumerate(calls) if c[1:3] == ("issue", "edit") and c[3] == str(n))
                   for n in (1, 2, 3))
    check("C3 (#801): the state is written, and read back, before any label is added or removed", order_ok, calls)
    check("C3 (#801): the board says what the labels said",
          (boards[1]["step"], boards[1]["layer"], boards[2]["step"], boards[2]["layer"], boards[3]["step"]) == ("waiting", "browser", "not-reproduced", "cli", "no-way"), boards)
    check("C3 (#801): needs-info and needs-human are added, the retired labels removed, one per call",
          (after[1], sorted(after[2]), after[3], after[4]) == ([], ["needs-info"], ["needs-human"], ["needs-info"])
          and all(len([a for a in c if a in ("--add-label", "--remove-label")]) == 1 for c in calls if c[1:3] == ("issue", "edit")), (after, calls))
    check("C3 (#801): an issue with no retired label is left alone", not any(c[:2] == ("state", 4) for c in calls) and (changed, skipped) == ([1, 2, 3], []), (changed, skipped))
    calls, after, boards, (changed, skipped), said = run({1: ["bug:unconfirmed", "layer:cli"], 2: ["repro:no-way"]}, refuse=(1,))
    check("C3 (#801): a board that refuses the state keeps its labels, and is listed",
          (after[1], [n for n, _ in skipped], changed, after[2], "#1" in said) == (["bug:unconfirmed", "layer:cli"], [1], [2], ["needs-human"], True), (after, skipped, said))
    calls, after, boards, (changed, skipped), said = run({1: ["repro:no-way", "layer:cli"]}, refuse_set=(1,))
    check("C3 (#801): a refused state set leaves the labels, nothing added",
          (after[1], [n for n, _ in skipped], any(c[1:3] == ("issue", "edit") for c in calls)) == (["repro:no-way", "layer:cli"], [1], False), (after, calls))
    calls, after, boards, (changed, skipped), said = run({1: ["could-not-reproduce"]}, echo_wrong=(1,))
    check("C3 (#801): a state that does not read back (not the bot's board) keeps the labels",
          (after[1], [n for n, _ in skipped]) == (["could-not-reproduce"], [1]), (after, skipped))
    calls, after, boards, (changed, skipped), said = run({1: ["bug:unconfirmed"], 2: ["repro:no-way", "layer:api"]}, dry=True)
    check("C3 (#801): --dry-run changes nothing and says what it would do",
          (not any(c[1:3] == ("issue", "edit") or (c[0] == "state" and c[2] == "set") for c in calls), after, boards, "would" in said)
          == (True, {1: ["bug:unconfirmed"], 2: ["repro:no-way", "layer:api"]}, {}, True), (calls, said))
    calls, after, boards, (changed, skipped), said = run({5: ["bug:unconfirmed", "layer:cli"]}, boards={5: {"step": "confirmed", "layer": "browser"}})
    check("C3 (#801): a step the new flow already wrote stays; only the labels come off",
          (boards[5], after[5]) == ({"step": "confirmed", "layer": "browser"}, []), (boards, after))
    check("C3 (#801): it is a mode of its own, never part of `all`", "retire-labels" in MODES and "retire-labels" not in ADOPT, MODES)


def delete_retired_test(check):
    """#805 C1, C3: the retired labels deleted against a stand-in for gh,
    one an open item carries kept and named, a repository's own left."""
    import contextlib
    import io
    import urllib.parse

    class Out:
        def __init__(self, stdout):
            self.stdout, self.returncode, self.stderr = stdout, 0, ""
    have, calls = ["accepted", "bug", "autopilot:run-2", "bug:unconfirmed", "help wanted"], []

    def fake(*args, **_):
        calls.append(args)
        if args[:2] == ("label", "list"):
            return Out(json.dumps([{"name": n} for n in have]))
        if args[:2] == ("label", "delete"):
            have.remove(args[2])
            return Out("")
        name = urllib.parse.unquote(args[-1].split("labels=", 1)[1].split("&", 1)[0])
        return Out(json.dumps([[{"number": 7}]] if name == "bug:unconfirmed" else [[]]))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        failed = delete_retired_labels({"name": "r"}, False, run=fake, retired=read_labels()["retired"])
    check("#805 C1: the retired labels are deleted, labels.yml's and the repository's own left",
          (failed, have), (0, ["accepted", "bug:unconfirmed", "help wanted"]))
    check("#805 C3: one an open item carries is kept, and the item named", "label bug:unconfirmed kept: still on #7 (open)" in out.getvalue(), True)


def retire_test(check, labels):
    """#803, C3: the labels the issue's Type or `needs-human` now say,
    retired from the open issues against a stand-in for gh: the Type set
    and read back before the label goes, a Type someone set kept, an issue
    with both labels and no Type left alone, `needs:maintainer` moved to
    `needs-human`, a PATCH that fails keeping the label; and labels.yml
    creates neither `enhancement` nor `bug`."""
    names = {str(l["name"]) for l in labels}
    check("#803 C3: labels.yml creates neither enhancement nor bug, nor needs:maintainer nor needs-triage",
          not names & {"enhancement", "bug", "needs:maintainer", "needs-triage"} and "needs-human" in names, sorted(names))

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr
    issues = {
        1: {"type": "", "labels": ["enhancement"]},
        2: {"type": "", "labels": ["bug", "help wanted"]},
        3: {"type": "Task", "labels": ["bug"]},
        4: {"type": "", "labels": ["bug", "enhancement"]},
        5: {"type": "", "labels": ["needs:maintainer", "run:runner-image"]},
        6: {"type": "", "labels": ["enhancement"]},
        7: {"type": "", "labels": ["enhancement"]},
    }
    calls = []
    unlisted = set()

    def fake(*args, check=True, input_text=None):
        calls.append(args)
        joined = " ".join(args)
        if args[:2] == ("api", "--paginate") and "/issues?" in joined:
            import urllib.parse
            want = urllib.parse.unquote(joined.split("labels=", 1)[1].split("&", 1)[0])
            if want in unlisted:
                raise RuntimeError("gh api: HTTP 410 Issues are disabled")
            rows = [{"number": n, "type": ({"name": i["type"]} if i["type"] else None), "labels": [{"name": x} for x in i["labels"]]}
                    for n, i in issues.items() if want in i["labels"]]
            rows.append({"number": 99, "pull_request": {}, "type": None, "labels": [{"name": want}]})
            return Out(json.dumps([rows]))
        if args[:3] == ("api", "-X", "PATCH"):
            n = int(args[3].rsplit("/", 1)[1])
            if n == 6:
                raise RuntimeError("gh api: HTTP 422")
            issues[n]["type"] = args[5].split("=", 1)[1]
            return Out("{}")
        if args[:1] == ("api",) and "/issues/" in joined:
            return Out(issues[int(args[1].rsplit("/", 1)[1])]["type"] + "\n")
        if args[:2] == ("issue", "edit"):
            n = int(args[2])
            if "--remove-label" in args:
                issues[n]["labels"].remove(args[args.index("--remove-label") + 1])
            if "--add-label" in args:
                issues[n]["labels"].append(args[args.index("--add-label") + 1])
            return Out("")
        raise AssertionError(f"an unexpected call: {joined}")
    saved = globals()["gh"], ORG
    import contextlib
    import io
    try:
        globals().update(gh=fake, ORG="o")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                failed_count = retire_labels({"name": "r"}, False)
                raised = None
            except RuntimeError as exc:
                failed_count, raised = None, str(exc)
        with contextlib.redirect_stdout(io.StringIO()) as dry_out:
            n_calls = len(calls)
            dry_count = retire_labels({"name": "r"}, True)
        # A list that fails (issues disabled, #803 review): said and
        # counted, and the other labels' issues still retired.
        issues.update({8: {"type": "", "labels": ["bug"]}, 9: {"type": "", "labels": ["enhancement"]}})
        unlisted.add("bug")
        with contextlib.redirect_stdout(io.StringIO()) as list_out:
            try:
                list_failed = retire_labels({"name": "r"}, False)
            except RuntimeError as exc:
                list_failed = f"raised: {exc}"
    finally:
        globals()["gh"], globals()["ORG"] = saved
    j = [" ".join(c) for c in calls]

    def at(text):
        return next((i for i, c in enumerate(j) if text in c), -1)
    check("#803 C3: an issue with no Type gets Feature for enhancement, read back, then the label goes",
          (issues[1], -1 < at("-X PATCH repos/o/r/issues/1 -f type=Feature") < at("api repos/o/r/issues/1 --jq") < at("issue edit 1 --repo o/r --remove-label enhancement")),
          ({"type": "Feature", "labels": []}, True))
    check("#803 C3: and Bug for bug, its other labels kept", issues[2], {"type": "Bug", "labels": ["help wanted"]})
    check("#803 C3: a Type someone set is kept, and the label goes", (issues[3], at("PATCH repos/o/r/issues/3")), ({"type": "Task", "labels": []}, -1))
    check("#803 C3: an issue with both labels and no Type is left alone, and said",
          (issues[4], at("issues/4 -f type"), "#4" in out.getvalue()), ({"type": "", "labels": ["bug", "enhancement"]}, -1, True))
    check("#803 C3: needs:maintainer moves to needs-human, added before the old one goes",
          (issues[5], -1 < at("issue edit 5 --repo o/r --add-label needs-human") < at("issue edit 5 --repo o/r --remove-label needs:maintainer")),
          ({"type": "", "labels": ["run:runner-image", "needs-human"]}, True))
    check("#803 C3: a PATCH that fails keeps the label, and the run says it failed and counts it, without raising",
          (issues[6]["labels"], raised, failed_count, "#6: retiring its labels failed" in out.getvalue() and "422" in out.getvalue()),
          (["enhancement"], None, 1, True))
    check("#803: an issue after the one that failed is still retired", issues[7], {"type": "Feature", "labels": []})
    check("#803: an issue it left alone is not counted as changed",
          "5 open issues changed, 1 failed" in out.getvalue(), out.getvalue())
    check("#803: a label whose issues cannot be listed is said and counted, and the other labels' issues still retired",
          (list_failed, issues[8], issues[9], "retiring bug failed" in list_out.getvalue()),
          (2, {"type": "", "labels": ["bug"]}, {"type": "Feature", "labels": []}, True))
    check("#803 C3: a pull request is never touched, nor a repository's label deleted",
          (any(" 99 " in c + " " or "/99" in c for c in j), any("label delete" in c or "-X DELETE" in c for c in j)), (False, False))
    check("#803 C3: a dry run reads nothing and says what it would do", (len(calls) == n_calls, "would" in dry_out.getvalue(), dry_count), (True, True, 0))


def self_test():
    failed = 0
    # The runs below write through a stand-in for gh, never a real clone:
    # as dilux-bot's would, unless a test names the environment (#327).
    real_by_git = globals()["by_git"]
    globals()["by_git"] = lambda env=None: False if env is None else real_by_git(env)
    # Nor wordpress.org (#671): a plugin the tests name is not published there.
    globals()["STABLE_OPENER"] = stand_in_place(404)

    def check(name, ok, detail=""):
        nonlocal failed
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": {detail}"))
        failed += 0 if ok else 1

    # #1238: a repository with `pre-pr: false` gets no dx.mk pull request:
    # sync_files returns before it reads anything of it.
    real_gh, calls = globals()["gh"], []
    globals()["gh"] = lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("gh called"))
    try:
        sync_files({"name": "t"}, {"repos": {"t": {"pre-pr": False}}}, "", False, part="pre-pr")
        check("#1238 pre-pr: false opens nothing", calls == [], calls)
    except AssertionError as e:
        check("#1238 pre-pr: false opens nothing", False, str(e))
    finally:
        globals()["gh"] = real_gh

    # #1200 C1: the drift check's hourly guard only delays a run.
    import tempfile
    with tempfile.TemporaryDirectory() as gdir:
        gfile = os.path.join(gdir, "last")
        check("#1200: no last run, it goes", drift_guard(gfile, now=1000) == (True, None))
        drift_guard(gfile, stamp=True, now=1000)
        check("#1200: within the hour, it waits until the hour is out", drift_guard(gfile, now=1500) == (False, 4600))
        check("#1200: an hour after, it goes", drift_guard(gfile, now=4600) == (True, None))
        open(gfile, "w").write("soon")
        check("#1200: a file that is not a time never stops it", drift_guard(gfile, now=1500) == (True, None))
        drift_guard(gfile, stamp=True)
        ran = subprocess.run([sys.executable, os.path.abspath(__file__), "guard", "--file", gfile, "--event", "schedule"],
                             capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "GITHUB_OUTPUT"})
        check("#1205: the daily schedule is never skipped", ran.returncode == 0 and "this one goes" in ran.stdout, ran.stdout + ran.stderr)

    # C8 (#563): the test repository is no product, and its identity
    # accepts nowhere else.
    packs = {"engine-test": {"publishes": "never"}, "wordpress-plugin": {"release": {}}}
    tconf = {"repos": {"t-test": {"kinds": [{"kind": "engine-test"}, {"kind": "wordpress-plugin"}]}, "plugin": {"kinds": [{"kind": "wordpress-plugin"}]}}}
    got = test_repo_drift(tconf, {"ai-agent-plugin": "t-test"}, packs, "t-test-bot", {"t-test": "write", "plugin": "write", "site": "read"})
    check("C8: an engine-test repository also of a product kind is named", any(l.startswith("t-test is of kind `engine-test` and also of `wordpress-plugin`") for l in got), got)
    check("C8: an engine-test repository that is a catalog is named", any(l.startswith("t-test is of kind `engine-test` and a catalog") for l in got), got)
    check("C8: the test identity with write elsewhere is named, read is not", [l for l in got if "test identity" in l] == ["the test identity t-test-bot has `write` on plugin: it may accept only in the test repository; take it back to read"], got)
    tconf["repos"]["t-test"]["kinds"] = [{"kind": "engine-test"}]
    check("C8: a test repository that is only that, and an identity with write there only, are in step",
          test_repo_drift(tconf, {}, packs, "t-test-bot", {"t-test": "write", "plugin": "read"}) == [], "")
    check("C8: this organisation's repos.yml keeps its test repository a test",
          test_repo_drift(sys.modules["org"].load(os.path.join(HERE, "..", "repos.yml")), sys.modules["org"].CATALOGS, {k: pack_of(k) for k in ("engine-test", "wordpress-plugin", "ai-agent-plugin")}, "someone-else", {}) == [], "")
    # C4 (#739): the test identity is its token's owner, whoever it is.
    got = test_repo_drift(tconf, {}, packs, "someone-else", {"t-test": "write", "plugin": "write"})
    check("C4 (#739): a token owner that is not {org}-test-bot, with write outside the test repository, is named",
          got == ["the test identity someone-else has `write` on plugin: it may accept only in the test repository; take it back to read"], got)
    got = test_repo_drift(tconf, {}, packs, "", {})
    check("C4 (#739): with no DX_TEST_LOGIN, the test identity is unknown, said, never skipped in silence",
          len(got) == 1 and got[0].startswith("the test identity is unknown: DX_TEST_LOGIN"), got)
    check("C4 (#739): with no test repository, no test identity is missed", test_repo_drift({"repos": {"plugin": {"kinds": [{"kind": "wordpress-plugin"}]}}}, {}, packs, "", {}) == [], "")
    import unittest.mock as um

    def no_github(*args, **kwargs):
        raise AssertionError(f"the self-test asked GitHub: gh {' '.join(map(str, args))}")
    # #748: with gh refused, a call org_drift makes that the test does not
    # stand in for fails here, not only on a runner with no token.
    with um.patch.dict(os.environ, {"DX_TEST_LOGIN": "Someone-Else"}), um.patch(__name__ + ".gh", no_github), um.patch(__name__ + ".org_rulesets", lambda: []), \
            um.patch(__name__ + ".org_drift_security", lambda conf: []), um.patch(__name__ + ".environments_drift", lambda envs: []), um.patch(__name__ + ".tag_bypass_drift", lambda rs, rid: []), um.patch(__name__ + ".release_app_id", lambda: 1), um.patch(__name__ + ".central_rulesets", lambda: []), um.patch(__name__ + ".test_identity_permissions", lambda names, login: {n: "write" for n in names} if login == "someone-else" else {}):
        got = org_drift(tconf)
    check("C4 (#739): the drift check asks GitHub about DX_TEST_LOGIN's login, and names it",
          got == ["the test identity someone-else has `write` on plugin: it may accept only in the test repository; take it back to read"], got)
    stale = {"name": MAIN_RULESET, "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"]}, **property_condition()},
             "rules": [{"type": "workflows", "parameters": {"workflows": [{"path": ".github/workflows/x.yml", "ref": "refs/tags/v6"}]}}]}
    with um.patch.dict(os.environ, {"DX_TEST_LOGIN": ""}), um.patch(__name__ + ".gh", no_github), um.patch(__name__ + ".org_rulesets", lambda: [stale]), \
            um.patch(__name__ + ".current_major", lambda: 7), um.patch(__name__ + ".org_drift_security", lambda conf: []), um.patch(__name__ + ".environments_drift", lambda envs: []), um.patch(__name__ + ".tag_bypass_drift", lambda rs, rid: []), um.patch(__name__ + ".release_app_id", lambda: 1), um.patch(__name__ + ".central_rulesets", lambda: []), \
            um.patch(__name__ + ".test_identity_permissions", lambda names, login: {}):
        got = org_drift({"repos": {}})
    check("#748: the drift check holds the org's rulesets against the current major",
          any("still holds the `workflows` rule" in l for l in got) and any("not `v7`" in l for l in got), got)

    block =f"{START} (x) -->\nRULES\n{END}\n"
    plain = "# AGENTS.md\n\nIntro.\n\n## Mine\n"
    once = with_block(plain, block)
    check("the block goes right after the first heading", once.startswith("# AGENTS.md\n\n" + START) and once.endswith("Intro.\n\n## Mine\n"), once)
    check("a second run changes nothing", with_block(once, block) == once, with_block(once, block))
    newer = with_block(once, block.replace("RULES", "NEW RULES"))
    check("a new block replaces the old one, and only it", "NEW RULES" in newer and "\nRULES" not in newer.replace("NEW RULES", "") and newer.endswith("Intro.\n\n## Mine\n"), newer)
    check("no heading: the block goes first", with_block("Just text.\n", block).startswith(START))
    for name, broken in (("a start with no end", f"# A\n{START} -->\nx\n"), ("an end before the start", f"# A\n{END}\n{START} -->\n"), ("two blocks", once + once)):
        try:
            with_block(broken, block)
            check(f"a broken block fails: {name}", False, "no error")
        except ValueError:
            check(f"a broken block fails: {name}", True)
    # #1128: the README block, at the end of a README with none, its own error.
    rb = f"{README_START} (x) -->\nBUILD\n{README_END}\n"
    readme = with_block("# P\n\nIntro.\n", rb, README_START, README_END, "README.md", "dx:dev-build", at_end=True)
    check("#1128: the README block goes at the end, once", readme == "# P\n\nIntro.\n\n" + rb
          and with_block(readme, rb, README_START, README_END, "README.md", "dx:dev-build", at_end=True) == readme, readme)
    try:
        with_block(readme + readme, rb, README_START, README_END, "README.md", "dx:dev-build")
        check("#1128: a broken README block fails, naming README.md", False, "no error")
    except ValueError as exc:
        check("#1128: a broken README block fails, naming README.md", "README.md has a broken dx:dev-build block" in str(exc), str(exc))
    check("#1128: the wordpress-plugin pack names its README block, another kind none",
          (readme_block("wordpress-plugin") or "").startswith(README_START) and readme_block("engine-test") is None and readme_block(None) is None, "")
    labels = read_labels()["labels"]
    names = [str(l["name"]) for l in labels]
    check("labels.yml: every label has a name, a colour and no repeat", all(re.fullmatch(r"[0-9A-F]{6}", str(l["color"])) for l in labels) and len(names) == len(set(names)), names)
    check("labels.yml: accepted is there", "accepted" in names)
    conf = load_yaml(os.path.join(CENTRAL, "repos.yml"))
    check("#488: outside contributors' runs need approval on a public repository, and the drift says when not",
          (conf["security"].get("fork_pr_approval"), fork_approval_drift(True, conf["security"], "first_time_contributors") is not None,
           fork_approval_drift(True, conf["security"], FORK_APPROVAL), fork_approval_drift(False, conf["security"], "first_time_contributors"), fork_approval_drift(True, conf["security"], None)),
          ("public-only", True, None, None, None))
    check("repos.yml: settings, security and files", isinstance(conf.get("settings"), dict) and isinstance(conf.get("security"), dict) and ".github/CODEOWNERS" in (conf.get("files") or {}), conf)
    projects = repos_conf.names_with(conf, "project")
    check("repos.yml: every Project is a positive number, every repository a name", projects and all(isinstance(n, int) and n > 0 for n in projects.values()) and all(re.fullmatch(r"[A-Za-z0-9._-]+", r) for r in projects), projects)
    known = design_systems()
    check("design systems: wordpress-admin is one", "wordpress-admin" in known, known)
    check("repos.yml: every design-system is a system of design-systems/ or local", design_system_problems(conf, known) == [], design_system_problems(conf, known))
    got = design_system_problems({"design-system": {"a": "wordpress-admin", "b": "local", "c": "material", "bad name": "local"}}, known)
    check("repos.yml: an unknown design system, and a name that is not a repository's, are refused", len(got) == 2 and "`material`" in got[0] and "bad name" in got[1], got)
    check("repos.yml: a design-system that is not a map is refused", design_system_problems({"design-system": ["a"]}, known) != [], "")
    block_file = open(os.path.join(CENTRAL, "agents-block.md"), encoding="utf-8").read()
    check("agents-block.md: carries both markers", block_file.startswith(START) and block_file.rstrip().endswith(END))
    # drift() against a stand-in for gh: one repository with a label of
    # another colour, a missing one, a setting off, CODEOWNERS different and
    # AGENTS.md without the block.
    global gh
    real = gh

    class Out:
        def __init__(self, stdout="", returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr

    def fake(*args, check=True, input_text=None):
        joined = " ".join(args)
        if args[:2] == ("label", "list"):
            return Out(json.dumps([{"name": "accepted", "color": "000000", "description": "x"}]))
        if joined.startswith("api repos/o/r/contents/.github/CODEOWNERS"):
            return Out("* @someone-else\n")
        if joined.startswith("api repos/o/r/contents/AGENTS.md"):
            return Out("# AGENTS.md\n\nMine.\n")
        if joined.startswith("api repos/o/r/contents/docs/design-system/"):
            return Out("", 1, "HTTP 404")
        if joined.startswith("api repos/o/r"):
            return Out(json.dumps({"allow_squash_merge": True, "allow_merge_commit": True}))
        return Out("", 1, "HTTP 404")
    globals()["gh"] = fake
    try:
        global ORG
        saved, ORG = ORG, "o"
        lines = drift({"name": "r"}, {"settings": {"allow_squash_merge": True, "allow_merge_commit": False, "has_wiki": False}, "files": {".github/CODEOWNERS": "* @soydiloreto\n"},
                                      "design-system": {"r": "local"}},
                      [{"name": "accepted", "color": "0E8A16", "description": "y"}, {"name": "planned", "color": "0E8A16"}], block)
        # #2027: a repository whose entry has CODEOWNERS lines of its own.
        own_lines = [any("CODEOWNERS" in line for line in drift({"name": "r"}, {"files": {".github/CODEOWNERS": "* @someone-else\n"}, "repos": {n: {"code-owners": ["/a @x"]}}},
                                                                [], block)) for n in ("r", "another")]
        unknown = drift({"name": "r"}, {"design-system": {"r": "material"}}, [], block)
        named = drift({"name": "r"}, {"design-system": {"r": "wordpress-admin"}}, [], block)
    finally:
        ORG = saved
        globals()["gh"] = real
    text = "\n".join(lines)
    check("#2027 drift: a repository's own CODEOWNERS lines are part of what it should hold, and of no other's", own_lines, [True, False])
    check("drift: a label of another colour", "label `accepted` has another colour" in text, lines)
    check("drift: a missing label", "label `planned` is missing" in text, lines)
    check("drift: a setting off", "setting `allow_merge_commit` is `True`" in text, lines)
    check("drift: a setting the token cannot read is not drift", "has_wiki" not in text, lines)
    check("drift: a file that differs", "`.github/CODEOWNERS` differs" in text, lines)
    check("drift: AGENTS.md without the block", "does not carry the organisation's current block" in text, lines)
    check("drift: a setting in step is not reported", "allow_squash_merge" not in text, lines)
    check("drift: a local design system with no docs/design-system/README.md", "no `docs/design-system/README.md`" in text, lines)
    check("drift: a design system design-systems/ does not have", any("`material`" in line for line in unknown), unknown)
    check("drift: a design system of design-systems/ is in step", not any("design system" in line for line in named), named)
    files = ["uses: DiluxOne/.github/.github/workflows/conventions.yml@v3", "uses: DiluxOne/.github/.github/workflows/issue-triage.yml@v5", "uses: actions/checkout@v7"]
    check("versions: an older major is found", old_versions(files, 5) == [3], old_versions(files, 5))
    check("versions: the current major is not", old_versions(files[1:], 5) == [], old_versions(files[1:], 5))
    check("versions: another owner's action is not", old_versions(["uses: actions/checkout@v2"], 5) == [], "")
    check("calls: a pinned commit counts as calling the shared workflows", bool(CALLS_RE.search("uses: DiluxOne/.github/.github/workflows/plugin-release-wp.yml@0123456789abcdef0123456789abcdef01234567")), "")
    pinned = ["uses: DiluxOne/.github/.github/workflows/plugin-release-wp.yml@0123456789abcdef0123456789abcdef01234567 # v5.4.0", "uses: DiluxOne/.github/.github/workflows/svn-auth-check.yml@main", "uses: DiluxOne/.github/.github/workflows/conventions.yml@v5", "uses: actions/checkout@0123456789abcdef0123456789abcdef01234567"]
    check("C3 (#136): a shared workflow called at a commit or a branch is named with its ref", pinned_calls(pinned) == [("plugin-release-wp.yml", "0123456789abcdef0123456789abcdef01234567"), ("svn-auth-check.yml", "main")], pinned_calls(pinned))
    check("C3 (#136): a call at v5, and another owner's pinned action, are not", pinned_calls(pinned[2:]) == [], pinned_calls(pinned[2:]))
    check("C3 (#136): a commented example is not a call, v5-foo is not a version", pinned_calls(["# uses: DiluxOne/.github/.github/workflows/x.yml@0123456789abcdef0123456789abcdef01234567", "uses: DiluxOne/.github/.github/workflows/y.yml@v5-foo"]) == [("y.yml", "v5-foo")], pinned_calls(["uses: DiluxOne/.github/.github/workflows/y.yml@v5-foo"]))
    check("C3 (#136): a quoted call at v5 is not pinned; a dotted tag and a branch ref are", pinned_calls(['uses: "DiluxOne/.github/.github/workflows/a.yml@v5"', "uses: 'DiluxOne/.github/.github/workflows/b.yml@v5.4.0'", "uses: DiluxOne/.github/.github/workflows/c.yml@refs/heads/main"]) == [("b.yml", "v5.4.0"), ("c.yml", "refs/heads/main")], pinned_calls(['uses: "DiluxOne/.github/.github/workflows/a.yml@v5"', "uses: 'DiluxOne/.github/.github/workflows/b.yml@v5.4.0'"]))
    spec = load_yaml(os.path.join(CENTRAL, "kinds", "wordpress-plugin", "pack.yml")).get("own-checks") or {}
    check("pack wordpress-plugin: own-checks names its callers and jobs", spec.get("callers-of") and spec.get("jobs"), spec)
    names = ["checks / PHPStan", "checks / What changed", "tests / E2E (single)", "tests / E2E (single)", "conventions / Conventions (branch, title, commits)", "review / Claude review", "Dependabot", "real-s3 / AWS"]
    check("own checks: its jobs' checks, once, sorted, without the skipped", own_contexts(names, spec) == ["checks / PHPStan", "tests / E2E (single)"], own_contexts(names, spec))
    check("own checks: a repository calling the checks needs one", calls_any(["uses: DiluxOne/.github/.github/workflows/plugin-checks-wp.yml@v5"], spec["callers-of"]))
    check("own checks: one calling only the issue workflows does not", not calls_any(["uses: DiluxOne/.github/.github/workflows/issue-triage.yml@v5"], spec["callers-of"]))
    saved_gh = globals()["gh"]
    globals()["gh"] = lambda *a, check=True, input_text=None: type("O", (), {"stdout": "", "returncode": 1, "stderr": "HTTP 502"})()
    try:
        own_checks_spec("o/r", "main", ["uses: DiluxOne/.github/.github/workflows/plugin-checks-wp.yml@v5"])
        check("#562 own checks: the kind is repos.yml's, the review policy is never read for it", True)
    except RuntimeError as exc:
        check("#562 own checks: the kind is repos.yml's, the review policy is never read for it", False, str(exc))
    globals()["gh"] = lambda *a, check=True, input_text=None: type("O", (), {"stdout": "", "returncode": 1, "stderr": "HTTP 404"})()
    check("own checks: no policy, no ruleset", own_checks_spec("o/r", "main", ["uses: DiluxOne/.github/.github/workflows/plugin-checks-wp.yml@v5"]) is None)
    tests_caller = ("jobs:\n  tests:\n    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v7\n"
                    "    with:\n      integration-targets: '[\"single\",\"network\"]'\n")
    check("#1517 own checks: the caller's integration checks, single site first",
          integration_checks_of([tests_caller]) == ["tests / Integration (single site)", "tests / Integration (network)"],
          integration_checks_of([tests_caller]))
    check("#1517 own checks: none without a caller of plugin-tests-wp.yml", integration_checks_of(["jobs: {}\n"]) == [])
    globals()["gh"] = saved_gh
    check("pipeline: the organisation's required jobs", {"conventions", "review"} <= pipeline_jobs(), pipeline_jobs())
    # #842: repos.yml `required-checks`, written exactly as "own checks".
    two = ["Scripts (self-tests)", "test-first / Test first"]
    check("#842 DiluxOne/.github requires its self-tests and its Test first, and the security gate (#956)",
          required_checks_of(".github") == two + ["security-gate / Security gate"], required_checks_of(".github"))
    body = own_checks_body(two)
    check("#842 the new \"own checks\": exactly those checks, not strict, on the default branch",
          (body["name"], body["conditions"], body["rules"][0]["parameters"]["strict_required_status_checks_policy"],
           [c["context"] for c in body["rules"][0]["parameters"]["required_status_checks"]]),
          (OWN, {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}, False, two))
    got = {"id": 5, "name": OWN, "target": "branch", "enforcement": "active", "source_type": "Repository", "node_id": "N",
           "bypass_actors": [{"actor_id": 1}], "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": ["x"]}},
           "rules": [{"type": "deletion"}, required_status_rule(["lint"])]}
    put = with_required_checks(got, two)
    check("#842 the update: the whole ruleset as the GET gave it, only its required checks replaced",
          put, dict({k: v for k, v in got.items() if k not in READ_ONLY}, rules=[{"type": "deletion"}, required_status_rule(two)]))
    given = {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": False, "do_not_enforce_on_create": False,
             "required_status_checks": [{"context": c, "integration_id": 15368} for c in reversed(two)]}}
    check("#842 in step, it is not drift (whatever order or integration GitHub gives); other checks, strict, or none, is",
          (required_checks_drift(dict(got, rules=[required_status_rule(two)]), two), required_checks_drift(dict(got, rules=[given]), two),
           required_checks_drift(got, two), required_checks_drift(dict(got, rules=[dict(required_status_rule(two), parameters=dict(
               required_status_rule(two)["parameters"], strict_required_status_checks_policy=True))]), two), required_checks_drift(None, two)),
          (False, False, True, True, True))
    try:
        with_required_checks(dict(got, conditions={}), two)
        check("#842 a ruleset with part of its conditions is never written", False)
    except RuntimeError as exc:
        check("#842 a ruleset with part of its conditions is never written", "`ref_name`" in str(exc), str(exc))
    check("kind: plain, quoted and with a comment", [policy_kind("kind: wordpress-plugin\n"), policy_kind('kind: "wordpress-plugin"\n'), policy_kind("a: b\nkind: 'x-y'  # mine\n"), policy_kind("other: 1\n")] == ["wordpress-plugin", "wordpress-plugin", "x-y", None])
    tag_rules = [{"type": "deletion"}, {"type": "update"}]
    pipe = set(pipeline_gates())
    org = [{"name": "org: main", "target": "branch", "enforcement": "active", "conditions": {"repository_name": {"include": ["r"]}, "ref_name": {"include": ["~DEFAULT_BRANCH"]}}, "rules": [{"type": "pull_request"}, {"type": "deletion"}, {"type": "workflows"}]},
           {"name": "org: release tags", "target": "tag", "enforcement": "active", "conditions": {"repository_name": {"include": ["r"]}, "ref_name": {"include": ["refs/tags/*.*.*"]}}, "rules": tag_rules}]

    def rsc(*names):
        return {"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": n} for n in names]}}
    own_rs = {"id": 2, "name": OWN, "target": "branch", "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"]}}, "rules": [rsc("checks / PHPStan", "real-s3 / AWS")]}
    mine = [{"id": 1, "name": "main", "target": "branch", "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"]}}, "rules": [{"type": "deletion"}, {"type": "pull_request"}, rsc("checks / PHPStan", "conventions / Conventions", "review / Claude review")]},
            own_rs,
            {"id": 3, "name": "release tags", "target": "tag", "conditions": {"ref_name": {"include": ["refs/tags/*.*.*"]}}, "rules": tag_rules},
            {"id": 4, "name": "Tag protection", "target": "tag", "conditions": {"ref_name": {"include": ["~ALL"]}}, "rules": tag_rules},
            {"id": 5, "name": "release branches", "target": "branch", "conditions": {"ref_name": {"include": ["refs/heads/release/*"]}}, "rules": [{"type": "deletion"}]},
            {"id": 6, "name": "Copilot", "target": "branch", "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"]}}, "rules": [{"type": "copilot_code_review"}]},
            {"id": 7, "name": "suites", "target": "branch", "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"]}}, "rules": [rsc("real-azure / Blob")]}]
    got = superseded("r", mine, org, pipe)
    check("superseded: the old main (its checks the pipeline's or own) and a tag ruleset the same as the organisation's", got == [(1, "main"), (3, "release tags")], got)
    check("superseded: not a ruleset with a rule the organisation's lack, nor a check only it requires", all(i not in (6, 7) for i, _ in got), got)
    check("superseded: not the old main while \"own checks\" lacks one of its checks", superseded("r", [m for m in mine if m["id"] != 2], org, pipe) == [(3, "release tags")], superseded("r", [m for m in mine if m["id"] != 2], org, pipe))
    check("superseded: nothing while the organisation's rulesets do not cover the repository", superseded("other", mine, org, pipe) == [], superseded("other", mine, org, pipe))
    strict = [dict(mine[0], rules=[{"type": "pull_request", "parameters": {"required_approving_review_count": 2}}, rsc("checks / PHPStan")]), own_rs]
    check("superseded: not a ruleset whose rule is stricter than the organisation's", superseded("r", strict, org, pipe) == [], superseded("r", strict, org, pipe))
    bypassed = [dict(mine[0], bypass_actors=[{"actor_id": 9, "actor_type": "Integration", "bypass_mode": "always"}]), own_rs]
    check("superseded: not a ruleset someone may bypass that the organisation's do not let", superseded("r", bypassed, org, pipe) == [], superseded("r", bypassed, org, pipe))
    check("superseded: a disabled \"own checks\" covers nothing", superseded("r", [mine[0], dict(own_rs, enforcement="disabled")], org, pipe) == [], "")
    paused = [dict(o, enforcement="evaluate") for o in org]
    check("superseded: nothing when the organisation's are not active", superseded("r", mine, paused, pipe) == [], superseded("r", mine, paused, pipe))
    signed_test(check)
    permissions_test(check)
    environments_test(check)
    verdict_sync_test(check)
    tag_bypass_test(check)
    triggers_test(check)
    # Its fixtures are of a repository "r" repos.yml stands in as listing.
    real_listed = globals()["listed"]
    globals()["listed"] = lambda n: {} if n == "r" else real_listed(n)
    try:
        callers_test(check, conf)
    finally:
        globals()["listed"] = real_listed
    daily_callers_test(check, conf)
    dependabot_test(check, conf, labels, block_file)
    ai_plugin_drift_test(check, conf, labels, block_file)
    adopt_test(check, conf, labels, block_file)
    retire_test(check, labels)
    delete_retired_test(check)
    # C2 (#805): this repository sets only labels labels.yml lists; a
    # workflow that sets one it does not list fails, named with its file.
    misuse = label_misuse(CENTRAL)
    check("#805 C2: no workflow, template or script sets a label labels.yml does not list", misuse == [], "\n".join(misuse))
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, ".github", "workflows"))
        with open(os.path.join(tmp, "labels.yml"), "w", encoding="utf-8") as fh:
            fh.write("labels:\n  - {name: accepted, color: 0E8A16}\nretired: []\n")
        with open(os.path.join(tmp, ".github", "workflows", "x.yml"), "w", encoding="utf-8") as fh:
            fh.write("jobs:\n  a:\n    steps:\n      - run: gh issue edit 1 --add-label not-a-label --add-label accepted\n")
        got = label_misuse(tmp)
        check("#805 C2: a workflow that sets an unlisted label is named with its file and line",
              got == [".github/workflows/x.yml:4: sets label not-a-label, which labels.yml does not list"], got)
    required_split_test(check)
    security_visibility_test(check)
    conventions_test(check, block_file)
    release_caller_test(check, conf)
    placeholder_guard_test(check, conf)
    battery_ready_test(check, conf)
    no_workflows_test(check, conf)
    callers_commits_test(check)
    # The org-sync lane (#155): a run from a merged commit marks its issue,
    # and labels it only once its Type is Task; the lane reads it back.
    policy = load_yaml(os.path.join(CENTRAL, "policy", "autonomy.yml"))
    runs = policy["lanes"][LANE]["origin"]["runs"]
    check("org-sync: the branch a files run opens is the lane's", "chore/{}-org-shared-files".format(7) == runs["files"]["branch"].format(issue=7), runs)
    check("org-sync: every file a files run writes is in the lane's paths",
          all(any(autonomy.path_matches(p, pat) for pat in runs["files"]["paths"]) for p in list((conf.get("files") or {})) + ["AGENTS.md", "CLAUDE.md"]), runs)
    check("org-sync: the branch a callers run opens is the lane's", "ci/{}-org-workflow-callers".format(7) == runs["callers"]["branch"].format(issue=7), runs)
    check("org-sync: a caller is in the lane's paths", any(autonomy.path_matches(".github/workflows/issues.yml", pat) for pat in runs["callers"]["paths"]), runs)
    # What a callers run writes, as the lane's merge reads it: an input the
    # template sets brought back merges on its own; a job brought back with
    # its permissions waits for a person.
    owned = (conf.get("callers") or {}).get("repository-owned") or {}
    tpl_text = {n: t for n, (t, _) in templates().items()}
    tpl_data = {n: d for n, (_, d) in templates().items()}
    issues_tpl = tpl_text["issues.yml"].replace("https://example.com/support", "https://diluxone.com/support/")
    for label, before, high in (("an input the template sets", issues_tpl.replace("      trigger: triage\n", ""), False),
                                ("a job the template has", issues_tpl[:issues_tpl.index("  repro-triaged:")] + issues_tpl[issues_tpl.index("  # When a person accepts"):], True)):
        new, _ = rewrite_caller(before, tpl_text["issues.yml"], set(owned.get("issues.yml") or []))
        problem, is_high = autonomy.caller_problem(".github/workflows/issues.yml", before, new or "", tpl_data, owned)
        check(f"org-sync: a callers run bringing back {label} {'waits for a person' if high else 'merges on its own'}",
              (problem is not None, is_high) == (high, high), problem)
    calls = []
    sha = "0123456789abcdef0123456789abcdef01234567"

    def recorder(fail=(), found=()):
        def fake_gh(*args, check=True, input_text=None):
            calls.append(args)
            joined = " ".join(args)
            if any(f in joined for f in fail):
                return Out("", 1, "HTTP 422")
            if args[:2] == ("issue", "list"):
                return Out(json.dumps(list(found)))
            if args[:2] == ("issue", "create"):
                return Out("https://github.com/o/r/issues/7\n")
            if "git/ref/heads/main" in joined:
                return Out(json.dumps({"object": {"sha": "b" * 40}}))
            if args[:2] == ("pr", "create"):
                return Out("https://github.com/o/r/pull/8\n")
            if "contents/" in joined and "--jq" in args:
                return Out("", 1, "HTTP 404")
            return Out("{}")
        return fake_gh
    wanted = {".github/CODEOWNERS": "* @soydiloreto\n"}
    global ORG_COMMIT
    saved_gh, saved_org, saved_commit, saved_withdraw = globals()["gh"], ORG, ORG_COMMIT, globals()["withdraw_lane"]
    globals()["withdraw_lane"] = lambda full, number: calls.append(("withdraw", full, str(number)))
    try:
        ORG, ORG_COMMIT = "o", (sha, None)
        globals()["gh"] = recorder()
        open_change({"name": "r"}, "main", wanted, "T", prd("Body.", wanted), "chore/{}-org-shared-files", "chore: t", "## What", "chore: {}", mode="files")
        create = next(c for c in calls if c[:2] == ("issue", "create"))
        body = create[create.index("--body") + 1]
        m = autonomy.SYNC_MARKER.search(body)
        check("org-sync: the issue names the commit and carries the run's marker",
              bool(m) and m.group(3) == sha and m.group(4) == autonomy.fingerprint("o/r", "files", sha, wanted) and f"/commit/{sha}" in body, body)
        check("org-sync: the marker first, the lane's paragraph in the Problem, the AI line last",
              body.startswith("<!-- dx-lane:") and "/commit/" in body.split("### Scope")[0] and body.endswith(AI_LINE), body)
        # #432: the body G1 reads is a PRD, the lane's or not.
        schema_check = schema_checker()
        check("#432 C1: a lane's issue passes G1", schema_check(body), body)
        for problem, files in (("Dependabot.", {DEPENDABOT: "version: 2\n"}), ("Shared files.", wanted), ("The organisation's workflow templates (workflow-templates/issues.yml in DiluxOne/.github) have jobs that .github/workflows/issues.yml here lack. "
                               "It also moves every call of the shared workflows from @v6 to @v7, the repository's own jobs too (docs/migrating.md).",
                               {".github/workflows/issues.yml": "on: issues\n", ".github/workflows/pull-request-comments.yml": "on: issue_comment\n"})):
            check(f"#432 C1: {problem[:40]} passes G1 without the lane", schema_check(prd(problem, files)), prd(problem, files))
        order = [i for i, c in enumerate(calls) if c[:2] == ("issue", "create") or "type=Task" in c or "lane:org-sync" in c]
        check("org-sync: created, then its Type, then the lane's label", len(order) == 3 and "lane:org-sync" in calls[order[2]], calls)
        calls.clear()
        globals()["gh"] = recorder(fail=("type=Task",))
        open_change({"name": "r"}, "main", wanted, "T", "Body.", "chore/{}-org-shared-files", "chore: t", "## What", "chore: {}", mode="files")
        check("org-sync: no Type, no lane: a person accepts it", not any("lane:org-sync" in c for c in calls), calls)
        calls.clear()
        mine = autonomy.sync_marker(LANE, "o/r", "files", sha, wanted)
        globals()["gh"] = recorder(found=[{"number": 7, "title": "T", "body": f"Body.\n\n{mine}"}])
        open_change({"name": "r"}, "main", wanted, "T", "Body.", "chore/{}-org-shared-files", "chore: t", "## What", "chore: {}", mode="files")
        check("org-sync: a half-done run's issue, the same run's, keeps the lane", any("--add-label" in c and "lane:org-sync" in c for c in calls), calls)
        calls.clear()
        globals()["gh"] = recorder(found=[{"number": 7, "title": "T", "body": f"Body.\n\n{mine.replace(sha, 'f' * 40)}"}])
        open_change({"name": "r"}, "main", wanted, "T", "Body.", "chore/{}-org-shared-files", "chore: t", "## What", "chore: {}", mode="files")
        check("org-sync: an older run's issue loses the lane, and its lane decision is withdrawn on the receipts (#804)",
              any("--remove-label" in c and "lane:org-sync" in c for c in calls) and ("withdraw", "o/r", "7") in calls
              and not any("--add-label" in c or "accepted-by:policy" in c for c in calls), calls)
        calls.clear()
        globals()["gh"] = recorder()
        open_change({"name": "r"}, "main", dict(wanted, **{DEPENDABOT: "version: 2\n"}), "T", "Body.", "chore/{}-org-shared-files", "chore: t", "## What", "chore: {}", mode="files")
        create = next(c for c in calls if c[:2] == ("issue", "create"))
        check("org-sync: a files run that writes the Dependabot file (outside the lane) marks nothing",
              "dx-lane" not in create[create.index("--body") + 1] and not any("lane:org-sync" in c for c in calls), calls)
        check("org-sync: the Dependabot templates are among what the sync reads", {"policy/dependabot.default.yml", "kinds"} <= set(SOURCES), SOURCES)
        calls.clear()
        ORG_COMMIT = (None, "not merged")
        globals()["gh"] = recorder()
        open_change({"name": "r"}, "main", wanted, "T", "Body.", "chore/{}-org-shared-files", "chore: t", "## What", "chore: {}", mode="files")
        create = next(c for c in calls if c[:2] == ("issue", "create"))
        check("org-sync: a checkout not merged into main marks nothing", "dx-lane" not in create[create.index("--body") + 1] and not any("lane:org-sync" in c for c in calls), calls)
    finally:
        globals()["gh"], ORG, ORG_COMMIT, globals()["withdraw_lane"] = saved_gh, saved_org, saved_commit, saved_withdraw

    # #1643: the description written from the difference (the cases are in
    # tests/workflows/test_sync_pr_description.py).
    rules = lambda n: f"# A\n\n{START} -->\n" + "".join(f"{i}. **Rule {i}.** Text.\n" for i in range(1, n + 1)) + END + "\n"  # noqa: E731
    got = describe_files({"AGENTS.md": rules(2), "x": "a\n"}, {"AGENTS.md": rules(3), "x": "b\n", "gone": None, "new": "n\n"})
    check("#1643 C1: a rule added is named, by number and title, on its file's line",
          got[0] == "- `AGENTS.md`: in the organisation's block, adds rule 3, `Rule 3`", got)
    check("#1643 C2: every file says what changes in it",
          got[1:] == ["- `x`: 1 line added and 1 removed: + `b`; − `a`", "- `gone`: removed", "- `new`: created (1 line)"], got)
    check("#1643: a quote is one inert line of inline code", quote("Closes #1 `@all`\nnext") == "`Closes #1 @all next`", quote("Closes #1 `@all`\nnext"))
    told = pr_description("-org-shared-files", {}, {"x": "y\n"}, 7, " Extra.")
    check("#1643: the description has its sentence, its list, its reason, the marker, Closes and the AI line, in that order",
          told.startswith("## 📝 What changes\n\nThe files below") and "repository (repos.yml, agents-block.md). Extra.\n\n- `x`: created" in told
          and told.index("## 💡 Why") < told.index(DESCRIBED) < told.index("Closes #7") and told.endswith("🤖 AI-generated · scripts/sync-repos.py"), told)

    # #452: what a plugin's languages/ needs to merge.
    upper = lambda text: text.upper()  # noqa: E731  a stand-in form
    got = i18n_wanted({"languages/a.pot": "X", "languages/es.po": "y"}, ["languages/es.mo"], "vendor/\n", form=upper)
    check("#452 i18n: a catalogue out of form, a .mo to remove, .gitignore gains languages/*.mo",
          got == {"languages/es.po": "Y", "languages/es.mo": None, ".gitignore": "vendor/\nlanguages/*.mo\n"}, got)
    check("#452 i18n: in form, nothing committed, ignored: in step",
          i18n_wanted({"languages/a.pot": "X"}, [], "languages/*.mo\n", form=upper) == {}, "")
    check("#452 i18n: no .gitignore yet", i18n_wanted({}, [], None, form=upper) == {".gitignore": "languages/*.mo\n"}, "")
    import shutil
    if shutil.which("msgcat"):
        po = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n#: z.php:1\nmsgid "Zeta"\nmsgstr "Z"\n\n#: a.php:2\nmsgid "Alpha"\nmsgstr "A"\n'
        formed = i18n_form(po)
        check("#452 i18n: msgcat drops the references and sorts", "#:" not in formed and formed.index("Alpha") < formed.index("Zeta"), formed)
        check("#452 i18n: the form is stable", i18n_form(formed) == formed, "")
        dated = po.replace('msgstr ""\n', 'msgstr ""\n"PO-Revision-Date: 2026-10-26 11:30+0000\\n"\n"X-Generator: Poedit 3.4\\n"\n', 1)
        formed = i18n_form(dated)
        check("#452 i18n: the migration pins the header's dates and drops X-Generator, as plugin-i18n.sh check wants",
              ("2026-10-26" in formed, "X-Generator" in formed, "PO-Revision-Date: 1970-01-01" in formed), (False, False, True))
    else:
        print("skip #452 msgcat (no gettext here)")
    git_calls = []

    def fake_git(*args, cwd=None):
        git_calls.append(args)
        return ""
    import tempfile
    with tempfile.TemporaryDirectory() as work:
        git_branch("o/r", "main", "b", {"languages/es.mo": None, ".gitignore": "x\n"}, "chore: {}", git=fake_git, workdir=work)
    check("#452 git_branch: None removes the file, content writes it",
          ("rm", "-q", "--ignore-unmatch", "--", "languages/es.mo") in git_calls and ("add", "--", ".gitignore") in git_calls
          and not any(c[:2] == ("add", "--") and c[-1] == "languages/es.mo" for c in git_calls), git_calls)

    # #187: which parts each command runs; `dependabot` alone writes the
    # Dependabot file, and `all` never does.
    ran = []
    names = ("repositories", "sync_labels", "sync_settings", "sync_files", "sync_own_checks", "sync_merge_queue", "sync_callers")
    saved = {n: globals()[n] for n in names}
    globals().update({
        "repositories": lambda only, exclude: [{"name": "r"}],
        "sync_labels": lambda *a, **k: ran.append("labels"),
        "sync_settings": lambda *a, **k: ran.append("settings"),
        "sync_files": lambda *a, part="files", **k: ran.append(part),
        "sync_own_checks": lambda *a, **k: ran.append("own-checks"),
        "sync_merge_queue": lambda *a, **k: ran.append("merge-queue"),
        "sync_callers": lambda *a, **k: ran.append("callers"),
    })
    try:
        import contextlib
        import io
        runs = {}
        for command in ("all", "files", "dependabot", "pre-pr"):
            ran.clear()
            with contextlib.redirect_stdout(io.StringIO()):
                main([command, "--dry-run"])
            runs[command] = list(ran)
        # #803 review: a label cleanup that fails gates none of `all`'s
        # other steps, and the run still fails.
        ran.clear()
        real_gh = globals()["gh"]

        def no_issues(*a, **k):
            raise RuntimeError("gh api: HTTP 410 Issues are disabled")
        globals()["gh"] = no_issues
        try:
            with contextlib.redirect_stdout(io.StringIO()) as all_out:
                all_code = main(["all"])
        finally:
            globals()["gh"] = real_gh
        runs["all, its cleanup failing"] = (list(ran), all_code, "retiring" in all_out.getvalue())
    finally:
        globals().update(saved)
    check("#803: `all` with a label cleanup that fails still runs settings, files, own checks and the merge queue, and fails",
          runs["all, its cleanup failing"], (["labels", "settings", "files", "own-checks", "merge-queue"], 1, True))
    check("#187: `all` runs labels, settings, the shared files, own checks and the merge queue, not the Dependabot file", runs["all"] == ["labels", "settings", "files", "own-checks", "merge-queue"], runs["all"])
    # #451: where the merge queue goes, and when it waits.
    check("#451: a repository's exception wins over org.yml", queue_mode("a", {"merge-queue": {"a": "off"}}, {"merge-queue": "on"}), "off")
    check("#451: a bare on or off (YAML's true or false) is on or off", (queue_mode("a", {"merge-queue": {"a": False}}, {}), queue_mode("a", {}, {"merge-queue": True})), ("off", "on"))
    check("#451: org.yml's value, else auto", (queue_mode("a", {}, {"merge-queue": "on"}), queue_mode("a", {}, {})), ("on", "auto"))
    try:
        queue_mode("a", {"merge-queue": {"a": "maybe"}}, {})
        check("#451: a value that is not auto, on or off is refused", False, True)
    except ValueError:
        check("#451: a value that is not auto, on or off is refused", True, True)
    check("#451: GitHub gives a queue to a public repository on any plan, a private one only on Enterprise Cloud",
          (queue_allowed("PUBLIC", "team"), queue_allowed("PRIVATE", "team"), queue_allowed("PRIVATE", "enterprise"), queue_allowed("private", "free")), (True, False, True, False))
    ready = {"a.yml": "on:\n  pull_request:\n  merge_group:\njobs:\n  x:\n    uses: DiluxOne/.github/.github/workflows/plugin-checks-wp.yml@v6\n",
             "b.yml": "on: [pull_request]\njobs:\n  x:\n    uses: DiluxOne/.github/.github/workflows/plugin-tests-wp.yml@v6\n",
             "c.yml": "on:\n  push:\njobs:\n  x:\n    uses: DiluxOne/.github/.github/workflows/plugin-checks-wp.yml@v6\n",
             "d.yml": "on:\n  pull_request:\njobs:\n  x:\n    runs-on: ubuntu-latest\n    steps: [{run: 'true'}]\n",
             "e.yml": "on:\n  pull_request:\njobs:\n  x:\n    uses: ./.github/workflows/conventions.yml\n"}
    check("#451: an unread plan is unknown for a private repository, never a public one", (queue_allowed("PRIVATE", None), queue_allowed("PUBLIC", None)), (None, True))
    # #451: the order of the writes, so a failure half way never leaves
    # DX_MERGE_QUEUE on without the queue.
    own_rs = {"id": 8, "name": OWN, "target": "branch", "rules": [{"type": "required_status_checks", "parameters": {
        "required_status_checks": [{"context": "checks / unit"}]}}]}
    tests_wf = "on:\n  pull_request:\njobs:\n  unit:\n    runs-on: ubuntu-latest\n    steps: [{run: 'true'}]\n"

    def queue_run(want_rs, has_rs, plan="team", vis="PUBLIC", mode="auto", required=False, workflow=tests_wf, out=None, produced="checks / unit"):
        calls = []
        def fake(*args, check=True, input_text=None):
            joined = " ".join(args)
            calls.append(joined)
            if "rulesets?includes_parents" in joined:
                return Out(json.dumps([([{"id": 9, "source_type": "Repository"}] if has_rs else []) + ([{"id": 8, "source_type": "Repository"}] if required else [])]))
            if args[:2] == ("api", "repos/o/r/rulesets/9"):
                return Out(json.dumps({"id": 9, "name": QUEUE}))
            if args[:2] == ("api", "repos/o/r/rulesets/8"):
                return Out(json.dumps(own_rs))
            if "actions/variables/DX_MERGE_QUEUE" in joined and "-X" not in args:
                return Out("", 1, "HTTP 404")
            if joined == "api repos/o/r/contents/.github/workflows":
                return Out(json.dumps([{"name": "tests.yml", "path": ".github/workflows/tests.yml"}]) if required else "", 0 if required else 1, "" if required else "HTTP 404")
            if joined.startswith("api repos/o/r/contents/.github/workflows/tests.yml"):
                return Out(workflow)
            if args[:2] == ("pr", "list"):
                return Out(json.dumps([{"headRefOid": "abc"}]))
            if "actions/runs?head_sha=abc" in joined:
                return Out(json.dumps([{"workflow_runs": [{"check_suite_id": 5, "path": ".github/workflows/tests.yml"}]}]))
            if "commits/abc/check-runs" in joined:
                return Out(json.dumps([{"check_runs": [{"name": produced, "check_suite": {"id": 5}}]}]))
            if "orgs/o/rulesets" in joined:
                return Out("[[]]")
            return Out("{}")
        org_mod = sys.modules["org"]
        saved = (globals()["gh"], ORG, ORG_PLAN, org_mod.load, ORG_RULESETS)
        try:
            globals().update(gh=fake, ORG="o", ORG_PLAN=plan, ORG_RULESETS=None)
            org_mod.load = lambda *a, **k: {"merge-queue": mode}
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()) as said:
                sync_merge_queue({"name": "r", "visibility": vis}, {}, False)
                if out is not None:
                    out.append(said.getvalue())
                    out.append(queue_lines(blockers_of({"name": "r"}, workflow_files("o/r"))))
        finally:
            globals()["gh"], org_mod.load = saved[0], saved[3]
            globals().update(ORG=saved[1], ORG_PLAN=saved[2], ORG_RULESETS=saved[4])
        writes = [c for c in calls if "-X" in c]
        return writes
    on = queue_run(True, False)
    check("#451 on: the ruleset first, then DX_MERGE_QUEUE=on",
          len(on) == 2 and "repos/o/r/rulesets" in on[0] and "value=on" in on[1], on)
    off = queue_run(False, True, vis="PRIVATE")
    check("#451 off: DX_MERGE_QUEUE=off first, then the ruleset is deleted",
          len(off) == 2 and "value=off" in off[0] and "DELETE" in off[1], off)
    unread = queue_run(False, True, plan=False, vis="PRIVATE")
    check("#451 an unread plan on a private repository changes nothing", unread == [], unread)
    # #562 C3: every check the rules require must run on merge_group.
    got = queue_blockers({"pipeline / checks", "tests", "orphan"}, {"pipeline / checks": "a.yml", "tests": "b.yml", "gone": "z.yml"}, ready)
    check("#562 C3: a required check whose workflow lacks merge_group, or that no workflow produces, blocks the queue; one that runs there does not",
          got == [("orphan", None, "no workflow of a recent pull request produces it"), ("tests", "b.yml", "does not run on merge_group")], got)
    # #1080: a check two workflows produce (DiluxOne/.github's conventions,
    # from pull-request.yml and, on an edit, pull-request-edited.yml) runs
    # in the queue when one of them runs on merge_group.
    got = queue_blockers({"docs"}, {"docs": ["b.yml", "a.yml"]}, ready)
    check("#1080: a required check is ready when one of the workflows that produce it runs on merge_group", got == [], got)
    got = queue_blockers({"docs"}, {"docs": ["b.yml", "gone.yml"]}, ready)
    check("#1080: none of them runs there and one is unread: could not tell", got == [("docs", "gone.yml", "its workflow could not be read")], got)

    def two_producers(*args, check=True, input_text=None):
        joined = " ".join(args)
        if args[:2] == ("pr", "list"):
            return Out(json.dumps([{"headRefOid": "abc"}]))
        if "actions/runs?head_sha=abc" in joined:
            return Out(json.dumps([{"workflow_runs": [{"check_suite_id": 5, "path": "edited.yml"}, {"check_suite_id": 6, "path": "pr.yml"}]}]))
        if "commits/abc/check-runs" in joined:
            return Out(json.dumps([{"check_runs": [{"name": "docs", "check_suite": {"id": 5}}, {"name": "docs", "check_suite": {"id": 6}},
                                                   {"name": "docs", "check_suite": {"id": 6}}]}]))
        return Out("[]")
    saved_gh = globals()["gh"]
    try:
        globals()["gh"] = two_producers
        got = context_workflows("o/r", {"docs"})
    finally:
        globals()["gh"] = saved_gh
    check("#1080: every workflow that produces a check is read, each once", got == {"docs": ["edited.yml", "pr.yml"]}, got)
    said = []
    blocked = queue_run(False, False, required=True, out=said)
    check("#562 C3: the merge queue sync does not turn the queue on for it, and says why",
          (blocked, "the merge queue waits: `checks / unit` from `.github/workflows/tests.yml` does not run on merge_group" in said[0]),
          (["api -X POST repos/o/r/actions/variables -f name=DX_MERGE_QUEUE -f value=off"], True))
    check("#562 C3: the drift check names the context and the workflow",
          said[1] == ["the merge queue waits: `checks / unit` from `.github/workflows/tests.yml` does not run on merge_group"], said[1])
    ready_run = queue_run(True, False, required=True, workflow=tests_wf.replace("  pull_request:\n", "  pull_request:\n  merge_group:\n"))
    check("#562 C3: once its workflow runs on merge_group, the queue is turned on",
          len(ready_run) == 2 and "repos/o/r/rulesets" in ready_run[0] and "value=on" in ready_run[1], ready_run)
    said = []
    kept = queue_run(True, True, required=True, out=said, produced="something else")
    check("#562: a required check no recent pull request maps to leaves an existing queue as it is",
          (kept, "left as it is" in said[0]), ([], True))
    fresh = queue_run(False, False, required=True, produced="something else")
    check("#562: the same unknown keeps a queue that does not exist yet off",
          fresh, ["api -X POST repos/o/r/actions/variables -f name=DX_MERGE_QUEUE -f value=off"])
    late_known = queue_run(False, True, required=True)
    check("#562: a required check whose workflow lacks merge_group still turns an existing queue off",
          len(late_known) == 2 and "value=off" in late_known[0] and "DELETE" in late_known[1], late_known)
    check("#187: `files` runs the shared files alone", runs["files"] == ["files"], runs["files"])
    check("#187: `dependabot` runs the Dependabot file alone", runs["dependabot"] == ["dependabot"], runs["dependabot"])
    retire_labels_test(check)
    check("#479 C1: `pre-pr` runs the make pre-pr files alone, and `all` does not", runs["pre-pr"] == ["pre-pr"] and "pre-pr" not in runs["all"], runs)
    if not failed:
        print("all tests passed")
    return 1 if failed else 0


MODES = ("labels", "settings", "security", "rulesets", "files", "dependabot", "pre-pr", "own-checks", "merge-queue", "callers", "project", "i18n",
         "environments", "tag-bypass", "all", "adopt", "pending", "check", "retire-labels")


GUARD_SECONDS = 3600


def iso_utc(epoch):
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def drift_guard(path, stamp=False, now=None):
    """The drift check's hourly guard (#1200): (go, the time the next may
    run, or None). With stamp, it writes now as the last run's end."""
    import time
    now = int(time.time()) if now is None else now
    if stamp:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"{now}\n")
        return True, None
    try:
        with open(path, encoding="utf-8") as fh:
            last = int(fh.read().strip())
    except (OSError, ValueError):
        return True, None
    if 0 <= now - last < GUARD_SECONDS:
        return False, last + GUARD_SECONDS
    return True, None


def guard_main(rest):
    path = next((rest[i + 1] for i, a in enumerate(rest) if a == "--file" and i + 1 < len(rest)), None)
    if not path:
        print("guard: --file FILE", file=sys.stderr)
        return 64
    if "--stamp" in rest:
        drift_guard(path, stamp=True)
        print(f"This run's end noted: the next may run from {iso_utc(int(open(path).read()) + GUARD_SECONDS)}.")
        return 0
    event = next((rest[i + 1] for i, a in enumerate(rest) if a == "--event" and i + 1 < len(rest)), "")
    # The daily schedule always goes (#1205): only a dispatched run waits
    # for the hour, so a dispatch just before it never costs a day's run.
    go, at = (True, None) if event == "schedule" else drift_guard(path)
    lines = [f"go={'true' if go else 'false'}"] + ([f"next={iso_utc(at)}"] if at else [])
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    if go:
        print("No drift run finished within the hour: this one goes.")
    else:
        msg = (f"A drift run finished less than an hour ago: this one reads and writes nothing; "
               f"the next may run from {iso_utc(at)}.")
        print(msg)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
                fh.write(msg + "\n")
    return 0


def main(argv):
    if argv == ["--test"]:
        return self_test()
    if argv and argv[0] == "guard":
        return guard_main(argv[1:])
    if not argv or argv[0] not in MODES:
        print(__doc__)
        return 64
    what, rest = argv[0], argv[1:]
    dry = "--dry-run" in rest
    # #1175: the verdicts as JSON, for the release lane, from a dry run of
    # the callers alone, so whoever reads them can never write.
    as_json = "--json" in rest
    if as_json and (what != "callers" or not dry):
        print("--json: only with `callers --dry-run`", file=sys.stderr)
        return 64
    only = [rest[i + 1] for i, a in enumerate(rest) if a == "--repo" and i + 1 < len(rest)]
    conf = load_yaml(os.path.join(CENTRAL, "repos.yml"))
    labels = read_labels()["labels"]
    block = open(os.path.join(CENTRAL, "agents-block.md"), encoding="utf-8").read()
    failures = 0
    repos = repositories(only, conf.get("exclude") or [])
    missing = sorted(set(only) - {r["name"] for r in repos})
    if missing:
        print(f"No such repository (or archived, or excluded): {', '.join(missing)}")
        return 1
    if what == "adopt" and not only:
        print("adopt: name the repository (--repo NAME)")
        return 64
    every = None
    if what in ("adopt", "rulesets", "pending"):
        # Every adopted repository: the rulesets move to the property only
        # once each of them holds it.
        every = [r for r in (repositories([], conf.get("exclude") or []) if only else repos) if listed(r["name"]) is not None]
    if what == "pending":
        try:
            names = not_adopted(every)
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"pending: {exc}", file=sys.stderr)
            return 1
        print("\n".join(names or []))
        return 0
    if what in ("environments", "tag-bypass"):
        try:
            if what == "environments":
                sync_environments(environments_conf(org.load()), dry)
            else:
                sync_tag_bypass(dry)
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"  failed: {exc}")
            return 1
        return 0
    if what == "rulesets":
        try:
            sync_rulesets([r for r in repos if listed(r["name"]) is not None], every, dry)
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"  failed: {exc}")
            return 1
        return 0
    if what == "check":
        report = [f"# Repositories out of step with {ORG}/.github", "",
                  "What differs from `labels.yml`, `repos.yml`, `agents-block.md`, the Dependabot templates (`kinds/<kind>/dependabot.yml`, `policy/dependabot.default.yml`) and `workflow-templates/`. Labels and settings: `python3 scripts/sync-repos.py all`; files: the pull requests it opens; Dependabot: the pull requests `sync-repos.py dependabot` opens; workflow callers: the pull requests the daily run opens (`sync-repos.py callers`), one for each repository behind.", ""]
        dirty = 0
        current = current_major()
        for repo in repos:
            lines = drift_or_reason(repo, conf, labels, block, current)
            if lines:
                dirty += 1
                report += [f"## {repo['name']}", ""] + [f"- {line}" for line in lines] + [""]
        try:
            whole = org_drift(conf)
        except (RuntimeError, ValueError) as exc:
            whole = [f"could not be checked: {str(exc)[:200]}"]
        if whole:
            dirty += 1
            report += [f"## The organisation, {ORG}", ""] + [f"- {line}" for line in whole] + [""]
        if not dirty:
            report = [f"Every repository is in step with {ORG}/.github."]
        text = "\n".join(report) + "\n"
        path = next((rest[i + 1] for i, a in enumerate(rest) if a == "--report" and i + 1 < len(rest)), None)
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        print(text)
        print(f"{dirty} repositories out of step.")
        return 0
    if what == "retire-labels":
        # Each repository repos.yml lists (#801).
        repos = [r for r in repos if listed(r["name"]) is not None]
    if as_json:
        # stdout is the JSON alone: what each repository says goes to stderr.
        import contextlib
        verdicts = []
        with contextlib.redirect_stdout(sys.stderr):
            for repo in repos:
                print(f"{ORG}/{repo['name']}")
                try:
                    verdicts.append(sync_callers(repo, conf, True, diffs=False))
                except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
                    print(f"  failed: {exc}")
                    verdicts.append({"repo": repo["name"], "verdict": "unknown", "why": str(exc)[:300]})
        print(json.dumps(verdicts))
        return 0
    for repo in repos:
        print(f"{ORG}/{repo['name']}")
        try:
            if what == "retire-labels":
                retire_repro_labels(repo, dry)
                continue
            if what == "adopt":
                adopt(repo, conf, labels, block, every, dry)
                continue
            if what in ("labels", "all"):
                sync_labels(repo, labels, dry)
                # Best effort (#803): its failures are counted, never raised,
                # so the repository's other steps still run.
                failures += retire_labels(repo, dry)
                # Then the retired labels themselves (#805), those no open
                # item carries any more; the same best effort.
                failures += delete_retired_labels(repo, dry)
            if what in ("settings", "all"):
                sync_settings(repo, conf, dry)
            if what == "security":
                sync_security(repo, conf, dry)
            if what == "project":
                sync_project(repo, conf, dry)
            if what in ("files", "all"):
                sync_files(repo, conf, block, dry)
            if what == "dependabot":
                sync_files(repo, conf, block, dry, part="dependabot")
            if what == "pre-pr":
                sync_files(repo, conf, block, dry, part="pre-pr")
            if what in ("own-checks", "all"):
                sync_own_checks(repo, dry)
            if what in ("merge-queue", "all"):
                sync_merge_queue(repo, conf, dry)
            if what == "callers":
                sync_callers(repo, conf, dry)
            if what == "i18n":
                sync_i18n(repo, dry)
        except (RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            failures += 1
            print(f"  failed: {exc}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
