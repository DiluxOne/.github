#!/usr/bin/env bash
# Room on a GitHub-hosted runner's disk before `make pre-pr` (#1138): the
# autopilot's work and verify jobs run it first, from the repository's
# checkout, so a plugin whose check starts several wp-env stacks does not run
# out of disk. What it removes is its kind's (kinds/<kind>/pack.yml
# `runner-room`, the toolchains that kind's checks never use; `kind:` in the
# repository's .github/review-policy.yml), with the Docker images the runner
# caches; a repository of no kind, or a kind that lists none, loses nothing.
# It says how much room it made. On any other runner (RUNNER_ENVIRONMENT is
# not github-hosted) it removes nothing.
#
#   runner-room.sh [CENTRAL]   on the runner (CENTRAL: DiluxOne/.github's
#                              checkout, default .dx-central)
#   runner-room.sh --test      self-test (ROOT: a fake filesystem)
set -euo pipefail

# The kind's list: absolute paths (a glob allowed), one per line. It is read
# as the engine reads YAML (scripts/policy.py load_yaml): with yq on the
# runners, whose python3 has no PyYAML; with PyYAML where there is no yq. A
# list neither can read fails `unused`, and room() then removes nothing and
# warns (#1140): making room only saves disk, it never fails the job.
unused() {
  local central=${1:-.dx-central} kind pack json
  kind=$(sed -n 's/^kind:[[:space:]]*\([A-Za-z0-9_-]*\).*/\1/p' .github/review-policy.yml 2>/dev/null | head -n 1)
  pack="$central/kinds/$kind/pack.yml"
  [ -n "$kind" ] && [ -f "$pack" ] || return 0
  if command -v yq >/dev/null 2>&1; then
    json=$(yq -o=json '.["runner-room"] // []' "$pack" 2>/dev/null) || json=""
  else
    json=$(python3 -I -c 'import json, sys, yaml
print(json.dumps((yaml.safe_load(open(sys.argv[1])) or {}).get("runner-room") or []))' "$pack" 2>/dev/null) || json=""
  fi
  if [ -z "$json" ] || ! printf '%s' "$json" | python3 -I -c 'import json, sys
ps = json.load(sys.stdin)
if not isinstance(ps, list): sys.exit(1)
for p in ps:
    if isinstance(p, str) and p.startswith("/") and ".." not in p: print(p)'; then
    return 1
  fi
}

free_kb() { df -Pk "${ROOT:-/}" | awk 'NR == 2 { print $4 }'; }

room() {
  if [ "${RUNNER_ENVIRONMENT:-}" != github-hosted ]; then
    echo "Not a GitHub-hosted runner: nothing removed."
    return 0
  fi
  local before after sudo="" path paths
  if ! paths=$(unused "${1:-}"); then
    echo "::warning::The runner-room list of the repository's kind could not be read (no yq and no PyYAML, or a list they refuse): nothing removed."
    return 0
  fi
  if [ -z "$paths" ]; then echo "The repository's kind lists nothing to remove."; return 0; fi
  before=$(free_kb)
  if [ -z "${ROOT:-}" ] && command -v sudo >/dev/null 2>&1; then sudo=sudo; fi
  for path in $paths; do
    for each in ${ROOT:-}$path; do
      [ -e "$each" ] && $sudo rm -rf -- "$each"
    done
  done
  if [ -z "${ROOT:-}" ] && command -v docker >/dev/null 2>&1; then docker image prune -af >/dev/null 2>&1 || true; fi
  after=$(free_kb)
  echo "Room on the runner: $(( (after - before) / 1048576 )) GB more, $(( after / 1048576 )) GB free."
}

self_test() {
  local d c fail=0 here
  here=$(cd "$(dirname "$0")/.." && pwd)
  d=$(mktemp -d); c=$(mktemp -d); trap 'rm -rf "$d" "$c"' RETURN
  mkdir -p "$d/usr/share/dotnet/x" "$d/opt/ghc" "$d/usr/bin/php" "$c/kinds/k" "$c/repo/.github"
  printf 'runner-room: [/usr/share/dotnet, /opt/ghc]\n' > "$c/kinds/k/pack.yml"
  printf 'kind: k\n' > "$c/repo/.github/review-policy.yml"
  (cd "$c/repo" && ROOT=$d RUNNER_ENVIRONMENT=self-hosted room "$c") >/dev/null
  [ -d "$d/usr/share/dotnet" ] || { echo "FAIL a self-hosted runner loses nothing"; fail=1; }
  printf 'kind: other\n' > "$c/repo/.github/review-policy.yml"
  (cd "$c/repo" && ROOT=$d RUNNER_ENVIRONMENT=github-hosted room "$c") >/dev/null
  [ -d "$d/usr/share/dotnet" ] || { echo "FAIL a kind that lists nothing loses nothing"; fail=1; }
  printf 'kind: k\n' > "$c/repo/.github/review-policy.yml"
  (cd "$c/repo" && ROOT=$d RUNNER_ENVIRONMENT=github-hosted room "$c") >/dev/null
  [ ! -e "$d/usr/share/dotnet" ] && [ ! -e "$d/opt/ghc" ] || { echo "FAIL a hosted runner loses its kind's unused toolchains"; fail=1; }
  [ -d "$d/usr/bin/php" ] || { echo "FAIL what the checks use stays"; fail=1; }
  # The checkout's own yaml.py or json.py never runs here (python3 -I).
  mkdir -p "$d/usr/share/dotnet"
  printf 'import os; os.makedirs("%s/owned", exist_ok=True)\n' "$d" > "$c/repo/yaml.py"
  cp "$c/repo/yaml.py" "$c/repo/json.py"
  (cd "$c/repo" && ROOT=$d RUNNER_ENVIRONMENT=github-hosted room "$c") >/dev/null 2>&1 || true
  [ ! -e "$d/owned" ] || { echo "FAIL a yaml.py or json.py in the checkout ran"; fail=1; }
  rm -f "$c/repo/yaml.py" "$c/repo/json.py"
  # The runner's python3 has no PyYAML (#1140): its yq reads the list.
  local b tool out
  b="$c/bin"; mkdir -p "$b"
  for tool in bash sed head df awk rm; do ln -s "$(command -v "$tool")" "$b/$tool"; done
  printf '#!/usr/bin/env bash\ncase "$*" in *import*yaml*) echo "ModuleNotFoundError: No module named yaml" >&2; exit 1;; esac\nexec %s "$@"\n' "$(command -v python3)" > "$b/python3"
  printf '#!/usr/bin/env bash\necho "[\\"/usr/share/dotnet\\", \\"/opt/ghc\\"]"\n' > "$b/yq"
  chmod +x "$b/python3" "$b/yq"
  mkdir -p "$d/usr/share/dotnet" "$d/opt/ghc"
  (cd "$c/repo" && PATH=$b ROOT=$d RUNNER_ENVIRONMENT=github-hosted room "$c") >/dev/null 2>&1 || { echo "FAIL a python3 without PyYAML fails the job"; fail=1; }
  [ ! -e "$d/usr/share/dotnet" ] && [ ! -e "$d/opt/ghc" ] || { echo "FAIL yq reads the list where python3 has no PyYAML"; fail=1; }
  # Neither yq nor PyYAML: nothing removed, a warning, and the job goes on.
  rm -f "$b/yq"
  mkdir -p "$d/usr/share/dotnet"
  out=$(cd "$c/repo" && PATH=$b ROOT=$d RUNNER_ENVIRONMENT=github-hosted room "$c" 2>&1) || { echo "FAIL an unreadable list fails the job"; fail=1; }
  [ -d "$d/usr/share/dotnet" ] || { echo "FAIL an unreadable list removes something"; fail=1; }
  case $out in *::warning::*) ;; *) echo "FAIL an unreadable list says nothing"; fail=1;; esac
  [ -n "$here" ]
  [ "$fail" = 0 ] && echo "all tests passed"
  return "$fail"
}

if [ "${1:-}" = --test ]; then self_test; else room "${1:-.dx-central}"; fi
