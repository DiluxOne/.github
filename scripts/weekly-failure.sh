#!/usr/bin/env bash
# The nightly run on `main` failed (weekly-failure.yml; daily since #1068,
# the name kept so the open issues keep their thread): record it on the one
# open `ci:weekly` issue, or open that issue, with the Type Bug (#375). The
# pull request that fixes the failure is a `fix`, and the conventions gate
# wants a `fix` to close a Bug, so an issue without the Type would stop its
# fix until a person set it by hand.
#
#   weekly-failure.sh          records the failure
#   weekly-failure.sh find     prints the number of the open `ci:weekly`
#                              issue, opening it (as above, with RUN_URL and
#                              SHA) when there is none: the autopilot's
#                              entry (#1068 C5), so a pull request whose
#                              check fails on `main` too waits on the same
#                              one issue, never a second
#   weekly-failure.sh --test   self-test against a stand-in for gh
#
# With no open `ci:weekly` issue it opens one with the Type Bug; when GitHub
# refuses the issue with a Type (the repository has no Bug type), it opens it
# without one, so the failure is never lost. With one open, it comments the
# run on it and sets the Type Bug only when it has none: a Type a person set
# stays. GitHub drops a Type a token without push access sends, without an
# error, so the Type is read back from GitHub's answer and a Type that did
# not stick is a warning, never a failed run: the record matters more than
# its Type.
#
# The issue is born as a PRD (#1328) that passes `issue-schema.py check
# --type Bug`, read from the run by scripts/main-red.py: its failed jobs and
# steps and their `failure` annotations (the failing tests and the
# assertions' errors), its run as the reproduction, so the
# `bugfix-reproduced` lane can accept it (issue-repro.yml's `run-bug`).
# Its criteria are one per failing test (#1548); after the merge, the next
# nightly run checks it: red again, it finds no open issue (the fix closed
# it) and opens a new one. A
# run it cannot read (no `actions: read` or `checks: read`, GitHub down)
# still records the failure, with the run's link alone and a warning.
#
# An open `ci:weekly` issue whose body does not pass the schema (one opened
# before #1328) becomes that PRD the next time a failure is recorded, when
# dilux-bot writes (BOT_LOGIN): its own issue gets the runs it recorded in a
# comment, then its body rewritten as the PRD (the bot's edit lets the lane
# accept it); one another token opened, which no lane can accept, is closed
# as not planned for a new PRD issue of the bot's. Without the bot, it gets
# the run's link only, as before.
#
# Only the nightly run's own record (no argument, from weekly-failure.yml)
# reads the run as a PRD. `find` is the autopilot's: its RUN_URL is any
# workflow's run at the head of `main`, not the nightly one, so the issue
# it opens keeps the run's link and the note, never a PRD whose
# reproduction claims a nightly run (NIGHTLY, cleared by find_or_open).
#
# Environment: GITHUB_REPOSITORY (owner/name), GH_TOKEN (issues: write; to
# set a Type, dilux-bot's; actions: read and checks: read to read the run),
# RUN_URL (the failed run), SHA (the commit it ran), BOT_LOGIN (dilux-bot's
# login, set only when GH_TOKEN is its token).
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

LABEL=ci:weekly
NIGHTLY=1
TITLE="The nightly run on main failed"
NOTE="Nothing merged caused this: the run tests the code of \`main\` as it was already tested, against today's WordPress, PHP and tools. Read the run, fix what drifted in a pull request, and close this issue when a scheduled run is green again."

# Set issue $1's Type to Bug and say whether GitHub kept it.
set_bug() {
  local got
  got=$(gh api -X PATCH "repos/$GITHUB_REPOSITORY/issues/$1" -f type=Bug --jq '.type.name // ""' 2>/dev/null) || got=""
  if [ "$got" = Bug ]; then echo "#$1: Type Bug."
  else echo "::warning::#$1: GitHub did not set the Type Bug (no Bug type in the repository, or a token without push access: pass DILUX_BOT_PRIVATE_KEY); set it by hand so its fix passes the conventions gate."; fi
}

# The run's PRD (#1328): its title in $WORK/title, its body in
# $WORK/prd.md, the run's jobs and annotations in $WORK/run/ (for
# main-red.py new). Exit 1, with a warning, when the run could not be read.
build_prd() {
  local id ids
  [ -n "${NIGHTLY:-}" ] || return 1
  rm -rf "$WORK/run" "$WORK/prd.md" "$WORK/title"; mkdir -p "$WORK/run"
  if ! gh api "repos/$GITHUB_REPOSITORY/actions/runs/${RUN_URL##*/}/jobs?per_page=100" > "$WORK/run/jobs.json" 2>/dev/null \
     || ! ids=$(python3 "$HERE/main-red.py" failed-jobs "$WORK/run/jobs.json" 2>/dev/null); then
    echo "::warning::Could not read the run's jobs (the token needs actions: read): the issue records the run's link alone, not its PRD."
    rm -rf "$WORK/run"; return 1
  fi
  for id in $ids; do
    [[ "$id" =~ ^[0-9]+$ ]] || continue
    gh api "repos/$GITHUB_REPOSITORY/check-runs/$id/annotations?per_page=100" > "$WORK/run/annotations-$id.json" 2>/dev/null \
      || { echo "::warning::Could not read the annotations of the job $id (the token needs checks: read): its failed steps stand for its tests."; echo '[]' > "$WORK/run/annotations-$id.json"; }
  done
  if ! python3 "$HERE/main-red.py" prd "$WORK/run" > "$WORK/prd.json"; then
    echo "::warning::Could not write the run's PRD: the issue records the run's link alone."
    rm -rf "$WORK/run"; return 1
  fi
  python3 -c 'import json, sys; p = json.load(open(sys.argv[1])); open(sys.argv[2], "w").write(p["title"]); open(sys.argv[3], "w").write(p["body"])' \
    "$WORK/prd.json" "$WORK/title" "$WORK/prd.md"
}

record() {
  local body open type author runs title also list n state
  gh label create "$LABEL" --repo "$GITHUB_REPOSITORY" --color B60205 --description "The nightly run on main failed" --force >/dev/null || return 1
  body="The nightly run on \`main\` failed on $(date -u +%F) at \`${SHA:0:7}\`: $RUN_URL"
  open=$(gh issue list --repo "$GITHUB_REPOSITORY" --label "$LABEL" --state open --json number --jq '.[0].number // empty') || return 1
  if [ -n "$open" ]; then
    # The open issue as GitHub has it: who opened it, its body, its Type.
    if ! gh api "repos/$GITHUB_REPOSITORY/issues/$open" > "$WORK/issue.json" 2>/dev/null \
       || ! python3 -c 'import json, sys; i = json.load(open(sys.argv[1])); open(sys.argv[2], "w").write(i.get("body") or ""); open(sys.argv[3], "w").write(((i.get("user") or {}).get("login") or "") + "\n" + ((i.get("type") or {}).get("name") or ""))' \
            "$WORK/issue.json" "$WORK/open.md" "$WORK/open.txt" 2>/dev/null; then
      gh issue comment "$open" --repo "$GITHUB_REPOSITORY" --body "$body" >/dev/null || return 1
      echo "Added to #$open."
      echo "::warning::#$open: could not read its Type; left as it is."; return 0
    fi
    author=$(sed -n 1p "$WORK/open.txt"); type=$(sed -n 2p "$WORK/open.txt")
    if python3 "$HERE/issue-schema.py" check --type Bug < "$WORK/open.md" >/dev/null 2>&1; then
      # A PRD already (ours or a person's, accepted or not): a comment
      # only, its body never edited (#1328 C4). The failing tests it does
      # not name go in the comment and on its board.
      also=""
      if build_prd; then also=$(python3 "$HERE/main-red.py" new "$WORK/open.md" "$WORK/run" || true); fi
      if [ -n "$also" ]; then
        list=$(head -n 10 <<<"$also" | sed 's/^/- `/; s/$/`/')
        n=$(wc -l <<<"$also")
        [ "$n" -le 10 ] || list=$(printf '%s\n- and %s more: the run lists them' "$list" "$((n - 10))")
        body=$(printf '%s\n\nAlso failing, not named in this issue'"'"'s PRD:\n\n%s' "$body" "$list")
      fi
      gh issue comment "$open" --repo "$GITHUB_REPOSITORY" --body "$body" >/dev/null || return 1
      echo "Added to #$open."
      if [ -n "$also" ]; then
        state=$(python3 -c 'import json, sys; print(json.dumps({"also": sys.argv[1].splitlines(), "run": sys.argv[2]}))' "$also" "$RUN_URL")
        if NUMBER="$open" BODY="$WORK/open.md" python3 "$HERE/receipts.py" state set "nightly=$state" >/dev/null; then
          echo "#$open: its board names the tests also failing."
        else
          echo "::warning::#$open: could not set the tests also failing on its board (the comment names them)."
        fi
      fi
    elif [ -n "${BOT_LOGIN:-}" ] && build_prd; then
      title=$(cat "$WORK/title")
      if [ "$author" != "$BOT_LOGIN" ]; then
        # Opened by another token (the caller's, without the bot's key):
        # no lane can accept it, its proof being "opened by the lane's
        # App". A PRD issue of the bot's takes its place (#1328 C3).
        replace "$open" "$title" "$body"; return
      fi
      # The bot's own issue, opened before #1328: its body becomes the PRD
      # (#1328 C3), the runs it recorded kept first in a comment, and the
      # bot's edit lets the lane accept it (issue-repro.yml's `run-bug`).
      runs=$(grep -oE 'https://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/actions/runs/[0-9]+' "$WORK/open.md" | awk '!seen[$0]++' | sed 's/^/- /' || true)
      gh issue comment "$open" --repo "$GITHUB_REPOSITORY" --body "$(printf '%s\n\nThis issue is now the PRD of that run, read from it, so a lane can accept it. The runs it recorded before:\n\n%s' "$body" "${runs:-- none}")" >/dev/null || return 1
      gh api -X PATCH "repos/$GITHUB_REPOSITORY/issues/$open" -f title="$title" -f body="$(cat "$WORK/prd.md")" --jq '.number' >/dev/null || return 1
      echo "Added to #$open, its body rewritten as the run's PRD."
    else
      gh issue comment "$open" --repo "$GITHUB_REPOSITORY" --body "$body" >/dev/null || return 1
      echo "Added to #$open."
    fi
    if [ -n "$type" ]; then echo "#$open: keeps its Type $type."; else set_bug "$open"; fi
    return 0
  fi
  title=$TITLE
  if build_prd; then
    title=$(cat "$WORK/title"); body=$(cat "$WORK/prd.md")
  else
    body=$(printf '%s\n\n%s' "$body" "$NOTE")
  fi
  open_issue "$title" "$body"
}

# Close issue $1, which no lane can accept, for a new one with title $2
# and the PRD (#1328 C3); $3 is the failure's line. A new issue that could
# not be opened leaves the failure on the old one, and fails.
replace() {
  local old=$1 title=$2 line=$3 out new
  if ! out=$(open_issue "$title" "$(cat "$WORK/prd.md")"); then
    echo "$out"
    gh issue comment "$old" --repo "$GITHUB_REPOSITORY" --body "$line" >/dev/null || true
    return 1
  fi
  echo "$out"
  new=$(grep -oE '(Opened #|/issues/)[0-9]+' <<<"$out" | head -n 1 | grep -oE '[0-9]+$' || true)
  gh issue comment "$old" --repo "$GITHUB_REPOSITORY" --body "$(printf '%s\n\nClosed for #%s, the PRD of this run, read from it: this issue was not opened by %s, so no lane can accept it.' "$line" "${new:-?}" "$BOT_LOGIN")" >/dev/null || return 1
  gh issue close "$old" --repo "$GITHUB_REPOSITORY" --reason "not planned" >/dev/null || return 1
  echo "Closed #$old for #${new:-?}."
}

# Open the `ci:weekly` issue with title $1 and body $2, with the Type Bug,
# or without one when GitHub refuses it.
open_issue() {
  local title=$1 body=$2 answer number err
  err=$(mktemp)
  if answer=$(gh api -X POST "repos/$GITHUB_REPOSITORY/issues" -f title="$title" -f body="$body" -f "labels[]=$LABEL" -f type=Bug --jq '"\(.number) \(.type.name // "")"' 2>"$err"); then
    number=${answer%% *}
    echo "Opened #$number."
    if [ "${answer#* }" = Bug ]; then echo "#$number: Type Bug."; else set_bug "$number"; fi
    rm -f "$err"; return 0
  fi
  answer=$(cat "$err" - <<<"$answer"); rm -f "$err"
  if grep -q 'HTTP 422' <<<"$answer"; then
    # Only a refusal (the repository has no Bug type) is retried without the
    # Type: any other failure may have opened the issue already.
    echo "::warning::GitHub refused the issue with the Type Bug ($(head -c 200 <<<"$answer")); opening it without one."
    gh issue create --repo "$GITHUB_REPOSITORY" --label "$LABEL" --title "$title" --body "$body" || return 1
  else
    echo "::error::Could not open the issue: $(head -c 300 <<<"$answer")"; return 1
  fi
}

# The open `ci:weekly` issue's number, opened first when there is none
# (#1068 C5). Exit 1, printing nothing, when it could not be read or opened.
find_or_open() {
  # The run is not the nightly one: no PRD claims it is (#1328).
  local open out NIGHTLY=""
  open=$(gh issue list --repo "$GITHUB_REPOSITORY" --label "$LABEL" --state open --json number --jq '.[0].number // empty') || return 1
  if [ -n "$open" ]; then echo "$open"; return 0; fi
  out=$(record) || { echo "$out" >&2; return 1; }
  echo "$out" >&2
  open=$(grep -oE '(Opened #|/issues/)[0-9]+' <<<"$out" | head -n 1 | grep -oE '[0-9]+$' || true)
  [ -n "$open" ] || return 1
  echo "$open"
}

if [ "${1:-}" = "--test" ]; then
  fail=0
  export GITHUB_REPOSITORY=DiluxOne/example RUN_URL=https://github.com/DiluxOne/example/actions/runs/42 SHA=0123456789abcdef0123456789abcdef01234567
  is() { if [ "$2" = "$3" ]; then echo "ok   $1"; else printf 'FAIL %s\n  want: %s\n  got:  %s\n' "$1" "$3" "$2"; fail=1; fi; }
  has() { if grep -qF -- "$3" <<<"$2"; then echo "ok   $1"; else printf 'FAIL %s\n  want a line with: %s\n  got:\n%s\n' "$1" "$3" "$2"; fail=1; fi; }
  hasnt() { if grep -qF -- "$3" <<<"$2"; then printf 'FAIL %s\n  did not want: %s\n  got:\n%s\n' "$1" "$3" "$2"; fail=1; else echo "ok   $1"; fi; }
  # A stand-in for gh: logs each call on one line and answers from the
  # variables below. OPEN: the open ci:weekly issue's number (empty: none).
  # TYPE: its Type ("unreadable": the read fails); AUTHOR: who opened it,
  # its body the old two lines. CREATE: the Type GitHub
  # keeps on create ("refuse": a 422, "down": a 502).
  # PATCH: the Type GitHub keeps on a PATCH. JOBS=unreadable: the run's
  # jobs cannot be read; otherwise one job failed, with one annotation.
  log=$(mktemp)
  gh() {
    echo "$*" >> "$log"
    case "$1 $2" in
      "api repos/"*"/actions/runs/"*) [ "${JOBS:-}" = unreadable ] && return 1
        echo '{"jobs":[{"id":5,"name":"E2E","conclusion":"failure","steps":[{"name":"Playwright","conclusion":"failure"}]}]}'; return 0 ;;
      "api repos/"*"/check-runs/"*) echo '[{"path":"tests/a.spec.ts","start_line":9,"annotation_level":"failure","message":"Expected 200, received 404"}]'; return 0 ;;
    esac
    case "$1 $2 ${3:-}" in
      "issue list "*) echo "${OPEN:-}" ;;
      "api -X POST") case "${CREATE:-}" in refuse) echo "gh: Validation Failed (HTTP 422)" >&2; return 1 ;; down) echo "gh: Bad Gateway (HTTP 502)" >&2; return 1 ;; esac; echo "7 ${CREATE:-}" ;;
      "issue comment "*) [ "${COMMENT:-}" = fails ] && return 1; true ;;
      "api -X PATCH") echo "${PATCH:-}" ;;
      "api repos/"*) [ "${TYPE:-}" = unreadable ] && return 1
        if [ -n "${TYPE:-}" ]; then type="{\"name\":\"$TYPE\"}"; else type=null; fi
        printf '{"user":{"login":"%s"},"body":"old: %s","type":%s}\n' "${AUTHOR:-someone}" "https://github.com/$GITHUB_REPOSITORY/actions/runs/40" "$type" ;;
      "issue create "*) echo "https://github.com/$GITHUB_REPOSITORY/issues/7" ;;
    esac
  }
  run() { : > "$log"; status=0; out=$(record 2>&1) || status=$?; calls=$(cat "$log"); }

  OPEN="" CREATE=Bug run
  has "C1: no open issue, so it is opened with the Type Bug" "$calls" "api -X POST repos/$GITHUB_REPOSITORY/issues -f title=$TITLE"
  has "C1: with the Type Bug" "$calls" "-f type=Bug"
  has "C1: and the ci:weekly label" "$calls" "-f labels[]=ci:weekly"
  has "C1: the body links the run" "$calls" "at \`0123456\` ($RUN_URL)"
  has "#1328 C1: the body is the run's PRD, its failing test and error" "$calls" "when \`tests/a.spec.ts:9\` runs, then it passes"
  has "#1328 C1: with its error" "$calls" "Expected 200, received 404"
  hasnt "C1: a Type kept on create needs no PATCH" "$calls" "-X PATCH"
  is "C1: the run passes" "$status" 0
  is "C1: says what it did" "$out" "$(printf 'Opened #7.\n#7: Type Bug.')"

  OPEN="" CREATE=Bug JOBS=unreadable run
  has "#1328: a run it cannot read still opens the issue, with the run's link" "$calls" "at \`0123456\`: $RUN_URL"
  has "#1328: and says why it is not a PRD" "$out" "::warning::Could not read the run's jobs"
  is "#1328: and the run passes" "$status" 0

  OPEN="" CREATE="" PATCH="" run
  has "a Type dropped on create is set again" "$calls" "api -X PATCH repos/$GITHUB_REPOSITORY/issues/7 -f type=Bug"
  has "and one that does not stick is a warning" "$out" "::warning::#7: GitHub did not set the Type Bug"

  OPEN="" CREATE=refuse run
  has "a refused Type still opens the issue, without one" "$calls" "issue create --repo $GITHUB_REPOSITORY --label ci:weekly --title $TITLE"
  has "and says so" "$out" "::warning::GitHub refused the issue with the Type Bug"
  is "and the run passes" "$status" 0

  OPEN="" CREATE=down run
  hasnt "any other failure opens no second issue" "$calls" "issue create"
  has "and is an error" "$out" "::error::Could not open the issue: gh: Bad Gateway (HTTP 502)"
  is "that fails the run" "$status" 1

  OPEN=12 TYPE="" PATCH=Bug run
  has "C2: an open issue gets the run as a comment" "$calls" "issue comment 12 --repo $GITHUB_REPOSITORY --body"
  has "C2: and, with no Type, the Type Bug" "$calls" "api -X PATCH repos/$GITHUB_REPOSITORY/issues/12 -f type=Bug"
  hasnt "C2: and no new issue" "$calls" "-X POST"
  is "C2: says what it did" "$out" "$(printf 'Added to #12.\n#12: Type Bug.')"

  OPEN=12 TYPE=Task run
  has "C3: an open issue with a Type gets the comment" "$calls" "issue comment 12"
  hasnt "C3: and keeps its Type" "$calls" "-X PATCH"
  has "C3: and says so" "$out" "#12: keeps its Type Task."

  OPEN=12 TYPE=unreadable run
  has "a Type it cannot read still gets the comment" "$calls" "issue comment 12"
  hasnt "and is left as it is" "$calls" "-X PATCH"
  has "with a warning" "$out" "::warning::#12: could not read its Type"

  OPEN=12 TYPE=Bug AUTHOR="dilux-bot[bot]" BOT_LOGIN="dilux-bot[bot]" run
  has "#1328 C3: the bot's old issue gets its runs in a comment" "$calls" "- https://github.com/$GITHUB_REPOSITORY/actions/runs/40"
  has "#1328 C3: and its body rewritten as the PRD" "$calls" "api -X PATCH repos/$GITHUB_REPOSITORY/issues/12 -f title=$TITLE -f body=<!-- dx-main-red -->"
  hasnt "#1328 C3: and no new issue" "$calls" "-X POST"
  OPEN=12 TYPE=Bug AUTHOR="github-actions[bot]" BOT_LOGIN="dilux-bot[bot]" CREATE=Bug run
  has "#1328 C3: another's old issue is replaced by a PRD issue" "$calls" "api -X POST repos/$GITHUB_REPOSITORY/issues"
  has "#1328 C3: and closed as not planned" "$calls" "issue close 12 --repo $GITHUB_REPOSITORY --reason not planned"
  hasnt "#1328 C3: its body untouched" "$calls" "api -X PATCH repos/$GITHUB_REPOSITORY/issues/12 -f title"
  OPEN=12 TYPE=Bug AUTHOR="github-actions[bot]" run
  hasnt "#1328 C3: without the bot's key, nothing is replaced" "$calls" "issue close"

  OPEN=12 COMMENT=fails run
  is "a comment GitHub refuses fails the run" "$status" 1
  hasnt "and touches no Type" "$calls" "-X PATCH"

  find_run() { : > "$log"; status=0; out=$(find_or_open 2>/dev/null) || status=$?; calls=$(cat "$log"); }
  OPEN=12 find_run
  is "#1068 C5: find prints the open issue's number" "$out" "12"
  hasnt "#1068 C5: and opens no second one, nor comments" "$calls" "-X POST"
  OPEN="" CREATE=Bug find_run
  is "#1068 C5: with none open, find opens it and prints its number" "$out $status" "7 0"
  has "#1068 C5: the one issue, Type Bug, with the run" "$calls" "-f type=Bug"
  hasnt "#1328: find's run is not the nightly one, so no PRD claims it" "$calls" "dx-main-red"
  hasnt "#1328: nor reads its jobs" "$calls" "/actions/runs/42/jobs"
  has "#1328: the run's link and the note instead" "$calls" "at \`0123456\`: $RUN_URL"
  OPEN="" CREATE=refuse find_run
  is "#1068 C5: opened without a Type, find still prints its number" "$out $status" "7 0"
  OPEN="" CREATE=down find_run
  is "#1068 C5: one that could not be opened prints nothing, and fails" "$out $status" " 1"

  unset -f gh; rm -f "$log"
  [ "$fail" -eq 0 ] && echo "all tests passed"
  exit "$fail"
fi

case "${1:-}" in
  "") record ;;
  find) find_or_open ;;
  *) echo "usage: weekly-failure.sh [find|--test]" >&2; exit 2 ;;
esac
