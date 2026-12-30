#!/usr/bin/env bash
# dx-gh-wait: the marker by which this wrapper finds the real gh, not itself.
#
# gh, waiting on GitHub's API rate limit (#925). The organisation's App has a
# fixed number of calls an hour; on a busy day it runs out, and a run that
# failed on "API rate limit already exceeded for installation ID …" stopped
# its issue or pull request until a person re-ran it. Every job of
# autopilot.yml, claude-review.yml, review-reply.yml and release-lane.yml,
# autopilot-sweep.yml's `sweep` (#1177), the engine jobs that loop over
# pull requests or issues (#1437), and auto-merge.yml's `decide` and the
# `rate-limited` jobs of auto-merge.yml and claude-review.yml (#1533),
# and the claims' and the boards' jobs that write (issue-claim.yml,
# waiting-update.yml, #1588), and issue-triage.yml's `triage` and
# issue-repro.yml's `write` and `report` (#1631),
# installs this as the `gh` first on its PATH (`--install`), so the bash
# steps and the Python scripts' gh calls all go through it:
#
#   gh-wait.sh <gh's arguments>   runs the real gh (the next `gh` on PATH
#       that is not this wrapper). On GitHub's rate-limit answer (the
#       primary limit: "API rate limit (already) exceeded"; a secondary one:
#       "secondary rate limit", "abuse detection", HTTP 429), it reads
#       `gh api rate_limit` (a call the limit does not count), sleeps until
#       the reset of the exhausted resource plus DX_RATE_SLACK seconds (5),
#       and runs the same command again, its stdin replayed when it reads
#       one (an argument `-`, `…=-` or `…@-`). A secondary limit, or no
#       reset given, backs off DX_RATE_BACKOFF seconds (60), then twice
#       that, and so on. GitHub's 502, 503 or 504 (#1437: "HTTP 50x" in
#       gh's stderr, or in its JSON `message`) is tried again after
#       DX_SERVER_BACKOFF seconds (5), doubled at each try, at most
#       DX_SERVER_TRIES tries (4), never past DX_RATE_DEADLINE, its stdin
#       replayed; then it prints `::error::GitHub answered HTTP <status> to
#       \`gh <a> <b>…\` for <n> tries over <s> s: given up` and gh's own
#       stderr, and exits with gh's status: no DX_RATE_NOTE, but in a job
#       that sets DX_SERVER_NOTE=1 (#1533: the review of claude-review.yml
#       and the decision of auto-merge.yml), where an outage ends as the
#       rate limit does: now plus DX_SERVER_LATER seconds (300) is noted
#       in DX_RATE_NOTE as the reset, so no person is asked and the hourly
#       sweep runs the job again once. Only a read is tried again on a 5xx (`only_reads`): a 502
#       or 504 on a write may come after GitHub did it, so a write's 5xx is
#       gh's own, at once, unless DX_SERVER_RETRY_WRITES=1 says the
#       caller's write is idempotent. Any other answer is gh's own, at once.
#       The wait is bounded by DX_RATE_DEADLINE (epoch seconds; the job's
#       end less 3 minutes, written by --install; an hour from the first
#       limit when unset): a reset after it is not waited for: it prints
#       `::error::GitHub's API rate limit for the App resets at <time>,
#       after this job's time: left for the next run`, writes the reset
#       (epoch seconds, the latest one) to DX_RATE_NOTE, and exits 1. It
#       calls no API to note it: the limit is spent then. The job reads the
#       note into its outputs, and a later job writes `rate_limited=<reset>`
#       on the issue's board once the reset passed (autopilot.yml
#       `rate-limited`, `--until`), so the hourly sweep continues the issue;
#       on a pull request's (#1533: the merge decision or the review, the
#       `rate-limited` jobs of auto-merge.yml and claude-review.yml), so the
#       hourly sweep runs that job again once.
#       #1630 C6: each call runs under GH_DEBUG=api (unless the caller
#       set GH_DEBUG: then nothing of it is read or changed); its debug
#       lines (from gh's `* Request at` to its `* Request took`, and its
#       `[cmd …]` lines) never reach the output, and gh's own stderr is
#       forwarded byte for byte (split_debug). A call refused for a rate
#       limit logs one line, `gh: refused by GitHub's rate limit:
#       resource=…, limit=…, remaining=…, reset=… (<iso>)`, from the
#       X-Ratelimit-* headers of the refused answer (403 or 429), each value
#       `?` unless it is a word: never a header, a body or a token.
#   gh-wait.sh --until RESET      sleeps until RESET (epoch seconds) plus
#       DX_RATE_SLACK, at most DX_RATE_UNTIL_MAX seconds (4500): the job
#       that writes the board waits there for a fresh limit. A RESET that is
#       not a number is an error.
#       Each call it runs is counted in DX_RATE_STATE (#1200), and before
#       the first one with each token it reads `gh api rate_limit` (free)
#       as that token's start, kept under a digest of the token.
#   gh-wait.sh --note-limited FILE...   for a job whose model's action was
#       itself cut by the limit (#1981), where no call of this wrapper
#       failed: reads each execution file as data (a JSON list of events, or
#       one per line). When a `result` event marked `is_error` has GitHub's
#       own refusal as its whole text, it notes the reset in DX_RATE_NOTE
#       (that of `gh api rate_limit`; now plus DX_RATE_BACKOFF for a
#       secondary limit, one already reset or one it cannot read), prints
#       the reset noted and exits 0. Anything else (a tool's output, a text
#       that only mentions the limit, the model's own limit, no file it can
#       read, no note it can write) notes nothing and exits 1.
#   gh-wait.sh --spent-reset      for a job whose model's action failed before
#       its model ran, so it left no execution file (#1980): reads
#       `gh api rate_limit` (free) with the step's token and, when `core` or
#       `graphql` has nothing remaining, prints the latest reset of those and
#       exits 0. Otherwise (`search` alone spent, a limit it cannot read) it
#       prints nothing and exits 1. It never waits, and notes nothing.
#   gh-wait.sh --note RESET       notes RESET (epoch seconds, 12 digits at
#       most), such a reset read earlier in the job, in DX_RATE_NOTE, prints
#       what the note holds (a later reset noted before stays) and exits 0;
#       exits 1, with nothing noted, on anything else or with no note it can
#       write.
#   gh-wait.sh --spent            the job's last step (#1200, `if: always()`):
#       reads `gh api rate_limit` again and writes to the job's summary the
#       calls this job ran through gh, the App's budget left (core and
#       GraphQL, with the reset) and what was spent of it since the job's
#       first call with the same token (other jobs of the App included: the
#       budget is shared; a start read with another token, github.token's,
#       is never compared with it, #1205).
#       A budget it cannot read is said so; it always exits 0.
#   gh-wait.sh --install MINUTES  copies itself to $RUNNER_TEMP/dx-gh/gh
#       (outside the workspace, so a later checkout cannot remove it), puts
#       that directory on $GITHUB_PATH and writes DX_RATE_DEADLINE (now +
#       MINUTES less 3 minutes), DX_RATE_NOTE ($RUNNER_TEMP/dx-gh/
#       rate-limited) and DX_RATE_STATE ($RUNNER_TEMP/dx-gh/state) to
#       $GITHUB_ENV.
#       With DX_JOB_TOKEN in its step's environment (#1631: github.token,
#       given to the `--install` step alone), it writes that token to
#       $RUNNER_TEMP/dx-gh/job-token (0600) and only DX_JOB_TOKEN_FILE, the
#       path, to $GITHUB_ENV.
#   gh-wait.sh --test             its own checks, with a fake gh.
#
# The job's own token (#1631): one App's budget for every repository ran out
# twice in two hours. Where --install got the job's token, a read-only call
# whose target is the job's own repository ($GITHUB_REPOSITORY, named by
# --repo, -R, GH_REPO, a URL or `repos/<own>/`: its issues, pull requests,
# checks and runs) runs with it, for that call only; a write, a search, a
# GraphQL call, another repository, any other resource and a call that names
# no repository keep the step's GH_TOKEN, as before. After a write to an
# issue or a pull request, reads of that object (of every one, when the
# write does not name it) keep the step's token until the job ends
# (DX_RATE_STATE/written). A read the job's token is refused (401, 403
# "Resource not accessible by integration", a rate limit, or a private
# repository's 404 or "Could not resolve to …", #1862) runs again at once
# with the step's token, with one log line; a 401 or a rate limit turns the
# job's token off for the job, a 403 or a 404 for that kind of resource
# (DX_RATE_STATE/job-token-off). With the step's token a 404 is gh's own,
# and a 5xx is tried again as above, with the same token. `--spent` says how many calls used it.
set -uo pipefail

MARK="dx-gh-wait"
SELF="${BASH_SOURCE[0]}"

real_gh() {
  local dir
  local IFS=:
  for dir in $PATH; do
    [ -n "$dir" ] && [ -x "$dir/gh" ] && [ ! -d "$dir/gh" ] || continue
    grep -q "^# $MARK" "$dir/gh" 2>/dev/null && continue
    printf '%s\n' "$dir/gh"
    return 0
  done
  return 1
}

# Whether gh reads its stdin for these arguments.
reads_stdin() {
  local a
  for a in "$@"; do
    case $a in -|*=-|*@-) return 0 ;; esac
  done
  return 1
}

# Whether a gh call only reads (#1437): a 502 or 504 on a write may come
# after GitHub did it, so only a read is tried again on a 5xx (any call when
# DX_SERVER_RETRY_WRITES=1, for a caller whose write is idempotent). FEED is
# the file of its stdin, for a GraphQL query read from it. A read: `gh api`
# with no method but GET and no field or --input (or -X GET), a GraphQL
# `query` (never a `mutation`), and the view/list subcommands below.
only_reads() {
  local feed=$1; shift
  [ "${DX_SERVER_RETRY_WRITES:-}" != 1 ] || return 0
  case ${1:-} in
    api) ;;
    search|status) return 0 ;;
    auth) case ${2:-} in status|token) return 0 ;; esac; return 1 ;;
    pr) case ${2:-} in view|list|diff|checks|status) return 0 ;; esac; return 1 ;;
    issue) case ${2:-} in view|list|status) return 0 ;; esac; return 1 ;;
    run) case ${2:-} in view|list|download|watch) return 0 ;; esac; return 1 ;;
    release) case ${2:-} in view|list|download) return 0 ;; esac; return 1 ;;
    workflow|repo|label|cache|secret|ruleset) case ${2:-} in view|list) return 0 ;; esac; return 1 ;;
    variable) case ${2:-} in get|list) return 0 ;; esac; return 1 ;;
    *) return 1 ;;
  esac
  shift
  local a method="" fields=0 input="" query="" endpoint="" text=""
  while [ $# -gt 0 ]; do
    a=$1; shift
    case $a in
      -X|--method) method=${1:-}; shift ;;
      -X*) method=${a#-X} ;;
      --method=*) method=${a#--method=} ;;
      -f|-F|--field|--raw-field)
        fields=1; case ${1:-} in query=*) query=${1#query=} ;; esac; shift ;;
      --field=*|--raw-field=*)
        fields=1; a=${a#*=}; case $a in query=*) query=${a#query=} ;; esac ;;
      --input) input=${1:-}; shift ;;
      --input=*) input=${a#--input=} ;;
      -H|--header|-q|--jq|-t|--template|-p|--preview|--hostname|--cache) shift ;;
      -*) ;;
      *) [ -n "$endpoint" ] || endpoint=$a ;;
    esac
  done
  if [ "$endpoint" = graphql ]; then
    if [ -n "$input" ]; then
      [ "$input" != - ] || input=$feed
      text=$(sed -nE 's/.*"query" *: *"([^"]*).*/\1/p' "$input" 2>/dev/null | head -n 1)
    else
      case $query in
        @-) text=$(cat "$feed" 2>/dev/null) ;;
        @*) text=$(cat "${query#@}" 2>/dev/null) ;;
        *) text=$query ;;
      esac
    fi
    text=$(printf '%s' "$text" | tr -d ' \t\r\n')
    case $text in query*|"{"*) return 0 ;; esac
    return 1
  fi
  method=$(printf '%s' "$method" | tr '[:lower:]' '[:upper:]')
  case $method in
    GET|HEAD) return 0 ;;
    "") [ "$fields" -eq 0 ] && [ -z "$input" ] ;;
    *) return 1 ;;
  esac
}

lower() { printf %s "$1" | tr '[:upper:]' '[:lower:]'; }

# The job's own token (#1631), from the file --install wrote (never from a
# variable a later step carries); nothing when there is none, when it is
# the step's GH_TOKEN already, or when no DX_RATE_STATE keeps the job's
# writes (C4 could not be kept).
job_token() {
  local f=${DX_JOB_TOKEN_FILE:-} t
  [ -n "$f" ] && [ -r "$f" ] && [ -n "${DX_RATE_STATE:-}" ] || return 0
  t=$(cat "$f" 2>/dev/null) || return 0
  [ -n "$t" ] && [ "$t" != "${GH_TOKEN:-${GITHUB_TOKEN:-}}" ] || return 0
  printf %s "$t"
}

# What a gh call targets (#1631): `<owner/repo>|<kind>|<number>`, each
# empty when the arguments do not name it. The kind: issues, pulls, checks,
# actions, graphql, or nothing (any other resource). The repository comes
# from --repo/-R, a URL, `repos/<o>/<r>/` or GH_REPO; never gh's guess from
# the git remote.
target_of() {
  local cmd=${1:-} a repo="" kind="" n="" ep="" rest
  case $cmd in
    issue|pr|run)
      case $cmd in issue) kind=issues ;; pr) kind=pulls ;; run) kind=actions ;; esac
      shift 2 2>/dev/null || shift $#
      while [ $# -gt 0 ]; do
        a=$1; shift
        case $a in
          -R|--repo) repo=${1:-}; shift ;;
          --repo=*) repo=${a#--repo=} ;;
          -R?*) repo=${a#-R} ;;
          -q|--jq|-t|--template|--json|-b|--body|-F|--body-file|-T|--title|-l|--label|--add-label|--remove-label \
            |-s|--state|-L|--limit|-S|--search|-A|--author|-a|--assignee|--add-assignee|--remove-assignee \
            |-B|--base|-H|--head|-m|--milestone|-p|--project|--add-project|--remove-project|-r|--reviewer \
            |--add-reviewer|--remove-reviewer|--reason|--comment|--subject|--workflow|--branch|--user|--event \
            |--commit|--status|--job|--app|--mention|--created|--match-head-commit) shift ;;
          -*) ;;
          *)
            [ -z "$n" ] || continue
            case $a in
              https://github.com/*/*/issues/*|https://github.com/*/*/pull/*)
                rest=${a#https://github.com/}; repo=$(printf %s "$rest" | cut -d/ -f1-2)
                n=$(printf %s "$rest" | cut -d/ -f4) ;;
              *) n=$a ;;
            esac ;;
        esac
      done
      case $n in *[!0-9]*) n="" ;; esac
      [ "$cmd" != run ] || n=""
      [ -n "$repo" ] || repo=${GH_REPO:-} ;;
    api)
      shift
      while [ $# -gt 0 ]; do
        a=$1; shift
        case $a in
          -X|--method|-f|-F|--field|--raw-field|--input|-H|--header|-q|--jq|-t|--template|-p|--preview|--hostname|--cache) shift ;;
          -*) ;;
          *) [ -n "$ep" ] || ep=$a ;;
        esac
      done
      ep=${ep#/}; ep=${ep%%\?*}
      case $ep in
        graphql) kind=graphql ;;
        repos/*/*/*)
          rest=${ep#repos/}
          repo=${rest%%/*}/$(printf %s "$rest" | cut -d/ -f2)
          rest=$(printf %s "$rest" | cut -d/ -f3-)
          [ "$repo" != "{owner}/{repo}" ] || repo=${GH_REPO:-}
          case $rest in
            issues|issues/*) kind=issues; n=${rest#issues}; n=${n#/}; n=${n%%/*} ;;
            pulls|pulls/*) kind=pulls; n=${rest#pulls}; n=${n#/}; n=${n%%/*} ;;
            commits/*/check-runs|commits/*/check-runs/*|commits/*/check-suites|commits/*/check-suites/*\
              |commits/*/status|commits/*/statuses|check-runs|check-runs/*|check-suites|check-suites/*) kind=checks ;;
            actions/runs|actions/runs/*|actions/jobs|actions/jobs/*) kind=actions ;;
          esac
          case $n in *[!0-9]*) n="" ;; esac ;;
      esac ;;
  esac
  printf '%s|%s|%s\n' "$repo" "$kind" "$n"
}

# Whether a call is a read of the job's own repository that the job's
# token makes (#1631): a read (`only_reads`, never widened by
# DX_SERVER_RETRY_WRITES) of $GITHUB_REPOSITORY's issues, pull requests,
# checks or runs.
own_read() {
  local feed=$1 tgt=$2; shift 2
  local repo=${tgt%%|*} kind
  kind=${tgt#*|}; kind=${kind%%|*}
  case "${1:-} ${2:-}" in
    "issue view"|"issue list"|"pr view"|"pr list"|"pr diff"|"pr checks"|"run view"|"run list") ;;
    api\ *) ;;
    *) return 1 ;;
  esac
  case $kind in issues|pulls|checks|actions) ;; *) return 1 ;; esac
  [ -n "$repo" ] && [ -n "${GITHUB_REPOSITORY:-}" ] && [ "$(lower "$repo")" = "$(lower "$GITHUB_REPOSITORY")" ] || return 1
  DX_SERVER_RETRY_WRITES='' only_reads "$feed" "$@"
}

# Why the job's token was refused a read (#1631), or nothing: "401" (bad
# credentials), "rate limit" (a primary or secondary answer of limit_of) or
# "403 not accessible" (its grants do not reach the resource) or "404 not
# found" (a private repository's answer to a token that cannot see it,
# #1862: `HTTP 404`, "Could not resolve to …", GitHub's JSON "Not Found").
# A 5xx is no refusal: tried again as today. It is asked only of a read the
# job's token made; with the step's token a 404 stays gh's own answer.
job_refused() {
  local err=$1 out=$2
  if grep -qE 'HTTP 401\b|Bad credentials' "$err" 2>/dev/null \
    || grep -qiE '"message": *"Bad credentials' "$out" 2>/dev/null; then echo 401; return 0; fi
  case $(limit_of "$err" "$out") in primary|secondary) echo "rate limit"; return 0 ;; esac
  if grep -q 'Resource not accessible by integration' "$err" 2>/dev/null \
    || grep -qiE '"message": *"Resource not accessible by integration' "$out" 2>/dev/null; then echo "403 not accessible"; return 0; fi
  # #1862: a private repository answers a token that cannot see a resource
  # with a 404, or GraphQL's "Could not resolve to …", never a 403.
  if grep -qE 'HTTP 404\b|Could not resolve to an issue or pull request|Could not resolve to a Repository' "$err" 2>/dev/null \
    || grep -qiE '"message": *"Not Found"' "$out" 2>/dev/null; then echo "404 not found"; fi
}

# The job's token off (#1631): for the rest of the job after a 401 or a
# rate limit (`*`), for that kind of resource only after a 403 or a 404, so
# a job granted `checks: read` but no `pull-requests: read` still reads its
# checks.
job_token_off() {
  local why=$1 kind=${2#*|}
  kind=${kind%%|*}
  case $why in 403*|404*) ;; *) kind='*' ;; esac
  printf '%s\n' "$kind" >> "$DX_RATE_STATE/job-token-off" 2>/dev/null || true
}

# A write's object (#1631 C4), to $DX_RATE_STATE/written: an issue's or a
# pull request's number (they share their numbers), or `*` when the
# arguments do not name it (a comment by its id, a new issue, a GraphQL
# mutation). A write to the job's own repository, or to none named (gh's
# guess is the job's own); never another's.
note_write() {
  local tgt=$1 repo=${1%%|*} kind n=${1##*|}
  kind=${tgt#*|}; kind=${kind%%|*}
  case $kind in
    graphql) n='*' ;;
    issues|pulls)
      [ -z "$repo" ] || [ "$(lower "$repo")" = "$(lower "${GITHUB_REPOSITORY:-}")" ] || return 0
      [ -n "$n" ] || n='*' ;;
    *) return 0 ;;
  esac
  printf '%s\n' "$n" >> "$DX_RATE_STATE/written" 2>/dev/null || true
}

# Whether an issue or pull-request read is of no object this job wrote
# (#1631 C4): a read of one written, of any after a `*`, or of a list or an
# unnamed one after any write, is the step's token's. Checks and runs never are.
not_written() {
  local kind=${1#*|} n=${1##*|} w="${DX_RATE_STATE:-}/written"
  kind=${kind%%|*}
  case $kind in issues|pulls) ;; *) return 0 ;; esac
  [ -s "$w" ] || return 0
  [ -n "$n" ] || return 1
  ! grep -qxF -e '*' -e "$n" "$w" 2>/dev/null
}

# Whether the job's token is still on for this target's kind.
job_token_on() {
  local kind=${1#*|} off="${DX_RATE_STATE:-}/job-token-off"
  kind=${kind%%|*}
  [ -f "$off" ] || return 0
  ! grep -qxF -e '*' -e "$kind" "$off" 2>/dev/null
}

iso() { date -u -d "@$1" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -r "$1" +%Y-%m-%dT%H:%M:%SZ; }

# "primary", "secondary", "server" (GitHub's 502, 503 or 504, #1437) or
# nothing, from a failed call's stderr and stdout: on stdout only GitHub's
# own answer counts (its JSON `message`), never an issue's text that a
# failed call happened to print.
limit_of() {
  local err=$1 out=$2
  if grep -qiE 'API rate limit (already )?exceeded' "$err" 2>/dev/null \
    || grep -qiE '"message": *"API rate limit (already )?exceeded' "$out" 2>/dev/null; then echo primary
  elif grep -qiE 'secondary rate limit|abuse detection|HTTP 429|rate limit exceeded' "$err" 2>/dev/null \
    || grep -qiE '"message": *"[^"]*(secondary rate limit|abuse detection)' "$out" 2>/dev/null; then echo secondary
  elif grep -qE 'HTTP 50[234]\b' "$err" 2>/dev/null \
    || grep -qiE '"message": *"[^"]*(HTTP 50[234]|502 Bad Gateway|503 Service Unavailable|504 Gateway Time-?out)' "$out" 2>/dev/null; then echo server
  fi
}

# GitHub's 5xx status in a failed call's output (502, 503 or 504), for the
# give-up line.
status_of() {
  { grep -ohE 'HTTP 50[234]' "$1" 2>/dev/null; grep -ohE '"message": *"[^"]*' "$2" 2>/dev/null; } | grep -oE '50[234]' | head -n 1
}

# The latest reset among the exhausted resources, or nothing.
reset_of() {
  "$1" api rate_limit 2>/dev/null | python3 -c '
import json, sys
try:
    res = json.load(sys.stdin).get("resources") or {}
except ValueError:
    sys.exit(0)
out = [int(r.get("reset") or 0) for r in res.values() if isinstance(r, dict) and r.get("remaining") == 0]
if out:
    print(max(out))'
}

# Writes AT (epoch seconds) to DX_RATE_NOTE, unless a later one is there.
note_reset() {
  local at=$1 was
  [ -n "${DX_RATE_NOTE:-}" ] || return 0
  was=$(cat "$DX_RATE_NOTE" 2>/dev/null || echo 0)
  case $was in ''|*[!0-9]*) was=0 ;; esac
  [ "$was" -ge "$at" ] || echo "$at" > "$DX_RATE_NOTE" 2>/dev/null || true
}

# Notes AT, then prints what the note holds: a later reset noted before
# stays. A note that could not be written is no limit noted: exit 1.
noted_reset() {
  local at=$1
  [ -n "${DX_RATE_NOTE:-}" ] || return 1
  note_reset "$at"
  at=$(cat "$DX_RATE_NOTE" 2>/dev/null) || return 1
  case $at in ''|*[!0-9]*) return 1 ;; esac
  echo "$at"
}

# A reset the job read before (#1980): a number of 12 digits at most.
note_given() {
  case ${1:-} in ''|*[!0-9]*|?????????????*) return 1 ;; esac
  noted_reset "$1"
}

# The latest reset of the App's spent limits, core and GraphQL's alone
# (#1980: `search` and the others are no limit of the App's budget).
spent_reset() {
  local gh
  gh=$(real_gh) || return 1
  "$gh" api rate_limit 2>/dev/null | python3 -c '
import json, sys
try:
    res = json.load(sys.stdin)["resources"]
    out = [int(res[k]["reset"]) for k in ("core", "graphql") if k in res and res[k]["remaining"] == 0]
except (ValueError, TypeError, KeyError):
    sys.exit(1)
if not out or max(out) <= 0:
    sys.exit(1)
print(max(out))'
}

# "primary" or "secondary" when one of the execution files shows that
# GitHub's API rate limit cut the model's action (#1981), or nothing: only a
# `result` event marked `is_error` whose whole text is GitHub's refusal, one
# short line. The text is matched, never printed.
limited_log() {
  python3 - "$@" <<'PY'
import json, re, sys
REFUSAL = re.compile(
    r"(?:Error: *|HTTP 403: *)?"
    r"(?:(?P<primary>API rate limit (?:already )?exceeded"
    r"(?: for (?:(?:installation|user|app|site)(?: ID)?(?: \d+)?|(?=[0-9a-f.:]*\d)[0-9a-f.:]+?))?)"
    r"|You have exceeded a secondary rate limit)"
    r"(?:[.](?: [^\n]{1,400})?)?"
    r"(?: *\(HTTP (?:403|429)\))?", re.I)
for path in sys.argv[1:]:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        continue
    try:
        events = json.loads(text)
        events = events if isinstance(events, list) else [events]
    except (ValueError, RecursionError):
        events = []
        for line in text.splitlines():
            try:
                events.append(json.loads(line))
            except (ValueError, RecursionError):
                continue
    for e in events:
        if not (isinstance(e, dict) and e.get("type") == "result" and e.get("is_error") is True and isinstance(e.get("result"), str)):
            continue
        m = REFUSAL.fullmatch(e["result"].strip())
        if m:
            print("primary" if m.group("primary") else "secondary")
            sys.exit(0)
PY
}

note_limited() {
  local kind gh now reset="" back=${DX_RATE_BACKOFF:-60}
  kind=$(limited_log "$@") || kind=""
  [ -n "$kind" ] && [ -n "${DX_RATE_NOTE:-}" ] || return 1
  if [ "$kind" = primary ] && gh=$(real_gh); then reset=$(reset_of "$gh" 2>/dev/null) || reset=""; fi
  case $reset in *[!0-9]*) reset="" ;; esac
  case $back in ''|*[!0-9]*) back=60 ;; esac
  now=$(date +%s)
  [ -n "$reset" ] && [ "$reset" -gt "$now" ] || reset=$((now + back))
  noted_reset "$reset"
}

give_up() {
  local at=$1
  echo "::error::GitHub's API rate limit for the App resets at $(iso "$at"), after this job's time: left for the next run" >&2
  note_reset "$at"
  exit 1
}

until_reset() {
  local at=${1:-} now wait max=${DX_RATE_UNTIL_MAX:-4500}
  case $at in ''|*[!0-9]*) echo "gh-wait.sh --until needs the reset, in epoch seconds (got [$at])." >&2; exit 64 ;; esac
  now=$(date +%s)
  wait=$((at - now + ${DX_RATE_SLACK:-5}))
  [ "$wait" -le "$max" ] || wait=$max
  if [ "$wait" -gt 0 ]; then
    echo "GitHub's API rate limit for the App resets at $(iso "$at"): it waits ${wait} s."
    sleep "$wait"
  fi
}

# Which token a reading belongs to (#1205): a digest of it, never the
# token. A job can call with github.token first and an App token later;
# their budgets are not the same, so a start is kept per token.
token_key() {
  local t=${GH_TOKEN:-${GITHUB_TOKEN:-}}
  { printf %s "$t" | sha256sum 2>/dev/null || printf %s "$t" | shasum -a 256 2>/dev/null; } | cut -c1-16
}

# The job's start (#1200): the budget before its first call with this
# token, read once per token.
note_start() {
  local key start
  [ -n "${DX_RATE_STATE:-}" ] || return 0
  key=$(token_key); start="$DX_RATE_STATE/start-${key:-none}"
  [ ! -s "$start" ] || return 0
  mkdir -p "$DX_RATE_STATE" 2>/dev/null || return 0
  if "$1" api rate_limit > "$start.tmp" 2>/dev/null; then
    mv "$start.tmp" "$start" 2>/dev/null || true
  else
    rm -f "$start.tmp"
  fi
}

# The job's spend line (#1200), to its summary.
spent() {
  local gh state=${DX_RATE_STATE:-} now="" calls=0 line key
  key=$(token_key)
  if [ -n "$state" ] && [ -f "$state/calls" ]; then calls=$(wc -c < "$state/calls" | tr -dc 0-9); fi
  local jcalls=""
  if [ -n "$state" ] && [ -f "$state/calls-job" ]; then jcalls=$(wc -c < "$state/calls-job" | tr -dc 0-9); fi
  if gh=$(real_gh); then now=$("$gh" api rate_limit 2>/dev/null) || now=""; fi
  line=$(CALLS="${calls:-0}" JCALLS="$jcalls" NOW="$now" START="$( [ -n "$state" ] && cat "$state/start-${key:-none}" 2>/dev/null)" python3 -c '
import json, os, time
def core(text):
    try:
        res = json.loads(text or "").get("resources") or {}
    except ValueError:
        return {}
    return res if isinstance(res, dict) else {}
calls = int(os.environ["CALLS"] or 0)
now, start = core(os.environ["NOW"]), core(os.environ["START"])
out = ["GitHub API: this job ran %d calls through gh." % calls]
if os.environ.get("JCALLS"):
    out[0] = out[0][:-1] + ", %d of them with the job\x27s own token (#1631), not the App\x27s." % int(os.environ["JCALLS"])
c, g = now.get("core") or {}, now.get("graphql") or {}
if "remaining" in c:
    reset = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(c.get("reset") or 0)))
    left = "The App\x27s budget left: core %s of %s (resets %s)" % (c.get("remaining"), c.get("limit", "?"), reset)
    if "remaining" in g:
        left += ", GraphQL %s of %s" % (g.get("remaining"), g.get("limit", "?"))
    out.append(left + ".")
    s = start.get("core") or {}
    if "remaining" in s and int(s.get("reset") or 0) == int(c.get("reset") or 0):
        out.append("%d of the App\x27s budget spent since this job first called with this token (other jobs of the App included)." % (int(s.get("remaining")) - int(c.get("remaining"))))
    elif "remaining" in s:
        out.append("The budget reset since this job first called with this token.")
    else:
        out.append("What it spent: unknown (no call of this job used this token).")
else:
    out.append("The App\x27s budget left: unknown (the rate limit could not be read at the end).")
print(" ".join(out))
' 2>/dev/null) || line="GitHub API: this job ran ${calls:-0} calls through gh."
  echo "$line"
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then printf '\n%s\n' "$line" >> "$GITHUB_STEP_SUMMARY" 2>/dev/null || true; fi
  return 0
}

# #1630 C6: gh's stderr under GH_DEBUG=api (RAW) split in two. Every line
# from gh's `* Request at` to its `* Request took`, and each `[cmd …]` line
# of gh's verbose output, is debug: never forwarded. Every other line is
# gh's own, written to ERR byte for byte (a last line with no newline keeps
# none). To LIMITS, one line: the resource, limit, remaining and reset of
# the last answer with status 403 or 429 (each `?` unless it matches
# ^[A-Za-z0-9_]+$); nothing when there is none. No other debug line, so no
# header, body or token, ever leaves this function.
split_debug() {
  local raw=$1 err=$2 limits=$3 nonl=0
  : > "$limits"
  [ ! -s "$raw" ] || [ -z "$(tail -c 1 "$raw")" ] || nonl=1
  awk -v err="$err" -v limits="$limits" -v nonl="$nonl" '
    function word(line,   v) { v = line; sub(/^[^:]*:[ \t]*/, "", v); sub(/[ \t\r]+$/, "", v); return (v ~ /^[A-Za-z0-9_]+$/) ? v : "?" }
    function head(line, name) { return tolower(substr(line, 1, length(name))) == name }
    BEGIN { inb = 0; out = 0; last = 0; got = 0 }
    {
      if (!inb && $0 ~ /^\* Request at /) { inb = 1; status = ""; r = l = m = s = "?"; last = 0; next }
      if (inb) {
        if ($0 ~ /^\* Request took /) { inb = 0; if (status == "403" || status == "429") { R = r; L = l; M = m; S = s; got = 1 } }
        else if ($0 ~ /^< HTTP\/[0-9.]+ [0-9][0-9][0-9]/) { split($0, a, " "); status = a[3] }
        else if (head($0, "< x-ratelimit-resource:")) r = word($0)
        else if (head($0, "< x-ratelimit-limit:")) l = word($0)
        else if (head($0, "< x-ratelimit-remaining:")) m = word($0)
        else if (head($0, "< x-ratelimit-reset:")) s = word($0)
        last = 0; next
      }
      if ($0 ~ /^\[[A-Za-z][^]]*\]$/) { last = 0; next }
      printf "%s%s", (out ? "\n" : ""), $0 > err; out = 1; last = 1
    }
    END {
      if (out && !(last && nonl)) printf "\n" > err
      if (!out) printf "" > err
      if (got) printf "%s %s %s %s\n", R, L, M, S > limits
    }' "$raw"
}

# #1630 C6: the line a call refused for a rate limit leaves in the log,
# from the refused answer's headers (split_debug's LIMITS); nothing when
# the caller set GH_DEBUG (no headers read).
log_refusal() {
  local limits=$1 r l m s when="?"
  [ -f "$limits" ] || return 0
  read -r r l m s < "$limits" 2>/dev/null || { r="?"; l="?"; m="?"; s="?"; }
  case ${s:-?} in ''|*[!0-9]*) ;; *) when=$(iso "$s") ;; esac
  echo "gh: refused by GitHub's rate limit: resource=${r:-?}, limit=${l:-?}, remaining=${m:-?}, reset=${s:-?} ($when)" >&2
}

# Runs gh once, its stdin from $feed, its output into $tmp (run's). Unless
# the caller set GH_DEBUG, under GH_DEBUG=api, its stderr split by
# split_debug (#1630 C6).
invoke() {
  rm -f "$tmp/limits"
  if [ -n "${GH_DEBUG:-}" ]; then
    if [ "$feed" = /dev/stdin ]; then "$@" > "$tmp/out" 2> "$tmp/err"
    else "$@" < "$feed" > "$tmp/out" 2> "$tmp/err"
    fi
    return
  fi
  local rc=0
  if [ "$feed" = /dev/stdin ]; then GH_DEBUG=api "$@" > "$tmp/out" 2> "$tmp/raw" || rc=$?
  else GH_DEBUG=api "$@" < "$feed" > "$tmp/out" 2> "$tmp/raw" || rc=$?
  fi
  split_debug "$tmp/raw" "$tmp/err" "$tmp/limits"
  rm -f "$tmp/raw"
  return "$rc"
}

run() {
  local gh rc kind reset wait now deadline tries=0 stries=0 sfirst=0 status
  gh=$(real_gh) || { echo "gh-wait.sh: no gh on PATH but this wrapper." >&2; exit 127; }
  TMP_DIR=$(mktemp -d)
  trap 'rm -rf "$TMP_DIR"' EXIT
  local tmp=$TMP_DIR
  local feed=/dev/stdin
  if reads_stdin "$@"; then cat > "$tmp/in"; feed="$tmp/in"; fi
  local reads=0
  if only_reads "$feed" "$@"; then reads=1; fi
  # #1631: a read of the job's own repository runs with the job's token,
  # for this call only; every other call with the step's GH_TOKEN.
  local jt use=0 tgt=""
  jt=$(job_token)
  if [ -n "$jt" ]; then
    tgt=$(target_of "$@")
    if ! DX_SERVER_RETRY_WRITES='' only_reads "$feed" "$@"; then note_write "$tgt"; fi
    if own_read "$feed" "$tgt" "$@" && job_token_on "$tgt" && not_written "$tgt"; then use=1; fi
  fi
  note_start "$gh"
  [ "$use" -eq 0 ] || GH_TOKEN=$jt note_start "$gh"
  while :; do
    rc=0
    [ -z "${DX_RATE_STATE:-}" ] || printf . >> "$DX_RATE_STATE/calls" 2>/dev/null || true
    if [ "$use" -eq 1 ]; then
      printf . >> "$DX_RATE_STATE/calls-job" 2>/dev/null || true
      GH_TOKEN=$jt invoke "$gh" "$@" || rc=$?
    else
      invoke "$gh" "$@" || rc=$?
    fi
    # #1631 C3: the job's token refused (401, 403 "not accessible", a rate
    # limit, a 404 #1862): the same read again at once with the step's
    # token, and the job's token off for the job (or for that kind, on a
    # 403 or a 404).
    if [ "$use" -eq 1 ] && [ "$rc" -ne 0 ]; then
      local why
      why=$(job_refused "$tmp/err" "$tmp/out")
      if [ -n "$why" ]; then
        [ "$why" != "rate limit" ] || log_refusal "$tmp/limits"
        echo "gh: the job's token could not read \`gh ${1:-} ${2:-}…\` ($why): read again with the step's token." >&2
        job_token_off "$why" "$tgt"
        use=0
        continue
      fi
    fi
    kind=""
    [ "$rc" -eq 0 ] || kind=$(limit_of "$tmp/err" "$tmp/out")
    if [ -z "$kind" ]; then
      cat "$tmp/out"; cat "$tmp/err" >&2
      return "$rc"
    fi
    now=$(date +%s)
    deadline=${DX_RATE_DEADLINE:-$((now + 3600))}
    # #1437: GitHub's 502, 503 or 504: DX_SERVER_BACKOFF seconds (5),
    # doubled at each try, at most DX_SERVER_TRIES tries (4), never past
    # the deadline; then gh's own failure, with its status named, and no
    # DX_RATE_NOTE but where DX_SERVER_NOTE=1 (#1533).
    if [ "$kind" = server ] && [ "$reads" -eq 0 ]; then
      echo "gh: GitHub answered HTTP $(status_of "$tmp/err" "$tmp/out") to \`gh ${1:-} ${2:-}…\`, a write it may have done already: not tried again." >&2
      cat "$tmp/out"; cat "$tmp/err" >&2
      return "$rc"
    fi
    if [ "$kind" = server ]; then
      local smax=${DX_SERVER_TRIES:-4} sback=${DX_SERVER_BACKOFF:-5}
      case $smax in ''|*[!0-9]*) smax=4 ;; esac
      case $sback in ''|*[!0-9]*) sback=5 ;; esac
      stries=$((stries + 1))
      [ "$sfirst" -gt 0 ] || sfirst=$now
      wait=$(( sback << (stries - 1) ))
      if [ "$stries" -ge "$smax" ] || [ $((now + wait)) -gt "$deadline" ]; then
        status=$(status_of "$tmp/err" "$tmp/out")
        echo "::error::GitHub answered HTTP ${status:-5xx} to \`gh ${1:-} ${2:-}…\` for $stries tries over $((now - sfirst)) s: given up" >&2
        # #1533: a job that opts in (DX_SERVER_NOTE=1) ends on GitHub's
        # outage as on its rate limit: the note, DX_SERVER_LATER s ahead.
        if [ "${DX_SERVER_NOTE:-}" = 1 ]; then
          local later=${DX_SERVER_LATER:-300}
          case $later in ''|*[!0-9]*) later=300 ;; esac
          echo "::error::GitHub's outage: left for the next run, after $(iso $((now + later)))" >&2
          note_reset $((now + later))
        fi
        cat "$tmp/out"; cat "$tmp/err" >&2
        return "$rc"
      fi
      echo "gh: GitHub answered HTTP $(status_of "$tmp/err" "$tmp/out") (try $stries of $smax): it waits ${wait} s and runs \`gh ${1:-} ${2:-}…\` again." >&2
      sleep "$wait"
      continue
    fi
    tries=$((tries + 1))
    log_refusal "$tmp/limits"
    reset=""
    [ "$kind" != primary ] || reset=$(reset_of "$gh")
    if [ -n "$reset" ] && [ "$reset" -gt "$now" ]; then
      wait=$((reset - now + ${DX_RATE_SLACK:-5}))
    else
      wait=$(( ${DX_RATE_BACKOFF:-60} * tries ))
      reset=$((now + wait))
    fi
    [ $((now + wait)) -le "$deadline" ] || give_up "$reset"
    echo "gh: GitHub's API rate limit ($kind) is spent: it waits ${wait} s, until $(iso $((now + wait))), and runs \`gh ${1:-} ${2:-}…\` again." >&2
    sleep "$wait"
  done
}

install() {
  local minutes=${1:-} dir
  case $minutes in ''|*[!0-9]*) echo "gh-wait.sh --install needs the job's timeout-minutes." >&2; exit 64 ;; esac
  : "${GITHUB_PATH:?gh-wait.sh --install runs in a job (GITHUB_PATH)}" "${GITHUB_ENV:?}" "${RUNNER_TEMP:?}"
  dir="$RUNNER_TEMP/dx-gh"
  mkdir -p "$dir" && cp "$SELF" "$dir/gh" && chmod 755 "$dir/gh"
  echo "$dir" >> "$GITHUB_PATH"
  {
    echo "DX_RATE_DEADLINE=$(( $(date +%s) + minutes * 60 - 180 ))"
    echo "DX_RATE_NOTE=$dir/rate-limited"
    echo "DX_RATE_STATE=$dir/state"
  } >> "$GITHUB_ENV"
  mkdir -p "$dir/state"
  # #1631: the job's own token (github.token, DX_JOB_TOKEN of this step
  # alone) to a file of its own, 0600, outside the workspace; only its path
  # to $GITHUB_ENV, so no later step carries the token in its environment.
  if [ -n "${DX_JOB_TOKEN:-}" ]; then
    rm -f "$dir/job-token"
    ( umask 077 && printf %s "$DX_JOB_TOKEN" > "$dir/job-token" ) && chmod 600 "$dir/job-token" \
      && echo "DX_JOB_TOKEN_FILE=$dir/job-token" >> "$GITHUB_ENV"
    echo "gh reads this job's own repository with the job's own token (#1631)."
  fi
  echo "gh waits on the API's rate limit in this job, until $(iso $(( $(date +%s) + minutes * 60 - 180 )))."
}

self_test() {
  local t fails=0 out rc
  # The job's own note and deadline are never the self-test's (#962): a case
  # that gives up would write the job's note, and the job would believe the
  # API's rate limit spent.
  unset DX_RATE_NOTE DX_RATE_DEADLINE DX_RATE_STATE DX_SERVER_NOTE DX_SERVER_LATER DX_JOB_TOKEN DX_JOB_TOKEN_FILE
  TMP_DIR=$(mktemp -d)
  trap 'rm -rf "$TMP_DIR"' EXIT
  t=$TMP_DIR
  mkdir -p "$t/bin"
  cat > "$t/bin/gh" <<'FAKE'
#!/usr/bin/env bash
if [ "$1 $2" = "api rate_limit" ]; then
  echo "{\"resources\": {\"core\": {\"remaining\": 0, \"reset\": $RESET}, \"search\": {\"remaining\": 3, \"reset\": 1}}}"; exit 0
fi
n=$(cat "$T/n" 2>/dev/null || echo 0); echo $((n + 1)) > "$T/n"
in=""; for a in "$@"; do [ "$a" != - ] || in=$(cat); done
echo "$in" >> "$T/stdin"
if [ "$n" -lt "${FAILS:-1}" ]; then echo "gh: $LIMIT (HTTP 403)" >&2; exit 1; fi
echo ok
FAKE
  chmod 755 "$t/bin/gh"
  check() { if [ "$1" = "$2" ]; then echo "ok: $3"; else echo "FAIL: $3 (got [$1], want [$2])"; fails=$((fails + 1)); fi; }
  local base=(env PATH="$t/bin:$PATH" T="$t" DX_RATE_SLACK=0 LIMIT="API rate limit already exceeded for installation ID 1")
  # The reset is one second ahead: it may have passed when the wrapper reads
  # it, and then it backs off instead (#954), one second, not the default 60.
  rc=0; out=$(printf 'body' | "${base[@]}" RESET=$(( $(date +%s) + 1 )) DX_RATE_BACKOFF=1 DX_RATE_DEADLINE=$(( $(date +%s) + 60 )) bash "$SELF" api x --input - 2>/dev/null) || rc=$?
  check "$rc $out $(cat "$t/n")" "0 ok 2" "a primary limit: waits for the reset and runs it again"
  check "$(tr '\n' ' ' < "$t/stdin")" "body body " "its stdin, replayed"
  rm -f "$t/n" "$t/stdin"
  rc=0; out=$("${base[@]}" RESET=$(( $(date +%s) + 900 )) DX_RATE_DEADLINE=$(( $(date +%s) + 10 )) bash "$SELF" pr view 1 2>&1) || rc=$?
  check "$rc $(cat "$t/n")" "1 1" "a reset after the deadline: fails at once"
  case $out in *"::error::GitHub's API rate limit for the App resets at "*", after this job's time: left for the next run"*) check y y "it names the reset" ;; *) check "$out" "the ::error:: line" "it names the reset" ;; esac
  rm -f "$t/n"
  local at=$(( $(date +%s) + 900 ))
  rc=0; "${base[@]}" RESET=$at DX_RATE_DEADLINE=$(( $(date +%s) + 10 )) DX_RATE_NOTE="$t/note" bash "$SELF" pr view 1 >/dev/null 2>&1 || rc=$?
  check "$rc $(cat "$t/n") $(cat "$t/note" 2>/dev/null)" "1 1 $at" "giving up: the reset noted in DX_RATE_NOTE, with no other call"
  rm -f "$t/n"
  rc=0; "${base[@]}" RESET=$((at - 100)) DX_RATE_DEADLINE=$(( $(date +%s) + 10 )) DX_RATE_NOTE="$t/note" bash "$SELF" pr view 1 >/dev/null 2>&1 || rc=$?
  check "$(cat "$t/note")" "$at" "an earlier reset leaves the later one noted"
  rm -f "$t/n"
  rc=0; out=$(DX_RATE_SLACK=0 bash "$SELF" --until $(( $(date +%s) - 10 ))) || rc=$?
  check "$rc $out" "0 " "--until a reset passed: no wait"
  rc=0; out=$(DX_RATE_SLACK=0 DX_RATE_UNTIL_MAX=1 bash "$SELF" --until $(( $(date +%s) + 900 ))) || rc=$?
  case $out in *"it waits 1 s."*) check "$rc" 0 "--until: at most DX_RATE_UNTIL_MAX" ;; *) check "$rc $out" "0 …it waits 1 s." "--until: at most DX_RATE_UNTIL_MAX" ;; esac
  rc=0; bash "$SELF" --until soon >/dev/null 2>&1 || rc=$?
  check "$rc" 64 "--until with no number: an error"
  rc=0; out=$("${base[@]}" RESET=0 DX_RATE_BACKOFF=1 DX_RATE_DEADLINE=$(( $(date +%s) + 60 )) LIMIT="You have exceeded a secondary rate limit" bash "$SELF" issue list 2>/dev/null) || rc=$?
  check "$rc $out" "0 ok" "a secondary limit: backs off and runs it again"
  rm -f "$t/n"
  rc=0; out=$("${base[@]}" RESET=0 FAILS=0 bash "$SELF" issue list 2>/dev/null) || rc=$?
  check "$rc $out $(cat "$t/n")" "0 ok 1" "no limit: one call"
  printf 'title: API rate limit exceeded again\n' > "$t/o"; printf 'gh: Not Found (HTTP 404)\n' > "$t/e"
  check "$(limit_of "$t/e" "$t/o")" "" "an issue's text on stdout is not GitHub's answer"
  printf '{"message": "API rate limit already exceeded for installation ID 1."}\n' > "$t/o"
  check "$(limit_of "$t/e" "$t/o")" "primary" "GitHub's JSON answer on stdout is"
  check "$(PATH="$t/bin:$PATH" real_gh)" "$t/bin/gh" "the real gh is the next one on PATH"
  mkdir -p "$t/wrap" && cp "$SELF" "$t/wrap/gh"
  check "$(PATH="$t/wrap:$t/bin:$PATH" real_gh)" "$t/bin/gh" "never this wrapper"
  mkdir -p "$t/state" && printf .. > "$t/state/calls"
  rc=0; out=$(PATH="$t/bin:$PATH" T="$t" RESET=1900000000 DX_RATE_STATE="$t/state" GITHUB_STEP_SUMMARY="$t/summary" bash "$SELF" --spent) || rc=$?
  case $(cat "$t/summary" 2>/dev/null) in *"ran 2 calls through gh. The App's budget left: core 0 of ?"*) check "$rc" 0 "--spent: the calls and the budget left, in the summary" ;; *) check "$rc $out" "0 …ran 2 calls…" "--spent: the calls and the budget left, in the summary" ;; esac
  # #1437: GitHub's 5xx, tried again with its stdin; given up after the tries.
  rm -f "$t/n" "$t/stdin"
  rc=0; out=$(printf '{"query":"query{x}"}' | "${base[@]}" RESET=0 DX_SERVER_BACKOFF=0 LIMIT="Server Error (HTTP 502)" bash "$SELF" api graphql --input - 2>/dev/null) || rc=$?
  check "$rc $out $(cat "$t/n") $(tr '\n' ' ' < "$t/stdin")" '0 ok 2 {"query":"query{x}"} {"query":"query{x}"} ' "a 502 on a GraphQL query: tried again, its stdin replayed"
  # A 5xx on a write may come after GitHub did it: one call, gh's own answer.
  rm -f "$t/n"
  rc=0; out=$(printf 'body' | "${base[@]}" RESET=0 FAILS=9 DX_SERVER_BACKOFF=0 LIMIT="Server Error (HTTP 502)" bash "$SELF" api repos/o/r/issues --input - 2>&1) || rc=$?
  case $out in *"a write it may have done already: not tried again"*) check "$rc $(cat "$t/n")" "1 1" "a 502 on a POST: one call, not tried again" ;; *) check "$out" "the not-tried-again line" "a 502 on a POST" ;; esac
  rm -f "$t/n"
  rc=0; printf 'body' | "${base[@]}" RESET=0 FAILS=1 DX_SERVER_BACKOFF=0 DX_SERVER_RETRY_WRITES=1 LIMIT="(HTTP 502)" bash "$SELF" issue comment 1 --body-file - >/dev/null 2>&1 || rc=$?
  check "$rc $(cat "$t/n")" "0 2" "DX_SERVER_RETRY_WRITES=1: a write tried again"
  local c want
  for c in "0|pr view 1" "0|api repos/o/r/pulls" "0|api -X GET search/issues -f q=x" "0|api graphql -f query=query{x}" \
           "0|api -H Accept:x repos/o/r" "0|search prs x" "0|run view 1" \
           "1|api repos/o/r/issues -f title=x" "1|api -X PATCH repos/o/r" "1|api --method=DELETE repos/o/r" \
           "1|api graphql -f query=mutation{x}" "1|issue create -t x" "1|issue comment 1 -b x" "1|pr create" "1|workflow run x" "1|pr merge 1"; do
    want=${c%%|*}; rc=0
    # shellcheck disable=SC2086  # the arguments, split on purpose
    DX_SERVER_RETRY_WRITES='' only_reads /dev/null ${c#*|} || rc=1
    check "$rc" "$want" "only_reads: ${c#*|}"
  done
  printf '{"query": "mutation { x }"}' > "$t/q"
  rc=0; only_reads "$t/q" api graphql --input - || rc=1; check "$rc" 1 "only_reads: a mutation on stdin is a write"
  rm -f "$t/n"
  rc=0; out=$("${base[@]}" RESET=0 FAILS=9 DX_SERVER_BACKOFF=0 DX_SERVER_TRIES=3 LIMIT="Server Error (HTTP 503)" bash "$SELF" pr view 1 2>&1) || rc=$?
  case $out in *"::error::GitHub answered HTTP 503 to \`gh pr view…\` for 3 tries over "*) check "$rc $(cat "$t/n")" "1 3" "a 503 that lasts: given up after DX_SERVER_TRIES, with gh's status" ;; *) check "$out" "the ::error:: line" "a 503 that lasts: given up" ;; esac
  # #1533: an outage noted as a rate limit only where the job opts in.
  rm -f "$t/note"
  rc=0; "${base[@]}" RESET=0 FAILS=9 DX_SERVER_BACKOFF=0 DX_SERVER_TRIES=2 DX_RATE_NOTE="$t/note" LIMIT="(HTTP 503)" bash "$SELF" pr view 1 >/dev/null 2>&1 || rc=$?
  check "$rc $(test -e "$t/note" && echo noted || echo none)" "1 none" "a 503 given up, no DX_SERVER_NOTE: no note"
  local before; before=$(date +%s)
  rc=0; "${base[@]}" RESET=0 FAILS=9 DX_SERVER_BACKOFF=0 DX_SERVER_TRIES=2 DX_SERVER_NOTE=1 DX_SERVER_LATER=600 DX_RATE_NOTE="$t/note" LIMIT="(HTTP 503)" bash "$SELF" pr view 1 >/dev/null 2>&1 || rc=$?
  out=$(cat "$t/note" 2>/dev/null || echo 0)
  if [ "$rc" = 1 ] && [ "$out" -ge $((before + 600)) ] && [ "$out" -le $(( $(date +%s) + 600 )) ]; then check ok ok "DX_SERVER_NOTE=1: a 503 given up notes now plus DX_SERVER_LATER"; else check "$rc $out" "1 ~$((before + 600))" "DX_SERVER_NOTE=1: a 503 given up notes now plus DX_SERVER_LATER"; fi
  echo 9999999999 > "$t/note"
  "${base[@]}" RESET=0 FAILS=9 DX_SERVER_BACKOFF=0 DX_SERVER_TRIES=2 DX_SERVER_NOTE=1 DX_RATE_NOTE="$t/note" LIMIT="(HTTP 503)" bash "$SELF" pr view 1 >/dev/null 2>&1
  check "$(cat "$t/note")" 9999999999 "DX_SERVER_NOTE=1: a later reset already noted is kept"
  rm -f "$t/note"
  printf 'body' | "${base[@]}" RESET=0 FAILS=9 DX_SERVER_BACKOFF=0 DX_SERVER_NOTE=1 DX_RATE_NOTE="$t/note" LIMIT="(HTTP 502)" bash "$SELF" api repos/o/r/issues --input - >/dev/null 2>&1
  check "$(test -e "$t/note" && echo noted || echo none)" none "DX_SERVER_NOTE=1: a write's 5xx, not tried again, notes nothing"
  rm -f "$t/n"
  rc=0; "${base[@]}" RESET=0 FAILS=9 DX_SERVER_BACKOFF=0 DX_SERVER_TRIES=lots LIMIT="(HTTP 502)" bash "$SELF" pr view 1 >/dev/null 2>&1 || rc=$?
  check "$rc $(cat "$t/n")" "1 4" "DX_SERVER_TRIES that is no number: the default 4"
  printf '{"message": "502 Bad Gateway"}\n' > "$t/o"; printf 'gh: (HTTP 502)\n' > "$t/e"
  check "$(limit_of /dev/null "$t/o") $(limit_of "$t/e" /dev/null)" "server server" "a 5xx, in stderr or GitHub's JSON answer"
  printf 'body: HTTP 502 in an issue\n' > "$t/o"
  check "$(limit_of /dev/null "$t/o")" "" "a 5xx in an issue's text is not GitHub's answer"
  # #1981: the model's action cut by the limit, read from its log.
  local ahead=$(( $(date +%s) + 900 )) said
  noted() { # RESET, then the files: "<exit status> <printed> <noted>"
    local r=$1 rc=0 o; shift
    rm -f "$t/note"
    o=$("${base[@]}" RESET="$r" DX_RATE_BACKOFF=60 DX_RATE_NOTE="$t/note" bash "$SELF" --note-limited "$@" 2>/dev/null) || rc=$?
    echo "$rc $o $(cat "$t/note" 2>/dev/null)"
  }
  soon() { # whether what `noted` said is now plus the backoff, noted as printed
    local rc at was; read -r rc at was <<<"$1"
    [ "$rc" = 0 ] && [ "$at" = "$was" ] && [ "$at" -ge $(( $(date +%s) + 30 )) ] && [ "$at" -le $(( $(date +%s) + 60 )) ] && echo soon || echo "$1"
  }
  event() { printf '[{"type": "system"}, {"type": "%s", "is_error": %s, "result": "%s"}]\n' "$1" "$2" "$3" > "$t/log"; }
  event result true "API rate limit exceeded for installation ID 1"
  check "$(noted "$ahead" "" "$t/nowhere" "$t/log")" "0 $ahead $ahead" "--note-limited: the limit in the action's log, its reset noted and printed"
  check "$(soon "$(noted 1 "$t/log")")" soon "--note-limited: already reset, now plus the backoff"
  printf '{"type": "system"}\nnot json\n{"type": "result", "is_error": true, "result": "Error: API rate limit already exceeded for installation ID 1."}\n' > "$t/log"
  check "$(noted "$ahead" "$t/log")" "0 $ahead $ahead" "--note-limited: one event per line, an Error: prefix"
  for said in "for user ID 7. If you reach out to GitHub Support for help, please include the request ID A:1." "for 203.0.113.9. (But here's the good news)" \
              "for 2001:db8::1" "for installation ID 1 (HTTP 403)" "for installation ID 1. (HTTP 403)" ""; do
    event result true "API rate limit exceeded${said:+ $said}"
    check "$(noted "$ahead" "$t/log")" "0 $ahead $ahead" "--note-limited: exceeded $said"
  done
  event result true "HTTP 403: You have exceeded a secondary rate limit. Please wait a few minutes before you try again."
  check "$(soon "$(noted "$ahead" "$t/log")")" soon "--note-limited: a secondary limit, now plus the backoff"
  for said in "result|false|API rate limit exceeded for installation ID 1" "user|true|API rate limit exceeded for installation ID 1" \
              "result|true|The diff handles API rate limit exceeded for installation ID 1" "result|true|API rate limit exceeded is what the diff handles" \
              "result|true|API rate limit exceeded for installation ID 1\\nand a longer answer" "result|true|You've hit your weekly limit · resets 7am (UTC)" \
              "result|true|API Error: 429 rate_limit_error" \
              "result|true|API rate limit exceeded for a diff that handles it" "result|true|API rate limit exceeded for installation ID 1 is handled here"; do
    IFS='|' read -r c want out <<<"$said"
    event "$c" "$want" "$out"
    check "$(noted "$ahead" "$t/log")" "1  " "--note-limited: not GitHub's refusal: $said"
  done
  printf 'API rate limit exceeded for installation ID 1\n' > "$t/log"
  check "$(noted "$ahead" "$t/log" "$t/nowhere" "$t")" "1  " "--note-limited: no log it can read"
  check "$(noted "$ahead")" "1  " "--note-limited: no file"
  event result true "API rate limit exceeded"
  echo 9999999999 > "$t/note"
  rc=0; out=$("${base[@]}" RESET="$ahead" DX_RATE_NOTE="$t/note" bash "$SELF" --note-limited "$t/log") || rc=$?
  check "$rc $out $(cat "$t/note")" "0 9999999999 9999999999" "--note-limited: a later reset already noted is kept, and printed"
  rc=0; out=$("${base[@]}" RESET="$ahead" DX_RATE_NOTE="$t/no/dir/note" bash "$SELF" --note-limited "$t/log" 2>/dev/null) || rc=$?
  check "$rc $out" "1 " "--note-limited: a note it cannot write is no limit noted"
  rm -f "$t/note"
  # #1980: the App's limit spent, read when the action left no log, and the
  # reset it gave noted later in the job.
  mkdir -p "$t/rl"
  # shellcheck disable=SC2016 # the fake's own variable.
  printf '#!/usr/bin/env bash\n[ -n "$ANSWER" ] || exit 1\necho "$ANSWER"\n' > "$t/rl/gh"; chmod 755 "$t/rl/gh"
  for said in "0 900|{\"resources\": {\"core\": {\"remaining\": 0, \"reset\": 900}, \"graphql\": {\"remaining\": 7, \"reset\": 950}}}|core spent" \
              "0 950|{\"resources\": {\"core\": {\"remaining\": 0, \"reset\": 900}, \"graphql\": {\"remaining\": 0, \"reset\": 950}, \"search\": {\"remaining\": 0, \"reset\": 999}}}|both spent, the later reset" \
              "1 |{\"resources\": {\"core\": {\"remaining\": 7, \"reset\": 900}, \"search\": {\"remaining\": 0, \"reset\": 999}}}|only search spent" \
              "1 |{\"resources\": {\"core\": {\"remaining\": 0, \"reset\": null}}}|no reset given" "1 |{\"message\": \"Bad credentials\"}|no limits in the answer" \
              "1 |[]|not an object" "1 |not json|no JSON" "1 ||gh failed"; do
    IFS='|' read -r want c said <<<"$said"
    rm -f "$t/note"
    rc=0; out=$(env PATH="$t/rl:$PATH" ANSWER="$c" DX_RATE_NOTE="$t/note" bash "$SELF" --spent-reset 2>/dev/null) || rc=$?
    check "$rc $out$(cat "$t/note" 2>/dev/null)" "$want" "--spent-reset: $said"
  done
  for said in "0 900 900||900" "0 950 950|950|900" "0 900 900|800|900" "1  |||" "1  ||soon" "1  ||9 9" "1  ||1234567890123" "1  ||-5"; do
    IFS='|' read -r want c out <<<"$said"
    rm -f "$t/note"; [ -z "$c" ] || echo "$c" > "$t/note"
    rc=0; said=$(DX_RATE_NOTE="$t/note" bash "$SELF" --note "$out" 2>/dev/null) || rc=$?
    check "$rc $said $(cat "$t/note" 2>/dev/null)" "$want" "--note: [$out], with [$c] noted before"
  done
  rc=0; out=$(DX_RATE_NOTE="$t/no/dir/note" bash "$SELF" --note 900 2>/dev/null) || rc=$?
  check "$rc $out" "1 " "--note: a note it cannot write is no limit noted"
  rc=0; out=$(bash "$SELF" --note 900 2>/dev/null) || rc=$?
  check "$rc $out" "1 " "--note: no DX_RATE_NOTE"
  rm -f "$t/note"
  # #1631: what a call targets, and which reads the job's token makes.
  for c in "o/r|issues|5|issue view 5 --repo o/r" "o/r|pulls|5|pr diff https://github.com/o/r/pull/5" \
           "o/r|pulls|5|api /repos/o/r/pulls/5/files?per_page=9" "o/r|issues||api repos/o/r/issues/comments/7" \
           "o/r|checks||api repos/o/r/commits/abc/check-runs" "o/r|actions||run list -R o/r -L 9" \
           "o/r|||api repos/o/r/contents/x" "|graphql||api graphql -f query=query{x}" "|pulls|2|pr view 2"; do
    want=${c%|*}
    # shellcheck disable=SC2086  # the arguments, split on purpose
    check "$(GH_REPO='' target_of ${c##*|})" "$want" "target_of: ${c##*|}"
  done
  for c in "0|api repos/O/R/issues/1" "0|pr view 2 --repo o/r" "1|pr view 2" "1|pr view 2 -R x/y" \
           "1|issue comment 1 -R o/r -b x" "1|api repos/o/r/issues -f title=x" "1|api repos/o/r/git/refs" "1|pr status -R o/r"; do
    want=${c%%|*}; rc=0
    # shellcheck disable=SC2086  # the arguments, split on purpose
    GITHUB_REPOSITORY=o/r GH_REPO='' DX_SERVER_RETRY_WRITES=1 own_read /dev/null "$(GH_REPO='' target_of ${c#*|})" ${c#*|} || rc=1
    check "$rc" "$want" "own_read: ${c#*|}"
  done
  # #1862: a private repository's 404 to the job's token is a refusal.
  : > "$t/o"
  printf 'GraphQL: Could not resolve to an issue or pull request with the number of 3. (repository.issue)\n' > "$t/e"
  check "$(job_refused "$t/e" "$t/o")" "404 not found" "job_refused: GraphQL's Could not resolve"
  printf 'gh: Not Found (HTTP 404)\n' > "$t/e"
  check "$(job_refused "$t/e" "$t/o")" "404 not found" "job_refused: gh's HTTP 404"
  : > "$t/e"; printf '{"message": "Not Found", "status": "404"}\n' > "$t/o"
  check "$(job_refused "$t/e" "$t/o")" "404 not found" "job_refused: GitHub's JSON Not Found"
  printf 'title: Not Found\nbody: Could not resolve to an issue or pull request\n' > "$t/o"
  check "$(job_refused "$t/e" "$t/o")" "" "job_refused: an issue's text on stdout is not GitHub's answer"
  mkdir -p "$t/j404" "$t/j404/state" && printf 'jobtok' > "$t/j404/token"
  cat > "$t/j404/gh" <<'FAKE'
#!/usr/bin/env bash
if [ "$1 $2" = "api rate_limit" ]; then echo '{"resources": {}}'; exit 0; fi
echo "${GH_TOKEN:-}" >> "$T/j404/tokens"
if [ "${GH_TOKEN:-}" = jobtok ] || [ "${MISSING:-}" = 1 ]; then
  echo 'GraphQL: Could not resolve to an issue or pull request with the number of 3. (repository.issue)' >&2; exit 1
fi
echo found
FAKE
  chmod 755 "$t/j404/gh"
  local j404=(env PATH="$t/j404:$PATH" T="$t" GH_TOKEN=steptok GITHUB_REPOSITORY=o/r GH_REPO='' DX_RATE_STATE="$t/j404/state" DX_JOB_TOKEN_FILE="$t/j404/token")
  rc=0; out=$("${j404[@]}" bash "$SELF" issue view 3 --repo o/r 2>"$t/j404/err") || rc=$?
  check "$rc $out $(tr '\n' ' ' < "$t/j404/tokens")" "0 found jobtok steptok " "a job's-token read Could not resolve: read again with the step's token"
  check "$(grep -c '(404 not found): read again with the step' "$t/j404/err")" 1 "its one log line"
  check "$(cat "$t/j404/state/job-token-off")" issues "the job's token off for issues only"
  rm -f "$t/j404/tokens"
  rc=0; "${j404[@]}" bash "$SELF" pr view 3 --repo o/r >/dev/null 2>&1 || rc=$?
  check "$rc $(tr '\n' ' ' < "$t/j404/tokens")" "0 jobtok steptok " "pull requests still try the job's token"
  rm -f "$t/j404/tokens" "$t/j404/state/job-token-off"
  rc=0; out=$("${j404[@]}" DX_JOB_TOKEN_FILE='' MISSING=1 bash "$SELF" issue view 3 --repo o/r 2>&1) || rc=$?
  case $out in *"Could not resolve"*) check "$rc $(tr '\n' ' ' < "$t/j404/tokens")" "1 steptok " "the step's own 404: gh's answer, one call" ;; *) check "$out" "gh's Could not resolve" "the step's own 404" ;; esac
  # #1630 C6: the debug lines split off, gh's own kept as they are.
  printf '[git remote -v]\n* Request at x\n> Authorization: token SECRET\n< HTTP/2.0 429 Too Many\n< X-Ratelimit-Resource: graphql\n< X-Ratelimit-Limit: 5000\n< X-Ratelimit-Remaining: 0\n< X-Ratelimit-Reset: 17$\n\n{"x": "SECRET"}\n* Request took 1ms\nown\n\nlast' > "$t/raw"
  split_debug "$t/raw" "$t/err" "$t/limits"
  check "$(od -An -c "$t/err" | tr -d ' \n')" 'own\n\nlast' "split_debug: gh's own stderr, byte for byte"
  check "$(cat "$t/limits")" "graphql 5000 0 ?" "split_debug: the refused answer's limits, a value that is no word as ?"
  rc=0; reads_stdin api x -F "body=@-" || rc=1; check "$rc" 0 "body=@- reads stdin"
  rc=0; reads_stdin pr view 1 || rc=1; check "$rc" 1 "pr view reads none"
  [ "$fails" -eq 0 ] || { echo "$fails failed"; exit 1; }
  echo "gh-wait.sh: all passed"
}

case "${1:-}" in
  --install) shift; install "$@" ;;
  --until) shift; until_reset "$@" ;;
  --note-limited) shift; note_limited "$@"; exit $? ;;
  --spent-reset) spent_reset; exit $? ;;
  --note) shift; note_given "$@"; exit $? ;;
  --spent) spent ;;
  --test) self_test ;;
  *) run "$@"; exit $? ;;
esac
