#!/usr/bin/env bash
# Room on a GitHub-hosted runner's disk before `make pre-pr` (#1138): the
# autopilot's work and verify jobs run it first, so a plugin whose check
# starts several wp-env stacks does not run out of disk. It removes the
# toolchains the image carries that no check of the organisation uses, and
# the Docker images it caches, and says how much room it made. On any other
# runner (RUNNER_ENVIRONMENT is not github-hosted) it removes nothing.
#
#   runner-room.sh          on the runner
#   runner-room.sh --test   self-test (ROOT: a fake filesystem)
set -euo pipefail

UNUSED=(/usr/share/dotnet /usr/local/lib/android /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache/CodeQL /usr/share/swift /usr/local/share/powershell /usr/local/julia*)

free_kb() { df -Pk "${ROOT:-/}" | awk 'NR == 2 { print $4 }'; }

room() {
  if [ "${RUNNER_ENVIRONMENT:-}" != github-hosted ]; then
    echo "Not a GitHub-hosted runner: nothing removed."
    return 0
  fi
  local before after sudo="" path
  before=$(free_kb)
  if [ -z "${ROOT:-}" ] && command -v sudo >/dev/null 2>&1; then sudo=sudo; fi
  for path in "${UNUSED[@]}"; do
    for each in ${ROOT:-}$path; do
      [ -e "$each" ] && $sudo rm -rf -- "$each"
    done
  done
  if [ -z "${ROOT:-}" ] && command -v docker >/dev/null 2>&1; then docker image prune -af >/dev/null 2>&1 || true; fi
  after=$(free_kb)
  echo "Room on the runner: $(( (after - before) / 1048576 )) GB more, $(( after / 1048576 )) GB free."
}

self_test() {
  local d fail=0
  d=$(mktemp -d); trap 'rm -rf "$d"' RETURN
  mkdir -p "$d/usr/share/dotnet/x" "$d/opt/ghc" "$d/usr/bin/php"
  ROOT=$d RUNNER_ENVIRONMENT=self-hosted room >/dev/null
  [ -d "$d/usr/share/dotnet" ] || { echo "FAIL a self-hosted runner loses nothing"; fail=1; }
  ROOT=$d RUNNER_ENVIRONMENT=github-hosted room >/dev/null
  [ ! -e "$d/usr/share/dotnet" ] && [ ! -e "$d/opt/ghc" ] || { echo "FAIL a hosted runner loses the unused toolchains"; fail=1; }
  [ -d "$d/usr/bin/php" ] || { echo "FAIL what the checks use stays"; fail=1; }
  [ "$fail" = 0 ] && echo "all tests passed"
  return "$fail"
}

if [ "${1:-}" = --test ]; then self_test; else room; fi
