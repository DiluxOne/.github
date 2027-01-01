#!/usr/bin/env bash
# Who may add `accepted` (#588), read once when the label is added and once
# more after GitHub's API rate limit resets (#1200): one decision, in one
# place, for both steps of issue-accepted.yml's `ready` job (#1205).
#
#   accept-guard.sh          the read; it writes to GITHUB_OUTPUT
#   accept-guard.sh --test   its own checks, with a fake gh and deciders.py
#
# Outputs: passed=true (a decider added it: the check and the seal run),
# refused=true (nothing is checked nor sealed), reset=<epoch> (the first
# read met the rate limit: the label stays, and it is read again after it).
#
# Exit 3 of deciders.py is the rate limit: no answer about anyone, so the
# label stays. The first read says when to read again; the read after the
# reset (AFTER=true), still limited, checks and seals nothing. Exit 1 is
# "may not", exit 2 "could not tell": both take the label off with a
# comment, never taken for yes. After the reset, the label is read first:
# a maintainer who took it off during the wait holds the issue, and
# nothing is checked nor sealed (#1205).
#
# In a repository at `decision-engine: table` (#2030, settings.py) a refusal,
# exit 1 or 2, is the table's step instead (step_run.py run --at guard):
# the label comes off only where the facts say that who added it does not
# decide here. Where nobody could tell, it stays, and the hourly sweep reads
# them again. refused=true either way: nothing is checked nor sealed here.
#
# Environment: GITHUB_REPOSITORY, GITHUB_OUTPUT, GH_TOKEN, NUMBER, LABEL,
# SENDER; AFTER=true for the read after the reset. DX_CENTRAL is where
# deciders.py, settings.py and step_run.py are (.dx-central by default).
set -euo pipefail

guard() {
  local rc=0 why reset labels
  if [ "${AFTER:-}" = true ]; then
    # The label, before anything: still there, or nothing goes on.
    labels=$(gh api "repos/$GITHUB_REPOSITORY/issues/$NUMBER/labels" --jq '.[].name') || labels=""
    if ! printf '%s\n' "$labels" | grep -qxF "$LABEL"; then
      echo "refused=true" >> "$GITHUB_OUTPUT"
      echo "\`$LABEL\` is no longer on the issue after the wait (or it could not be read): nothing is checked nor sealed."
      return 0
    fi
  fi
  why=$(python3 "${DX_CENTRAL:-.dx-central}/scripts/deciders.py" may accepted "$SENDER") || rc=$?
  echo "$why"
  if [ "$rc" = 0 ]; then echo "passed=true" >> "$GITHUB_OUTPUT"; return 0; fi
  if [ "$rc" = 3 ]; then
    reset=$(printf '%s\n' "$why" | sed -n 's/^rate_limited=\([0-9]\{1,12\}\)$/\1/p' | tail -1)
    if [ "${AFTER:-}" != true ] && [ -n "$reset" ]; then
      echo "reset=$reset" >> "$GITHUB_OUTPUT"
      echo "GitHub's API rate limit is spent: \`$LABEL\` stays, and who may add it is read again after the reset."
      return 0
    fi
    echo "refused=true" >> "$GITHUB_OUTPUT"
    echo "::warning::GitHub's API rate limit is still spent: \`$LABEL\` stays, and nothing is checked nor sealed; add it again in a while."
    return 0
  fi
  echo "refused=true" >> "$GITHUB_OUTPUT"
  if [ "$(python3 "${DX_CENTRAL:-.dx-central}/scripts/settings.py" decision-engine "$GITHUB_REPOSITORY")" = table ]; then
    python3 "${DX_CENTRAL:-.dx-central}/scripts/step_run.py" run "$GITHUB_REPOSITORY" "$NUMBER" --at guard \
      || echo "::warning::The table's step could not be carried out: \`$LABEL\` stays, nothing is sealed, and the hourly sweep reads who added it again."
    return 0
  fi
  gh issue edit "$NUMBER" --repo "$GITHUB_REPOSITORY" --remove-label "$LABEL" >/dev/null
  [ "$rc" = 1 ] || why="Who may add it could not be read now; add it again in a while, or ask a maintainer."
  # shellcheck disable=SC2016 # Markdown's backticks, not a command.
  gh issue comment "$NUMBER" --repo "$GITHUB_REPOSITORY" --body "$(printf '**Not accepted:** `%s` was taken off. %s\n\n🤖 AI-generated · Claude Opus 5.6 (Anthropic)' "$LABEL" "$why")" >/dev/null
}

self_test() {
  local dir fail=0
  dir=$(mktemp -d)
  trap 'rm -rf "$dir"' RETURN
  mkdir -p "$dir/bin" "$dir/c/scripts"
  # gh: records each call; the labels read answers $LABELS.
  cat > "$dir/bin/gh" <<'EOF'
#!/usr/bin/env bash
printf '%s %s\n' "$1" "$2" >> "$CALLS"
case "$*" in *"/labels"*) [ "${LABELS_FAIL:-}" = 1 ] && exit 1; printf '%s' "${LABELS:-}" | tr ',' '\n' ;; esac
EOF
  chmod +x "$dir/bin/gh"
  cat > "$dir/c/scripts/deciders.py" <<'EOF'
import os, sys
print(os.environ["SAY"])
sys.exit(int(os.environ["RC"]))
EOF
  printf 'import os\nprint(os.environ.get("ENGINE") or "today")\n' > "$dir/c/scripts/settings.py"
  printf 'import os, sys\nopen(os.environ["CALLS"], "a").write("table " + " ".join(sys.argv[1:]) + "\\n")\n' > "$dir/c/scripts/step_run.py"
  # case NAME RC SAY AFTER LABELS WANT_OUTPUT WANT_CALLS(grep -c of gh calls)
  case_() {
    local name=$1 rc=$2 say=$3 after=$4 labels=$5 want=$6 calls=$7 got n
    : > "$dir/out"; : > "$dir/calls"
    ( PATH="$dir/bin:$PATH" CALLS="$dir/calls" GITHUB_OUTPUT="$dir/out" GITHUB_REPOSITORY=o/r NUMBER=7 LABEL=accepted SENDER=eve \
      DX_CENTRAL="$dir/c" RC=$rc SAY=$say AFTER=$after LABELS=$labels LABELS_FAIL=${FAIL:-} ENGINE=${ENGINE:-} guard ) > /dev/null
    got=$(tr '\n' ' ' < "$dir/out"); n=$(grep -c . "$dir/calls" || true)
    if [ "$got" != "$want" ] || [ "$n" != "$calls" ]; then
      echo "FAIL $name: output '$got' (want '$want'), $n gh calls (want $calls)"; fail=1
    else echo "ok   $name"; fi
  }
  case_ "a decider passes" 0 "eve may" "" "" "passed=true " 0
  case_ "the first rate limit waits" 3 "rate_limited=1700000000" "" "" "reset=1700000000 " 0
  case_ "a rate limit with no reset refuses" 3 "limited" "" "" "refused=true " 0
  case_ "may not: the label comes off" 1 "eve may not" "" "" "refused=true " 2
  case_ "could not tell: the label comes off" 2 "?" "" "" "refused=true " 2
  case_ "after the reset, a decider passes" 0 "eve may" true "bug,accepted" "passed=true " 1
  case_ "after the reset, still limited, refuses" 3 "rate_limited=1700000000" true "accepted" "refused=true " 1
  case_ "after the reset, may not" 1 "eve may not" true "accepted" "refused=true " 3
  case_ "taken off during the wait: nothing goes on" 0 "eve may" true "bug" "refused=true " 1
  FAIL=1 case_ "the labels unread after the wait: nothing goes on" 0 "eve may" true "accepted" "refused=true " 1
  ENGINE=table case_ "at table, could not tell: the table's step alone" 2 "?" "" "" "refused=true " 1
  ENGINE=table case_ "at table, may not: the table's step alone" 1 "eve may not" "" "" "refused=true " 1
  ENGINE=table case_ "at table, a decider passes" 0 "eve may" "" "" "passed=true " 0
  ENGINE=compare case_ "at compare, as today" 2 "?" "" "" "refused=true " 2
  [ "$fail" = 0 ] && echo "accept-guard.sh: all checks pass"
  return "$fail"
}

case "${1:-}" in
  --test) self_test ;;
  "") guard ;;
  *) echo "usage: accept-guard.sh [--test]" >&2; exit 2 ;;
esac
