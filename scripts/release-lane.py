#!/usr/bin/env python3
"""The engine's release lane (#563): a fix merged into a green main reaches
every repository with no person's step, once every release scenario passed
in the test repository; a breaking change waits on a person.

.github/workflows/release-lane.yml runs it on main, never on a fork's code:

  release-lane.py plan --repo R [--event push|merge_group --head-sha S]
        which commit to plan (#1178, `planned`): a dispatch plans main; the
        run of "Pull request" on a merge group plans its commit once main
        is it (looked at every 30 seconds, 5 minutes at most, else
        nothing); a push run plans its commit while main is it and no lane
        of the merge group of the same commit runs or succeeded. Then
        what is releasable since the last vX.Y.Z (scripts/next-version.py,
        from the labels of what merged) and whether a commit since says `!`:
        JSON {release, version, previous, major, breaking, why, sha}, `sha`
        the commit planned, the only one the lane may release; exit 0
  release-lane.py candidate --central OWNER/.github
        in a checkout of main: the `release-candidate` commit, main with
        the reusable workflows' inner calls of the engine at `@vN` moved to
        `@vN-next` (GitHub reads them before any expression, so the
        scenarios would otherwise try vN's), checked to differ from main in
        nothing else, made through the API with GH_TOKEN (scripts/api-
        commit.py, so GitHub signs it: never `git commit` and a push from
        the runner, #610), and the lightweight `vN-next` tag moved to it;
        a `vN-next` already on such a commit of main's HEAD with the same
        tree is kept, nothing moved (#929). Prints `vN-next`'s sha
  release-lane.py candidate --suffix canary --base SHA [--config DIR]
        (#1445) when repos.yml names canaries (`canary: true`): the
        canaries' commit, SHA (the planned commit) with the inner calls at
        `@vN-canary`, on the `release-canary` branch, made through the API,
        never tagged; prints its sha, or nothing when none is named
  release-lane.py decide --plan F --results F [--run URL]
        from the plan and the scenarios' results (scripts/release-scenarios.py
        run): `release`, `bug` (one failed: nothing tagged, nothing moved,
        and one filing per scenario that failed after its retry, #843, in
        the issue schema's sections so G1 passes it, #694, with its
        class, `classify`: an `engine` failure a bug, a `harness` or an
        `infrastructure` one a Task, each with the scenario's mark) or
        `issue` (a `!`: the release issue for a person, nothing tagged); JSON.
        `act` names too, as a warning that fails nothing (#843), the pairs
        no scenario's runs triggered, which merge recorded
  release-lane.py callers --verdicts F [--config DIR]
        (#1175) before `v7` moves: the verdicts `sync-repos.py callers
        --dry-run --json` printed from the plan's commit (so against the
        candidate's templates), with repos.yml and org.yml read from DIR
        (this checkout by default). `.github`, repos.yml `no-workflows` and
        org.yml `test-repo` (whose callers sit at `@v7-next` during the
        lane) never count; of the rest, one `behind` or `unknown` holds the
        release, but one whose repos.yml entry says `callers-hold-release:
        false`, which is left out and named. A table in GITHUB_STEP_SUMMARY
        names each with https://github.com/<owner>/<name>, its verdict and
        why; JSON {hold, behind, unknown, left_out} on stdout; exit 1 when
        any holds, or when the verdicts cannot be read
  release-lane.py act --plan F --results F --repo R [--run URL]
                      [--callers RESULT --callers-behind JSON]
        does what `decide` says, and names in a Flaky line (on stderr and
        in GITHUB_STEP_SUMMARY, #843) each scenario that failed, then
        passed on its retry, which fails nothing. A failure is a comment on
        its scenario's open report (the lane's mark and the scenario's),
        else a new issue (#843). A release, only while main is still the
        plan's `sha` (else `none`): the release pull request (CHANGELOG.md
        from scripts/changelog.py build, its commit made through the API
        with GH_TOKEN by scripts/api-commit.py, so GitHub signs it, #780),
        merged by the lane itself once its required checks pass, every
        other check finished and GitHub says it can merge, and asked for
        again when the merge was called off (#1702)
        (`gh pr merge --squash --match-head-commit`, never auto-merge, which never merges a CHANGELOG.md-only pull
        request, `risk:high`, #798), `vX.Y.Z` tagged at its
        merge commit when its parent is that `sha`, or at that `sha` when
        main moved and the lane brought the pull request up to date
        (`gh pr update-branch`, its new head's checks waited for again)
        and the merge changed CHANGELOG.md alone (#925); an earlier lane's
        release pull request still open is reused (#925), `vN` moved to it
        (lightweight: `git tag -f` and a push of that ref alone, with a
        lease on the commit `vN` was at, #1178), its GitHub Release
        published or, when engine-release.yml made it first, edited; JSON
        {moved_at, version, previous, major[, error]} on stdout, `previous`
        the highest vN.x.y at `vN` before the move (#1178), and exit 1 when
        `vN` moved but the Release failed (the watch still runs) or when
        the lease was refused (`vN` did not move). Each write of a release
        (the branch, its pull request, the update with main, the merge, the
        tag, `vN`, the Release) that fails with GitHub's own error is tried
        4 times, 5, 10 and 20 seconds apart, and what it leaves is read
        before each new try, so nothing is made twice (`github_write`,
        #1995). Nothing moves while a
        run of release-watch.yml is queued or in progress (#1178), and
        `act` names in a Quarantined line each scenario that failed while
        quarantined (scenarios.yml `quarantine:`), which fails nothing.
        With `--callers` (the `callers` job's result, #1175), a release only
        when it is `success`: anything else is {do: none, why, callers,
        behind}, nothing tagged nor pushed; `bug` and `issue` are as they
        were. Without it (a run by hand), as before. With
        `--canary-commit C` and canaries named in repos.yml (#1445): the
        version is tagged, `vN-canary` moves to C (a lease on where it
        was), `vN` does not, and the JSON carries `stage: canary`,
        `canaries`, `canary_previous`, `canary_commit` and `lease`; with
        none named, `vN` moves as before. The summary says which
        (`canary_note`)
  release-lane.py watch --repo R --release FILE [--stage S --state F]
                        [--minutes 30] [--every 120] [--org O] [--property P]
        release-watch.yml's (#1178): FILE is the lane's `lane-release`
        artifact, {version, previous, major, moved_at} (`watched_release`),
        never an input. For `--minutes` after `vN` moved, every `--every`
        seconds: the runs
        of every adopted repository (org.yml `adopted-property`) since the
        move that ended in `startup_failure` (but for a workflow whose
        last run before the move for the same event ended so too, #1043,
        #1094) or failed in one of the
        engine's own steps of an engine job (ENGINE_STEPS, never the
        product's lint or tests inside it), read with GH_READ_TOKEN, but
        for one whose engine jobs failed in "Set up job" alone and whose
        logs show only a network cut of an action's download
        (`cut_by_network`), which is passed over; on the
        first, `vN` back at `previous` with a lease on the watched
        release's commit (#1178: when a later release moved `vN` first, it
        stays there, and the release says why), a bug with the run's link,
        and the release says so. A release at the canaries (#1445, `stage:
        canary`) is watched there first, for org.yml
        `release.canary-watch-minutes` (`canary_watch`): a run that calls
        the engine at `@vN-canary` and fails, is cancelled or never starts
        puts `vN-canary` back and stops the release (`canary_stop`); green,
        `vN` moves, and the watch above follows. `--stage canaries` watches
        the canaries alone (none: nothing) and writes F; `--stage
        repositories` reads F and watches every repository from the move
        (nothing when the canaries stopped it): release-watch.yml's two
        steps, each on tokens minted for it (an App token lasts an hour)
  release-lane.py --test

Every command goes through `sh`, so the self-test records them with a fake
`gh` and `git`.
"""
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BREAKING = re.compile(r"^[a-z]+(\([^)]*\))?!:")
CANDIDATE = "release-candidate"
MARK = "<!-- dx-release-lane -->"


def sh(*argv, input=None, env=None):
    out = subprocess.run(list(argv), capture_output=True, text=True, input=input, env=env)
    if out.returncode:
        err = RuntimeError(f"{' '.join(argv[:3])}: {(out.stderr or out.stdout).strip()}")
        # What it printed, kept: `gh pr checks` exits 8 or 1 with its JSON.
        err.stdout, err.stderr = out.stdout, out.stderr
        raise err
    return out.stdout


# The plan.

def plan(nxt, subjects):
    """From next-version.py's JSON (with --tag-prefix v) and the subjects of
    the commits since the last release. Pure."""
    breaking = [s for s in subjects if BREAKING.match(s)] or (["a `type:breaking` or `version:major` label"] if nxt.get("bump") == "major" else [])
    version = f"v{nxt['next']}"
    out = {"release": bool(nxt.get("pending")), "version": version, "previous": f"v{nxt['last']}",
           "major": f"v{version[1:].split('.')[0]}", "breaking": bool(breaking)}
    if not out["release"]:
        out["why"] = "nothing releasable merged since the last release"
    elif breaking:
        out["why"] = f"a breaking change ({breaking[0]}): the scenarios run, then a person releases it"
    else:
        out["why"] = f"{nxt.get('bump')} since {out['previous']}"
    return out


# The candidate.

def rewrite_inner(text, central, major, suffix="next"):
    """A reusable workflow's calls of the engine at `@vN` moved to
    `@vN-<suffix>`: `next` for the scenarios' candidate, `canary` for the
    canaries' (#1445). Pure."""
    return re.sub(rf"(uses:\s*{re.escape(central)}/\.github/workflows/[^@\s]+)@{re.escape(major)}(?=\s|$)", rf"\1@{major}-{suffix}", text, flags=re.M)


def only_refs_differ(main_files, candidate_files, major, suffix="next"):
    """The files where the candidate differs from main in more than its
    inner refs: [] when it is main but those. Pure."""
    out = [p for p in sorted(set(main_files) | set(candidate_files))
           if (candidate_files.get(p) or "").replace(f"@{major}-{suffix}", f"@{major}") != (main_files.get(p) or "")]
    return out


def same_candidate(root, major, tree, run=sh):
    """The commit `vN-next` points at when it is the candidate this
    checkout would build (its parent HEAD, its tree `tree`), else ""."""
    try:
        kept = run("git", "-C", root, "rev-parse", "-q", "--verify", f"refs/tags/{major}-next^{{commit}}").strip()
        if not kept:
            return ""
        same = (run("git", "-C", root, "rev-parse", f"{kept}^{{tree}}").strip() == tree
                and run("git", "-C", root, "rev-parse", f"{kept}^").strip() == run("git", "-C", root, "rev-parse", "HEAD").strip())
    except RuntimeError:
        return ""
    return kept if same else ""


# How long a lane on the merge queue's run waits for main to be its commit
# (#1178), and how often it looks.
QUEUE_WAIT, QUEUE_EVERY = 5, 30
# The states of a run not finished yet (`gh run list`'s `status`).
LANE_RUNNING = ("queued", "in_progress", "waiting", "requested", "pending")


def lane_title(event, sha):
    """The lane's run-name for the run of "Pull request" on `event` at
    `sha` (release-lane.yml `run-name`), by which a lane finds its sibling.
    Pure."""
    return f"Release lane: {event} {sha}"


def planned(event, head_sha, main_sha, siblings):
    """Whether the lane on the run of "Pull request" on `event` at
    `head_sha`, with main at `main_sha`, plans (#1178): {mode, why}, `mode`
    `plan`, `wait` (main is not that commit yet: look again) or `none`. A
    dispatch (no event) plans main. A `merge_group` run plans its commit
    once main is it, so the lane need not wait for the push run of main.
    A `push` run plans nothing when main moved past it (its own run plans
    it), or when the lane of the merge group of the same commit (in
    `siblings`, this workflow's runs as `gh run list` gives them, by
    `lane_title`) is running or succeeded; it plans when that lane failed
    or was cancelled, or when there is none. Pure."""
    if not event:
        return {"mode": "plan", "why": "a dispatch plans main"}
    if event == "merge_group":
        if head_sha and main_sha == head_sha:
            return {"mode": "plan", "why": f"main is {head_sha[:12]}, the commit the merge queue's run passed"}
        return {"mode": "wait", "why": f"main is not {head_sha[:12]}, the merge group's commit, yet"}
    if event == "push":
        if main_sha != head_sha:
            return {"mode": "none", "why": "main is past the green run's commit; its own run plans it"}
        for s in siblings or []:
            if s.get("displayTitle") != lane_title("merge_group", head_sha):
                continue
            where = s.get("url") or f"run {s.get('databaseId')}"
            if s.get("status") in LANE_RUNNING:
                return {"mode": "none", "why": f"the merge queue's lane of {head_sha[:12]} is running ({where}): it plans this commit"}
            if s.get("status") == "completed" and s.get("conclusion") == "success":
                return {"mode": "none", "why": f"the merge queue's lane of {head_sha[:12]} succeeded ({where}): it planned this commit"}
        return {"mode": "plan", "why": f"main is {head_sha[:12]}, the commit the push run passed, and no lane of its merge group ran it to success"}
    return {"mode": "none", "why": f"a run on {event} plans nothing"}


def plan_target(event, head_sha, repo, run=sh, sleep=time.sleep, root=".", run_id="", minutes=QUEUE_WAIT, every=QUEUE_EVERY):
    """`planned`, with main fetched every `every` seconds while it says
    `wait`, `minutes` at most, then `none` (#1178): {mode, why, sha}, `sha`
    the commit to plan."""
    waited = 0
    while True:
        run("git", "-C", root, "fetch", "-q", "origin", "main")
        main_sha = run("git", "-C", root, "rev-parse", "origin/main").strip()
        siblings = []
        if event == "push":
            # This lane's runs but its own (#1178): its merge group's sibling.
            listed = json.loads(run("gh", "run", "list", "--repo", repo, "--workflow", "release-lane.yml", "--limit", "100",
                                    "--json", "displayTitle,status,conclusion,databaseId,url") or "[]")
            siblings = [s for s in listed if str(s.get("databaseId")) != str(run_id)]
        d = dict(planned(event, head_sha, main_sha, siblings), sha=head_sha or main_sha)
        if d["mode"] != "wait":
            return d
        if waited >= minutes * 60:
            return dict(d, mode="none", why=f"{d['why']} after {minutes} minutes: nothing planned, the next lane releases it")
        sleep(every)
        waited += every


# #1445: the canaries' commit, the planned commit with the inner calls at
# `@vN-canary`, on its own branch, never tagged by the candidate job: the
# release moves `vN-canary` to it.
CANARY_BRANCH = "release-canary"


def candidate(central, major, root=".", run=sh, suffix="next", base=None):
    """The candidate commit (`suffix` next: `vN-next` at it) or, with
    `suffix` canary and the planned commit `base` (#1445), the canaries'
    commit on CANARY_BRANCH, untagged. Returns its sha."""
    canary = suffix == "canary"
    if canary:
        # From the planned commit, whatever the `next` candidate left.
        run("git", "-C", root, "checkout", "-f", "-B", CANARY_BRANCH, base or "HEAD")
    files = {}
    for path in sorted(glob.glob(os.path.join(root, ".github", "workflows", "*.yml"))):
        text = open(path, encoding="utf-8").read()
        if re.search(r"^  workflow_call:", text, re.M):
            files[os.path.relpath(path, root)] = text
    moved = {p: rewrite_inner(t, central, major, suffix) for p, t in files.items()}
    wrong = only_refs_differ(files, moved, major, suffix)
    if wrong:
        raise RuntimeError(f"the candidate differs from main beyond its inner refs: {', '.join(wrong)}")
    if not canary:
        run("git", "-C", root, "checkout", "-B", CANDIDATE)
    for p, t in moved.items():
        if t != files[p]:
            with open(os.path.join(root, p), "w", encoding="utf-8") as fh:
                fh.write(t)
    # The organisation's ruleset refuses an unsigned commit on any branch
    # (#610): the commit object is built here without `git commit` (empty
    # when nothing moved, as --allow-empty made it), then made again through
    # the API with the App's token (scripts/api-commit.py, GH_TOKEN), which
    # GitHub signs, moves the branch and points the local HEAD at it. It
    # runs from the checkout, which in release-lane.yml is `root`.
    run("git", "-C", root, "add", "-u")
    tree = run("git", "-C", root, "write-tree").strip()
    if canary:
        sha = run("git", "-C", root, "commit-tree", tree, "-p", "HEAD", "-m", f"chore: release canary, inner calls at @{major}-canary").strip()
        run("git", "-C", root, "reset", "-q", "--soft", sha)
        run(sys.executable, os.path.join(HERE, "api-commit.py"), "push", CANARY_BRANCH, "--onto", "HEAD~1", "--force")
        return run("git", "-C", root, "rev-parse", "HEAD").strip()
    # #929: a `vN-next` already built on this commit, with this tree, is
    # the same candidate: kept, no tag moved, so the scenarios it passed
    # (keyed on main's sha and `vN-next`'s) still count for it.
    kept = same_candidate(root, major, tree, run)
    if kept:
        return kept
    sha = run("git", "-C", root, "commit-tree", tree, "-p", "HEAD", "-m", f"chore: release candidate, inner calls at @{major}-next").strip()
    run("git", "-C", root, "reset", "-q", "--soft", sha)
    run(sys.executable, os.path.join(HERE, "api-commit.py"), "push", CANDIDATE, "--onto", "HEAD~1", "--force")
    run("git", "-C", root, "tag", "-f", f"{major}-next", "HEAD")
    run("git", "-C", root, "push", "-f", "origin", f"refs/tags/{major}-next")
    return run("git", "-C", root, "rev-parse", "HEAD").strip()


# The decision.

def visible(text):
    """`text` with its HTML comments shown, never hidden: a scenario's why
    may quote a marker. Pure."""
    return str(text).replace("<!--", "&lt;!--").replace("-->", "--&gt;")


# The lane's run, as GitHub names it: the reproduction of a bug it opens
# (#699 C6), named in the `bugfix-reproduced` lane's mark.
RUN_URL = re.compile(r"^https://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/actions/runs/[0-9]+$")
REPRO_LANE = "bugfix-reproduced"


def bug_body(happened, reproduce, problem, scope, criterion, criticality="Critical", lane_run="", scenario="", task=False):
    """A bug the lane opens itself (#694), in the issue schema's sections
    (policy/issue-schema.yml): its mark first, the report's (What happened?,
    Steps to reproduce), then the PRD's (Problem, Scope, Out of scope,
    Acceptance criteria, Criticality), so G1 passes it and it goes the
    reproduced-bug way, never `incomplete`. Pure."""
    # With the lane's run (#699 C6), the `bugfix-reproduced` lane's mark
    # after the lane's own: the lane accepts it by policy, that run its
    # reproduction (policy/autonomy.yml origin, the Problem's line).
    lane = f"<!-- dx-lane: {REPRO_LANE} run: {lane_run} -->\n" if lane_run else ""
    # #843: the scenario's own mark after the lane's, first in What
    # happened? (the schema allows only its own marks before the first
    # heading), which finds its open report; a Task's body starts with its
    # first heading, the lane's mark under it, so the triage, which takes a
    # body that starts with the mark as a bug (issue-triage.yml `nightly`),
    # leaves it to a person.
    mine = f"{scenario_mark(scenario)}\n" if scenario else ""
    head, under = ("", f"{MARK}\n{mine}") if task else (f"{MARK}\n{lane}", mine)
    return (f"{head}### What happened?\n\n{under}{happened}\n\n### Steps to reproduce\n\n{reproduce}\n\n### Problem\n\n{problem}\n\n### Scope\n\n"
            + "".join(f"- {item}\n" for item in scope)
            + "\n### Out of scope\n\n- Changing the gates or what they check.\n\n### Acceptance criteria\n\n"
            + f"- C1: {criterion}\n\n### Criticality\n\n{criticality}\n")


# What failed a scenario (#843), each row's `class`, set where the row is
# made (scripts/release-scenarios.py): the engine's own behaviour, the
# player (its code, its fixtures, a precondition that did not hold before
# the engine acted, the callers' move), or GitHub (failing or rate limited
# until the scenario's time ran out, a job cancelled or past its timeout, a
# run held or never started).
CLASSES = ("engine", "harness", "infrastructure")
# How each class is filed: its title, its Type, and what its PRD says.
FILED = {
    "engine": ("fix: release scenario {sid} fails", "Bug"),
    "harness": ("test: release scenario {sid} fails in the harness", "Task"),
    "infrastructure": ("ci: release scenario {sid} fails on infrastructure", "Task"),
}
WHERE = {
    "engine": "in what the engine did: its `until` or `expect` did not hold, or could no longer hold",
    "harness": "in the harness, not in what the engine did: scripts/release-scenarios.py, the scenario's fixtures in tests/release/scenarios.yml, "
               "or a precondition of the scenario that did not hold before the engine acted",
    "infrastructure": "on GitHub's side, not in what the engine did: GitHub failing or rate limited until the scenario's time ran out, "
                      "a job cancelled or past its timeout, or a run GitHub held or never started",
}
FIX = {
    "engine": "The cause of the failure above, in the engine, fixed with a test that would have caught it.",
    "harness": "The cause of the failure above, in scripts/release-scenarios.py or the scenario's fixtures, fixed with a test that would have caught it.",
    "infrastructure": "What made the scenario fail on GitHub's side (its limits, its polling, the job's time), made to hold, or the scenario made to wait it out.",
}


def classify(row):
    """The class of a failing row (#843): its `class`, or `engine` for a
    row with none (an older results file), so a failure is never hidden as
    someone else's. Pure."""
    c = str(row.get("class") or "")
    return c if c in CLASSES else "engine"


def scenario_mark(sid):
    """The mark of a scenario's report (#843): its open report is found by
    it, and the lane's next failure of it comments there. Pure."""
    return f"<!-- dx-lane-scenario: {re.sub(r'[^A-Za-z0-9._-]', '-', str(sid))} -->"


def filing(p, r, lane_run=""):
    """The report of one scenario that failed after its retry (#843): its
    class, title, Type and body, in the issue schema's sections, so G1
    passes it. Only an engine failure is a bug: its body starts with the
    lane's mark (the triage's bug) and carries the `bugfix-reproduced`
    lane's, with the lane's run as its reproduction; a harness or an
    infrastructure failure is a Task, the lane's mark under its first
    heading. Pure."""
    sid, cls = str(r.get("id")), classify(r)
    title, kind = FILED[cls]
    bug = cls == "engine"
    run = lane_run if bug and RUN_URL.match(lane_run or "") else ""
    why = visible("; ".join(str(w) for w in r.get("why") or []) or "failed")
    tries = f" (it failed on each of its {r['attempts']} attempts)" if isinstance(r.get("attempts"), int) and r["attempts"] > 1 else ""
    body = bug_body(
        f"Class: {cls}\n\nThe release lane tried {p['version']} at `{p['major']}-next` in the test repository, and the scenario `{sid}` failed{tries}, {WHERE[cls]}. "
        f"Nothing was tagged and `{p['major']}` did not move.\n\n- `{sid}`: {why} ({r.get('run') or 'no run'})"
        + (f"\n\nThe lane's run: {lane_run}" if lane_run else ""),
        f"Run the release lane (.github/workflows/release-lane.yml) on {p['version']}'s candidate: it plays every scenario of tests/release/scenarios.yml "
        f"in the test repository at `{p['major']}-next` (scripts/release-scenarios.py play), `{sid}` among them.",
        f"The release candidate {p['version']} fails the release scenario `{sid}` {WHERE[cls]}, so the lane releases nothing and `{p['major']}` stays where it is."
        + (f"\nReproduced by: {lane_run} scenario `{sid}`." if run else ""),
        [FIX[cls]],
        f"Given {p['version']}'s candidate with the fix, when the release lane plays `{sid}` in the test repository, then it passes and the lane releases it.",
        lane_run=run, scenario=sid, task=not bug)
    return {"scenario": sid, "class": cls, "type": kind, "title": title.format(sid=sid), "body": body,
            "run": str(r.get("run") or ""), "why": why}


def decide(p, results, lane_run=""):
    """What the lane does, from its plan and the scenarios' results, and the
    lane's run (`lane_run`) a bug names: `bug` with one filing per scenario
    that failed after its retry (#843, `filing`), the first's also at the
    top (`scenario`, `run`, `title`, `body`). Pure."""
    if not p.get("release"):
        return {"do": "none", "why": p.get("why", "")}
    # #1178: a quarantined scenario's failure (release-scenarios.py merge)
    # releases all the same; act names it in a Quarantined line.
    failed = [r for r in results if not r.get("ok") and not r.get("quarantined")]
    if not results:
        failed = [{"id": "(none ran)", "why": ["no scenario result"], "run": "", "class": "harness"}]
    if failed:
        filings = [filing(p, r, lane_run) for r in failed]
        first = filings[0]
        return {"do": "bug", "scenario": first["scenario"], "run": first["run"], "title": first["title"], "body": first["body"], "filings": filings}
    if p.get("breaking"):
        return {"do": "issue", "why": p.get("why", "")}
    return {"do": "release", "version": p["version"]}


def release(p, repo, run=sh, sleep=time.sleep, minutes=60, root=".", canaries=(), canary_commit=""):
    """The release pull request, merged, the tag, the move and the Release,
    of the commit the scenarios tried (the plan's `sha`) and nothing else.
    Main past it still releases it (#1185): the release pull request
    carries that commit's changelog on main's current commit (#1695), and the
    tag and `vN` point at the commit the scenarios tried, never at main or
    the merge; what merged after it is planned by its own green run. An
    earlier lane's release pull request of this version, still open, is
    reused; one someone else opened there stops it, nothing pushed (#925).
    A release pull request merged on a main that moved (before the step or
    while it waited) tags the commit the scenarios tried, not its merge,
    and only when the merge changed CHANGELOG.md alone. Returns {moved_at,
    version, previous}, with `error` when the Release could not be
    published after `vN` moved (the watch still runs); or {do: none, why}
    when main no longer holds the commit the scenarios tried. With
    `canaries` (#1445), `vN-canary` moves to `canary_commit` instead of
    `vN` (`ship`)."""
    version, major, planned = p["version"], p["major"], p.get("sha") or ""
    if canaries and not canary_commit:
        raise RuntimeError(f"repos.yml names canaries ({', '.join(canaries)}) but the candidate job built no canary commit: nothing tagged, {major} did not move")
    if not planned:
        raise RuntimeError("the plan names no commit: nothing is released that the scenarios did not try")
    run("git", "-C", root, "fetch", "-q", "origin", "main")
    head = run("git", "-C", root, "rev-parse", "origin/main").strip()
    if head != planned:
        # #1185: main moved past it, which still releases it; only a main
        # that no longer holds it (a history rewritten) releases nothing.
        try:
            run("git", "-C", root, "merge-base", "--is-ancestor", planned, "origin/main")
        except RuntimeError:
            return {"do": "none", "why": f"main ({head[:12]}) no longer holds {planned[:12]}, the commit the scenarios tried: nothing released"}
    # #1178: a watch of the last release still running may move `vN` back:
    # this lane moves nothing, and the next one releases this commit.
    watching = watch_running(repo, run)
    if watching:
        return {"do": "none", "why": f"a watch of the last release is running ({watching}): {major} moves after it; the next lane releases this commit"}
    pr = release_pull(p)
    engine_post().refuse("pull", pr["title"], pr["branch"], pr["body"])
    branch = pr["branch"]
    # An earlier lane's release pull request of this version, still open
    # (#925): its own is reused (the push below replaces its commit); one
    # someone else opened stops the lane before anything is pushed.
    stale = own_open_pull(repo, branch, run)
    log = run("python3", os.path.join(HERE, "changelog.py"), "build", "--next", version, "--head", planned)
    # #1695: on main as it is now, not on the commit the scenarios tried: a
    # new branch whose workflow files no branch has any more (main changed
    # them while the lane ran) is refused with a 403, as this token may not
    # write workflows. The changelog is still the planned commit's.
    run("git", "-C", root, "checkout", "-B", branch, head)
    with open(os.path.join(root, "CHANGELOG.md"), "w", encoding="utf-8") as fh:
        fh.write(log)
    run("git", "-C", root, "commit", "-qam", f"chore: release {version}")
    # The ruleset refuses an unsigned commit on any branch (#610, #780): the
    # commit is made again through the API with GH_TOKEN (scripts/api-
    # commit.py), which GitHub signs, onto main's commit (main moving again
    # leaves the pull request BEHIND and merge_when_checked updates it). It
    # runs from the checkout, as candidate() does.
    def push():
        pushed = run(sys.executable, os.path.join(HERE, "api-commit.py"), "push", branch, "--onto", "HEAD~1", "--force")
        # The head it pushed (api-commit.py says "<branch> is at <sha> on
        # GitHub"): the one the merge follows, never the reused pull
        # request's old head that GitHub may still show for a moment.
        found = re.search(r" is at (\S+) on GitHub", pushed or "")
        return found.group(1) if found else ""
    expect = github_write(f"pushing the branch {branch}", push, lambda: pushed_release(branch, head, run, root), sleep)
    if stale:
        number = str(stale)
        github_write(f"editing the release pull request #{number}",
                     lambda: run("gh", "pr", "edit", number, "--repo", repo, "--title", pr["title"], "--body", pr["body"]),
                     lambda: shows(run("gh", "pr", "view", number, "--repo", repo, "--json", "title,body"), title=pr["title"], body=pr["body"]), sleep)
    else:
        number = open_release_pull(repo, pr, run, sleep)
    sha = merge_when_checked(repo, number, run, sleep, minutes, expect=expect)
    run("git", "-C", root, "fetch", "-q", "origin", sha)
    parent = run("git", "-C", root, "rev-parse", f"{sha}^").strip()
    target = sha
    if parent != planned:
        # Main moved before the step or while it merged (#925, the Spec's
        # rule E; #1185): the merge's
        # parent carries commits no scenario played, so the tag is the
        # commit they tried, on main below it, once the merge is the lane's
        # own release (its diff is CHANGELOG.md alone); CHANGELOG.md gains
        # its section on main one commit later.
        changed = [f for f in run("git", "-C", root, "diff", "--name-only", parent, sha).split() if f]
        try:
            run("git", "-C", root, "merge-base", "--is-ancestor", planned, parent)
            below = True
        except RuntimeError:
            below = False
        if changed != ["CHANGELOG.md"] or not below:
            raise RuntimeError(f"the release pull request #{number} merged onto {parent[:12]}, not {planned[:12]}, the commit the scenarios tried, "
                               f"and {'it changed ' + ', '.join(changed) if changed != ['CHANGELOG.md'] else 'that commit is not below it'}: nothing tagged, {major} did not move")
        target = planned
    return ship(p, repo, target, run, root, canaries, canary_commit, sleep)


# #1445: what a release's summary says of its canaries.
NO_CANARY = "no canary is named in repos.yml: every repository gets it at once"
REQUIRED_WORKFLOW = "org-pull-request.yml"


def canary_note(major, canaries):
    """The summary's line on who gets the release first (#1445). Pure."""
    if not canaries:
        return NO_CANARY
    return (f"the canaries ({', '.join(canaries)}) get it first at `{major}-canary`; `{major}` moves for every other repository once their runs "
            f"stay green for the watch's time. The required workflow, {REQUIRED_WORKFLOW}, runs at `{major}` in every repository, "
            f"so it reaches the canaries with everyone else.")


# What git says of a push whose lease did not hold: the remote's ref moved
# since it was read, before the push or as GitHub took it.
LEASE_REFUSED = re.compile(r"stale info|cannot lock ref", re.I)


def not_moved(version, tag, was, err):
    """What a release says when the move of TAG, last read at WAS, failed
    with ERR (#1995): its lease refused, the push refused or failed on every
    try, or where TAG is could not be read after a failed try. Pure."""
    if getattr(err, "unread", False):
        return f"{version} is tagged, but where {tag} is could not be read after its move failed ({err})"
    if LEASE_REFUSED.search(str(err)):
        return f"{version} is tagged, but {tag} did not move: it was no longer at {was[:12] or 'nothing'} when pushed ({err})"
    return f"{version} is tagged, but {tag} did not move ({err})"


def ship(p, repo, target, run=sh, root=".", canaries=(), canary_commit="", sleep=time.sleep):
    """`vX.Y.Z` tagged at `target`, then `vN` moved there with a lease on
    where it was (#1178), and the Release published. With `canaries`
    (#1445): `vN-canary` moved to `canary_commit` instead, with a lease on
    where it was, `vN` left where it is for the watch to move
    (`canary_watch`), and the Release marked as at the canaries; returns
    {stage: canary, canaries, canary_previous (where `vN-canary` was, else
    `vN`'s commit, where it goes back to), canary_commit, lease (`vN`'s
    commit, the lease of its move)}. Every return carries `canary_note`.
    Each push and the Release go through `github_write` (#1995), which reads
    the remote's own tags: the local ones are made before the push. A tag's
    move is tried again whole, with the same target and the same lease."""
    version, major = p["version"], p["major"]
    # #1178: `previous` is the release `vN` points at now (after a
    # rollback, not the last vX.Y.Z), and its commit the lease of the move.
    previous, lease = at_major(major, p["previous"], run, root)
    canaries = list(canaries or [])
    if canaries and not canary_commit:
        raise RuntimeError(f"repos.yml names canaries ({', '.join(canaries)}) but no canary commit was built: nothing tagged, {major} did not move")
    note = canary_note(major, canaries)
    run("git", "-C", root, "tag", version, target)
    github_write(f"pushing the tag {version}", lambda: run("git", "-C", root, "push", "origin", f"refs/tags/{version}"),
                 lambda: remote_tag(version, run, root) == target, sleep)
    if canaries:
        tag = f"{major}-canary"
        was = at_tag(tag, run, root)
        try:
            github_write(f"moving {tag}", lambda: move(tag, canary_commit, run, root, was), lambda: remote_tag(tag, run, root) == canary_commit, sleep)
        except RuntimeError as err:
            return {"version": version, "previous": previous, "canary_note": note,
                    "error": not_moved(version, tag, was, err)}
        out = {"moved_at": now(), "version": version, "previous": previous, "major": major, "stage": "canary", "canaries": canaries,
               "canary_previous": was or lease, "canary_commit": canary_commit, "lease": lease, "canary_note": note}
        try:
            notes = run("python3", os.path.join(HERE, "changelog.py"), "notes", version)
            publish(version, f"> At the canaries ({', '.join(canaries)}) first, through `{tag}`: `{major}` moves once their runs stay green.\n\n{notes}", repo, run, sleep)
        except RuntimeError as err:
            out["error"] = f"{tag} moved to {version}, but its Release could not be published: {err}"
        return out
    try:
        github_write(f"moving {major}", lambda: move(major, target, run, root, lease), lambda: remote_tag(major, run, root) == target, sleep)
    except RuntimeError as err:
        # #1178: `vN` moved since it was read (a rollback, another lane), or
        # GitHub did not take its move (#1995): the tag is out, `vN` stays,
        # and nothing is watched.
        return {"version": version, "previous": previous, "canary_note": note,
                "error": not_moved(version, major, lease, err)}
    out = {"moved_at": now(), "version": version, "previous": previous, "major": major, "canary_note": note}
    # From here `vN` moved: whatever fails, the watch must still run.
    try:
        notes = run("python3", os.path.join(HERE, "changelog.py"), "notes", version)
        publish(version, notes, repo, run, sleep)
    except RuntimeError as err:
        out["error"] = f"{major} moved to {version}, but its Release could not be published: {err}"
    return out


def at_tag(tag, run=sh, root="."):
    """The commit the tag `tag` points at on the remote, or "" (#1445):
    the tags are fetched first, so a local tag that `move` just set and
    failed to push never passes for the remote's."""
    run("git", "-C", root, "fetch", "-q", "--force", "--tags", "origin")
    try:
        return run("git", "-C", root, "rev-parse", "--verify", "-q", f"refs/tags/{tag}^{{commit}}").strip()
    except RuntimeError:
        return ""


def remote_ref(ref, run=sh, root="."):
    """The commit REF (`refs/…`, whole) is at on the remote now, or "" when
    it has none: read from the remote, never from the checkout (#1995)."""
    at = dict(reversed(line.split("\t", 1)) for line in run("git", "-C", root, "ls-remote", "origin", ref, f"{ref}^{{}}").splitlines() if "\t" in line)
    return at.get(f"{ref}^{{}}") or at.get(ref) or ""


def remote_tag(tag, run=sh, root="."):
    """The commit the tag TAG is at on the remote, or "" (#1995). Not
    `at_tag`: a fetch keeps a local tag the remote lacks, so a new tag whose
    push failed would pass for one that was pushed."""
    return remote_ref(f"refs/tags/{tag}", run, root)


def pushed_release(branch, parent, run=sh, root="."):
    """The commit BRANCH is at on the remote when it is the release this
    checkout pushes (HEAD's tree, on PARENT, main's commit), else "": what an
    earlier lane left there, or nothing (#1995)."""
    at = remote_ref(f"refs/heads/{branch}", run, root)
    if not at:
        return ""
    run("git", "-C", root, "fetch", "-q", "origin", at)
    same = (run("git", "-C", root, "rev-parse", f"{at}^{{tree}}").strip() == run("git", "-C", root, "rev-parse", "HEAD^{tree}").strip()
            and run("git", "-C", root, "rev-parse", f"{at}^").strip() == parent)
    return at if same else ""


def shows(answer, **want):
    """Whether gh's JSON ANSWER holds each of WANT's texts, but for the line
    ends and the outer blank space GitHub may change (#1995). Pure."""
    got = json.loads(answer or "{}")
    return all(str(got.get(k) or "").replace("\r\n", "\n").strip() == v.replace("\r\n", "\n").strip() for k, v in want.items())


WATCH = "release-watch.yml"


def watch_running(repo, run=sh):
    """The URL of a run of release-watch.yml (#1178) queued, waiting or in
    progress, or "". A run for a lane that moved nothing ends with its
    check job, in seconds, outside release-lane-move (#1181)."""
    runs = json.loads(run("gh", "run", "list", "--repo", repo, "--workflow", WATCH, "--limit", "20", "--json", "status,databaseId,url") or "[]")
    busy = [r for r in runs if r.get("status") in LANE_RUNNING]
    return (busy[0].get("url") or f"run {busy[0].get('databaseId')}") if busy else ""


def lane_logins():
    """The logins the App opens pull requests as (scripts/org.py)."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import org
    return {org.APP, f"app/{org.APP}", org.BOT}


def own_open_pull(repo, branch, run=sh):
    """The number of the lane's own open release pull request of BRANCH
    (#925: one an earlier lane left, with the lane's MARK, opened by the
    App), or None when none is open. Raises, closing nothing, on one open
    there that is not the lane's."""
    pulls = json.loads(run("gh", "pr", "list", "--repo", repo, "--head", branch, "--state", "open", "--json", "number,body,author") or "[]")
    mine = lane_logins()
    for pull in pulls:
        author = pull.get("author") or {}
        login = author.get("login", "") if isinstance(author, dict) else str(author)
        if MARK not in str(pull.get("body") or "") or login not in mine:
            raise RuntimeError(f"#{pull.get('number')} is open on {branch} and is not the release lane's: nothing pushed, closed or tagged; close it or let it merge, then dispatch the lane")
    return pulls[0]["number"] if pulls else None


# #1995: GitHub's own failure of a call, the one place that names it: an HTTP
# 500, 502, 503 or 504 as gh and as git say it, a connection cut, and its
# GraphQL sentence, which names no status (#1997). Never a bare `timeout`,
# which the name of a required check may hold: autopilot.py's TRANSIENT, which
# decides what runs again in other jobs, takes it.
GITHUB_ERROR = re.compile(
    r"Something went wrong while executing your query"
    r"|\bHTTP[ /]*(?:[\d.]+ )?(?:500|502|503|504)\b|returned error: (?:500|502|503|504)\b"
    r"|\b(?:500|502|503|504) (?:Bad Gateway|Service Unavailable|Gateway Time-?out)\b|Internal Server Error"
    r"|connection (?:was )?reset|(?:unexpected|early) EOF\b|: EOF\b|remote end hung up|unexpected disconnect"
    r"|(?:connection|operation) timed out|\bi/o timeout\b|TLS handshake timeout", re.I)

# A refusal wins over all of it (#1995): after an HTTP 403 git also says that
# the remote end hung up, and a ruleset names the checks it asks for.
REFUSED = re.compile(r"\bHTTP[ /]*(?:[\d.]+ )?4\d\d\b|returned error: 4\d\d\b|\bGH0\d\d\b|! \[rejected\]", re.I)


def github_own_error(text):
    """Whether TEXT is an error of GitHub's own (GITHUB_ERROR), worth another
    try: never a permission, a ruleset, a conflict, a validation or a rate
    limit. Pure."""
    return bool(GITHUB_ERROR.search(text or "")) and not REFUSED.search(text or "")


# #1995: the seconds waited between the tries of one write of the release.
WRITE_WAITS = (5, 10, 20)
WRITE_TRIES = len(WRITE_WAITS) + 1


def github_write(what, write, done, sleep=time.sleep):
    """WRITE() a step of the release to GitHub (WHAT, as its error names it)
    and return what it returns, tried again when it fails with GitHub's own
    error (github_own_error, #1995): WRITE_TRIES tries in all, WRITE_WAITS
    seconds between them. GitHub may have done a write before it failed, so
    each new try reads first what the write leaves: DONE() returns it (true)
    when it is there, which is returned with nothing written again, False
    when it is not, or None when the answer does not say, which uses up the
    try as a read that fails with GitHub's own error does. An "already
    exists" after a failed try is that try's work, not shown yet: from then
    on it is only looked for. Any other error, of the write or of the read,
    is raised at once. After the last try it is read once more; not there,
    a RuntimeError names the write and GitHub's last answer. An error whose
    last word was a read that failed or did not say has `unread` set: the
    write may have been done."""
    last, exists = None, False
    for attempt in range(1, WRITE_TRIES + 1):
        if attempt > 1:
            wait = WRITE_WAITS[attempt - 2]
            print(f"::warning::{what} failed; try {attempt} of {WRITE_TRIES} in {wait} seconds: {' '.join(str(last).split())}", file=sys.stderr)
            sleep(wait)
            try:
                found = done()
            except RuntimeError as err:
                if not github_own_error(str(err)):
                    err.unread = True
                    raise
                last = err
                continue
            if found:
                return found
            if found is None or exists:
                continue
        try:
            return write()
        except RuntimeError as err:
            exists = attempt > 1 and "already exists" in str(err)
            if not exists and not github_own_error(str(err)):
                raise
            last = err
    try:
        found = done()
    except RuntimeError as err:
        if not github_own_error(str(err)):
            err.unread = True
            raise
        found = None
    if found:
        return found
    failed = RuntimeError(f"{what} failed {WRITE_TRIES} times; GitHub's last answer: {last}")
    failed.unread = found is None
    raise failed from last


def open_release_pull(repo, pr, run=sh, sleep=time.sleep):
    """Opens the release pull request PR (release_pull's) and returns its
    number. GitHub's own error is tried again (github_write, #1997), each
    new try looking first for the lane's pull request, which GitHub may have
    opened before it failed; someone else's there (own_open_pull) stops it."""
    def create():
        url = run("gh", "pr", "create", "--repo", repo, "--base", "main", "--head", pr["branch"], "--title", pr["title"], "--body", pr["body"]).strip()
        return url.rstrip("/").rsplit("/", 1)[-1]
    return github_write("opening the release pull request", create, lambda: str(own_open_pull(repo, pr["branch"], run) or ""), sleep)


DONE = ("COMPLETED", "SUCCESS", "FAILURE", "ERROR")


def required_checks(repo, number, run=sh):
    """The release pull request's required checks, [{name, bucket}]: none
    while GitHub reports none yet, and what `gh pr checks` prints even when
    it exits non-zero (8 while one is pending, 1 when one failed)."""
    try:
        out = run("gh", "pr", "checks", number, "--repo", repo, "--required", "--json", "name,bucket")
    except RuntimeError as err:
        printed = getattr(err, "stdout", "") or ""
        if printed.strip():
            return json.loads(printed)
        text = (getattr(err, "stderr", "") or "") + str(err)
        if "no required checks reported" in text or "no checks reported" in text:
            return []
        raise
    return json.loads(out or "[]")


# #1702: what GitHub says of a pull request it can merge now. `BLOCKED` also
# covers a required check it has not reported yet (the review's, which starts
# once the pull request's own run ended).
MERGEABLE = ("CLEAN", "UNSTABLE", "HAS_HOOKS")
# How many times the lane asks for one merge before it says so and stops.
MERGE_ASKS = 3


def merge_pending(repo, number, run=sh):
    """Whether the merge asked for pull request NUMBER still stands (#1702):
    it is in the merge queue, or has auto-merge on. None when it could not
    be read, which is never taken for a merge called off."""
    owner, _, name = repo.partition("/")
    query = ("query($o:String!,$n:String!,$p:Int!){repository(owner:$o,name:$n){pullRequest(number:$p)"
             "{isInMergeQueue autoMergeRequest{enabledAt}}}}")
    try:
        got = json.loads(run("gh", "api", "graphql", "-f", f"query={query}", "-f", f"o={owner}", "-f", f"n={name}", "-F", f"p={number}"))
        pull = got["data"]["repository"]["pullRequest"]
        return bool(pull["isInMergeQueue"] or pull["autoMergeRequest"])
    except (RuntimeError, ValueError, KeyError, TypeError):
        return None


def merge_taken(repo, number, run=sh):
    """Whether GitHub took the merge asked for pull request NUMBER (#1995):
    it merged, or the merge still stands (`merge_pending`, its None too)."""
    view = json.loads(run("gh", "pr", "view", number, "--repo", repo, "--json", "mergedAt") or "{}")
    return True if view.get("mergedAt") else merge_pending(repo, number, run)


def head_moved(repo, number, head, run=sh):
    """Whether pull request NUMBER is no longer at HEAD (#1995); None when
    the answer names no head."""
    seen = json.loads(run("gh", "pr", "view", number, "--repo", repo, "--json", "headRefOid") or "{}").get("headRefOid")
    return seen != head if seen else None


def merge_when_checked(repo, number, run=sh, sleep=time.sleep, minutes=60, expect=""):
    """The release pull request merged by the lane itself, never by
    auto-merge (#798: it changes only CHANGELOG.md, which the review floors
    to `risk:high`, and the auto-merge decision never merges that): once
    its required checks pass at the head first seen and every other check
    there finished, and GitHub says it can merge (MERGEABLE, #1702: a required
    check not reported yet blocks it), `gh pr merge --squash
    --match-head-commit`, which merges or queues in the merge queue and
    never goes past either; then waited for until it merged. A merge called
    off (out of the queue with auto-merge off, on two polls in a row) is
    asked for again once its checks are read again, MERGE_ASKS times at
    most. One that is BEHIND main (main moved while
    it waited, #925) is brought up to date first (`gh pr update-branch`,
    once per move of main): the head that update makes is the one it
    follows, its checks waited for again. Returns the merge commit. Raises
    on a required check that fails or is cancelled, a pull request that
    closes, a head that anyone else moves, or `minutes` running out, naming
    what it waited on. `expect` is the head the lane just pushed: until
    GitHub shows it on the pull request (a reused one may show its old head
    a moment after a force push, #925), it is waited for, not followed."""
    head, waited, queued, why, settled, updating = "", 0, False, "its checks did not finish", None, False
    asks = off = 0
    while True:
        view = json.loads(run("gh", "pr", "view", number, "--repo", repo, "--json", "mergedAt,mergeCommit,state,headRefOid,mergeStateStatus,statusCheckRollup") or "{}")
        if view.get("mergedAt"):
            return (view.get("mergeCommit") or {}).get("oid", "")
        if view.get("state") == "CLOSED":
            raise RuntimeError(f"the release pull request #{number} closed unmerged: nothing tagged")
        seen = view.get("headRefOid") or ""
        if not head and expect and seen != expect:
            why = f"its head did not show the push {expect[:12]}"
        else:
            head = head or seen
        if head and seen and seen != head:
            if not updating:
                raise RuntimeError(f"the release pull request #{number} changed head ({seen[:12]}, not {head[:12]}): nothing tagged")
            # The head the lane's own update made (#925): followed, and its
            # checks waited for again.
            head, updating, settled = seen, False, None
        if queued:
            # Two polls in a row: GitHub may show neither for a moment, right
            # after the merge is asked for or as it lands.
            off = off + 1 if merge_pending(repo, number, run) is False else 0
            if off >= 2:
                queued, off = False, 0
        if not queued and head and not updating and str(view.get("mergeStateStatus") or "").upper() == "BEHIND":
            # Main moved while it waited (#925): GitHub merges main into it
            # (a commit it makes and signs), once per move of main.
            github_write(f"updating the release pull request #{number} with main", lambda: run("gh", "pr", "update-branch", number, "--repo", repo),
                         lambda: head_moved(repo, number, head, run), sleep)
            updating, why = True, "its update with main did not show"
        elif not queued and head and not updating:
            required = required_checks(repo, number, run)
            bad = [c.get("name") for c in required if c.get("bucket") in ("fail", "cancel")]
            if bad:
                raise RuntimeError(f"the release pull request #{number} failed its required check {bad[0]}: nothing tagged")
            rollup = view.get("statusCheckRollup") or []
            pending = [c.get("name") or c.get("context") for c in rollup if (c.get("status") or c.get("state") or "").upper() not in DONE]
            pending += [c.get("name") for c in required if c.get("bucket") not in ("pass", "skipping")]
            # No required check reported may only mean GitHub has not
            # registered them yet: a finished rollup is trusted then only
            # when the next poll finds the same one, still with none.
            done = sorted(str(c.get("name") or c.get("context")) for c in rollup) if rollup and not pending else None
            state = str(view.get("mergeStateStatus") or "").upper()
            ready = done is not None and (required or done == settled)
            if ready and (not state or state in MERGEABLE):
                if asks >= MERGE_ASKS:
                    raise RuntimeError(f"the merge of the release pull request #{number} was asked for {asks} times and called off each time: nothing tagged")
                asks += 1
                github_write(f"merging the release pull request #{number}",
                             lambda: run("gh", "pr", "merge", number, "--repo", repo, "--squash", "--match-head-commit", head),
                             lambda: merge_taken(repo, number, run), sleep)
                queued, why = True, "it did not merge from the merge queue"
            else:
                settled = done if not required else None
                why = (f"its check {pending[0]} did not finish" if pending
                       else f"GitHub did not let it merge ({state})" if ready
                       else "it reported no required check yet" if done is not None else "it reported no check")
        if waited >= minutes * 60:
            raise RuntimeError(f"the release pull request #{number} did not merge in {minutes} minutes: {why}; nothing tagged")
        sleep(30)
        waited += 30


def release_pull(p):
    """The release pull request's title, branch and body. The body names the
    range its changelog lists (#2002): the previous version to the commit the
    scenarios tried, which the review compares it with. It is written before
    the merge, so it says both commits `release` may tag. Pure."""
    version, major, previous, sha = p["version"], p["major"], p["previous"], p["sha"]
    body = (f"{MARK}\nThe release lane's release of {version}: every release scenario passed at `{major}-next`.\n\n"
            f"The tag `{version}` points at `{sha}`, the commit the scenarios tried; or, only if nothing merged after that commit, "
            f"at this pull request's merge, which adds `CHANGELOG.md` alone to it. "
            f"The changelog's new section lists what merged since the previous version, `{previous}`: `{previous}..{sha}`. "
            f"What merged after that commit is not in this version: it goes in the next one.\n")
    return {"title": f"chore: release {version}", "branch": f"chore/release-{version}", "body": body}


def engine_post():
    """scripts/engine-post.py (#694): what the engine posts is checked first."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("engine_post", os.path.join(HERE, "engine-post.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def as_release(run, environ=None):
    """`run`, its commands under dilux-release's token (#1529): GH_TOKEN is
    DX_RELEASE_TOKEN, which the workflow mints in the `release`
    environment, for the GitHub Release; `run` itself when there is none."""
    environ = os.environ if environ is None else environ
    token = environ.get("DX_RELEASE_TOKEN") or ""
    if not token:
        return run

    def released(*argv, input=None):
        return run(*argv, input=input, env={**environ, "GH_TOKEN": token})
    return released


NOT_FOUND = re.compile(r"not found", re.I)


def publish(version, notes, repo, run=sh, sleep=time.sleep):
    """The GitHub Release of `version`: engine-release.yml also makes it on
    the tag's push, so the one that exists is edited, and a create that
    lost the race ("already exists") edits the one the workflow made. Only
    a look that says "not found" leads to a create: any other error is a
    refusal, raised, or GitHub's own, tried again (github_write, #1995),
    each try looking first. With dilux-release's token (as_release, #1529)."""
    run = as_release(run)

    def view(fields):
        """gh's JSON of the Release, or "" when there is none."""
        try:
            return run("gh", "release", "view", version, "--repo", repo, "--json", fields) or "{}"
        except RuntimeError as err:
            if not NOT_FOUND.search(str(err)):
                raise
            return ""

    def edit():
        run("gh", "release", "edit", version, "--repo", repo, "--title", version, "--notes", notes, "--latest")

    def write():
        if view("tagName"):
            return edit()
        try:
            run("gh", "release", "create", version, "--repo", repo, "--title", version, "--notes", notes, "--verify-tag", "--latest")
        except RuntimeError as err:
            if "already exists" not in str(err):
                raise
            try:
                edit()
            except RuntimeError as late:
                # There, but not shown yet: github_write looks for it.
                raise err if NOT_FOUND.search(str(late)) else late
    github_write(f"publishing the Release {version}", write, lambda: shows(view("name,body"), name=version, body=notes), sleep)


def version_key(tag):
    """(N, x, y) of `vN.x.y`. Pure."""
    return tuple(int(n) for n in tag[1:].split("."))


def at_major(major, fallback, run=sh, root="."):
    """(previous, commit) of `vN` on the remote (#1178): the highest
    `vN.x.y` tag at `vN`'s commit and that commit, or (`fallback`, "") when
    `vN` does not exist; (`fallback`, commit) when no such tag is there."""
    run("git", "-C", root, "fetch", "-q", "--force", "--tags", "origin")
    try:
        at = run("git", "-C", root, "rev-parse", "--verify", "-q", f"refs/tags/{major}^{{commit}}").strip()
    except RuntimeError:
        return fallback, ""
    if not at:
        return fallback, ""
    tags = [t for t in run("git", "-C", root, "tag", "--points-at", at, "-l", f"{major}.*.*").split()
            if re.fullmatch(rf"{re.escape(major)}\.\d+\.\d+", t)]
    return (max(tags, key=version_key) if tags else fallback), at


def move(major, target, run=sh, root=".", expect=""):
    """`vN` at `target`, lightweight: a tag with no object of its own (an
    annotated one breaks the organisation's required workflow); pushed
    with a lease (#1178): only while `vN` is still at `expect` on the
    remote (`""`, while there is no `vN`), else a RuntimeError and nothing
    moves."""
    run("git", "-C", root, "tag", "-f", major, f"{target}^{{commit}}")
    run("git", "-C", root, "push", f"--force-with-lease=refs/tags/{major}:{expect}", "origin", f"refs/tags/{major}")


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def open_bug(repo, title, body, run=sh, kind="Bug"):
    """A bug the lane opens itself (#694), checked first (scripts/engine-
    post.py: it passes G1, never `incomplete`), with the Type Bug and its
    mark first, so the triage and the reproduction take it as a person's
    bug (issue-triage.yml `nightly`, issue-repro.yml NIGHTLY). A Task
    (#843: a harness or an infrastructure failure) carries the mark too,
    never first, so the triage leaves it to a person. Returns its URL."""
    engine_post().refuse("issue", body)
    if kind == "Bug" and not body.startswith(MARK):
        raise RuntimeError("the lane's bug does not start with its mark: the triage would never see it")
    if kind != "Bug" and (body.startswith(MARK) or MARK not in body):
        raise RuntimeError("the lane's task must carry its mark, never first: the triage would take it as a bug")
    return run("gh", "api", f"repos/{repo}/issues", "-f", f"title={title}", "-f", f"body={body}", "-f", f"type={kind}", "--jq", ".html_url").strip()


def open_issues(repo, run=sh):
    """The open issues of `repo`, as the issues API lists them (pull
    requests among them). Raises RuntimeError or ValueError."""
    pages_ = json.loads(run("gh", "api", f"repos/{repo}/issues?state=open&per_page=100", "--paginate", "--slurp") or "[]")
    return [i for page in pages_ for i in (page if isinstance(page, list) else [page]) if isinstance(i, dict)]


def report_of(issues, sid):
    """The number of the open report of the scenario `sid` (#843): an issue
    whose body carries the lane's mark and that scenario's, or None. Pure."""
    mine = [i["number"] for i in issues if not i.get("pull_request") and MARK in (i.get("body") or "") and scenario_mark(sid) in (i.get("body") or "")]
    return min(mine) if mine else None


def file_reports(p, filings, repo, run=sh, lane_run=""):
    """Each filing (#843) as a comment on its scenario's open report, or a
    new issue (a Bug for an engine failure, else a Task). Returns (filed,
    warnings): [{scenario, class, issue, how}]; a list that cannot be read
    files new issues, so no failure goes unsaid."""
    warnings = []
    try:
        issues = open_issues(repo, run)
    except (RuntimeError, ValueError) as err:
        issues = []
        warnings.append(f"The open failure reports could not be listed, so each failure opens its own: {err}")
    filed = []
    for f in filings:
        n = report_of(issues, f["scenario"])
        if n is not None:
            body = (f"{MARK}\nThe release lane's candidate {p['version']} fails this scenario again.\n\nClass: {f['class']}\n\n"
                    f"- `{f['scenario']}`: {f['why']} ({f['run'] or 'no run'})" + (f"\n\nThe lane's run: {lane_run}" if lane_run else ""))
            run("gh", "issue", "comment", str(n), "--repo", repo, "--body", body)
            filed.append({"scenario": f["scenario"], "class": f["class"], "issue": n, "how": "commented"})
        else:
            url = open_bug(repo, f["title"], f["body"], run, f["type"])
            filed.append({"scenario": f["scenario"], "class": f["class"], "issue": url, "how": "opened"})
            # A second row of the same id in this run (the move's and the
            # back's `callers`) comments on the one just opened.
            number = url.rstrip("/").rsplit("/", 1)[-1]
            if number.isdigit():
                issues.append({"number": int(number), "body": f["body"]})
    return filed, warnings


# A candidate's failure report, as decide() titled it before #843.
REPORT = re.compile(r"^fix: release candidate v(\d+)\.(\d+)\.(\d+) fails scenario ")
# A scenario's report, as `filing` titles it (#843), with no version: a
# release means every scenario passed, so each open one no longer holds.
SCENARIO_REPORT = re.compile(r"^(fix: release scenario \S+ fails|test: release scenario \S+ fails in the harness|ci: release scenario \S+ fails on infrastructure)$")
SCENARIO_MARK = re.compile(r"<!-- dx-lane-scenario: [^>]* -->")


def stale_reports(issues, version):
    """The numbers of the open issues (as the issues API lists them) that
    are the lane's report of a candidate's failure (its mark first, its
    title) for a version at or below `version`, the one just released
    (#832). A rollback's bug and the breaking release's issue are other
    titles. A scenario's report (#843, `filing`: its title, the lane's mark
    and the scenario's in its body) is stale at any release. Pure."""
    released = tuple(int(n) for n in version.lstrip("v").split("."))
    out = []
    for i in issues:
        title, body = i.get("title") or "", i.get("body") or ""
        if i.get("pull_request"):
            continue
        m = REPORT.match(title)
        if m and body.startswith(MARK) and tuple(int(n) for n in m.groups()) <= released:
            out.append(i["number"])
        elif SCENARIO_REPORT.match(title) and MARK in body and SCENARIO_MARK.search(body):
            out.append(i["number"])
    return sorted(out)


def close_reports(repo, version, run=sh, lane_run=""):
    """Closes, as completed, the reports stale_reports() finds once
    `version` is released, each with a comment naming it. Returns (closed,
    warnings): nothing here fails a release."""
    try:
        issues = open_issues(repo, run)
    except (RuntimeError, ValueError) as err:
        return [], [f"The open failure reports could not be listed, so none was closed: {err}"]
    comment = (f"Released as {version}, which passed every scenario: this candidate's failure no longer holds a release."
               + (f"\n\nThe lane's run: {lane_run}" if lane_run else ""))
    closed, warnings = [], []
    for n in stale_reports(issues, version):
        try:
            run("gh", "issue", "close", str(n), "--repo", repo, "--reason", "completed", "--comment", comment)
            closed.append(n)
        except RuntimeError as err:
            warnings.append(f"#{n}, a failure report {version} supersedes, could not be closed: {err}")
    return closed, warnings


def flaky_line(results):
    """The scenarios that failed, then passed on their retry (#843): one
    line naming each and its first failure, or "" when none. Pure."""
    rows = [r for r in results if r.get("ok") and r.get("flaky")]
    if not rows:
        return ""
    named = []
    for r in rows:
        first = visible("; ".join(str(w) for w in r.get("first_why") or []) or "failed")
        named.append(f"`{r.get('id')}` (it failed first: {first}, then passed on its retry)")
    return "Flaky: " + "; ".join(named)


def quarantined_line(results):
    """The scenarios that failed while quarantined (#1178, release-
    scenarios.py merge): one line naming each, until when, its issue and
    its failure, or "" when none. Pure."""
    rows = [r for r in results if not r.get("ok") and r.get("quarantined")]
    if not rows:
        return ""
    named = [f"`{r.get('id')}` (until {r.get('until')}, #{r.get('issue')}): {visible('; '.join(str(w) for w in r.get('why') or []) or 'failed')}"
             for r in rows]
    return "Quarantined: " + "; ".join(named)


def untriggered(text):
    """The pairs no scenario's runs triggered (#843), as scripts/release-
    scenarios.py merge records them in its results file, or []. Pure."""
    m = re.search(r"<!-- dx-untriggered (.*) -->", text or "")
    try:
        got = json.loads(m.group(1)) if m else []
    except ValueError:
        return []
    return [str(p) for p in got] if isinstance(got, list) else []


# The callers (#1175): no `v7` while an adopted repository's are behind.

def callers_gate(verdicts, conf, test_repo):
    """From sync-repos.py's verdicts and repos.yml (`conf`): {hold, behind,
    unknown, left_out}, names in the verdicts' order. `.github`,
    `no-workflows` and the test repository never count. Pure."""
    never = {".github", test_repo} | set(conf.get("no-workflows") or [])
    entries = conf.get("repos") or {}
    out = {"hold": [], "behind": [], "unknown": [], "left_out": []}
    for v in verdicts:
        name, verdict = str(v.get("repo") or ""), v.get("verdict")
        if name in never or verdict not in ("behind", "unknown"):
            continue
        if (entries.get(name) or {}).get("callers-hold-release") is False:
            out["left_out"].append(name)
            continue
        out["hold"].append(name)
        out[verdict].append(name)
    return out


def callers_summary(verdicts, gate, owner):
    """The step summary's table of the repositories that hold or are left
    out, each with its URL, verdict and why. Pure."""
    why = {str(v.get("repo")): v for v in verdicts}

    def row(name):
        v = why.get(name) or {}
        return f"| https://github.com/{owner}/{name} | {v.get('verdict', '')} | {visible(' '.join(str(v.get('why', '')).split())).replace('|', '/')} |"
    lines = ["## The callers against the candidate's templates (#1175)", ""]
    if gate["hold"]:
        lines += ["`v7` does not move while these callers are behind (`python3 scripts/sync-repos.py callers --repo NAME` brings them in step; "
                  "then `gh run rerun --failed`):", "", "| Repository | Verdict | Why |", "| --- | --- | --- |"] + [row(n) for n in gate["hold"]]
    else:
        lines += ["Every adopted repository's callers are in step with the candidate's templates."]
    if gate["left_out"]:
        lines += ["", "Left out (repos.yml `callers-hold-release: false`):", "", "| Repository | Verdict | Why |", "| --- | --- | --- |"] + [row(n) for n in gate["left_out"]]
    return "\n".join(lines) + "\n"


def callers_held(p, d, callers, behind, owner):
    """`act`'s decision once the `callers` job ended `callers`: a release
    only when it succeeded; any other result holds it, naming BEHIND. Pure."""
    if d.get("do") != "release" or callers is None or callers == "success":
        return d
    named = ", ".join(f"{n} https://github.com/{owner}/{n}" for n in behind) or "the callers job's verdicts (see its summary)"
    out = {"do": "none", "why": f"callers behind the candidate {p.get('version', '')}: {named}", "callers": callers, "behind": list(behind)}
    if d.get("flaky"):
        out["flaky"] = d["flaky"]
    return out


def act(p, results, repo, run=sh, sleep=time.sleep, root=".", lane_run="", callers=None, behind=(), canaries=(), canary_commit=""):
    d = decide(p, results, lane_run)
    if flaky_line(results):
        # #843: a flaky scenario fails nothing, and the summary names it.
        d["flaky"] = flaky_line(results)
    # #1175: `v7` moves only once every adopted repository's callers are in
    # step with the candidate's templates; the scenarios' bugs and the
    # release issue are filed as before.
    d = callers_held(p, d, callers, behind, repo.split("/", 1)[0])
    if quarantined_line(results):
        # #1178: a quarantined failure fails nothing, and the summary names it.
        d["quarantined"] = quarantined_line(results)
    if d["do"] == "bug":
        # #843: one report per scenario, or a comment on its open one.
        d["filed"], warnings = file_reports(p, d["filings"], repo, run, lane_run)
        if warnings:
            d["warnings"] = warnings
    elif d["do"] == "issue":
        ri = release_issue(p["version"][1:], d["why"], lane_run)
        engine_post().refuse("release", ri["title"], ri["labels"])
        run("gh", "issue", "create", "--repo", repo, "--title", ri["title"], "--body", ri["body"], *sum((["--label", l] for l in ri["labels"]), []))
    elif d["do"] == "release":
        d.update(release(p, repo, run, sleep, root=root, canaries=canaries, canary_commit=canary_commit))
        # #832: its tag moved, so the earlier candidates' reports no longer hold.
        if d.get("moved_at"):
            d["closed"], warnings = close_reports(repo, d["version"], run, lane_run)
            if warnings:
                d["warnings"] = warnings
    return d


def release_issue(version, why, lane_run=""):
    import importlib.util
    spec = importlib.util.spec_from_file_location("release_issue", os.path.join(HERE, "release-issue.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.engine_issue(version, why, lane_run)


# The watch.

# The steps of an engine job that are the engine's own, not the product's:
# the runner resolving the engine's actions, and the engine's checkouts of
# its scripts and configuration. A product's lint, test or review that fails
# inside an engine job is the product's, and moves nothing back.
SETUP_STEP = "Set up job"
ENGINE_STEPS = (SETUP_STEP, "The organisation's configuration (#197)", "The organisation's scripts and policy", "The scripts")
# #1437: the step that fails an engine job when its loop could not read
# more than half of the pull requests or issues it tried
# (scripts/read-share.py): a broken release that left every run green. It
# counts in a caller's engine job and in the central repository's own runs
# (the sweep runs there), where nothing else counts.
READ_STEPS = ("The items it could not read (#1437)",)


# The runner's own lines in a failed SETUP_STEP's log that say why: every
# error, and the warning that carries the cause of a failed download. Its
# summary after the last try names no cause, so it settles nothing.
SETUP_SAID = re.compile(r"##\[error\](.*)|##\[warning\](Failed to download action .*)")
DOWNLOAD_SUMMARY = re.compile(r"Failed to download archive '[^']*' after \d+ attempts?\.?")
# What GITHUB_ERROR lacks of a network failure, as the runner says it: a
# connection that could not be made, a host that did not resolve, and a 5xx
# as .NET writes it, `502 (Bad Gateway)`. A 4xx written so is a refusal.
NETWORK_ERROR = re.compile(
    r"Resource temporarily unavailable|Connection refused|(?:Network|Host) is unreachable|No route to host"
    r"|Name or service not known|Temporary failure in name resolution|No such host is known|Could not resolve host"
    r"|\b50[0234] \((?:Internal|Bad|Service|Gateway)\b", re.I)
NETWORK_REFUSED = re.compile(r"\b4\d\d \([A-Z]|\(4\d\d: ")


def network_cut(log):
    """Whether the LOG of a job that failed in SETUP_STEP shows a network cut
    of a download and nothing else: at least one of the runner's lines that
    say why (SETUP_SAID) names a network failure (github_own_error or
    NETWORK_ERROR, never a 4xx), none says anything else but
    DOWNLOAD_SUMMARY, and at least one is an error: a warning alone is a try
    that failed and was made again, not what failed the job. An action that
    cannot be resolved, an error it does not know and an empty log are not
    one. Pure."""
    lines = list(SETUP_SAID.finditer(log or ""))
    if not any(m.group(1) is not None for m in lines):
        return False
    said = [(m.group(1) or m.group(2) or "").strip() for m in lines]
    causes = [line for line in said if not DOWNLOAD_SUMMARY.fullmatch(line)]
    return bool(causes) and all(
        (github_own_error(line) or NETWORK_ERROR.search(line)) and not REFUSED.search(line) and not NETWORK_REFUSED.search(line)
        for line in causes)


def run_key(run_):
    """(repository, workflow id, event) of a run, the key of `before`: a
    workflow GitHub blocks on one event still runs on its others (#1094).
    Pure."""
    return ((run_.get("repository") or {}).get("full_name"), run_.get("workflow_id"), run_.get("event"))


def engine_jobs(run_, central):
    """The failed jobs of a run (`failed_jobs`: {id, name, steps}, the names
    of the steps that failed) that make it the engine's (engine_failure): a
    job of a workflow of the engine (one of its `referenced_workflows`,
    whose jobs are named `<caller> / <job>`) that failed in one of
    ENGINE_STEPS or READ_STEPS; in the central repository's own runs, any
    job that failed in READ_STEPS. Pure."""
    jobs = [j for j in run_.get("failed_jobs") or [] if isinstance(j, dict)]
    if run_.get("central_own"):
        return [j for j in jobs if any(st in READ_STEPS for st in j.get("steps") or [])]
    if not any(str(w.get("path", "")).startswith(f"{central}/.github/workflows/") for w in run_.get("referenced_workflows") or []):
        return []
    return [j for j in jobs if " / " in str(j.get("name", "")) and any(st in ENGINE_STEPS + READ_STEPS for st in j.get("steps") or [])]


def engine_failure(run_, central, before=None):
    """Whether a run, as `gh api repos/R/actions/runs/ID` gives it with its
    failed jobs, failed on the engine: it never started, or a job of it
    failed in one of the engine's own steps (engine_jobs). A run that never
    started is not the release's when its workflow's last run before the
    move for the same event ended so too (`before`, {(repository,
    workflow id, event): conclusion}, #1043, #1094: GitHub's block of an
    event, not the engine); one whose earlier
    run is not in `before` (unread, or none) still is. A failed job in one
    of READ_STEPS is the engine's too (#1437); in the central repository's
    own runs (`central_own`, adopted or not, #1617: a pull request there
    runs its own workflow files, not the release's), it is the only
    failure that counts. What the log of a failed SETUP_STEP says is not
    read here (cut_by_network). Pure."""
    if run_.get("conclusion") == "startup_failure" and not run_.get("central_own"):
        return (before or {}).get(run_key(run_)) != "startup_failure"
    return run_.get("conclusion") == "failure" and bool(engine_jobs(run_, central))


def cut_by_network(run_, central, read, cut):
    """Whether a run that failed on the engine (engine_failure) did so only
    because the network cut the download of an action, which is not the
    release's: every one of its engine_jobs failed in SETUP_STEP and in
    nothing else, where no step of the product has run, and the log of each,
    read with `read`, is a network_cut. `cut` holds the ids of the jobs
    found so, which are not read again. A log that cannot be read, or a job
    with no id, still counts as the release's. Nothing of a log is printed:
    the repository may be private."""
    jobs, full = engine_jobs(run_, central), (run_.get("repository") or {}).get("full_name")
    if not jobs or any(set(j["steps"]) != {SETUP_STEP} for j in jobs):
        return False
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import facts
    new = [j.get("id") for j in jobs if j.get("id") not in cut]
    for job in new:
        if type(job) is not int:
            return False
        try:
            log = facts.read_job_log(full, job, lambda args: read("gh", *args))
        except (RuntimeError, ValueError) as err:
            why = " ".join(str(getattr(err, "stderr", "") or type(err).__name__).split())
            print(f"::warning::{full}: the log of the failed job {job} could not be read ({why}); its failure counts", file=sys.stderr)
            return False
        if not network_cut(log):
            return False
    cut.update(new)
    if new:
        print(f"::notice::{run_.get('html_url', '')} failed only because the network cut the download of an action: not the release's, passed over", file=sys.stderr)
    return True


def first_failure(runs, central, since, minutes=30, before=None):
    """The first run, by its start, within `minutes` after `since` that
    failed on the engine (engine_failure, with `before`), or None. Pure."""
    start = parse_time(since)
    end = start + datetime.timedelta(minutes=minutes)
    inside = [r for r in runs if start <= parse_time(r.get("created_at")) <= end and engine_failure(r, central, before)]
    return min(inside, key=lambda r: parse_time(r.get("created_at"))) if inside else None


def parse_time(value):
    return datetime.datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def pages(text):
    """The items of `gh api --paginate --jq` output, which prints one JSON
    array per page: every page's array, joined. Pure."""
    out, text, at = [], text or "", 0
    decoder = json.JSONDecoder()
    while True:
        while at < len(text) and text[at].isspace():
            at += 1
        if at >= len(text):
            return out
        value, at = decoder.raw_decode(text, at)
        out.extend(value if isinstance(value, list) else [value])


def adopted(org_name, prop, run=sh):
    values = pages(run("gh", "api", "--paginate", f"orgs/{org_name}/properties/values?per_page=100", "--jq", "[.[]]"))
    return sorted(v["repository_full_name"] for v in values
                  if any(p.get("property_name") == prop and str(p.get("value")).lower() == "true" for p in v.get("properties") or []))


def from_a_fork(r, full):
    """A `pull_request` run from a fork runs the fork's own workflow files
    and code: anyone can make it fail, so it never rolls a release back
    (#1172), nor one whose head repository is unknown. `pull_request_target`
    and every other event run the
    repository's own files, and count. Pure."""
    head = ((r.get("head_repository") or {}).get("full_name") or "")
    # A head repository that cannot be read (a deleted fork) is a fork's:
    # what cannot be told apart from untrusted fails closed.
    return r.get("event") == "pull_request" and head.lower() != full.lower()


def runs_since(full, since, run=sh, before=None):
    """The runs of `full` since `since`, a failed one with its failed jobs.
    For each workflow with a `startup_failure` among them, its last run
    for the same event before `since` goes into `before` (engine_failure, #1043); one that
    cannot be read is left out, so its failure still counts."""
    listed = pages(run("gh", "api", "--paginate", f"repos/{full}/actions/runs?created=>={since}&per_page=100", "--jq", ".workflow_runs"))
    out = []
    for r in listed:
        if from_a_fork(r, full):
            continue
        r = dict(r, repository=dict(r.get("repository") or {}, full_name=full))
        if r.get("conclusion") == "startup_failure" and before is not None and r.get("workflow_id") is not None and run_key(r) not in before:
            try:
                last = json.loads(run("gh", "api", f"repos/{full}/actions/workflows/{r['workflow_id']}/runs?created=<{since}&event={r.get('event') or ''}&per_page=1",
                                      "--jq", "[.workflow_runs[] | .conclusion]") or "[]")
            except (RuntimeError, ValueError) as err:
                print(f"::warning::{full}: the last run before the move of workflow {r['workflow_id']} could not be read ({err}); its startup_failure counts", file=sys.stderr)
                last = None
            if isinstance(last, list) and last and isinstance(last[0], str):
                before[run_key(r)] = last[0]
        if r.get("conclusion") == "failure":
            jobs = pages(run("gh", "api", "--paginate", f"repos/{full}/actions/runs/{r['id']}/jobs?per_page=100", "--jq", "[.jobs[] | select(.conclusion == \"failure\") | {id, name, steps: [.steps[]? | select(.conclusion == \"failure\") | .name]}]"))
            r = dict(r, failed_jobs=jobs)
        out.append(r)
    return out


def rollback(p, failure, repo, run=sh, root="."):
    """`vN` back at the previous release, a bug with the run's link, and
    the release says so: True. Only while `vN` still points at the watched
    version's commit (a lease on it, #1178): when a later release moved it
    first, `vN` stays there, and the bug and the release say why: False."""
    major, link, version = p["major"], failure.get("html_url", ""), p["version"]
    watched = run("git", "-C", root, "rev-parse", "--verify", "-q", f"refs/tags/{version}^{{commit}}").strip()
    try:
        move(major, p["previous"], run, root, watched)
        stays = ""
    except RuntimeError:
        stays, at = at_major(major, "", run, root)
        if at == watched:
            # Still the watched release's: the push failed for another reason.
            raise
        stays = stays or (at[:12] or "nothing")
    note = (f"`{major}` stays at {stays}: a later release moved it before this failure was found ({link})" if stays
            else f"{major} moved back to {p['previous']}: this release failed in a repository ({link}).")
    bug = rollback_bug(p, link, stays and note)
    open_bug(repo, bug["title"], bug["body"], run)
    rel = as_release(run)
    body = json.loads(rel("gh", "release", "view", version, "--repo", repo, "--json", "body") or "{}").get("body", "")
    rel("gh", "release", "edit", version, "--repo", repo, "--notes", f"> {note}\n\n{body}")
    return not stays


def rollback_bug(p, link, stays=""):
    """The watch's bug, in the issue schema's sections (#694); with
    `stays` (#1178), why `vN` stays where a later release moved it. Pure."""
    major, version, previous = p["major"], p["version"], p["previous"]
    if stays:
        return {"title": f"fix: {version} failed in a repository after a later release moved {major}",
                "body": bug_body(f"Within 30 minutes of `{major}` moving to {version}, a run failed on the engine: {link}\n\n{stays}.",
                                 f"Read the run {link}: it failed in one of the engine's own steps of an engine job (scripts/release-lane.py ENGINE_STEPS), or never started.",
                                 f"{version} fails in an adopted repository; `{major}` was not moved back, since a later release already moved it, which may carry the same failure.",
                                 [f"The cause of the failure in {link}, in the engine, fixed with a test that would have caught it, so the next release does not fail there."],
                                 f"Given the fix, when the next release reaches the adopted repositories, then no run fails in the engine's own steps and `{major}` stays.")}
    return {"title": f"fix: {version} failed in a repository; {major} is back at {previous}",
            "body": bug_body(f"Within 30 minutes of `{major}` moving to {version}, a run failed on the engine: {link}\n\n`{major}` points at {previous} again.",
                             f"Read the run {link}: it failed in one of the engine's own steps of an engine job (scripts/release-lane.py ENGINE_STEPS), or never started.",
                             f"{version} fails in an adopted repository, so the release lane moved `{major}` back to {previous} and every repository runs the previous release.",
                             [f"The cause of the failure in {link}, in the engine, fixed with a test that would have caught it, so the next release does not fail there."],
                             f"Given the fix, when the next release reaches the adopted repositories, then no run fails in the engine's own steps and `{major}` stays.")}


VERSION_TAG = re.compile(r"^(v\d+)\.\d+\.\d+$")
SHA = re.compile(r"^[0-9a-f]{40}$")


def watched_release(d, canaries=None):
    """The release release-watch.yml watches (#1178), as the lane's `act`
    wrote it to its `lane-release` artifact: {version, previous, major,
    moved_at}, checked: `version` and `previous` are `vN.x.y` tags of the
    same `major`, `moved_at` a time; a ValueError otherwise, and nothing
    is watched or moved. One at the canaries (#1445, `stage: canary`) also
    names its `canaries`, each one of `canaries` (repos.yml `canary:
    true`), and the commits `canary_previous` and `canary_commit` (where
    `vN-canary` goes back to, and where the release moved it) and `lease`
    (where `vN` was, or none). Pure."""
    d = d if isinstance(d, dict) else {}
    version, previous, major, moved_at = (str(d.get(k) or "") for k in ("version", "previous", "major", "moved_at"))
    v, prev = VERSION_TAG.match(version), VERSION_TAG.match(previous)
    if not v or not prev or v.group(1) != major or prev.group(1) != major:
        raise ValueError(f"lane-release names no release to watch: version {version!r}, previous {previous!r}, major {major!r}")
    try:
        parse_time(moved_at)
    except ValueError:
        raise ValueError(f"lane-release names no time of the move: {moved_at!r}") from None
    out = {"version": version, "previous": previous, "major": major, "moved_at": moved_at}
    if d.get("stage") in (None, ""):
        return out
    if d.get("stage") != "canary":
        raise ValueError(f"lane-release names a stage it does not know: {d.get('stage')!r}")
    named, known = d.get("canaries"), set(canaries or [])
    if not isinstance(named, list) or not named or not all(isinstance(n, str) and n in known for n in named):
        raise ValueError(f"lane-release names canaries repos.yml does not ({named!r}; repos.yml: {sorted(known)})")
    prev, commit, lease = (str(d.get(k) or "") for k in ("canary_previous", "canary_commit", "lease"))
    if not SHA.match(prev) or not SHA.match(commit) or (lease and not SHA.match(lease)):
        raise ValueError(f"lane-release names no commits for the canaries: {prev!r}, {commit!r}, {lease!r}")
    return dict(out, stage="canary", canaries=list(named), canary_previous=prev, canary_commit=commit, lease=lease)


# #1445: a run in a canary that calls the engine at `vN-canary` fails the
# canaries' watch when it ends so, or never starts in the watch's time.
CANARY_FAILED = ("failure", "cancelled", "startup_failure", "timed_out")


def calls_canary(run_, central, major):
    """Whether a run calls the engine at `<major>-canary` (one of its
    `referenced_workflows`, at the ref `refs/tags/<major>-canary`). Pure."""
    tag = f"{major}-canary"
    return any(isinstance(w, dict) and str(w.get("path", "")).startswith(f"{central}/.github/workflows/")
               and (w.get("ref") == f"refs/tags/{tag}" or str(w.get("path", "")).endswith(f"@{tag}"))
               for w in run_.get("referenced_workflows") or [])


def canary_failure(run_, central, major, ended=False):
    """Whether a run of a canary fails the canaries' watch (#1445): it calls
    the engine at `<major>-canary` and concluded failure, cancelled,
    startup_failure or timed_out, or had a job fail in READ_STEPS (#1437),
    or, once the watch's time `ended`, has still not started (queued or
    waiting). Pure."""
    if not calls_canary(run_, central, major):
        return False
    if str(run_.get("conclusion") or "") in CANARY_FAILED:
        return True
    if any(isinstance(j, dict) and any(st in READ_STEPS for st in j.get("steps") or []) for j in run_.get("failed_jobs") or []):
        return True
    return bool(ended) and str(run_.get("status") or "") in ("queued", "waiting", "requested", "pending")


def canary_watch(p, repo, central, org_name, run=sh, sleep=time.sleep, minutes=30, every=120, root=".", read=None):
    """The canaries' watch (#1445), before `vN` moves: for `minutes` after
    `vN-canary` moved, every `every` seconds, every run since in each of
    `p`'s canaries (a fork's aside, `runs_since`) read with `read`; the
    first that fails (`canary_failure`) stops the release (`canary_stop`)
    and is returned, with `stopped`. When the time passed green, `vN`
    moves to the release with the lease `p["lease"]` and None is returned:
    the usual watch of every repository follows. A read that fails at the
    last poll raises, and nothing moves."""
    read = read or run
    major, since, waited = p["major"], p["moved_at"], 0
    fulls = [f"{org_name}/{n}" for n in p["canaries"]]
    while True:
        ended = waited >= minutes * 60
        try:
            runs = [r for full in fulls for r in runs_since(full, since, read)]
            failed = ""
        except (RuntimeError, ValueError) as err:
            runs, failed = [], str(err)
            print(f"::warning::the canaries' watch could not read the runs: {failed}", file=sys.stderr)
        bad = sorted((r for r in runs if canary_failure(r, central, major, ended)), key=lambda r: str(r.get("created_at") or ""))
        if bad:
            return dict(bad[0], stopped=canary_stop(p, bad[0], repo, run, root))
        if ended:
            if failed:
                raise RuntimeError(f"the canaries' watch could not read the runs at its last poll: {major} does not move ({failed})")
            target = run("git", "-C", root, "rev-parse", "--verify", "-q", f"refs/tags/{p['version']}^{{commit}}").strip()
            move(major, target, run, root, p.get("lease") or "")
            return None
        sleep(every)
        waited += every


def canary_stop(p, failure, repo, run=sh, root="."):
    """The release stopped at the canaries (#1445): `vN-canary` back at
    `canary_previous` with a lease on the release's canary commit (when
    something else moved it first, it stays there, and the bug says so),
    `vN` left where it is, a bug with the run's link, and the Release
    says it stopped at the canaries. True when `vN-canary` went back."""
    major, version, link = p["major"], p["version"], failure.get("html_url", "")
    tag = f"{major}-canary"
    try:
        move(tag, p["canary_previous"], run, root, p["canary_commit"])
        back = True
    except RuntimeError:
        if at_tag(tag, run, root) == p["canary_commit"]:
            # Still the release's: the push failed for another reason.
            raise
        back = False
    note = (f"The release stopped at the canaries: a run there failed ({link}); `{tag}` is back where it was and `{major}` did not move."
            if back else f"The release stopped at the canaries: a run there failed ({link}); `{major}` did not move, and `{tag}` stays where something else moved it.")
    bug = canary_bug(p, link, note)
    open_bug(repo, bug["title"], bug["body"], run)
    rel = as_release(run)
    body = json.loads(rel("gh", "release", "view", version, "--repo", repo, "--json", "body") or "{}").get("body", "")
    rel("gh", "release", "edit", version, "--repo", repo, "--notes", f"> {note}\n\n{body}")
    return back


def canary_back(p, run=sh, root="."):
    """After `vN` went back on a release that went to the canaries first
    (#1445): `vN-canary` back at `canary_previous` too, with a lease on the
    release's canary commit; True when it moved. One that something else
    moved first stays, named in a warning; a push that fails while the
    remote's tag is still the release's raises."""
    tag = f"{p['major']}-canary"
    try:
        move(tag, p["canary_previous"], run, root, p["canary_commit"])
        return True
    except RuntimeError as err:
        if at_tag(tag, run, root) == p["canary_commit"]:
            # Still the release's on the remote: the push failed for
            # another reason, and the canaries would stay on it.
            raise
        print(f"::warning::{tag} did not go back with {p['major']}: it was no longer at the release's canary commit ({err})", file=sys.stderr)
        return False


def canary_bug(p, link, note):
    """The canaries' watch's bug, in the issue schema's sections (#694,
    #1445). Pure."""
    major, version, canaries = p["major"], p["version"], ", ".join(p.get("canaries") or [])
    return {"title": f"fix: {version} failed at the canaries; {major} did not move",
            "body": bug_body(f"Within the canaries' watch of {version} ({canaries}), a run that calls the engine at `@{major}-canary` failed, was cancelled or never started: {link}\n\n{note}",
                             f"Read the run {link}: it calls the engine at `@{major}-canary` (scripts/release-lane.py canary_failure).",
                             f"{version} fails in a canary, so the release stopped there: every other repository stays on the release `{major}` points at.",
                             [f"The cause of the failure in {link}, in the engine, fixed with a test that would have caught it, so the next release passes the canaries."],
                             f"Given the fix, when the next release reaches the canaries, then no run there fails within the watch and `{major}` moves.")}


def watch(p, repo, central, org_name, prop, since, run=sh, sleep=time.sleep, minutes=30, every=120, root=".", read=None):
    """Returns the failed run it rolled back on, or None. `read` reads every
    repository's runs (a read-only token for the installation); `run`
    writes, in this repository alone (its tags, issues and Release). The
    central repository's own runs are read too (#1437): there only a job
    failed in READ_STEPS counts (engine_failure). A run that failed only
    because the network cut the download of an action (cut_by_network, read
    from its jobs' logs) is passed over, and the next one looked at."""
    read = read or run
    waited = 0
    # The ids of the jobs whose log was a network cut: it is read once.
    cut = set()
    # The last run before the move of each workflow that failed to start
    # since: it does not change, so it is read once (one that failed to
    # read is tried again at the next poll).
    before = {}
    while True:
        # A read that fails is tried again at the next poll, never taken for
        # a quiet half hour: the last poll failing is an error.
        try:
            fulls = adopted(org_name, prop, read)
            runs = [r for full in fulls if full != central for r in runs_since(full, since, read, before)]
            # Adopted or not (#1617): its pull requests run their own files.
            runs += [dict(r, central_own=True) for r in runs_since(central, since, read, before)]
            failed = ""
        except (RuntimeError, ValueError) as err:
            runs, failed = [], str(err)
            print(f"::warning::the watch could not read the runs: {failed}", file=sys.stderr)
        bad = first_failure(runs, central, since, minutes, before)
        while bad and cut_by_network(bad, central, read, cut):
            runs = [r for r in runs if r is not bad]
            bad = first_failure(runs, central, since, minutes, before)
        if bad:
            return dict(bad, rolled_back=rollback(p, bad, repo, run, root))
        if waited >= minutes * 60:
            if failed:
                raise RuntimeError(f"the watch could not read the runs at its last poll, nothing is known of the last minutes: {failed}")
            return None
        sleep(every)
        waited += every


def _raises_value(fn):
    try:
        fn()
    except ValueError as err:
        return err
    return None


def _raises(fn):
    try:
        fn()
    except RuntimeError as err:
        return err
    return None


MOVE_GROUP = "release-lane-move"

# The lane runs release-watch.yml watches (#1178): this repository's, on
# main or on a merge group of main. A run started by workflow_run carries
# the head branch of the run that started it, so the lane the merge queue's
# run started is on gh-readonly-queue/main/..., and a gate on main alone
# would watch no release planned from the merge queue. Only a workflow_run
# lane is taken on a queue branch: a dispatch from one is not main's. The
# watch job's `if` is this text (check_workflow), `lane_run_watched` its
# twin, tested on each branch.
QUEUE_PREFIX = "gh-readonly-queue/main/"
WATCH_IF = ("github.event.workflow_run.head_repository.full_name == github.repository && "
            "(github.event.workflow_run.head_branch == 'main' || "
            "(github.event.workflow_run.event == 'workflow_run' && "
            f"startsWith(github.event.workflow_run.head_branch, '{QUEUE_PREFIX}')))")


# release-watch.yml's watch job (#1445): its limit, in minutes, holds the
# canaries' watch (at most org.py CANARY_WATCH_MAX) and every repository's
# 30 after it; each runs on App tokens minted for it, which last an hour.
WATCH_TIMEOUT = 100
TOKEN_MINUTES = 60


def watch_stages_fit(canary_max, repos_minutes=30, timeout=WATCH_TIMEOUT, token=TOKEN_MINUTES, margin=15):
    """Whether the watch's two stages fit (#1445): each with `margin`
    minutes for its polls, moves and bug within its tokens' hour, and both
    within the job's limit. Pure."""
    return (canary_max + margin <= token and repos_minutes + margin <= token
            and canary_max + repos_minutes + 2 * margin <= timeout)


# release-watch.yml's watch runs only when its check found the lane run's
# lane-release artifact (#1181): its `if` is this, then WATCH_IF.
WATCH_GO = "needs.check.outputs.watch == 'true'"


def lane_run_watched(r, repo):
    """Whether release-watch.yml watches the lane run `r` (the API's) of
    `repo`: WATCH_IF in Python. Pure."""
    head = (r.get("head_repository") or {}).get("full_name")
    branch = str(r.get("head_branch") or "")
    return head == repo and (branch == "main" or (r.get("event") == "workflow_run" and branch.startswith(QUEUE_PREFIX)))


def check_workflow(check, path=os.path.join(ROOT, ".github", "workflows", "release-lane.yml"),
                   watch_path=os.path.join(ROOT, ".github", "workflows", WATCH)):
    """What the self-test cannot see in a fake: the tokens release-lane.yml
    and release-watch.yml mint, and (#1178) that the watch is a workflow of
    its own that runs once `vN` moved even when `act` failed, reading the
    release from the lane's `lane-release` artifact alone."""
    import yaml
    jobs = (yaml.safe_load(open(path, encoding="utf-8")) or {}).get("jobs") or {}
    watch_doc = yaml.safe_load(open(watch_path, encoding="utf-8")) or {}
    watch_on = watch_doc.get("on", watch_doc.get(True)) or {}
    wjob = (watch_doc.get("jobs") or {}).get("watch") or {}
    cjob = (watch_doc.get("jobs") or {}).get("check") or {}
    wsteps = wjob.get("steps") or []
    crun = " ".join(str(st.get("run")) for st in cjob.get("steps") or [])
    check("#1178 C10: workflow: the lane has no `watch` job", "watch" in jobs, False)
    check(f"#1178 C10: workflow: act and release-watch's watch share the group {MOVE_GROUP}, never cancelled",
          (jobs.get("act", {}).get("concurrency"), wjob.get("concurrency")), ({"group": MOVE_GROUP, "cancel-in-progress": False},) * 2)
    astep_ = next((st for st in jobs.get("act", {}).get("steps") or [] if st.get("id") == "act"), {})
    check("#1178 C10: workflow: act uploads lane-release whatever it decided, from the file its act step writes once vN moved",
          ([(st.get("with") or {}).get("path") for st in jobs.get("act", {}).get("steps") or []
            if "upload-artifact" in str(st.get("uses")) and st.get("if") == "always()" and (st.get("with") or {}).get("name") == "lane-release"],
           "lane-release/release.json" in str(astep_.get("run"))), (["${{ runner.temp }}/lane-release/"], True))
    loads = [st for st in wsteps if "download-artifact" in str(st.get("uses"))]
    wrun = " ".join(str(st.get("run")) for st in wsteps if "release-lane.py watch" in str(st.get("run")))
    check("#1178 C10: workflow: the watch reads previous from the lane run's lane-release artifact, with --release and no --previous",
          ([((st.get("with") or {}).get("name"), (st.get("with") or {}).get("run-id")) for st in loads],
           "--release \"$RUNNER_TEMP/lane-release/release.json\"" in wrun, "--previous" in wrun or "--version" in wrun),
          ([("lane-release", "${{ github.event.workflow_run.id }}")], True, False))
    check("#1178 C10: workflow: release-watch.yml has no workflow_dispatch, and runs on the lane's completed runs alone",
          ("workflow_dispatch" in watch_on, (watch_on.get("workflow_run") or {}).get("workflows"), "inputs." in open(watch_path, encoding="utf-8").read()),
          (False, ["Release lane"], False))
    check("#1178 workflow: the watch runs on this repository's lane of main or of its merge queue alone (WATCH_IF), reading another run's artifact",
          (" ".join(str(cjob.get("if")).split()), " ".join(str(wjob.get("if")).split()), wjob.get("permissions"), wjob.get("environment")),
          (WATCH_IF, f"{WATCH_GO} && ({WATCH_IF})", {"contents": "read", "actions": "read"}, "release"))
    # #1181: a lane run that moved nothing never joins the group. GitHub
    # keeps one pending job per group, the newest: a no-op watch in it would
    # cancel a waiting act or a real watch.
    check(f"#1181 workflow: only a lane run that moved vN joins {MOVE_GROUP}: release-watch's check, outside the group, gates its watch",
          ("concurrency" in cjob, "environment" in cjob, cjob.get("permissions"), wjob.get("needs") in ("check", ["check"]),
           (cjob.get("outputs") or {}).get("watch")),
          (False, False, {"actions": "read"}, True, "${{ steps.what.outputs.watch }}"))
    check("#1181 workflow: an artifact list release-watch's check cannot read fails it, and the watch's download is never allowed to fail",
          ("artifacts?name=lane-release" in crun, "set -euo pipefail" in crun, "exit 1" in crun,
           any(st.get("continue-on-error") for st in (cjob.get("steps") or []) + wsteps), [st.get("if") for st in loads]),
          (True, True, True, False, [None]))

    # #1445: the watch's two stages, each on tokens minted after the one
    # before it ended (an App token lasts an hour), within the job's limit.
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import org
    staged = [(i, st) for i, st in enumerate(wsteps) if "release-lane.py watch" in str(st.get("run"))]
    stages = [re.search(r"--stage (\w+)", str(st.get("run"))) for _, st in staged]
    minted_at = {st.get("id"): i for i, st in enumerate(wsteps) if "create-github-app-token" in str(st.get("uses"))}
    fresh = []
    for n, (i, st) in enumerate(staged):
        after = staged[n - 1][0] if n else -1
        refs = [re.fullmatch(r"\$\{\{ steps\.([\w-]+)\.outputs\.token \}\}", str(v)) for v in (st.get("env") or {}).values()]
        fresh.append(bool(refs) and all(m and after < minted_at.get(m.group(1), -2) < i for m in refs))
    gh_wait = next(((st.get("env") or {}).get("TIMEOUT") for st in wsteps if "gh-wait.sh" in str(st.get("run"))), None)
    check("#1445 workflow: the watch runs the canaries' stage, then every repository's, each on tokens minted for it",
          ([m.group(1) if m else None for m in stages], fresh), (["canaries", "repositories"], [True, True]))
    # The always() report after both stages reads with the repositories'
    # read token first: the first one may be past its hour by then.
    spent = next(((st.get("env") or {}).get("GH_TOKEN") for st in wsteps if st.get("name") == "The API calls it spent"), None)
    check("#1445 workflow: the API-spend report reads with the token minted for the repositories' stage",
          spent, "${{ steps.read-repos.outputs.token || steps.read.outputs.token }}")
    check("#1445 workflow: the watch's limit holds both stages, each within its tokens' hour",
          (wjob.get("timeout-minutes"), gh_wait, watch_stages_fit(org.CANARY_WATCH_MAX)), (WATCH_TIMEOUT, WATCH_TIMEOUT, True))

    def tokens(job):
        return [st.get("with") or {} for st in jobs.get(job, {}).get("steps") or [] if "create-github-app-token" in str(st.get("uses"))]
    cand = tokens("candidate")
    # dilux-bot's commits the candidate through the API; dilux-release's
    # (#1529) pushes `v7-next` and writes nothing else.
    check("workflow: the candidate's token may push the workflow files it rewrites",
          [t.get("permission-workflows") for t in cand if "DILUX_BOT_PRIVATE_KEY" in str(t.get("private-key"))], ["write"])
    check("#1529 workflow: the candidate pushes v7-next with dilux-release's token, contents alone",
          [{k: v for k, v in t.items() if k.startswith("permission-")} for t in cand if "DILUX_RELEASE_PRIVATE_KEY" in str(t.get("private-key"))],
          [{"permission-contents": "write"}])
    envs = [st.get("env") or {} for st in jobs.get("candidate", {}).get("steps") or [] if "release-lane.py candidate" in str(st.get("run"))]
    check("workflow: the candidate's commit, and the canaries' (#1445), are made with the App's token (#610)", [e.get("GH_TOKEN") for e in envs],
          ["${{ steps.app.outputs.token }}"] * 2)
    canary_steps = [st for st in jobs.get("candidate", {}).get("steps") or [] if "--suffix canary" in str(st.get("run"))]
    act_env = next((st.get("env") or {} for st in jobs.get("act", {}).get("steps") or [] if st.get("id") == "act"), {})
    check("#1445 workflow: the candidate job builds the canaries' commit and act moves v7-canary to it",
          (len(canary_steps), (jobs.get("candidate", {}).get("outputs") or {}).get("canary"), act_env.get("CANARY"),
           "--canary-commit" in str(next((st.get("run") for st in jobs.get("act", {}).get("steps") or [] if st.get("id") == "act"), ""))),
          (1, "${{ steps.canary.outputs.canary }}", "${{ needs.candidate.outputs.canary }}", True))
    # C8 (#694): the triage and the reproduction take the lane's bug (its
    # mark first, the bot's) as they take the nightly review's.
    triage = yaml.safe_load(open(os.path.join(ROOT, ".github", "workflows", "issue-triage.yml"), encoding="utf-8"))["jobs"]
    repro = yaml.safe_load(open(os.path.join(ROOT, ".github", "workflows", "issue-repro.yml"), encoding="utf-8"))["jobs"]
    nightly_env = [st.get("env", {}).get("NIGHTLY", "") for job in repro.values() for st in job.get("steps") or [] if "NIGHTLY" in (st.get("env") or {})]
    check("C8: workflow: the triage's bot-bug job and the reproduction take an issue that starts with the lane's mark",
          (f"startsWith(github.event.issue.body, '{MARK[:-4].strip()}')" in str(triage["nightly"]["if"]), len(nightly_env) > 0 and all(f"startsWith(github.event.issue.body, '{MARK[:-4].strip()}')" in e for e in nightly_env),
           "vars.DX_BOT_LOGIN" in str(triage["nightly"]["if"])), (True, True, True))
    watch_tokens = [st.get("with") or {} for st in wsteps if "create-github-app-token" in str(st.get("uses"))]
    writes = [t for t in watch_tokens if any(v == "write" for k, v in t.items() if k.startswith("permission-"))]
    check("workflow: the watch's write token is this repository's alone", bool(writes) and all(t.get("repositories") for t in writes), True)
    wide = [t for t in watch_tokens if not t.get("repositories")]
    check("workflow: the watch's installation-wide token only reads", bool(wide) and all(v in ("read",) for t in wide for k, v in t.items() if k.startswith("permission-")), True)
    # The move and back jobs wait on the callers pull request's checks with
    # the token each passes as DX_CALLERS_TOKEN: that token reads them (#627).
    used, minted = [], []
    for job in ("move", "play", "back"):
        steps = jobs.get(job, {}).get("steps") or []
        mine = {st.get("id"): st.get("with") or {} for st in steps if "create-github-app-token" in str(st.get("uses"))}
        minted += list(mine.values()) or [{}]
        waits = [(st.get("env") or {}).get("DX_CALLERS_TOKEN") for st in steps if re.search(r"release-scenarios\.py (move|back)\b", str(st.get("run")))]
        used += [mine.get(m.group(1)) if (m := re.fullmatch(r"\$\{\{ steps\.([\w-]+)\.outputs\.token \}\}", str(w))) else None for w in waits] or [None]
    check("workflow: the waits on the callers pull request, move's, a re-run play job's (#929) and back's, each use a token of its own job (#627)",
          len(used) == 3 and all(t is not None for t in used), True)
    check("workflow: the waits' tokens read the checks and the statuses (#627)",
          [(t or {}).get("permission-checks") == "read" and (t or {}).get("permission-statuses") == "read" for t in used], [True, True, True])
    check("workflow: the waits' tokens are the test repository's alone (#627)",
          [(t or {}).get("repositories") for t in used], ["${{ steps.test.outputs.repo }}"] * 3)
    check("workflow: every App token of the move, play and back jobs asks for checks: read and statuses: read (#627)",
          all(t.get("permission-checks") == "read" and t.get("permission-statuses") == "read" for t in minted), True)
    # The test identity (#739): the move job checks DX_TEST_LOGIN against
    # its token's owner before the callers move, so nothing plays when it differs.
    msteps = jobs.get("move", {}).get("steps") or []
    at = lambda pattern: next((i for i, st in enumerate(msteps) if re.search(pattern, str(st.get("run")))), None)
    guard, moving = at(r"org\.py test-identity --check"), at(r"release-scenarios\.py move\b")
    genv = (msteps[guard].get("env") or {}) if guard is not None else {}
    check("#739 workflow: move checks DX_TEST_LOGIN against DX_TEST_TOKEN's owner before the callers move",
          (guard is not None and moving is not None and guard < moving, genv.get("GH_TOKEN"), genv.get("DX_TEST_LOGIN")),
          (True, "${{ secrets.DX_TEST_TOKEN }}", "${{ vars.DX_TEST_LOGIN }}"))
    # The groups play at once, each in its job, between the move and the back.
    play = jobs.get("play", {})
    check("workflow: play is a matrix over the move job's groups, and one group's failure cancels no other's",
          ((play.get("strategy") or {}).get("matrix"), (play.get("strategy") or {}).get("fail-fast")),
          ({"group": "${{ fromJSON(needs.move.outputs.groups) }}"}, False))
    check("#707 workflow: play runs on GitHub's runners, never DX_RUNNER_HEAVY, where the test repository's jobs it waits for run",
          play.get("runs-on"), "ubuntu-latest")
    needs = lambda job: [jobs.get(job, {}).get("needs")] if isinstance(jobs.get(job, {}).get("needs"), str) else jobs.get(job, {}).get("needs") or []
    check("workflow: play needs move, and plays only once the callers moved, and only a group left to play (#929)", ("move" in needs("play"), play.get("if")),
          (True, "needs.move.outputs.moved == 'true' && needs.move.outputs.groups != '[]'"))
    # #929: the candidate's key reaches the groups and the act steps, and
    # the act job leaves its table for the next lane on the same candidate.
    gstep = next((st for st in jobs.get("move", {}).get("steps") or [] if st.get("id") == "groups"), {})
    astep = next((st for st in jobs.get("act", {}).get("steps") or [] if st.get("id") == "act"), {})
    key = {"SHA": "${{ needs.plan.outputs.sha }}", "NEXT": "${{ needs.candidate.outputs.next }}"}
    check("#929 workflow: the groups and act steps read the candidate's key, main's sha and v7-next's",
          ([(gstep.get("env") or {}).get(k) for k in key], [(astep.get("env") or {}).get(k) for k in key]), (list(key.values()), list(key.values())))
    check("#929 workflow: the move job reads its own repository's earlier runs, and nothing more",
          (jobs.get("move", {}).get("permissions"), (gstep.get("env") or {}).get("GH_TOKEN")), ({"contents": "read", "actions": "read"}, "${{ github.token }}"))
    check("#929 workflow: act uploads scenarios-results whatever it decided",
          "scenarios-results" in [(st.get("with") or {}).get("name") for st in jobs.get("act", {}).get("steps") or []
                                  if "upload-artifact" in str(st.get("uses")) and st.get("if") == "always()"], True)
    psteps = play.get("steps") or []
    # #929: on a re-run alone, play mints the callers' App token, used by
    # its own step that moves them again, never by the scenarios.
    papp = [st for st in psteps if "create-github-app-token" in str(st.get("uses"))]
    check("#929 workflow: play mints an App token on a re-run alone, for the callers' move, never the scenarios'",
          ([(st.get("id"), st.get("if")) for st in papp], [st.get("id") for st in psteps if "steps.callers.outputs.token" in json.dumps(st.get("env") or {})],
           [st.get("if") for st in psteps if st.get("id") == "rerun"]),
          ([("callers", "github.run_attempt != '1'")], ["rerun"], ["github.run_attempt != '1'"]))
    check("workflow: the play step holds the test identity's tokens alone (#694: its fork token, for the scenario from a fork)",
          [v for st in psteps if st.get("id") == "play" for k, v in (st.get("env") or {}).items() if "token" in str(v).lower() or "TOKEN" in k],
          ["${{ secrets.DX_TEST_TOKEN }}", "${{ secrets.DX_TEST_FORK_TOKEN }}"])
    check("workflow: back needs play and runs under always(), so the callers come back whatever the groups did",
          ("play" in needs("back"), "always()" in str(jobs.get("back", {}).get("if"))), (True, True))
    check("workflow: act reads the move, the play and the back jobs", {"move", "play", "back"} <= set(needs("act")), True)
    # #1175: the callers job only reads and stops; act reads its result
    # through env: alone, and releases only on its success.
    cjob = jobs.get("callers", {})
    ctok = tokens("callers")
    check("#1175 workflow: the callers job needs the plan, runs when it releases, in no environment, reading its own repository alone",
          (needs("callers"), cjob.get("if"), "environment" in cjob, cjob.get("permissions")),
          (["plan"], "needs.plan.outputs.release == 'true'", False, {"contents": "read"}))
    check("#1175 workflow: the callers job's App token asks for no write permission",
          bool(ctok) and all(v == "read" for t in ctok for k, v in t.items() if k.startswith("permission-")), True)
    check("#1175 workflow: the callers job asks sync-repos.py for a dry run alone",
          [bool(re.search(r"sync-repos\.py callers --dry-run --json\b", str(st.get("run")))) for st in cjob.get("steps") or [] if "sync-repos.py" in str(st.get("run"))], [True])
    outside = json.dumps({**{k: v for k, v in jobs.get("act", {}).items() if k != "steps"},
                          "steps": [{k: v for k, v in st.items() if k != "env"} for st in jobs.get("act", {}).get("steps") or []]})
    check("#1175 workflow: act needs callers and reads its result only through env:",
          ("callers" in needs("act"), "needs.callers" in outside, (astep.get("env") or {}).get("CALLERS"), '--callers "$CALLERS"' in str(astep.get("run"))),
          (True, False, "${{ needs.callers.result }}", True))
    # bash sets these itself: a step's `env:` of one of them reaches its
    # script as bash's value, never the workflow's (GROUPS is the user's
    # group ids).
    special = {"GROUPS", "UID", "EUID", "PPID", "BASHPID", "RANDOM", "SECONDS", "LINENO", "HOSTNAME", "PWD", "OLDPWD", "SHELLOPTS", "BASH_VERSION"}
    check("workflow: no step's env names a variable bash sets itself",
          sorted({k for job in jobs.values() for st in job.get("steps") or [] for k in st.get("env") or {} if k in special}), [])
    # The play job has an hour, its play step (50 minutes, above three
    # attempts, #1178, of every scenario's limit of 15: #694) stops before
    # it, and the bug names those two numbers (#690).
    play_step = next((st for st in psteps if st.get("id") == "play"), {})
    env = next((st.get("env") or {} for st in jobs.get("act", {}).get("steps") or [] if st.get("id") == "act"), {})
    job_t, play_t = play.get("timeout-minutes") or 0, play_step.get("timeout-minutes") or 0
    check("C3: workflow: the play job has 60 minutes, its play step 50, and the bug names both (#690, #694, #1178)",
          (job_t == 60, play_t == 50, str(env.get("SCENARIOS_TIMEOUT")), str(env.get("PLAY_TIMEOUT"))), (True, True, str(job_t), str(play_t)))

class Fake:
    """A fake `gh` and `git` that records every command."""

    def __init__(self, answers=None):
        self.calls, self.answers = [], answers or {}

    def __call__(self, *argv, input=None):
        self.calls.append(argv)
        for key, value in self.answers.items():
            if " ".join(argv).startswith(key) or key in " ".join(argv):
                return value(argv) if callable(value) else value
        return ""

    def has(self, *prefix):
        return any(c[:len(prefix)] == prefix for c in self.calls)

    def named(self, word):
        return [c for c in self.calls if any(word in str(a) for a in c)]


def self_test():
    failed = 0

    def check(name, got, want=True):
        nonlocal failed
        print(("ok   " if got == want else "FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
        failed |= got != want

    nxt = {"last": "7.10.0", "next": "7.10.1", "bump": "patch", "pending": True}
    p = dict(plan(nxt, ["fix(autopilot): a stuck draft goes on (#600)"]), sha="p1")
    check("plan: a fix since the last release is a patch, not breaking", (p["release"], p["version"], p["previous"], p["major"], p["breaking"]), (True, "v7.10.1", "v7.10.0", "v7", False))
    check("plan: nothing pending, nothing released", plan(dict(nxt, pending=False, bump="none"), [])["release"], False)
    h1178, o1178 = "a" * 40, "b" * 40
    mains = iter([o1178, h1178])
    naps = []
    got = plan_target("merge_group", h1178, "O/.github", run=lambda *a, input=None: next(mains) if "rev-parse" in a else "", sleep=naps.append)
    stale = plan_target("merge_group", h1178, "O/.github", run=lambda *a, input=None: o1178 if "rev-parse" in a else "", sleep=naps.append)
    check("#1178 C5: the merge queue's run plans its commit once main is it, and nothing after 5 minutes of another",
          (got["mode"], got["sha"], stale["mode"], sum(naps)), ("plan", h1178, "none", 30 + 5 * 60))
    sib = {"displayTitle": f"Release lane: merge_group {h1178}", "status": "in_progress", "conclusion": "", "databaseId": 7, "url": "u7"}
    check("#1178 C6: a push run plans nothing while its merge group's lane runs or succeeded, and plans when it failed or there is none",
          [planned("push", h1178, h1178, s)["mode"] for s in ([sib], [dict(sib, status="completed", conclusion="success")],
                                                              [dict(sib, status="completed", conclusion="failure")], [])],
          ["none", "none", "plan", "plan"])
    rolled = Fake({"rev-parse --verify": "c73\n", "tag --points-at": "v7.2.9\nv7.3.0\nv7-next\n"})
    check("#1178 C7: previous is the highest vN.x.y at vN's commit (v7.3.0 after v7.4.0 rolled back), with that commit; the plan's when there is none",
          (at_major("v7", "v7.4.0", rolled), at_major("v7", "v7.4.0", Fake({"rev-parse --verify": "c73\n"}))), (("v7.3.0", "c73"), ("v7.4.0", "c73")))
    def stale_push(argv):
        if any(str(a).startswith("--force-with-lease") for a in argv):
            raise RuntimeError("stale info")
        return ""
    later = Fake({"refs/tags/v7.4.0^{commit}": "c74\n", "refs/tags/v7^{commit}": "c75\n", "tag --points-at": "v7.5.0\n", "push": stale_push,
                  "gh release view": json.dumps({"body": "notes"})})
    kept = rollback({"version": "v7.4.0", "previous": "v7.3.0", "major": "v7"}, {"html_url": "L"}, "O/.github", run=later)
    check("#1178 C8: a rollback after a later release moved v7 is refused by its lease: v7 stays, and the release and the bug say why",
          (kept, [c for c in later.calls if "push" in c][0][3:5], all("`v7` stays at v7.5.0: a later release moved it before this failure was found (L)" in " ".join(c)
                                                                         for c in later.calls if c[:3] in (("gh", "release", "edit"), ("gh", "api", "repos/O/.github/issues")))),
          (False, ("push", "--force-with-lease=refs/tags/v7:c74"), True))
    busy = Fake({"gh run list": json.dumps([{"status": "in_progress", "databaseId": 9, "url": "W"}]), "rev-parse origin/main": "p1\n"})
    held_back = release(p, "O/.github", run=busy, sleep=lambda s: None, minutes=1, root=".")
    check("#1178 C9: a watch running holds the move: nothing pushed, and it says why",
          (held_back["do"], "a watch of the last release is running (W)" in held_back["why"], [c for c in busy.calls if "push" in c or c[:3] == ("gh", "pr", "create")]),
          ("none", True, []))
    check("#1178 C10: the watch's release comes checked from lane-release, a previous of another major or none refused",
          (watched_release({"version": "v7.4.0", "previous": "v7.3.0", "major": "v7", "moved_at": "2026-12-14T10:00:00Z"})["previous"],
           isinstance(_raises_value(lambda: watched_release({"version": "v7.4.0", "previous": "v6.9.0", "major": "v7", "moved_at": "2026-12-14T10:00:00Z"})), ValueError),
           isinstance(_raises_value(lambda: watched_release({"version": "v7.4.0", "major": "v7", "moved_at": "2026-12-14T10:00:00Z"})), ValueError)),
          ("v7.3.0", True, True))
    lane_run = {"event": "workflow_run", "head_branch": "main", "head_repository": {"full_name": "O/.github"}}
    check("#1178: the watch takes the lane of main and of its merge queue, never another branch, a dispatch from a queue branch or a fork",
          [lane_run_watched(dict(lane_run, **d), "O/.github") for d in
           ({}, {"head_branch": "gh-readonly-queue/main/pr-9-abc"}, {"event": "workflow_dispatch"}, {"head_branch": "feat/1-x"},
            {"event": "workflow_dispatch", "head_branch": "gh-readonly-queue/main/pr-9-abc"}, {"head_branch": "gh-readonly-queue/other/pr-9-abc"},
            {"head_repository": {"full_name": "f/.github"}, "head_branch": "gh-readonly-queue/main/pr-9-abc"})],
          [True, True, True, False, False, False, False])
    held = {"id": "q", "ok": False, "why": ["slow"], "run": "", "quarantined": True, "until": "2026-12-16", "issue": 9}
    check("#1178 C4: a quarantined failure releases, named in a Quarantined line; one with no quarantine is filed",
          (decide(p, [held])["do"], quarantined_line([held]), decide(p, [dict(held, quarantined=False)])["do"], quarantined_line([dict(held, ok=True)])),
          ("release", "Quarantined: `q` (until 2026-12-16, #9): slow", "bug", ""))
    check("plan: a `!` is breaking", plan(dict(nxt, bump="minor", next="7.11.0"), ["feat!: a required input"])["breaking"], True)
    check("plan: a major label is breaking", plan(dict(nxt, bump="major", next="8.0.0"), [])["breaking"], True)

    reports = [{"number": 1, "title": "fix: release candidate v7.9.0 fails scenario a", "body": MARK + "\n"},
               {"number": 2, "title": "fix: release candidate v7.100.0 fails scenario a", "body": MARK + "\n"},
               {"number": 3, "title": "fix: release candidate v7.9.1 fails scenario a", "body": "no mark\n"},
               {"number": 4, "title": "fix: v7.9.0 rolled back after a failure in o/r", "body": MARK + "\n"}]
    check("#832: a release supersedes the marked reports of candidates at or below it, compared as numbers",
          (stale_reports(reports, "v7.10.1"), stale_reports(reports, "v7.100.0")), ([1], [1, 2]))
    f = Fake({"issues?state=open": json.dumps([reports]), "gh issue close": lambda a: (_ for _ in ()).throw(RuntimeError("HTTP 403"))})
    closed, warned = close_reports("O/.github", "v7.10.1", f, "https://run")
    check("#832: a close that fails is a warning, never an error", (closed, len(warned)), ([], 1))

    central = "O/.github"
    text = "jobs:\n  a:\n    uses: O/.github/.github/workflows/autopilot.yml@v7\n  b:\n    uses: ./.github/workflows/x.yml\n"
    moved = rewrite_inner(text, central, "v7")
    check("candidate: the inner calls move to @v7-next", moved, text.replace("autopilot.yml@v7", "autopilot.yml@v7-next"))
    check("candidate: differs from main only in those refs", only_refs_differ({"a.yml": text}, {"a.yml": moved}, "v7"), [])
    check("candidate: anything else is named", only_refs_differ({"a.yml": text}, {"a.yml": moved + "# more\n"}, "v7"), ["a.yml"])
    check("#1445 candidate: the canaries' inner calls move to @v7-canary, and nothing else",
          (rewrite_inner(text, central, "v7", "canary") == text.replace("autopilot.yml@v7", "autopilot.yml@v7-canary"),
           only_refs_differ({"a.yml": text}, {"a.yml": rewrite_inner(text, central, "v7", "canary")}, "v7", "canary")), (True, []))
    check("#1445 C5: with no canary named, the summary says every repository gets it at once; with some, who first and the required workflow",
          (canary_note("v7", []), "org-pull-request.yml" in canary_note("v7", ["a"]) and "`v7-canary`" in canary_note("v7", ["a"])),
          ("no canary is named in repos.yml: every repository gets it at once", True))
    at_canary = {"conclusion": "failure", "status": "completed", "referenced_workflows": [{"path": f"{central}/.github/workflows/x.yml@v7-canary", "ref": "refs/tags/v7-canary"}]}
    check("#1445 canary_failure: a failed run at @v7-canary, one not started when the watch ends; not one at @v7",
          (canary_failure(at_canary, central, "v7"), canary_failure(dict(at_canary, conclusion="", status="queued"), central, "v7"),
           canary_failure(dict(at_canary, conclusion="", status="queued"), central, "v7", ended=True),
           canary_failure(dict(at_canary, referenced_workflows=[{"path": f"{central}/.github/workflows/x.yml@v7", "ref": "refs/tags/v7"}]), central, "v7")),
          (True, False, True, False))
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, ".github", "workflows"))
        with open(os.path.join(root, ".github", "workflows", "a.yml"), "w", encoding="utf-8") as fh:
            fh.write("on:\n  workflow_call:\n" + text)
        fake = Fake()
        candidate(central, "v7", root=root, run=fake)
        words = [[str(a) for a in c] for c in fake.calls]
        check("candidate: no commit is made in the runner (#610)", [c for c in words if c[:1] == ["git"] and "commit" in c], [])
        check("candidate: no branch is pushed from the runner (#610)", [c for c in words if c[:1] == ["git"] and "push" in c and any(a.startswith("refs/heads/") or a.startswith("HEAD:") for a in c)], [])
        check("candidate: its commit goes through the API, signed (#610)", [c[2:] for c in words if c[1:2] and c[1].endswith("api-commit.py")], [["push", CANDIDATE, "--onto", "HEAD~1", "--force"]])
        check("candidate: v7-next is moved at the signed commit", fake.has("git", "-C", root, "push", "-f", "origin", "refs/tags/v7-next"), True)
        # #929: v7-next already on a commit of this HEAD with this tree is kept.
        def main_again():
            with open(os.path.join(root, ".github", "workflows", "a.yml"), "w", encoding="utf-8") as fh:
                fh.write("on:\n  workflow_call:\n" + text)
        main_again()
        same = Fake({"write-tree": "T\n", "v7-next^{commit}": "K\n", "K^{tree}": "T\n", "rev-parse K^": "M\n", "rev-parse HEAD": "M\n"})
        check("#929 candidate: the same candidate keeps v7-next, pushes nothing and prints it",
              (candidate(central, "v7", root=root, run=same), [c for c in same.calls if "push" in c]), ("K", []))
        other = Fake({"write-tree": "T\n", "v7-next^{commit}": "K\n", "K^{tree}": "U\n", "rev-parse K^": "M\n", "rev-parse HEAD": "M\n"})
        main_again()
        candidate(central, "v7", root=root, run=other)
        check("#929 candidate: another tree is a new candidate, v7-next moved to it", other.has("git", "-C", root, "push", "-f", "origin", "refs/tags/v7-next"), True)

    passed = [{"id": "issue-complete", "ok": True, "why": [], "run": "https://github.com/o/t/actions/runs/1"},
              {"id": "spec-to-draft", "ok": True, "why": [], "run": "https://github.com/o/t/actions/runs/2"}]
    # C4: a fix, main green, every scenario passing.
    with tempfile.TemporaryDirectory() as root:
        def missing(argv):
            raise RuntimeError("release not found")

        def merged(parent="p1", main="p1", **more):
            # Open with its checks green at h1 until the lane merges it.
            fake = Fake()

            def view(argv):
                if fake.has("gh", "pr", "merge"):
                    return json.dumps({"mergedAt": "2026-11-02T10:00:00Z", "mergeCommit": {"oid": "abc123"}, "state": "MERGED", "headRefOid": "h1"})
                return json.dumps({"mergedAt": None, "state": "OPEN", "headRefOid": "h1", "statusCheckRollup": [{"name": "ci", "status": "COMPLETED"}]})
            fake.answers = {"rev-parse origin/main": main + "\n", "rev-parse abc123^": parent + "\n",
                            "gh pr create": "https://github.com/O/.github/pull/700\n",
                            "gh pr view": view, "gh pr checks": json.dumps([{"name": "ci", "bucket": "pass"}]),
                            "changelog.py build": "# Changelog\n", "changelog.py notes": "notes\n", **more}
            return fake
        fake = merged(**{"gh release view": missing})
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        check("C4: all pass → release", d["do"], "release")
        check("C4: the release is built from the commit the scenarios tried", (fake.has("git", "-C", root, "checkout", "-B", "chore/release-v7.10.1", "p1"), bool([c for c in fake.named("changelog.py") if "build" in c and c[-1] == "p1"])), (True, True))
        check("C4: the release pull request is merged", fake.has("gh", "pr", "merge", "700"), True)
        merges = [c for c in fake.calls if c[:3] == ("gh", "pr", "merge")]
        want = ("gh", "pr", "merge", "700", "--repo", "O/.github", "--squash", "--match-head-commit", "h1")
        auto = "--" + "auto"
        check("#798: the lane merges it itself, once, at the head it saw, never by auto-merge",
              (merges, any(auto in c for c in fake.calls)), ([want], False))
        first_merge = next(i for i, c in enumerate(fake.calls) if c[:3] == ("gh", "pr", "merge"))
        check("#798: the merge comes only after its required checks were read",
              any(c[:3] == ("gh", "pr", "checks") and "--required" in c for c in fake.calls[:first_merge]), True)
        check("C4: no branch is pushed with git from release() (#780)", [c for c in fake.calls if c[:1] == ("git",) and "push" in c and any(a.startswith("refs/heads/") or a.startswith("HEAD:") for a in c)], [])
        check("C4: the release commit goes through the API, signed (#780)", [list(c[2:]) for c in fake.calls if c[1:2] and c[1].endswith("api-commit.py")], [["push", "chore/release-v7.10.1", "--onto", "HEAD~1", "--force"]])
        check("C4: vX.Y.Z is tagged at its merge commit, lightweight", (fake.has("git", "-C", root, "tag", "v7.10.1", "abc123"), fake.has("git", "-C", root, "push", "origin", "refs/tags/v7.10.1")), (True, True))
        tags = [c for c in fake.calls if c[3:4] == ("tag",)]
        check("C4: no tag is annotated", any("-a" in c or "-m" in c or "-s" in c for c in tags), False)
        check("C4: v7 points at it, a force push of that ref alone", (fake.has("git", "-C", root, "tag", "-f", "v7", "abc123^{commit}"), any(c[:4] == ("git", "-C", root, "push") and str(c[4]).startswith("--force-with-lease=refs/tags/v7:") and c[-1] == "refs/tags/v7" for c in fake.calls)), (True, True))
        check("C4: its GitHub Release is published", fake.has("gh", "release", "create", "v7.10.1"), True)
        check("C4: no person's step: no release issue", fake.has("gh", "issue", "create"), False)
        check("C4: what the watch needs", (d["version"], d["previous"], "error" in d), ("v7.10.1", "v7.10.0", False))
        # Main moved past the commit the scenarios tried (#1185): it is
        # still released, tagged at that commit, never at main or the merge.
        fake = merged(main="p2", parent="p2", **{"diff --name-only": "CHANGELOG.md\n"})
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        check("#1185: main moved since the plan: the commit the scenarios tried is released, never main",
              (d["do"], d.get("version"), [c[-1] for c in fake.calls if c[3:4] == ("tag",)]), ("release", "v7.10.1", ["p1", "p1^{commit}"]))
        fake = merged(main="p2", **{"merge-base --is-ancestor p1 origin/main": lambda a: (_ for _ in ()).throw(RuntimeError("exit 1"))})
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        check("#1185: main no longer holds the commit the scenarios tried: nothing released", (d["do"], fake.has("gh", "pr"), [c for c in fake.calls if c[3:4] == ("tag",)]), ("none", False, []))
        fake = merged(parent="p2")
        try:
            act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
            raised = False
        except RuntimeError as err:
            raised = "nothing tagged" in str(err)
        check("main moved while the release pull request waited: an error, nothing tagged, v7 not moved", (raised, [c for c in fake.calls if c[3:4] == ("tag",)]), (True, []))
        # #1997: GitHub's own error on `gh pr create`.
        graphql = "gh pr create: pull request create failed: GraphQL: Something went wrong while executing your query on 2026-12-31T00:05:58Z."
        exists = 'gh pr create: a pull request for branch "chore/release-v7.10.1" into branch "main" already exists'
        its_own = json.dumps([{"number": 700, "body": MARK + "\nx", "author": {"login": min(lane_logins())}}])
        theirs = json.dumps([{"number": 701, "body": "x", "author": {"login": "someone"}}])

        def creating(creates, lists):
            """act() with `gh pr create` and `gh pr list` answering CREATES and
            LISTS in order, an error raised: what it returned or raised, how
            many creates, the waits before the merge's own, the tags and
            the commands."""
            creates, lists, waits = iter(creates), iter(lists), []

            def next_of(answers):
                def answer(argv):
                    value = next(answers)
                    if isinstance(value, Exception):
                        raise value
                    return value
                return answer
            fake = merged(**{"gh pr create": next_of(creates), "gh pr list": next_of(lists), "gh release view": missing})
            try:
                out = act(p, passed, "O/.github", run=fake, sleep=lambda s: fake.has("gh", "pr", "view") or waits.append(s), root=root)["do"]
            except RuntimeError as err:
                out = str(err)
            return out, len([c for c in fake.calls if c[:3] == ("gh", "pr", "create")]), waits, [c for c in fake.calls if c[3:4] == ("tag",)], fake
        url = "https://github.com/O/.github/pull/700\n"
        out, made, waits, _, fake = creating([RuntimeError(graphql)], ["[]", its_own])
        check("#1997: a create that failed but opened the pull request is found, never created twice, and merged",
              (out, made, waits, fake.has("gh", "pr", "merge", "700")), ("release", 1, [5], True))
        out, made, waits, tags, _ = creating([RuntimeError("gh pr create: HTTP 403: Resource not accessible by integration")], ["[]"])
        check("#1997: an error that is not GitHub's own is raised at once, nothing tagged", ("HTTP 403" in out, made, waits, tags), (True, 1, [], []))
        out, made, waits, tags, _ = creating([RuntimeError(exists)], ["[]"])
        check("#1997: \"already exists\" on the first try is raised at once", (out, made, waits, tags), (exists, 1, [], []))
        out, made, waits, tags, _ = creating([RuntimeError(graphql)] * 4, ["[]"] * 5)
        check("#1995: GitHub's error every time: four creates, raised with its last answer and the tries, nothing tagged",
              ("failed 4 times" in out, graphql in out, made, waits, tags), (True, True, 4, [5, 10, 20], []))
        out, made, waits, tags, _ = creating([RuntimeError(graphql)], ["[]", theirs])
        check("#1997: someone else's pull request found on the second try stops the lane, nothing tagged", ("#701" in out, made, tags), (True, 1, []))
        out, made, waits, _, fake = creating([RuntimeError(graphql), RuntimeError(exists)], ["[]", "[]", its_own])
        check("#1997: \"already exists\" on the second try is found on the third", (out, made, waits, fake.has("gh", "pr", "merge", "700")), ("release", 2, [5, 10], True))
        out, made, waits, _, _ = creating([RuntimeError(graphql), url], ["[]", RuntimeError("gh pr list: HTTP 502: Bad Gateway"), "[]"])
        check("#1997: a lookup that fails with GitHub's own error uses up its try and creates nothing", (out, made, waits), ("release", 2, [5, 10]))
        check("#1997: which errors are GitHub's own",
              [github_own_error(t) for t in (graphql, "HTTP 502: Bad Gateway", "read: connection reset by peer", "HTTP 422: Validation Failed", "API rate limit exceeded", "")],
              [True, True, True, False, False, False])
        # #798: the release pull request's checks, before and while it merges.

        def opened(checks, rollup=None, head=lambda n: "h1", state="OPEN", merge_at=None):
            fake, views = Fake(), []

            def view(argv):
                views.append(1)
                if merge_at is not None and fake.has("gh", "pr", "merge") and len(views) >= merge_at:
                    return json.dumps({"mergedAt": "2026-11-02T10:00:00Z", "mergeCommit": {"oid": "abc123"}, "state": "MERGED"})
                return json.dumps({"mergedAt": None, "state": state, "headRefOid": head(len(views)),
                                   "statusCheckRollup": rollup if rollup is not None else [{"name": "ci", "status": "COMPLETED"}]})
            fake.answers = {"rev-parse origin/main": "p1\n", "rev-parse abc123^": "p1\n",
                            "gh pr create": "https://github.com/O/.github/pull/700\n",
                            "gh pr view": view, "gh pr checks": checks,
                            "changelog.py build": "# Changelog\n", "changelog.py notes": "notes\n", "gh release view": missing}
            return fake

        def tagged(fake):
            return [c for c in fake.calls if c[3:4] == ("tag",) or c[:2] == ("gh", "release")]

        def exits(code, stdout):
            def raise_(argv):
                err = RuntimeError(f"gh pr checks: exit {code}")
                err.stdout, err.stderr = stdout, ""
                raise err
            return raise_
        pending_then_pass = iter([exits(8, json.dumps([{"name": "ci", "bucket": "pending"}])), lambda argv: json.dumps([{"name": "ci", "bucket": "pass"}])])
        fake = opened(lambda argv: next(pending_then_pass)(argv), merge_at=3)
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        merges = [c for c in fake.calls if c[:3] == ("gh", "pr", "merge")]
        check("#798: a pending required check (exit 8) is waited for, then merged once, and released",
              (d["do"], len(merges), fake.has("git", "-C", root, "tag", "v7.10.1", "abc123")), ("release", 1, True))
        fake = opened(exits(1, json.dumps([{"name": "ci", "bucket": "fail"}])))
        err = _raises(lambda: act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root))
        check("#798: a failed required check raises, naming it, merges and tags nothing",
              ("required check ci" in str(err), fake.has("gh", "pr", "merge"), tagged(fake)), (True, False, []))
        fake = opened(json.dumps([{"name": "ci", "bucket": "cancel"}]))
        err = _raises(lambda: act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root))
        check("#798: a cancelled required check raises, merges and tags nothing", ("required check ci" in str(err), fake.has("gh", "pr", "merge"), tagged(fake)), (True, False, []))
        fake = opened(json.dumps([]), state="CLOSED")
        err = _raises(lambda: act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root))
        check("#798: a closed release pull request raises, tags nothing", ("closed unmerged" in str(err), fake.has("gh", "pr", "merge"), tagged(fake)), (True, False, []))
        fake = opened(json.dumps([{"name": "ci", "bucket": "pending"}]), head=lambda n: "h1" if n == 1 else "h2")
        err = _raises(lambda: act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root))
        check("#798: a head that moves raises, merges and tags nothing", ("changed head" in str(err), fake.has("gh", "pr", "merge"), tagged(fake)), (True, False, []))
        fake = opened(json.dumps([{"name": "ci", "bucket": "pass"}]), rollup=[{"name": "lint", "status": "IN_PROGRESS"}])
        err = _raises(lambda: release(p, "O/.github", run=fake, sleep=lambda s: None, minutes=1, root=root))
        check("#798: a check still running holds the merge; the budget out raises naming it, tags nothing",
              ("did not merge in 1 minutes" in str(err), "lint" in str(err), fake.has("gh", "pr", "merge"), tagged(fake)), (True, True, False, []))
        fake = opened(json.dumps([{"name": "ci", "bucket": "pass"}]))
        err = _raises(lambda: release(p, "O/.github", run=fake, sleep=lambda s: None, minutes=1, root=root))
        check("#798: queued but never merged: one merge call, the timeout says the merge queue, tags nothing",
              (len([c for c in fake.calls if c[:3] == ("gh", "pr", "merge")]), "merge queue" in str(err), tagged(fake)), (1, True, []))
        # No required check reported yet: a finished rollup waits one poll.
        late = iter([lambda argv: json.dumps([]), lambda argv: json.dumps([{"name": "ci", "bucket": "pending"}]),
                     lambda argv: json.dumps([{"name": "ci", "bucket": "pass"}])])
        fake = opened(lambda argv: next(late)(argv), rollup=[{"name": "lint", "status": "COMPLETED"}], merge_at=4)
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        merges = [i for i, c in enumerate(fake.calls) if c[:3] in (("gh", "pr", "merge"), ("gh", "pr", "checks"))]
        check("#800: no required check yet and a finished rollup: no merge until the required one registers and passes",
              (d["do"], [fake.calls[i][2] for i in merges]), ("release", ["checks", "checks", "checks", "merge"]))
        fake = opened(json.dumps([]), rollup=[{"name": "lint", "status": "COMPLETED"}], merge_at=3)
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        steps = [c[2] for c in fake.calls if c[:3] in (("gh", "pr", "merge"), ("gh", "pr", "checks"))]
        check("#800: none required, the same finished rollup on two polls: merged once, on the second",
              (d["do"], steps), ("release", ["checks", "checks", "merge"]))
        grown = iter([[{"name": "lint", "status": "COMPLETED"}], [{"name": "lint", "status": "COMPLETED"}, {"name": "pipeline", "status": "COMPLETED"}]])
        fake = opened(json.dumps([]), rollup=[], merge_at=99)
        rollups = []

        def view(argv):
            rollups.append(1)
            r = next(grown, None) or [{"name": "lint", "status": "COMPLETED"}, {"name": "pipeline", "status": "COMPLETED"}]
            if fake.has("gh", "pr", "merge"):
                return json.dumps({"mergedAt": "2026-11-02T10:00:00Z", "mergeCommit": {"oid": "abc123"}, "state": "MERGED"})
            return json.dumps({"mergedAt": None, "state": "OPEN", "headRefOid": "h1", "statusCheckRollup": r})
        fake.answers["gh pr view"] = view
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        check("#800: a rollup that grows between polls is not settled: merged only once it stays the same",
              (d["do"], len(rollups)), ("release", 4))
        bot = sorted(lane_logins())[0]
        check("#925: the lane's own open release pull request is reused; none open, none",
              (own_open_pull("O/.github", "chore/release-v7.10.1", Fake({"gh pr list": json.dumps([{"number": 690, "body": MARK, "author": {"login": bot}}])})),
               own_open_pull("O/.github", "chore/release-v7.10.1", Fake({"gh pr list": "[]"}))), (690, None))
        check("#925: one open without the mark, or opened by a person, stops the lane, naming it",
              ["#691" in str(_raises(lambda: own_open_pull("O/.github", "b", Fake({"gh pr list": json.dumps([{"number": 691, "body": body, "author": {"login": who}}])}))))
               for body, who in (("notes", bot), (MARK, "ana"))], [True, True])
        fake = Fake()
        check("a plan with no commit releases nothing", ("no commit" in str(_raises(lambda: release(dict(p, sha=""), "O/.github", run=fake, root=root))), fake.calls), (True, []))
        # engine-release.yml made the Release first.

        def created_first(argv):
            raise RuntimeError("a release with the same tag name already exists")
        fake = merged(**{"gh release view": missing, "gh release create": created_first})
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        check("the Release made by engine-release.yml first is edited, not an error", (fake.has("gh", "release", "edit", "v7.10.1"), "error" in d), (True, False))
        fake = merged()
        act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        check("a Release that exists already is edited, never created twice", (fake.has("gh", "release", "edit", "v7.10.1"), fake.has("gh", "release", "create")), (True, False))
        fake = merged(**{"gh release": missing})
        d = act(p, passed, "O/.github", run=fake, sleep=lambda s: None, root=root)
        check("the Release fails after v7 moved: still a release, with its error and what the watch needs",
              (d["do"], bool(d.get("error")), bool(d.get("moved_at")), any(c[:4] == ("git", "-C", root, "push") and str(c[4]).startswith("--force-with-lease=refs/tags/v7:") and c[-1] == "refs/tags/v7" for c in fake.calls)), ("release", True, True, True))
        # C5: one scenario fails.
        fake = Fake()
        failing = passed[:1] + [{"id": "spec-to-draft", "ok": False, "why": ["no label autopilot"], "run": "https://github.com/o/t/actions/runs/9"}]
        d = act(p, failing, "O/.github", run=fake, root=root)
        bug = fake.named("release scenario spec-to-draft fails")
        check("C5: one fails → a bug", d["do"], "bug")
        check("C5: nothing tagged, v7 not moved, nothing released", [c for c in fake.calls if c[:1] == ("git",) or c[:2] in (("gh", "release"), ("gh", "pr"))], [])
        check("C5: the bug names the scenario and its run", bool(bug) and "spec-to-draft" in " ".join(bug[0]) and "https://github.com/o/t/actions/runs/9" in " ".join(bug[0]), True)
        check("C5: no result at all is a failure", decide(p, [])["do"], "bug")
        opened = [c for c in fake.calls if c[:3] == ("gh", "api", "repos/O/.github/issues")]
        check("C8: the bug is opened with the Type Bug and starts with its mark",
              (len(opened), "type=Bug" in opened[0], next(a for a in opened[0] if a.startswith("body=")).startswith("body=" + MARK + "\n")), (1, True, True))
        refused = Fake()
        err = _raises(lambda: open_bug("O/.github", "fix: x", "Not the schema's.", refused))
        check("C7: a bug the schema would refuse is never posted, and says why", (refused.has("gh", "issue", "create"), "would not pass its own checks" in str(err)), (False, True))
        schema = lambda body: subprocess.run([sys.executable, os.path.join(HERE, "issue-schema.py"), "check"], input=body, capture_output=True, text=True)
        quoting = failing + [{"id": "issue-complete", "ok": False, "why": ["no comment with <!-- dx-board -->"], "run": ""}]
        for how, d in (("with the lane's run", decide(p, quoting, "https://github.com/O/.github/actions/runs/7")), ("with none", decide(p, failing)), ("of no result", decide(p, []))):
            got = schema(d["body"])
            check(f"C4: the bug's body, {how}, passes issue-schema.py check", (got.returncode, got.stdout if got.returncode else ""), (0, ""))
        d = decide(p, quoting, "https://github.com/O/.github/actions/runs/7")
        check("#843 C4: one report per failing scenario, each starting with the lane's mark, naming its scenario and the lane's run, and hiding no marker it quotes (its three marks aside: the lane's, the scenario's, #699's)",
              ([f["scenario"] for f in d["filings"]], [f["body"].startswith(MARK + "\n") for f in d["filings"]], [f"`{f['scenario']}`" in f["body"] for f in d["filings"]],
               ["actions/runs/7" in f["body"] for f in d["filings"]], [f["body"].count("<!--") for f in d["filings"]]),
              (["spec-to-draft", "issue-complete"], [True, True], [True, True], [True, True], [3, 3]))
        check("#843: a row with no class is the engine's, never hidden as someone else's", (classify({"id": "x"}), classify({"class": "harness"}), classify({"class": "nope"})), ("engine", "harness", "engine"))
        check("#699 C6: the bug names the lane's run as its reproduction: the bugfix-reproduced lane's mark, and the Problem's line",
              (d["body"].split("\n")[1], "\nReproduced by: https://github.com/O/.github/actions/runs/7 scenario `spec-to-draft`." in d["body"],
               "dx-lane:" in decide(p, failing)["body"], "Reproduced by:" in decide(p, failing, "not a run")["body"]),
              ("<!-- dx-lane: bugfix-reproduced run: https://github.com/O/.github/actions/runs/7 -->", True, False, False))
        # C7: a `!`, the scenarios pass.
        fake = Fake()
        pb = plan(dict(nxt, bump="minor", next="7.11.0"), ["feat(autopilot)!: a required input"])
        d = act(pb, passed, "O/.github", run=fake, root=root)
        issue = [c for c in fake.calls if c[:3] == ("gh", "issue", "create")]
        check("C7: a breaking change whose scenarios pass → the release issue", d["do"], "issue")
        check("C7: the release issue is the Release form's", bool(issue) and ("--title", "Release 7.11.0") == issue[0][5:7] and "lane:release" in issue[0], True)
        check("C7: nothing tagged, nothing moved", [c for c in fake.calls if c[:1] == ("git",) or c[:2] == ("gh", "release")], [])
        # C6: a startup_failure within 30 minutes of the move.
        since = "2026-11-02T10:00:00Z"
        runs = [{"id": 1, "created_at": "2026-11-02T10:05:00Z", "conclusion": "success", "html_url": "u1"},
                {"id": 2, "created_at": "2026-11-02T10:12:00Z", "conclusion": "startup_failure", "html_url": "https://github.com/O/a/actions/runs/2"},
                {"id": 3, "created_at": "2026-11-02T10:45:00Z", "conclusion": "startup_failure", "html_url": "late"}]
        check("C6: the first engine failure within 30 minutes", first_failure(runs, central, since)["id"], 2)
        check("C6: one after 30 minutes is not the release's", first_failure(runs[2:], central, since), None)
        known = [dict(runs[1], workflow_id=7, event="pull_request_target", repository={"full_name": "O/a"})]
        check("#1043: a startup_failure of a workflow whose last run before the move ended so too is not the release's",
              (first_failure(known, central, since, before={("O/a", 7, "pull_request_target"): "startup_failure"}), first_failure(known, central, since, before={("O/a", 7, "pull_request_target"): "success"})["id"],
               first_failure(known, central, since, before={})["id"]), (None, 2, 2))
        own = {"conclusion": "failure", "referenced_workflows": [{"path": "O/.github/.github/workflows/issue-triage.yml@v7"}],
               "failed_jobs": [{"name": "triage / classify", "steps": ["The organisation's configuration (#197)"]}]}
        check("C6: an engine job failing in one of the engine's own steps is the engine's", engine_failure(own, central), True)
        check("C6: a failure in the repository's own job is not", engine_failure(dict(own, failed_jobs=[{"name": "build", "steps": ["Set up job"]}]), central), False)
        check("C6: the product's test failing inside an engine job is the product's, never a rollback",
              engine_failure(dict(own, failed_jobs=[{"name": "checks / tests", "steps": ["PHPUnit"]}]), central), False)
        quiet = Fake({"properties/values": json.dumps([{"repository_full_name": "O/a", "properties": [{"property_name": "dx-adopted", "value": "true"}]}]),
                      "repos/O/a/actions/runs?": json.dumps([dict(own, id=5, created_at="2026-11-02T10:05:00Z", failed_jobs=None)]),
                      "runs/5/jobs": json.dumps([{"name": "checks / tests", "steps": ["PHPUnit"]}])})
        check("C6: a red test in an adopted repository moves nothing back",
              (watch(dict(p, version="v7.10.1", previous="v7.10.0"), "O/.github", central, "O", "dx-adopted", "2026-11-02T10:00:00Z", run=Fake(), read=quiet, sleep=lambda s: None, every=1800, root=root)), None)
        props = json.dumps([{"repository_full_name": "O/a", "properties": [{"property_name": "dx-adopted", "value": "true"}]},
                            {"repository_full_name": "O/b", "properties": [{"property_name": "dx-adopted", "value": "false"}]}])
        reader = Fake({"properties/values": props, "repos/O/a/actions/runs?": json.dumps(runs[:2])})
        fake = Fake({"gh release view": json.dumps({"body": "notes"})})
        moved_p = dict(p, version="v7.10.1", previous="v7.10.0")
        bad = watch(moved_p, "O/.github", central, "O", "dx-adopted", since, run=fake, sleep=lambda s: None, root=root, read=reader)
        check("C6: the watch reads only the adopted repositories", (bool(reader.named("repos/O/a/")), bool(reader.named("repos/O/b/"))), (True, False))
        check("C6: the other repositories are only read, with the read token; every write is this repository's",
              (all(c[:2] == ("gh", "api") and "-X" not in c for c in reader.calls), all("repos/O/a" not in " ".join(c) for c in fake.calls)), (True, True))
        check("C6: v7 points at the previous release again", (fake.has("git", "-C", root, "tag", "-f", "v7", "v7.10.0^{commit}"), any(c[:4] == ("git", "-C", root, "push") and str(c[4]).startswith("--force-with-lease=refs/tags/v7:") and c[-1] == "refs/tags/v7" for c in fake.calls)), (True, True))
        made = [c for c in fake.calls if c[:3] == ("gh", "api", "repos/O/.github/issues")]
        check("C6: a bug with the run's link, of Type Bug", bool(made) and "https://github.com/O/a/actions/runs/2" in " ".join(made[0]) and "type=Bug" in made[0], True)
        edit = [c for c in fake.calls if c[:3] == ("gh", "release", "edit")]
        check("C6: the release says so", bool(edit) and "moved back to v7.10.0" in " ".join(edit[0]) and bad["id"] == 2, True)
        two = (json.dumps([{"repository_full_name": "O/a", "properties": [{"property_name": "dx-adopted", "value": "true"}]}]) + "\n"
               + json.dumps([{"repository_full_name": "O/c", "properties": [{"property_name": "dx-adopted", "value": "true"}]}]) + "\n")
        check("C6: two pages of properties are both read", adopted("O", "dx-adopted", Fake({"properties/values": two})), ["O/a", "O/c"])
        forks = [{"id": 7, "event": "pull_request", "conclusion": "failure", "head_repository": {"full_name": "stranger/a"}},
                 {"id": 8, "event": "pull_request_target", "conclusion": "failure", "head_repository": {"full_name": "stranger/a"}},
                 {"id": 9, "event": "pull_request", "conclusion": "failure", "head_repository": {"full_name": "O/a"}}]
        read_forks = Fake({"actions/runs?": json.dumps(forks), "/jobs": "[]"})
        check("#1172 C1-C2: a fork's pull_request run is left out; pull_request_target and the repository's own branch count",
              [r["id"] for r in runs_since("O/a", since, read_forks)], [8, 9])
        check("C6: two pages of runs are both read", [r["id"] for r in runs_since("O/a", since, Fake({"actions/runs?": json.dumps(runs[:1]) + "\n" + json.dumps(runs[1:]) + "\n"}))], [1, 2, 3])
        check("C6: every list is read with --paginate", all("--paginate" in c for c in reader.calls), True)
        broken = Fake({"properties/values": lambda argv: (_ for _ in ()).throw(RuntimeError("HTTP 502"))})
        err = _raises(lambda: watch(moved_p, "O/.github", central, "O", "dx-adopted", since, run=Fake(), read=broken, sleep=lambda s: None, every=1800, root=root))
        check("C6: a read that keeps failing is an error, never a quiet half hour", "could not read" in str(err), True)
        flaky = iter([RuntimeError("HTTP 502")])

        def once(argv):
            e = next(flaky, None)
            if e:
                raise e
            return props
        fake = Fake({"gh release view": json.dumps({"body": "notes"})})
        bad = watch(moved_p, "O/.github", central, "O", "dx-adopted", since, run=fake, sleep=lambda s: None, root=root,
                    read=Fake({"properties/values": once, "repos/O/a/actions/runs?": json.dumps(runs[:2])}))
        check("C6: a read that fails once is tried again at the next poll", (bad or {}).get("id"), 2)
        fake = Fake({"properties/values": props, "repos/O/a/actions/runs?": json.dumps(runs[:1])})
        check("C6: a quiet half hour moves nothing", (watch(moved_p, "O/.github", central, "O", "dx-adopted", since, run=fake, sleep=lambda s: None, every=600, root=root), fake.has("git")), (None, False))
        swept = {"id": 40, "created_at": "2026-11-02T10:20:00Z", "conclusion": "failure", "html_url": "https://github.com/O/.github/actions/runs/40"}
        own_read = Fake({"properties/values": props, f"repos/{central}/actions/runs?": json.dumps([swept]),
                         "runs/40/jobs": json.dumps([{"name": "sweep (O/a)", "steps": list(READ_STEPS)}])})
        fake = Fake({"gh release view": json.dumps({"body": "notes"})})
        bad = watch(moved_p, "O/.github", central, "O", "dx-adopted", since, run=fake, sleep=lambda s: None, every=1800, root=root, read=own_read)
        check("#1437 C3: the central repository's sweep failing its read check rolls v7 back",
              ((bad or {}).get("id"), fake.has("git", "-C", root, "tag", "-f", "v7", "v7.10.0^{commit}")), (40, True))
        check("#1437: in the central repository's own runs, nothing else counts",
              engine_failure(dict(swept, central_own=True, failed_jobs=[{"name": "a / b", "steps": ["Set up job"]}]), central), False)
    twice = Fake({"issues?state=open": json.dumps([[]]), "repos/O/.github/issues": "https://github.com/O/.github/issues/77\n"})
    rows = [{"id": "callers", "ok": False, "why": ["not moved"], "run": "", "class": "harness"}, {"id": "callers", "ok": False, "why": ["not back"], "run": "", "class": "harness"}]
    filed, _ = file_reports(p, decide(p, rows)["filings"], "O/.github", twice)
    check("#843: two rows of one scenario in a run open one report and comment on it", [(f["how"], f["issue"]) for f in filed],
          [("opened", "https://github.com/O/.github/issues/77"), ("commented", 77)])
    check("#843: the pairs no scenario triggered, read from the results file", (untriggered("x\n<!-- dx-untriggered [\"a.yml:issues\"] -->\n"), untriggered("none"), untriggered("<!-- dx-untriggered nope -->")),
          (["a.yml:issues"], [], []))
    check("#843: a flaky scenario is named with its first failure, and fails nothing",
          (flaky_line([{"id": "a", "ok": True, "flaky": True, "first_why": ["no <!-- x -->"]}, {"id": "b", "ok": False, "flaky": True}]), decide(p, [{"id": "a", "ok": True, "flaky": True}])["do"]),
          ("Flaky: `a` (it failed first: no &lt;!-- x --&gt;, then passed on its retry)", "release"))
    # #1175: the callers gate.
    conf = {"no-workflows": ["nw"], "repos": {"a": {}, "out": {"callers-hold-release": False}, "nw": {}}}
    verdicts = [{"repo": "a", "verdict": "behind", "why": "would open"}, {"repo": "u", "verdict": "unknown", "why": "HTTP 403"},
                {"repo": "out", "verdict": "behind", "why": "x"}, {"repo": "nw", "verdict": "behind", "why": "x"},
                {"repo": ".github", "verdict": "behind", "why": "x"}, {"repo": "t", "verdict": "behind", "why": "x"},
                {"repo": "ok", "verdict": "in-step", "why": "callers in step"}, {"repo": "s", "verdict": "skipped", "why": "x"}]
    gate = callers_gate(verdicts, conf, "t")
    check("#1175: behind and unknown hold, callers-hold-release: false is left out, .github, no-workflows and the test repository never count",
          gate, {"hold": ["a", "u"], "behind": ["a"], "unknown": ["u"], "left_out": ["out"]})
    summary = callers_summary(verdicts, gate, "O")
    check("#1175: the summary names each with its URL, and the left out", ("https://github.com/O/a" in summary, "https://github.com/O/u" in summary,
                                                                              "Left out" in summary and "https://github.com/O/out" in summary), (True, True, True))
    held = act(p, [{"id": "a", "ok": True}], "O/.github", Fake(), callers="failure", behind=["a"])
    check("#1175 C8: act with the callers failed releases nothing and names them", (held["do"], held["behind"], "https://github.com/O/a" in held["why"]), ("none", ["a"], True))
    check("#1175: a decision that is not a release is never changed by the callers",
          callers_held(p, {"do": "bug"}, "failure", [], "O"), {"do": "bug"})
    check_workflow(check)
    import copy
    import yaml
    real = yaml.safe_load(open(os.path.join(ROOT, ".github", "workflows", "release-lane.yml"), encoding="utf-8"))

    def broken(change):
        """The names check_workflow fails on a copy of release-lane.yml
        that `change` broke."""
        wf = copy.deepcopy(real)
        change(wf["jobs"])
        names = []
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "release-lane.yml")
            with open(path, "w", encoding="utf-8") as fh:
                yaml.safe_dump(wf, fh)
            check_workflow(lambda name, got, want=True: names.append(name) if got != want else None, path)
        return names
    app = {"uses": "actions/create-github-app-token@x", "id": "app", "with": {}}
    for how, change, word in (
            ("fail-fast", lambda j: j["play"]["strategy"].update({"fail-fast": True}), "matrix"),
            ("one runner for every group", lambda j: j["play"].update({"runs-on": "self-hosted"}), "DX_RUNNER_HEAVY"),
            ("play before the move", lambda j: j["play"].update({"needs": ["plan"]}), "play needs move"),
            ("another App token in play", lambda j: j["play"]["steps"].insert(0, app), "re-run alone"),
            ("play's App token on every attempt", lambda j: next(s for s in j["play"]["steps"] if s.get("id") == "callers").pop("if"), "re-run alone"),
            ("the callers' token in the play step", lambda j: next(s for s in j["play"]["steps"] if s.get("id") == "play")["env"].update({"DX_CALLERS_TOKEN": "${{ steps.callers.outputs.token }}"}),
             "re-run alone"),
            ("back only when play passed", lambda j: j["back"].update({"if": "needs.move.result != 'skipped'"}), "always()"),
            ("back before play", lambda j: j["back"].update({"needs": ["plan", "move"]}), "back needs play"),
            ("back's token without statuses", lambda j: next(s for s in j["back"]["steps"] if s.get("id") == "back")["with"].pop("permission-statuses"), "statuses"),
            ("move's token for every repository", lambda j: next(s for s in j["move"]["steps"] if s.get("id") == "app")["with"].pop("repositories"), "alone"),
            ("act's groups in bash's GROUPS", lambda j: next(s for s in j["act"]["steps"] if s.get("id") == "act")["env"].update({"GROUPS": "x"}), "bash sets"),
            ("a callers token that writes", lambda j: next(s for s in j["callers"]["steps"] if s.get("id") == "app")["with"].update({"permission-contents": "write"}), "no write"),
            ("the callers job in the release environment", lambda j: j["callers"].update({"environment": "release"}), "no environment"),
            ("act not needing callers", lambda j: j["act"].update({"needs": ["plan", "candidate", "move", "play", "back"]}), "act needs callers"),
            ("act reading needs.callers in its run", lambda j: next(s for s in j["act"]["steps"] if s.get("id") == "act").update(
                {"run": next(s for s in j["act"]["steps"] if s.get("id") == "act")["run"].replace('"$CALLERS"', "${{ needs.callers.result }}")}), "act needs callers"),
            ("the callers without --dry-run", lambda j: next(s for s in j["callers"]["steps"] if s.get("id") == "callers").update(
                {"run": "python3 scripts/sync-repos.py callers --json"}), "dry run")):
        names = broken(change)
        check(f"C1: check_workflow fails a release-lane.yml with {how}", any(word in n for n in names), True)
    print("all tests passed" if not failed else "some tests failed")
    return 1 if failed else 0


def canaries_named(config=ROOT):
    """repos.yml's canaries (#1445, repos_conf.canaries), from `config`."""
    import yaml
    sys.path.insert(0, HERE)
    import repos_conf
    with open(os.path.join(config, "repos.yml"), encoding="utf-8") as fh:
        return repos_conf.canaries(yaml.safe_load(fh) or {})


def main(argv):
    if argv == ["--test"]:
        return self_test()
    import argparse
    ap = argparse.ArgumentParser(prog="release-lane.py")
    ap.add_argument("mode", choices=("plan", "candidate", "decide", "act", "watch", "callers"))
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--central", default="")
    ap.add_argument("--plan", default="")
    ap.add_argument("--results", default="")
    ap.add_argument("--run", default="")
    ap.add_argument("--release", default="")
    ap.add_argument("--minutes", type=int, default=30)
    ap.add_argument("--every", type=int, default=120)
    ap.add_argument("--org", default="")
    ap.add_argument("--property", default="")
    ap.add_argument("--event", default="")
    ap.add_argument("--head-sha", default="")
    ap.add_argument("--verdicts", default="")
    ap.add_argument("--config", default=ROOT)
    ap.add_argument("--callers", default=None)
    ap.add_argument("--callers-behind", default="")
    # #1445: the canaries' candidate, and the commit the release moves
    # `vN-canary` to.
    ap.add_argument("--suffix", default="next", choices=("next", "canary"))
    ap.add_argument("--base", default="")
    ap.add_argument("--canary-commit", default="")
    # #1445: release-watch.yml watches in two steps, each on tokens minted
    # for it: the canaries (moving `vN` when green), then every repository;
    # --state carries the first's outcome to the second.
    ap.add_argument("--stage", default="all", choices=("all", "canaries", "repositories"))
    ap.add_argument("--state", default="")
    a = ap.parse_args(argv)
    sys.path.insert(0, HERE)
    import org
    central = a.central or org.CENTRAL

    def load(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def results_of(path):
        text = open(path, encoding="utf-8").read() if path and os.path.exists(path) else ""
        m = re.search(r"<!-- dx-scenarios (.*) -->", text)
        return json.loads(m.group(1)) if m else []

    if a.mode == "plan":
        # #1178: the merge queue's run plans its commit once main is it; a
        # push run whose merge-queue lane runs or released plans nothing.
        target = plan_target(a.event, a.head_sha, a.repo, run_id=os.environ.get("GITHUB_RUN_ID", ""))
        if target["mode"] != "plan":
            print(json.dumps({"release": False, "why": target["why"]}))
            if os.environ.get("GITHUB_STEP_SUMMARY"):
                with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
                    fh.write(f"\nNothing planned: {target['why']}\n")
            return 0
        sh("git", "checkout", "-q", "--detach", target["sha"])
        nxt = json.loads(sh("python3", os.path.join(HERE, "next-version.py"), "--repo", a.repo, "--tag-prefix", "v", "--json"))
        subjects = sh("git", "log", "--format=%s", f"v{nxt['last']}..HEAD").splitlines()
        print(json.dumps(dict(plan(nxt, subjects), sha=sh("git", "rev-parse", "HEAD").strip())))
        return 0
    if a.mode == "candidate":
        if a.suffix == "canary" and not canaries_named(a.config):
            # #1445: no canary named, no canary commit: `vN` moves as today.
            print("")
            return 0
        print(candidate(central, load(a.plan)["major"] if a.plan else "v7", suffix=a.suffix, base=a.base or None))
        return 0
    if a.mode == "decide":
        print(json.dumps(decide(load(a.plan), results_of(a.results), a.run)))
        return 0
    if a.mode == "callers":
        import yaml
        try:
            verdicts = load(a.verdicts)
            if not isinstance(verdicts, list) or not all(isinstance(v, dict) for v in verdicts):
                raise ValueError("not a list of verdicts")
        except (OSError, ValueError) as err:
            print(f"::error::the callers' verdicts cannot be read ({err}): v7 does not move", file=sys.stderr)
            return 1
        conf_org = org.load(os.path.join(a.config, "org.yml"))
        with open(os.path.join(a.config, "repos.yml"), encoding="utf-8") as fh:
            conf = yaml.safe_load(fh) or {}
        owner = a.org or str(conf_org.get("org") or org.ORG)
        gate = callers_gate(verdicts, conf, org.test_repo(conf_org))
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
                fh.write(callers_summary(verdicts, gate, owner))
        print(json.dumps(gate))
        for name in gate["hold"]:
            print(f"::error::the callers of https://github.com/{owner}/{name} are behind the candidate: v7 does not move", file=sys.stderr)
        return 1 if gate["hold"] else 0
    if a.mode == "act":
        try:
            behind = json.loads(a.callers_behind) if a.callers_behind else []
        except ValueError:
            behind = []
        behind = [str(n) for n in behind] if isinstance(behind, list) else []
        d = act(load(a.plan), results_of(a.results), a.repo, lane_run=a.run, callers=a.callers, behind=behind,
                canaries=canaries_named(a.config), canary_commit=a.canary_commit)
        if d.get("canary_note") and os.environ.get("GITHUB_STEP_SUMMARY"):
            # #1445: who gets the release first, or that every repository
            # gets it at once.
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
                fh.write(f"\n{d['canary_note'][0].upper()}{d['canary_note'][1:]}.\n")
        missing = untriggered(open(a.results, encoding="utf-8").read() if a.results and os.path.exists(a.results) else "")
        if missing:
            # #843: a pair no scenario's runs triggered is named, and fails nothing.
            d["untriggered"] = missing
        print(json.dumps(d))
        if missing:
            print(f"::warning::Pairs no scenario triggered: {', '.join(missing)}", file=sys.stderr)
        for key in ("flaky", "quarantined"):
            if d.get(key):
                # stdout stays the JSON the workflow reads: the Flaky line
                # (#843) and the Quarantined line (#1178) go to the log as a
                # warning and to the lane's summary.
                print(f"::warning::{d[key]}", file=sys.stderr)
                if os.environ.get("GITHUB_STEP_SUMMARY"):
                    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
                        fh.write(f"\n{d[key]}\n")
        for w in d.get("warnings", []):
            print(f"::warning::{w}", file=sys.stderr)
        if d.get("error"):
            print(f"::error::{d['error']}", file=sys.stderr)
        return 1 if d.get("error") else 0
    if a.mode == "watch":
        conf = org.load()
        # #1178: the release, its previous one and the move's time from the
        # lane's lane-release artifact alone; its version must be a tag.
        p = watched_release(load(a.release), canaries_named(a.config))
        sh("git", "rev-parse", "--verify", "-q", f"refs/tags/{p['version']}^{{commit}}")
        # GH_READ_TOKEN reads every repository's runs; GH_TOKEN writes here.
        token = os.environ.get("GH_READ_TOKEN") or os.environ.get("GH_TOKEN", "")
        read_env = dict(os.environ, GH_TOKEN=token)

        def read(*argv, input=None):
            return sh(*argv, input=input, env=read_env)
        if a.stage != "all" and not a.state:
            print("::error::watch --stage canaries or repositories needs --state", file=sys.stderr)
            return 64
        if a.stage == "repositories":
            # #1445: what the canaries' step left: stopped there, nothing
            # more to watch; else `vN` moved at `moved_at`.
            state = load(a.state)
            if not isinstance(state, dict) or state.get("go") not in (True, False):
                print(f"::error::{a.state} says nothing of the canaries' watch: nothing is watched", file=sys.stderr)
                return 1
            if not state["go"]:
                print("The release stopped at the canaries: nothing more to watch.")
                return 0
            p = dict(p, moved_at=str(state.get("moved_at") or p["moved_at"]))
        elif p.get("stage") == "canary":
            # #1445: the canaries first; `vN` moves only once their runs
            # stayed green for org.yml `release.canary-watch-minutes`.
            stopped = canary_watch(p, a.repo, central, a.org or org.ORG, minutes=org.canary_watch_minutes(conf), every=a.every, read=read)
            if stopped:
                if a.state:
                    with open(a.state, "w", encoding="utf-8") as fh:
                        json.dump({"go": False}, fh)
                print(json.dumps({"stopped_at_canaries": True, "run": stopped.get("html_url", "")}))
                return 0
            p = dict(p, moved_at=now())
            if os.environ.get("GITHUB_STEP_SUMMARY"):
                with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
                    fh.write(f"\nThe canaries ({', '.join(p['canaries'])}) stayed green: {p['major']} moved to {p['version']} at {p['moved_at']}.\n")
        if a.stage == "canaries":
            with open(a.state, "w", encoding="utf-8") as fh:
                json.dump({"go": True, "moved_at": p["moved_at"]}, fh)
            return 0
        bad = watch(p, a.repo, central, a.org or org.ORG, a.property or str(conf.get("adopted-property") or "dx-adopted"), p["moved_at"],
                    minutes=a.minutes, every=a.every, read=read)
        if bad and bad.get("rolled_back") and p.get("stage") == "canary":
            # #1445: `vN` went back, so the canaries go back too.
            canary_back(p)
        print(json.dumps({"rolled_back": bool(bad and bad.get("rolled_back")), "run": (bad or {}).get("html_url", "")}))
        return 0
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
