#!/usr/bin/env bash
# Whether a readme says its next version is ready.
#
#   release-ready.sh readme.txt
#
# Reads the newest entry under `== Changelog ==`: its heading (`= X.Y.Z =` or
# `= Unreleased =`) and the first non-blank line under it, before the next
# heading. Prints "<heading>\t<first line>" and exits 0 when the entry is
# ready, 1 when that first line is `Unreleased.` (or `Unreleased`): the hold
# that keeps the release job from creating a deployment. A changelog fragment
# beside the readme (changelog.d/<n>.md, #452) holds it too: a change is
# waiting for the release pull request to write it in. Exits 2 when the
# readme has no changelog entry at all and no fragment waits, which the
# release job treats as ready (its own changelog step then refuses the
# missing entry). Before a plugin's first version (FIRST_VERSION=true, no
# X.Y.Z tag, #1150) a fragment holds nothing: the changelog is the readme's,
# written by hand, and the release ignores changelog.d/.
#
#   release-ready.sh --newest readme.txt
#   release-ready.sh --notes readme.txt X.Y.Z
#
# The version of the newest entry under `== Changelog ==` (empty when it is
# not `= X.Y.Z =`), and the lines of the entry `= X.Y.Z =` there: never a
# heading of another section, such as `== Upgrade Notice ==`, which a
# wordpress.org readme often puts before the changelog (#1169).
#
#   release-ready.sh --test
#
# Runs its own tests.
set -euo pipefail

# "<heading>\t<first non-blank line before the next heading>"; the line is
# empty when the entry has nothing under it; nothing at all when there is
# no entry under `== Changelog ==`.
first_entry() {
  awk '
    { sub(/\r$/, "") }
    /^== Changelog ==$/ { c = 1; next }
    c && /^= .* =$/ { if (h) exit; h = 1; heading = $0; next }
    h && NF { out = heading "\t" $0; exit }
    END { if (h) print (out == "" ? heading "\t" : out) }
  ' "$1"
}

newest() {
  local heading
  heading=$(first_entry "$1" | cut -f1)
  [[ "$heading" =~ ^=\ ([0-9]+\.[0-9]+\.[0-9]+)\ =$ ]] && printf '%s\n' "${BASH_REMATCH[1]}"
  return 0
}

notes() {
  awk -v head="= $2 =" '
    { sub(/\r$/, "") }
    /^== .* ==$/ { c = ($0 == "== Changelog =="); if (found) exit; next }
    c && $0 == head { found = 1; next }
    found && /^=/ { exit }
    found { print }
  ' "$1"
}

# Whether a changelog fragment waits beside the readme (#452).
fragments() {
  [ "${FIRST_VERSION:-}" != true ] || return 1
  find "$(dirname "$1")/changelog.d" -maxdepth 1 -type f -name '*.md' 2>/dev/null | grep -q .
}

ready() {
  local line
  line=$(first_entry "$1")
  if [ -z "$line" ]; then
    fragments "$1" || return 2
    printf '= Unreleased =\t\n'
    return 1
  fi
  printf '%s\n' "$line"
  case "${line#*	}" in
    Unreleased.|Unreleased) return 1 ;;
  esac
  ! fragments "$1"
}

test_case() {
  local name=$1 expected=$2 body=$3 fragment=${4:-} dir tmp rc
  dir=$(mktemp -d); tmp=$dir/readme.txt
  printf '%s\n' "$body" > "$tmp"
  if [ -n "$fragment" ]; then mkdir -p "$dir/changelog.d" && printf '%s\n' "$fragment" > "$dir/changelog.d/7.md"; fi
  rc=0; ready "$tmp" >/dev/null || rc=$?
  rm -rf "$dir"
  if [ "$rc" -eq "$expected" ]; then echo "ok   $name"; else echo "FAIL $name: exit $rc, expected $expected"; return 1; fi
}

expect() {
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: '$2', expected '$3'"; return 1; fi
}

if [ "${1:-}" = "--test" ]; then
  fail=0
  test_case "held: Unreleased. under the version"    1 $'== Changelog ==\n\n= 2.0.0 =\nUnreleased.\n\n* A bullet.\n\n= 1.0.0 =\nFirst.' || fail=1
  test_case "held: no dot"                            1 $'== Changelog ==\n\n= 2.0.0 =\nUnreleased\n\n= 1.0.0 =\nFirst.' || fail=1
  test_case "held: under = Unreleased = heading"      1 $'== Changelog ==\n\n= Unreleased =\nUnreleased.\n* A bullet.' || fail=1
  test_case "ready: notes written"                    0 $'== Changelog ==\n\n= 2.0.0 =\n\n* A bullet.\n* Another.\n\n= 1.0.0 =\nFirst.' || fail=1
  test_case "ready: empty newest entry is not held by the previous one" 0 $'== Changelog ==\n\n= 2.0.0 =\n\n= 1.0.0 =\nUnreleased.\nFirst.' || fail=1
  test_case "ready: Unreleased. only in an older entry" 0 $'== Changelog ==\n\n= 2.0.0 =\n* Done.\n\n= 1.0.0 =\nUnreleased.' || fail=1
  test_case "ready: Unreleased. as a bullet is a bullet" 0 $'== Changelog ==\n\n= 2.0.0 =\n* Unreleased.' || fail=1
  test_case "no entry"                                2 $'== Description ==\nNothing here.' || fail=1
  test_case "no changelog section"                    2 $'= 2.0.0 =\nUnreleased.' || fail=1
  test_case "held: CRLF line endings"                 1 $'== Changelog ==\r\n\r\n= 2.0.0 =\r\nUnreleased.\r\n' || fail=1
  test_case "#452 held: a fragment waits, the readme is written" 1 $'== Changelog ==\n\n= 2.0.0 =\n* Done.' '* Fixed.' || fail=1
  test_case "#452 held: a fragment waits, no entry yet" 1 $'== Description ==\nNothing here.' '* Fixed.' || fail=1
  test_case "#452 ready: no fragment, the readme written" 0 $'== Changelog ==\n\n= 2.0.0 =\n* Fixed.' || fail=1
  FIRST_VERSION=true test_case "#1150 ready: a fragment holds nothing before the first version" 0 $'== Changelog ==\n\n= 1.0.0 =\n* First.' '* Fixed.' || fail=1
  FIRST_VERSION=true test_case "#1150 held: the hold still holds before the first version" 1 $'== Changelog ==\n\n= 1.0.0 =\nUnreleased.\n* First.' '* Fixed.' || fail=1
  notice=$'=== P ===\n\n== Upgrade Notice ==\n\n= 3.0.0 =\nNeeds PHP 8.3.\n\n= 2.0.0 =\nOld.\n\n== Changelog ==\n\n= 3.0.0 =\n* New.\n\n= 2.0.0 =\n* Older.\n\n== Other Notes ==\n\n= 9.9.9 =\nNot a version.'
  d=$(mktemp -d); printf '%s\n' "$notice" > "$d/readme.txt"
  expect "#1169 newest: the changelog's, not the Upgrade Notice's" "$(newest "$d/readme.txt")" 3.0.0 || fail=1
  expect "#1169 notes: the changelog's entry alone" "$(notes "$d/readme.txt" 3.0.0 | tr '\n' '|')" '* New.||' || fail=1
  printf '== Changelog ==\n\n= Unreleased =\n* A.\n' > "$d/readme.txt"
  expect "#1169 newest: empty for = Unreleased =" "$(newest "$d/readme.txt")" "" || fail=1
  rm -rf "$d"
  [ "$fail" -eq 0 ] && echo "all tests passed"
  exit "$fail"
fi

case "${1:-}" in
  --newest) [ -f "${2:-}" ] || { echo "usage: release-ready.sh --newest <readme.txt>" >&2; exit 64; }; newest "$2"; exit 0 ;;
  --notes) [ -f "${2:-}" ] && [ -n "${3:-}" ] || { echo "usage: release-ready.sh --notes <readme.txt> <X.Y.Z>" >&2; exit 64; }; notes "$2" "$3"; exit 0 ;;
esac
[ $# -eq 1 ] && [ -f "$1" ] || { echo "usage: release-ready.sh <readme.txt> | --newest <readme.txt> | --notes <readme.txt> <X.Y.Z> | --test" >&2; exit 64; }
ready "$1"
