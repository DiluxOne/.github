#!/usr/bin/env bash
# Who may steer the autopilot (#588): issue-triage.yml's `steer` job reads
# it once when `accepted`, `autopilot:continue` or `expedite` is added, and
# once more after GitHub's API rate limit resets (#1200): one decision, in
# one place, for both steps.
#
#   steer-guard.sh          the read; it writes to GITHUB_OUTPUT
#   steer-guard.sh --test   its own checks, with a fake gh and deciders.py
#
# Outputs: ok=true|false (whether the autopilot may go on from it),
# sweep=true (a label it kept asks for the sweep, #1177), reset=<epoch>
# (the first read met the rate limit: the label stays, and it is read
# again after it).
#
# `expedite` is a decider's, as `accepted` is (#1177 C8), and one issue
# per repository carries it (C10): a list that cannot be read keeps none.
# Exit 1 of deciders.py is "may not", exit 2 "could not tell": both take
# `autopilot:continue` or `expedite` off with a comment, never taken for
# yes (`accepted`'s own refusal is issue-accepted.yml's). Exit 3 is the
# rate limit (#1200): no answer about anyone, never a denial, so the label
# stays. The first read says when to read again; the read after the reset
# (AFTER=true) first reads the label (taken off during the wait, nothing
# goes on), and, still limited, takes it off as unverified, with a comment
# that asks to put it back (fail closed: the sweep never acts on a label
# nobody verified). UNVERIFIED=true does that alone, for a job that got no
# token after the reset. In a repository at `decision-engine: table` (#2030,
# settings.py) an `accepted` nobody could verify stays on, with ok=false:
# nothing starts from it, and the hourly sweep, which there acts on nothing
# whose adder it did not read, reads them again.
#
# Environment: GITHUB_REPOSITORY, GITHUB_OUTPUT, GH_TOKEN, NUMBER, LABEL,
# SENDER; AFTER=true for the read after the reset. DX_CENTRAL is where
# deciders.py and settings.py are (.dx-central by default).
set -euo pipefail

# #1648 C2 asks for the AI line of the three comments below: "a comment ...
# the engine writes with Opus ... names Claude Opus 5.6".

# Fail closed (#1205): a label whose adder could not be verified, even
# after the reset, comes off, so the sweep never acts on it; the comment
# says it could not be verified, never that it was refused.
unverified() {
  echo "ok=false" >> "$GITHUB_OUTPUT"
  if [ "$LABEL" = accepted ] && [ "$(python3 "${DX_CENTRAL:-.dx-central}/scripts/settings.py" decision-engine "$GITHUB_REPOSITORY")" = table ]; then
    echo "::warning::Who added \`$LABEL\` could not be verified: it stays, nothing starts from it, and the hourly sweep reads them again."
    return 0
  fi
  gh issue edit "$NUMBER" --repo "$GITHUB_REPOSITORY" --remove-label "$LABEL" >/dev/null
  # shellcheck disable=SC2016 # Markdown's backticks, not a command.
  gh issue comment "$NUMBER" --repo "$GITHUB_REPOSITORY" --body "$(printf '`%s` was taken off for now: GitHub'"'"'s API rate limit left no way to verify who may add it. Nothing was refused; put it back in a while.\n\n🤖 AI-generated · Claude Opus 5.6 (Anthropic)' "$LABEL")" >/dev/null
  echo "::warning::\`$LABEL\` could not be verified after the rate limit's reset: taken off, to be put back."
}

steer() {
  local rc=0 why action first others n title reset labels
  if [ "${UNVERIFIED:-}" = true ]; then unverified; return 0; fi
  case $LABEL in accepted|expedite) action="accepted" ;; *) action="continue" ;; esac
  if [ "${AFTER:-}" = true ]; then
    labels=$(gh api "repos/$GITHUB_REPOSITORY/issues/$NUMBER/labels" --jq '.[].name') || labels=""
    if ! printf '%s\n' "$labels" | grep -qxF "$LABEL"; then
      echo "ok=false" >> "$GITHUB_OUTPUT"
      echo "\`$LABEL\` is no longer on the issue after the wait (or it could not be read): nothing goes on."
      return 0
    fi
  fi
  why=$(python3 "${DX_CENTRAL:-.dx-central}/scripts/deciders.py" may "$action" "$SENDER") || rc=$?
  echo "$why"
  if [ "$rc" = 3 ]; then
    reset=$(printf '%s\n' "$why" | sed -n 's/^rate_limited=\([0-9]\{1,12\}\)$/\1/p' | tail -1)
    if [ "${AFTER:-}" != true ] && [ -n "$reset" ]; then
      { echo "ok=false"; echo "reset=$reset"; } >> "$GITHUB_OUTPUT"
      echo "GitHub's API rate limit is spent: \`$LABEL\` stays, and who may add it is read again after the reset."
    else
      unverified
    fi
    return 0
  fi
  if [ "$rc" = 0 ] && [ "$LABEL" = expedite ]; then
    first=""
    if ! others=$(gh issue list --repo "$GITHUB_REPOSITORY" --state open --label expedite --limit 100 --json number --jq '.[].number'); then
      first="?"
    fi
    for n in $others; do [ "$n" = "$NUMBER" ] || { first=$n; break; }; done
    if [ -n "$first" ]; then
      echo "ok=false" >> "$GITHUB_OUTPUT"
      gh issue edit "$NUMBER" --repo "$GITHUB_REPOSITORY" --remove-label "$LABEL" >/dev/null
      if [ "$first" = "?" ]; then
        why="Whether another issue here already carries it could not be read now; add it again in a while."
      else
        why="#$first already carries it, and one issue per repository goes first in the core's queue: take it off #$first first."
      fi
      # shellcheck disable=SC2016 # Markdown's backticks, not a command.
      gh issue comment "$NUMBER" --repo "$GITHUB_REPOSITORY" --body "$(printf '**Not expedited:** `%s` was taken off. %s\n\n🤖 AI-generated · Claude Opus 5.6 (Anthropic)' "$LABEL" "$why")" >/dev/null
      return 0
    fi
  fi
  if [ "$rc" = 0 ]; then { echo "ok=true"; echo "sweep=true"; } >> "$GITHUB_OUTPUT"; return 0; fi
  echo "ok=false" >> "$GITHUB_OUTPUT"
  [ "$action" = continue ] || [ "$LABEL" = expedite ] || return 0
  gh issue edit "$NUMBER" --repo "$GITHUB_REPOSITORY" --remove-label "$LABEL" >/dev/null
  [ "$rc" = 1 ] || why="Who may add it could not be read now; add it again in a while, or ask a maintainer."
  title="The autopilot does not continue"; [ "$LABEL" != expedite ] || title="Not expedited"
  # shellcheck disable=SC2016 # Markdown's backticks, not a command.
  gh issue comment "$NUMBER" --repo "$GITHUB_REPOSITORY" --body "$(printf '**%s:** `%s` was taken off. %s\n\n🤖 AI-generated · Claude Opus 5.6 (Anthropic)' "$title" "$LABEL" "$why")" >/dev/null
}

self_test() {
  local dir fail=0
  dir=$(mktemp -d)
  trap 'rm -rf "$dir"' RETURN
  mkdir -p "$dir/bin" "$dir/c/scripts"
  # gh: records each call; the labels read answers $LABELS, the list $OTHERS.
  cat > "$dir/bin/gh" <<'GH'
#!/usr/bin/env bash
printf '%s %s\n' "$1" "$2" >> "$CALLS"
case "$*" in
  *"/labels"*) [ "${LABELS_FAIL:-}" = 1 ] && exit 1; printf '%s' "${LABELS:-}" | tr ',' '\n' ;;
  "issue list"*) printf '%s' "${OTHERS:-}" | tr ',' '\n' ;;
esac
GH
  chmod +x "$dir/bin/gh"
  cat > "$dir/c/scripts/deciders.py" <<'PY'
import os, sys
print(os.environ["SAY"])
sys.exit(int(os.environ["RC"]))
PY
  printf 'import os\nprint(os.environ.get("ENGINE") or "today")\n' > "$dir/c/scripts/settings.py"
  # case NAME LABEL RC SAY AFTER LABELS WANT_OUTPUT WANT_CALLS
  case_() {
    local name=$1 lbl=$2 rc=$3 say=$4 after=$5 labels=$6 want=$7 calls=$8 got n
    : > "$dir/out"; : > "$dir/calls"
    ( PATH="$dir/bin:$PATH" CALLS="$dir/calls" GITHUB_OUTPUT="$dir/out" GITHUB_REPOSITORY=o/r NUMBER=7 LABEL=$lbl SENDER=eve \
      DX_CENTRAL="$dir/c" RC=$rc SAY=$say AFTER=$after LABELS=$labels LABELS_FAIL=${FAIL:-} OTHERS=${OTHERS:-} UNVERIFIED=${UNVERIFIED:-} ENGINE=${ENGINE:-} steer ) > /dev/null
    got=$(tr '\n' ' ' < "$dir/out"); n=$(grep -c . "$dir/calls" || true)
    if [ "$got" != "$want" ] || [ "$n" != "$calls" ]; then
      echo "FAIL $name: output '$got' (want '$want'), $n gh calls (want $calls)"; fail=1
    else echo "ok   $name"; fi
  }
  case_ "a decider's continue goes" autopilot:continue 0 "eve may" "" "" "ok=true sweep=true " 0
  case_ "may not: the continue comes off" autopilot:continue 1 "eve may not" "" "" "ok=false " 2
  case_ "could not tell: the continue comes off" autopilot:continue 2 "?" "" "" "ok=false " 2
  case_ "the rate limit keeps the continue and waits" autopilot:continue 3 "rate_limited=1700000000" "" "" "ok=false reset=1700000000 " 0
  case_ "the rate limit keeps an expedite" expedite 3 "rate_limited=1700000000" "" "" "ok=false reset=1700000000 " 0
  case_ "an accepted refused is issue-accepted.yml's" accepted 1 "eve may not" "" "" "ok=false " 0
  case_ "after the reset, a decider's continue goes" autopilot:continue 0 "eve may" true "autopilot:continue" "ok=true sweep=true " 1
  case_ "after the reset, still limited, it comes off unverified" autopilot:continue 3 "rate_limited=1700000000" true "autopilot:continue" "ok=false " 3
  case_ "a rate limit with no reset comes off unverified" autopilot:continue 3 "limited" "" "" "ok=false " 2
  UNVERIFIED=true case_ "no token after the reset: it comes off unverified" expedite 0 "eve may" "" "" "ok=false " 2
  case_ "after the reset, may not" autopilot:continue 1 "eve may not" true "autopilot:continue" "ok=false " 3
  case_ "taken off during the wait: nothing goes on" autopilot:continue 0 "eve may" true "bug" "ok=false " 1
  OTHERS=3,7 case_ "a second expedite comes off" expedite 0 "eve may" "" "" "ok=false " 3
  ENGINE=table case_ "at table, an accepted that is still limited stays" accepted 3 "rate_limited=1700000000" true "accepted" "ok=false " 1
  ENGINE=table UNVERIFIED=true case_ "at table, with no token after the reset, it stays" accepted 0 "eve may" "" "" "ok=false " 0
  ENGINE=table UNVERIFIED=true case_ "at table, any other label comes off unverified" expedite 0 "eve may" "" "" "ok=false " 2
  ENGINE=compare UNVERIFIED=true case_ "at compare, as today" accepted 0 "eve may" "" "" "ok=false " 2
  [ "$fail" = 0 ] && echo "steer-guard.sh: all checks pass"
  return "$fail"
}

case "${1:-}" in
  --test) self_test ;;
  "") steer ;;
  *) echo "usage: steer-guard.sh [--test]" >&2; exit 2 ;;
esac
