#!/usr/bin/env python3
"""How the auto-merge merges a pull request (#1267): the merge method read
from GitHub, never left out, and the merge itself.

  merge-method.py method   the method for the base branch BASE_REF of
                           GITHUB_REPOSITORY, one line: `--squash`,
                           `--merge` or `--rebase`, `queue` where a merge
                           queue holds it; exit 1 with why when it cannot
                           be read (never a guess)
  merge-method.py merge    auto-merge turned on for pull request PR at
                           HEAD with BODY as its commit body:
                           `gh pr merge PR --auto [METHOD]
                           --match-head-commit HEAD --body BODY`
  merge-method.py decided  the decision merges pull request PR at HEAD, in
                           a repository at `decision-engine: table` (#2030):
                           `decision` = merge on its board, with what an
                           earlier decision wrote cleared, as `merge` does,
                           and no auto-merge: the table's own step,
                           `enqueue` (step_run.py), merges it once
                           everything at that head is green. Exit 1 when
                           the board could not be written
  merge-method.py person   a person merges pull request PR (#1282): prints
                           `A human merges this one: WHY.` and writes
                           `person_merges` = WHY at `person_merges_head` =
                           HEAD on its board, which the waiting view shows
                           on the maintainer instead of "checks running";
                           with DESCRIPTION_MISMATCH=true (the review said
                           the description does not match the code, #1318)
                           `description_mismatch_head` = HEAD too, which the
                           view shows as the autopilot's fix round, else it
                           is cleared; a write that fails only warns (exit 0)
  merge-method.py wait     the merge of pull request PR waits for a
                           required check still queued or in progress at
                           HEAD (#1623), or not created yet while another
                           run of it is going (#1968); WHY: G7's `waits
                           for a required check: ` reason. `check_wait` =
                           its names and `check_wait_head` = HEAD on its
                           board, with the decision pairs of a `wait` and
                           `person_merges` cleared; no merge, nobody asked;
                           the hourly sweep decides it again once that
                           head's checks are green
  merge-method.py rate-limited   the decision or the review of pull
                           request PR at HEAD was stopped by GitHub's API
                           rate limit (#1533): `rate_limited` = RESET (epoch
                           seconds), `rate_limited_head` = HEAD and
                           `rate_limited_job` = JOB (`decision` or `review`)
                           on its board, and nothing else; the hourly sweep
                           runs that job again once (autopilot.py
                           sweep_pr_rate_limited)
  merge-method.py --test   self-test, without the network

`merge`, `decided` and `person` read the pull request's board first (#1377): while
a round of the autopilot works on it (`round_running`) or one was lost and
not made up for (`lost_round`), as merge_hold reads them, or
when the board cannot be read (or was edited by hand), none turns
auto-merge on nor writes `person_merges`: each prints why, writes
`merge_held_head` = HEAD (the hourly sweep decides that head again once the
hold is over, autopilot.py decision_rerun) and exits 0.

The method, the first that applies:

  - the base branch's rules (repos/{repo}/rules/branches/{base}) have a
    `merge_queue` rule: the queue's own method holds (GitHub refuses one
    given beside it), so no flag is passed;
  - they have `pull_request` rules naming `allowed_merge_methods`: what
    all of them allow, squash first, then merge, then rebase;
  - otherwise the repository's settings (`allow_squash_merge`,
    `allow_merge_commit`, `allow_rebase_merge`), in the same order.

A read that fails, rules that allow nothing in common, or settings that
allow none or cannot be told: the method is unknown, with why.

A failure is written on the pull request's board (`merge_failed`, at
`merge_failed_head`, under the engine's commit `merge_failed_ref`, #1274)
and cleared once auto-merge turns on, with a person's merge (`person_merges`,
`person_merges_head`, #1282), a description that did not match
(`description_mismatch_head`, #1318) and a wait on a check (`check_wait`,
`check_wait_head`, #1623) an earlier decision wrote.

#1533: a decision that met GitHub's API rate limit is no decision. The
decide job puts scripts/gh-wait.sh first on its PATH, which notes a reset
past the job's time in DX_RATE_NOTE; while that note holds a reset,
`person` and `failed` write nothing on the board (no `person_merges`, no
`merge_failed`: a read the limit failed never turns into "a person merges
it" or "not accepted") and exit 1. `merge` and `person` clear the
`rate_limited*` keys with the board's other failure keys.

Every end of the decision (#1477) writes `decision` (`person`, `failed`,
`wait` (#1623), or `merge` once auto-merge is on), `decision_ref` (the engine's commit it
ended under, engine_ref) and `decision_head` (HEAD, #1855) on the board, in
the same write: the hourly sweep decides again, once per head and release, a
decision that asked a person under an engine older than the latest release,
or one that ran at a head the board records no outcome for (autopilot.py
decision_rerun).

Environment: GH_TOKEN, GITHUB_REPOSITORY (owner/name), BASE_REF (the base
branch's name), PR, HEAD, BODY, WHY (person: why a person merges it),
DESCRIPTION_MISMATCH (person: `true` when the review said the description
does not match the code).
"""
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ORDER = ("squash", "merge", "rebase")
SETTING = {"squash": "allow_squash_merge", "merge": "allow_merge_commit", "rebase": "allow_rebase_merge"}
QUEUE = "queue"


def first_line(text, limit=200):
    """One line of `text`, cut to `limit` characters. Pure."""
    line = next((l.strip() for l in (text or "").splitlines() if l.strip()), "")
    return line if len(line) <= limit else line[:limit - 1] + "…"


def choose(rules, settings):
    """(method, why): method one of ORDER or QUEUE, or None with why when
    it cannot be told. `rules` the base branch's rules (a list of dicts),
    `settings` the repository's (a dict, or None when not read). Pure."""
    rules = [r for r in rules or [] if isinstance(r, dict)]
    if any(r.get("type") == "merge_queue" for r in rules):
        return QUEUE, "the base branch has a merge queue"
    allowed = None
    for r in rules:
        if r.get("type") != "pull_request":
            continue
        methods = (r.get("parameters") or {}).get("allowed_merge_methods")
        if not isinstance(methods, list):
            continue
        these = {str(m) for m in methods}
        allowed = these if allowed is None else allowed & these
    if allowed is not None:
        for m in ORDER:
            if m in allowed:
                return m, "the base branch's rules allow it"
        return None, "the base branch's rules allow no merge method in common"
    if not isinstance(settings, dict):
        return None, "the repository's settings could not be read"
    told = [settings.get(SETTING[m]) for m in ORDER]
    if all(v is None for v in told):
        return None, "the repository's settings do not say which merge methods they allow"
    for m in ORDER:
        if settings.get(SETTING[m]) is True:
            return m, "the repository's settings allow it"
    return None, "the repository's settings allow no merge method"


def gh(*args):
    """(returncode, stdout, stderr) of `gh` with those arguments."""
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def method(repo, base):
    """(method, why) for the base branch `base` of `repo`, read from
    GitHub; method None when it cannot be told."""
    if not repo or not base:
        return None, "the repository or its base branch is not known"
    rc, out, err = gh("api", f"repos/{repo}/rules/branches/{urllib.parse.quote(base, safe='')}?per_page=100", "--paginate", "--jq", ".[]")
    if rc != 0:
        return None, f"the base branch's rules could not be read ({first_line(err) or f'gh exit {rc}'})"
    try:
        rules = [json.loads(l) for l in out.splitlines() if l.strip()]
    except ValueError:
        return None, "the base branch's rules could not be read (not JSON)"
    found, why = choose(rules, {})
    if found or any(r.get("type") == "pull_request" and isinstance((r.get("parameters") or {}).get("allowed_merge_methods"), list)
                    for r in rules if isinstance(r, dict)):
        return found, why
    rc, out, err = gh("api", f"repos/{repo}")
    if rc != 0:
        return None, f"the repository's settings could not be read ({first_line(err) or f'gh exit {rc}'})"
    try:
        settings = json.loads(out)
    except ValueError:
        return None, "the repository's settings could not be read (not JSON)"
    return choose(rules, settings)


def merge_argv(pr, repo, found, head, body):
    """gh's arguments to turn auto-merge on. Pure."""
    flag = [] if found == QUEUE else [f"--{found}"]
    return ["pr", "merge", str(pr), "--repo", repo, "--auto", *flag, "--match-head-commit", head, "--body", body]


def board(repo, pr, *pairs):
    """`receipts.py state set` on the pull request's board (as
    autopilot.set_board does): (ok, what it said)."""
    env = dict(os.environ, GITHUB_REPOSITORY=repo, NUMBER=str(pr), ITEM="pr")
    env.pop("BODY", None)  # BODY here is the merge's body, not an issue's file
    r = subprocess.run([sys.executable, os.path.join(HERE, "receipts.py"), "state", "set", *pairs], env=env, capture_output=True, text=True)
    return r.returncode == 0, first_line(r.stderr or r.stdout)


def engine_ref():
    """The commit of DiluxOne/.github these scripts were checked out at
    (#1274), "" when it cannot be told."""
    r = subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def decision_pairs(outcome, head):
    """The board's pairs of how the merge decision ended (#1477): `decision`
    = OUTCOME (person, failed, wait or merge), `decision_ref` = the engine's
    commit it ended under (engine_ref, "" when it cannot be told), which
    the hourly sweep compares with the latest release, and `decision_head`
    = HEAD, the head it decided (#1855): a `merge` leaves no other key that
    names it, and a head with no outcome is decided again."""
    return f"decision={json.dumps(outcome)}", f"decision_ref={json.dumps(engine_ref())}", f"decision_head={json.dumps(head)}"


# #1533: the board's keys of a job GitHub's API rate limit stopped.
RATE_KEYS = ("rate_limited", "rate_limited_head", "rate_limited_job", "rate_limited_rerun")
RATE_JOBS = ("decision", "review")


def rate_reset(path=None):
    """The reset (epoch seconds) scripts/gh-wait.sh noted in DX_RATE_NOTE
    (#1533) when a call of this job met GitHub's API rate limit past the
    job's time, kept to its first 12 digits; 0 when there is none."""
    path = os.environ.get("DX_RATE_NOTE", "") if path is None else path
    if not path:
        return 0
    try:
        with open(path) as f:
            digits = re.sub(r"[^0-9]", "", f.read())[:12]
    except OSError:
        return 0
    return int(digits) if digits else 0


def rate_held(pr):
    """Whether this job met the rate limit (rate_reset): then the decision
    says so and writes nothing. Pure but for the note."""
    reset = rate_reset()
    if not reset:
        return False
    when = datetime.datetime.fromtimestamp(reset, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"::warning::#{pr}: GitHub's API rate limit stopped this decision (it resets at {when}): nothing is written, "
          "nobody is asked; the board gets the reset once it passed, and the hourly sweep decides it again (#1533).")
    return True


def rate_limited(repo, pr, head, reset, job):
    """`rate_limited` = RESET, `rate_limited_head` = HEAD and
    `rate_limited_job` = JOB on the pull request's board (#1533), and
    nothing else. Exit 1 when RESET is not a number of 12 digits at most,
    JOB is not one of RATE_JOBS, or the write fails."""
    reset = str(reset or "").strip()
    if not re.fullmatch(r"[0-9]{1,12}", reset) or int(reset) <= 0 or job not in RATE_JOBS or not pr:
        print(f"::error::rate-limited needs PR, RESET (epoch seconds) and JOB ({' or '.join(RATE_JOBS)}); got [{pr}] [{reset}] [{job}].")
        return 1
    ok, said = board(repo, pr, f"rate_limited={int(reset)}", f"rate_limited_head={json.dumps(head)}", f"rate_limited_job={json.dumps(job)}")
    if not ok:
        print(f"::error::#{pr}'s board could not be written ({said}).")
        return 1
    print(f"#{pr}: its {job} was stopped by GitHub's API rate limit; the hourly sweep runs it again once (#1533).")
    return 0


def failed(repo, pr, head, text):
    """`merge_failed` = text at `head` on the pull request's board, which
    the waiting view reads (waiting.py blocker), with the engine it failed
    under (`merge_failed_ref`, #1274: the hourly sweep decides it again
    once a newer release is out); exit 1 either way. Under the rate limit
    (#1533, rate_held) nothing is written."""
    if rate_held(pr):
        return 1
    ok, said = board(repo, pr, f"merge_failed={json.dumps(text)}", f"merge_failed_head={json.dumps(head)}",
                     f"merge_failed_ref={json.dumps(engine_ref())}", *decision_pairs("failed", head))
    if not ok:
        print(f"::error::#{pr}'s board could not be written ({said}): {text}")
    return 1


# #1377: how long a round's `round_running` on a pull request's board holds
# its merge: the timeouts of the jobs a round runs through (prep 15, the
# work 135, apply-and-end 30 minutes, autopilot.yml). A run that died
# before its end clears nothing, so its hold lapses then.
ROUND_HOLD_MINUTES = 180


def _when(text):
    try:
        return datetime.datetime.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def merge_hold(board, now_at):
    """Why the merge of a pull request waits (#1377), "" when it does not:
    a round of the autopilot under way on it (`round_running`, younger
    than ROUND_HOLD_MINUTES at `now_at`, a datetime; one whose time cannot
    be read holds), or a round that was lost and not made up for
    (`lost_round`). Pure."""
    board = board if isinstance(board, dict) else {}
    lost = board.get("lost_round")
    if lost:
        url = lost.get("url") if isinstance(lost, dict) else ""
        return f"a round of the autopilot was lost ({url or 'its run'}) and is not made up for yet"
    run = board.get("round_running")
    if run:
        url = run.get("url") if isinstance(run, dict) else ""
        started = _when(run.get("at")) if isinstance(run, dict) else None
        if started is None or now_at - started < datetime.timedelta(minutes=ROUND_HOLD_MINUTES):
            return f"a round of the autopilot is under way on it ({url or 'its run'})"
    return ""


def refusal_round_ran(board, head, now_at):
    """Whether the fix round G7's refusal at `head` asked for ran (#2081),
    from the pull request's board, for a round that leaves `rounds` as it
    was (a continue is a run): a round started since the ask
    (`round_started` is no longer what `refusal_fix_started` kept of it),
    none is under way or lost and not made up for (merge_hold at `now_at`),
    and its end did not send it back for another at this head
    (`silent_retry`). A board with no `refusal_fix_started`, asked before
    that key was written, cannot say: False. Pure."""
    board = board if isinstance(board, dict) else {}
    kept, started = board.get("refusal_fix_started"), board.get("round_started")
    if not isinstance(kept, str) or not started or started == kept:
        return False
    return not merge_hold(board, now_at) and not (head and board.get("silent_retry") == head)


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def read_board(repo, pr):
    """(state, ok) of the pull request's board, as receipts.py reads it;
    ok False when it cannot be read or was edited by hand (#802)."""
    env = dict(os.environ, GITHUB_REPOSITORY=repo, NUMBER=str(pr), ITEM="pr")
    env.pop("BODY", None)
    r = subprocess.run([sys.executable, os.path.join(HERE, "receipts.py"), "state", "get"], env=env, capture_output=True, text=True)
    if r.returncode != 0:
        return None, False
    try:
        state = json.loads(r.stdout or "{}")
    except ValueError:
        return None, False
    return (state, True) if isinstance(state, dict) else (None, False)


def held(repo, pr, head):
    """Why the merge of pull request PR waits (#1377), "" when it does not:
    merge_hold on its board; a board that cannot be read holds it
    (fails closed). When held, `merge_held_head` = head on the board (a
    write that fails only warns)."""
    if not repo or not pr:
        return ""
    state, ok = read_board(repo, pr)
    why = merge_hold(state, now()) if ok else "its board could not be read"
    if why:
        done, said = board(repo, pr, f"merge_held_head={json.dumps(head)}", "decision_rerun_head=")
        if not done:
            print(f"::warning::#{pr}'s board could not note the held merge ({said}).")
    return why


# What an earlier decision left on the board, off once one merges.
CLEARED = ("merge_failed=", "merge_failed_head=", "merge_failed_ref=", "person_merges=", "person_merges_head=", "description_mismatch_head=",
           "merge_held_head=", "check_wait=", "check_wait_head=", *(f"{k}=" for k in RATE_KEYS))


def decided(repo, pr, head):
    """The decision merges pull request PR at HEAD, and the table's own step
    does it (#2030): how it ended on the board, and nothing turned on. Under
    a round (#1377) it is not decided, as `merge` is not."""
    wait_for = held(repo, pr, head)
    if wait_for:
        print(f"#{pr}: it is not decided yet: {wait_for} (#1377).")
        return 0
    ok, said = board(repo, pr, *(CLEARED if board_has_failure(repo, pr) else ()), *decision_pairs("merge", head))
    print(f"#{pr}: its merge is decided at {head}." if ok else f"::error::#{pr}'s board could not record the decision ({said}): nothing merges it until it does.")
    return 0 if ok else 1


def merge():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    pr, head, body = os.environ.get("PR", ""), os.environ.get("HEAD", ""), os.environ.get("BODY", "")
    wait = held(repo, pr, head)
    if wait:
        print(f"#{pr}: auto-merge is not turned on: {wait}. Its next head, or the sweep once that is over, decides it again (#1377).")
        return 0
    found, why = method(repo, os.environ.get("BASE_REF", ""))
    if not found:
        # Never `gh pr merge` without a method: outside a terminal it
        # always fails. A person decides, and the board says why.
        print(f"::error::#{pr}: the merge method could not be read ({why}); auto-merge is not turned on, a person merges it.")
        return failed(repo, pr, head, f"the merge waits on a person: the merge method could not be read ({why})")
    rc, out, err = gh(*merge_argv(pr, repo, found, head, body))
    if rc != 0:
        text = f"the merge failed: {first_line(err or out) or f'gh exit {rc}'}"
        print(f"::error::#{pr}: {text}")
        return failed(repo, pr, head, text)
    print(f"#{pr}: auto-merge on ({'the merge queue' if found == QUEUE else '--' + found}: {why}).")
    # #1477: how the decision ended, under which engine, written every
    # time; a failure, or a person's merge, an earlier run wrote is cleared
    # in the same write when the board holds one. A write that fails only
    # warns: the merge is on, and waiting.py reads either at its own head only.
    clear = CLEARED if board_has_failure(repo, pr) else ()
    ok, said = board(repo, pr, *clear, *decision_pairs("merge", head))
    # #1546: the stop on G7 the hourly sweep asked again no longer holds.
    if (read_board(repo, pr)[0] or {}).get("stop_redecide_ref"):
        stop_clear(repo, pr)
    if not ok:
        print(f"::warning::#{pr}'s board could not record the decision{' or clear its earlier merge failure' if clear else ''} ({said}).")
    return 0


def stop_clear(repo, pr):
    """`autopilot.py stop-clear g7` (#1546), its output printed: a failure
    only warns, the merge is on."""
    r = subprocess.run([sys.executable, os.path.join(HERE, "autopilot.py"), "stop-clear", "g7"],
                       env=dict(os.environ, GITHUB_REPOSITORY=repo, PR=str(pr)), capture_output=True, text=True)
    print((r.stdout or r.stderr).strip()[:300])


def board_has_failure(repo, pr):
    """Whether the pull request's board holds `merge_failed` or
    `person_merges` (#1282); a board that cannot be read counts as holding
    it, so the clear is tried."""
    env = dict(os.environ, GITHUB_REPOSITORY=repo, NUMBER=str(pr), ITEM="pr")
    env.pop("BODY", None)
    for key in ("merge_failed", "person_merges", "description_mismatch_head", "merge_held_head", "rate_limited", "check_wait"):
        r = subprocess.run([sys.executable, os.path.join(HERE, "receipts.py"), "state", "get", key], env=env, capture_output=True, text=True)
        if r.returncode != 0 or r.stdout.strip() not in ("", "null"):
            return True
    return False


def person(repo, pr, head, why):
    """A person merges it (#1282): the decision's line, and `person_merges`
    = why at `person_merges_head` = head on the pull request's board, which
    the waiting view reads (waiting.py blocker). A write that fails only
    warns: the decision stands. Exit 0. Under the rate limit (#1533,
    rate_held) nothing is written, and exit 1. The reason is one line, cut at
    300 characters, but one made only of required checks still pending or
    that did not run (#2075), which the sweep reads back whole
    (autopilot.py check_wait_names)."""
    whole = first_line(why, len(why or ""))
    why = (whole if pending_names(whole, not_run=True) else first_line(why, 300)) or "the decision gave no reason"
    if rate_held(pr):
        return 1
    # #1377: nobody is asked to merge it while a round works on it, or a
    # lost one is not made up for: its next head is decided again.
    wait = held(repo, pr, head)
    if wait:
        print(f"#{pr}: nobody is asked to merge it yet: {wait}. Its next head, or the sweep once that is over, decides it again (#1377).")
        return 0
    print(f"A human merges this one: {why}.")
    # #1318: the review's "the description does not match the code", at
    # this head: the autopilot's own pull request gets a round that
    # corrects it (waiting.py). Anything else clears an earlier one.
    mismatch = json.dumps(head) if os.environ.get("DESCRIPTION_MISMATCH") == "true" else ""
    # #1391 C7: the policy it was decided under, so the sweep decides it
    # again once a release changes that policy.
    # #1477: and the engine that decided, so the sweep decides it again
    # once a newer release is out.
    ok, said = board(repo, pr, f"person_merges={json.dumps(why)}", f"person_merges_head={json.dumps(head)}", f"description_mismatch_head={mismatch}",
                     f"person_merges_policy={json.dumps(policy_digest())}", *decision_pairs("person", head), *(f"{k}=" for k in RATE_KEYS))
    if not ok:
        print(f"::warning::#{pr}'s board could not be written ({said}); it may still say it waits on the checks.")
    return 0


# #1623: G7's reason when all a product's pull request misses is a required
# check still queued or in progress at its head, or not created yet while
# another run of it is going (#1968): a wait on that check, never a person's
# merge.
CHECK_WAIT = "waits for a required check: "
PENDING_PART = re.compile(r"(?:.*?: )?`([^`]+)` is pending(?: at \S+)?(?:: each criterion's test must fail at the base and pass at the head)?")
# #1873: a required check GitHub had not created yet (a job with `needs`)
# is read by G7 as "did not run"; the sweep counts it with the pending ones,
# and so does G7 while another run of the head is going (#1968).
NOT_RUN_PART = re.compile(r"(?:.*?: )?`([^`]+)` did not run(?: at \S+)?(?:: each criterion's test must fail at the base and pass at the head)?")
# #1968: the same said of "Test first" when it is the check that runs a
# criterion's test (autopilot.py check_problem names the test first): the
# check's name, and never one that concluded.
TEST_NOT_RUN_PART = re.compile(r"(?:.*?: )?`[^`]+` did not pass in `([^`]+)` \(did not run(?: at \S+)?\)")


def pending_names(why, not_run=False):
    """The check names of a G7 reason (#1623) made only of "`<name>` is
    pending at …" parts (G6's ` (G6)` suffix and the `evidence missing: `
    prefix stripped; "<id>: `<name>` is pending …" and "…: `<name>` is
    pending …" too), in order and once each; None when any part says
    anything else (failed, skipped, did not run, not a required check, a
    second review missing…) or there is none. With NOT_RUN (#1873, the
    sweep's check_wait_due; #1968, G7 while another run of the head is
    going), a "`<name>` did not run …" part counts too: a check GitHub had
    not created yet; so does "`<test>` did not pass in `<name>` (did not
    run …)", for the check, never the test. Pure."""
    text = str(why or "").strip()
    if text.endswith(" (G6)"):
        text = text[:-len(" (G6)")]
    if text.startswith("evidence missing: "):
        text = text[len("evidence missing: "):]
    names = []
    reads = (PENDING_PART, NOT_RUN_PART, TEST_NOT_RUN_PART) if not_run else (PENDING_PART,)
    for part in text.split("; "):
        m = next((m for m in (r.fullmatch(part.strip()) for r in reads) if m), None)
        if not m:
            return None
        names.append(m.group(1))
    return list(dict.fromkeys(names)) or None


def not_created(rollup, names):
    """Those of the check NAMES with no check run in ROLLUP, the head's
    checks as the caller already read them (its `contexts`, #1968): GitHub
    has not created them yet. [] when they were not read, or not every one:
    nothing is known to be missing. Pure: this script reads no checks."""
    contexts = (rollup if isinstance(rollup, dict) else {}).get("contexts")
    if not isinstance(contexts, dict) or "nodes" not in contexts or (contexts.get("pageInfo") or {}).get("hasNextPage"):
        return []
    there = {c.get("name") for c in contexts["nodes"] or [] if isinstance(c, dict)}
    return [n for n in names if n not in there]


def wait(repo, pr, head, why):
    """The merge of pull request PR waits for a required check still
    queued or in progress at HEAD, or not created yet while another run of
    it is going (#1623, #1968): `check_wait` = its names (read from WHY,
    G7's CHECK_WAIT reason) at `check_wait_head` = HEAD on its board, with
    the decision pairs of a `wait`, and any `person_merges` an earlier
    decision wrote cleared. It enables no merge and mentions
    nobody; the hourly sweep decides it again once that head's checks are
    green (autopilot.py decision_rerun). A write that fails only warns.
    Exit 0; under the rate limit (#1533) nothing is written, and exit 1."""
    text = str(why or "")
    body = text[len(CHECK_WAIT):] if text.startswith(CHECK_WAIT) else text
    names = re.findall(r"`([^`]+)`", body.rsplit(" at ", 1)[0]) or ["a required check"]
    if rate_held(pr):
        return 1
    shown = ", ".join(f"`{n}`" for n in names)
    print(f"The merge waits for {shown} at {head}: the hourly sweep decides it again once it finishes.")
    ok, said = board(repo, pr, f"check_wait={json.dumps(names)}", f"check_wait_head={json.dumps(head)}", "person_merges=", "person_merges_head=",
                     *decision_pairs("wait", head))
    if not ok:
        print(f"::warning::#{pr}'s board could not be written ({said}); it may still say it waits on the checks.")
    return 0


def policy_digest():
    """autopilot.verdict_digest of this checkout (#1391 C7); "" when it
    cannot be read, which the sweep reads as an older policy."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("autopilot_digest", os.path.join(HERE, "autopilot.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.verdict_digest()
    except Exception as err:  # noqa: BLE001  a digest missing only re-decides it once more
        print(f"::warning::The policy's digest could not be read ({str(err)[:200]}).")
        return ""


def self_test():
    failed = 0

    def check(name, got, want):
        nonlocal failed
        if got == want:
            print(f"ok   {name}")
        else:
            print(f"FAIL {name}: got {got!r}, want {want!r}")
            failed = 1

    def offline(*args):
        raise AssertionError(f"the self-test called gh {' '.join(args[:2])}")
    globals()["gh"] = offline
    pr_rule = lambda *m: {"type": "pull_request", "parameters": {"allowed_merge_methods": list(m)}}  # noqa: E731
    check("a merge queue holds the method", choose([{"type": "merge_queue"}, pr_rule("squash")], None)[0], QUEUE)
    check("a ruleset that allows only squash: squash", choose([pr_rule("squash")], None)[0], "squash")
    check("a ruleset that allows only rebase: rebase", choose([pr_rule("rebase")], None)[0], "rebase")
    check("squash first when it is allowed", choose([pr_rule("merge", "squash", "rebase")], None)[0], "squash")
    check("several rulesets: what all allow", choose([pr_rule("squash", "merge"), pr_rule("merge")], None)[0], "merge")
    check("rulesets with nothing in common: unknown", choose([pr_rule("squash"), pr_rule("rebase")], None)[0], None)
    check("a pull_request rule without methods: the settings", choose([{"type": "pull_request", "parameters": {}}],
                                                                     {"allow_squash_merge": False, "allow_merge_commit": True})[0], "merge")
    check("no rule, settings squash first", choose([], {"allow_squash_merge": True, "allow_merge_commit": True})[0], "squash")
    check("no rule, settings unread: unknown", choose([], None)[0], None)
    check("no rule, settings that say nothing: unknown", choose([], {"name": "r"})[0], None)
    check("no rule, settings that allow none: unknown",
          choose([], {"allow_squash_merge": False, "allow_merge_commit": False, "allow_rebase_merge": False})[0], None)
    check("the queue passes no flag", merge_argv(12, "o/r", QUEUE, "abc", "b"),
          ["pr", "merge", "12", "--repo", "o/r", "--auto", "--match-head-commit", "abc", "--body", "b"])
    check("squash passes --squash", merge_argv(12, "o/r", "squash", "abc", "b")[6], "--squash")
    check("no base branch: unknown, nothing read", method("o/r", "")[0], None)
    check("#1274 the engine's commit, or nothing", bool(re.fullmatch(r"([0-9a-f]{40})?", engine_ref())), True)
    said = []
    globals()["board"] = lambda repo, pr, *pairs: (said.append(pairs), (True, ""))[1]
    globals()["read_board"] = lambda repo, pr: ({}, True)
    check("#1282 person writes why at the head", (person("o/r", 8, "abc", "risk is high\nmore"), said),
          (0, [('person_merges="risk is high"', 'person_merges_head="abc"', "description_mismatch_head=", f"person_merges_policy={json.dumps(policy_digest())}", *decision_pairs("person", "abc"),
                *(f"{k}=" for k in RATE_KEYS))]))
    said.clear()
    waits = "; ".join(f"C{i}: `checks / unit` is pending at {'a' * 40}" for i in range(1, 9)) + " (G6)"
    person("o/r", 8, "abc", waits + "\nmore")
    person("o/r", 8, "abc", waits.replace("is pending", "concluded failure"))
    check("#2075 a reason made only of check waits is kept whole, any other is cut at 300",
          [json.loads(pairs[0].partition("=")[2]) for pairs in said], [waits, waits.replace("is pending", "concluded failure")[:299] + "…"])
    said.clear()
    os.environ["DESCRIPTION_MISMATCH"] = "true"
    try:
        person("o/r", 8, "abc", "the description does not match the code")
    finally:
        os.environ.pop("DESCRIPTION_MISMATCH")
    check("#1318 a mismatch writes its head too", said[0][2], 'description_mismatch_head="abc"')
    check("#1477, #1855 person names the decision, its engine and its head", said[0][-3 - len(RATE_KEYS):len(said[0]) - len(RATE_KEYS)],
          ('decision="person"', f"decision_ref={json.dumps(engine_ref())}", 'decision_head="abc"'))
    said.clear()
    globals()["failed"]("o/r", 8, "abc", "x")
    check("#1855 a failed merge names its head", said[0][-3:], ('decision="failed"', f"decision_ref={json.dumps(engine_ref())}", 'decision_head="abc"'))
    said.clear()
    globals()["board_has_failure"] = lambda repo, pr: True
    check("#2030 decided writes the decision, clears an earlier one's and turns nothing on", (decided("o/r", 8, "abc"), said),
          (0, [(*CLEARED, *decision_pairs("merge", "abc"))]))
    check("an error cut to one line", first_line("\n  first\nsecond", 4), "fir…")
    # #1623: only pending checks are a wait, named; anything else is not.
    check("#1623 pending parts give their checks", pending_names("C1: `a` is pending at h; C2: `b` is pending at h (G6)"), ["a", "b"])
    check("#1623 a failed part is no wait", pending_names("C1: `a` is pending at h; C2: `b` concluded failure at h (G6)"), None)
    check("#1873 a did-not-run part is no wait by default", pending_names("C1: `a` is pending at h; C2: `b` did not run at h (G6)"), None)
    check("#1873 with not_run, a did-not-run part counts", pending_names("C1: `a` is pending at h; C2: `b` did not run at h (G6)", not_run=True), ["a", "b"])
    check("#1873 with not_run, Test first's did-not-run reason counts",
          pending_names("evidence missing: `test-first / Test first` did not run at h: each criterion's test must fail at the base and pass at the head", not_run=True),
          ["test-first / Test first"])
    check("#1968 with not_run, a test's Test first that did not run counts, named by its check; one that concluded does not",
          [pending_names(f"C1: `tests/t.py` did not pass in `test-first / Test first` ({said} at h) (G6)", not_run=True) for said in ("did not run", "concluded failure")],
          [["test-first / Test first"], None])
    rolled = lambda more=False: {"contexts": {"pageInfo": {"hasNextPage": more}, "nodes": [{"name": "a"}, {"context": "b"}]}}  # noqa: E731
    check("#1968 not_created: the names with no check run, none when not every check was read",
          [not_created(r, ["a", "b"]) for r in (rolled(), rolled(more=True), {}, None)], [["b"], [], [], []])
    check("#1873 with not_run, a failed part is still no wait", pending_names("C1: `a` did not run at h; C2: `b` concluded failure at h (G6)", not_run=True), None)
    said.clear()
    check("#1623 wait names the checks, clears a person's merge, asks nobody",
          (wait("o/r", 8, "abc", f"{CHECK_WAIT}`a`, `b` at abc"), said[0][:4], said[0][-3], said[0][-1]),
          (0, ('check_wait=["a", "b"]', 'check_wait_head="abc"', "person_merges=", "person_merges_head="), 'decision="wait"', 'decision_head="abc"'))
    # #1377: a round under way holds both the merge and the ask.
    said.clear()
    globals()["read_board"] = lambda repo, pr: ({"round_running": {"url": "u", "at": now().strftime("%Y-%m-%dT%H:%M:%SZ")}}, True)
    check("#1377 a round under way: nobody asked, the head noted", (person("o/r", 8, "abc", "risk"), said),
          (0, [('merge_held_head="abc"', "decision_rerun_head=")]))
    globals()["read_board"] = lambda repo, pr: (None, False)
    check("#1377 an unread board holds", bool(held("o/r", 8, "abc")), True)
    globals()["read_board"] = lambda repo, pr: ({}, True)
    check("#1377 nothing on the board: no hold", held("o/r", 8, "abc"), "")
    check("#1377 a lost round not made up for holds, whatever its age; a dead round's hold lapses",
          (bool(merge_hold({"lost_round": {"url": "u", "count": 1}}, now())),
           merge_hold({"round_running": {"at": "2026-01-01T00:00:00Z"}}, now())), (True, ""))
    # #2081: the round a refusal asked for ran, with no push.
    ran = {"refusal_fix_started": "", "round_started": "2026-12-19T08:00:00Z"}
    under = {"round_running": {"at": now().strftime("%Y-%m-%dT%H:%M:%SZ")}}
    for what, board_, want in (("started since the ask and over", ran, True),
                               ("started since an ask that kept an earlier round", dict(ran, refusal_fix_started="2026-12-18T08:00:00Z"), True),
                               ("none started", {"refusal_fix_started": ""}, False),
                               ("the last one started before the ask", dict(ran, refusal_fix_started=ran["round_started"]), False),
                               ("under way", dict(ran, **under), False), ("lost", dict(ran, lost_round={"count": 1}), False),
                               ("a silent end sent back at this head", dict(ran, silent_retry="abc"), False),
                               ("a silent end sent back at an older head", dict(ran, silent_retry="old"), True),
                               ("asked before the key was written", {"round_started": ran["round_started"]}, False), ("no board", None, False)):
        check(f"#2081 the refusal's round, {what}", refusal_round_ran(board_, "abc", now()), want)
    # #1533: a decision the rate limit stopped writes nothing.
    import tempfile
    with tempfile.NamedTemporaryFile("w", delete=False) as f:
        f.write("1900000000\n")
    os.environ["DX_RATE_NOTE"] = f.name
    try:
        said.clear()
        check("#1533 under the rate limit: person and failed write nothing, exit 1",
              (person("o/r", 8, "abc", "risk"), globals()["failed"]("o/r", 8, "abc", "x"), said), (1, 1, []))
    finally:
        os.environ.pop("DX_RATE_NOTE")
        os.unlink(f.name)
    check("#1533 rate-limited writes the reset, the head and the job", (rate_limited("o/r", 8, "abc", "1900000000", "review"), said[-1:]),
          (0, [("rate_limited=1900000000", 'rate_limited_head="abc"', 'rate_limited_job="review"')]))
    check("#1533 rate-limited refuses a reset that is no number", rate_limited("o/r", 8, "abc", "9" * 13, "review"), 1)
    return failed


def main(argv):
    mode = argv[0] if argv else ""
    if mode == "--test":
        return self_test()
    if mode == "method":
        found, why = method(os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("BASE_REF", ""))
        if not found:
            print(why, file=sys.stderr)
            return 1
        print(found if found == QUEUE else f"--{found}")
        return 0
    if mode == "merge":
        return merge()
    if mode == "decided":
        return decided(os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("PR", ""), os.environ.get("HEAD", ""))
    if mode == "person":
        return person(os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("PR", ""), os.environ.get("HEAD", ""), os.environ.get("WHY", ""))
    if mode == "wait":
        return wait(os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("PR", ""), os.environ.get("HEAD", ""), os.environ.get("WHY", ""))
    if mode == "rate-limited":
        return rate_limited(os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("PR", ""), os.environ.get("HEAD", ""),
                            os.environ.get("RESET", ""), os.environ.get("JOB", ""))
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
