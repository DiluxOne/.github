#!/usr/bin/env bash
# Runs one end-to-end suite of plugin-tests-wp.yml: whole, or only what a
# pull request touches (#352, scripts/repro-ways.py affected).
#
#   e2e-run.sh run     RUN (the suite's command), TARGETED (the plan JSON, or
#                      empty), SITE (single or network), CENTRAL (the
#                      organisation's checkout), LEVEL (empty, `pr`, `queue`
#                      or `whole`, scripts/test-level.py),
#                      FLAKY_REPORT (where Playwright's JSON report goes, or
#                      empty)
#   e2e-run.sh --test  self-test, with a stand-in for npx
#
# Targeted: the mapped tests through the suite's own command, when that
# command is Playwright's own (`npx playwright test ...`, which takes file
# filters and --pass-with-no-tests, so a suite they are not part of runs
# none), alone: any other command (an npm script, a wrapper, a list of
# commands) runs whole, as the filters could land on the wrong part. The reproduction tests run on the single site, in
# chromium, through the kind's playwright.dx-repro.config.ts.
#
# LEVEL=whole (#1146): every suite whole, whatever the plan says: the
# release, the nightly run, a push, a run by hand.
#
# LEVEL=queue (#1146): the merge's gate, the queue's group (or the pull
# request where there is no queue). Targeted, the mapped tests, the smoke set
# and the reproduction tests; otherwise (a path nothing maps) every suite.
#
# LEVEL=pr (#479): a pull request in a repository with a merge queue, whose
# group is the merge's gate. It runs the mapped tests and the smoke set
# (the plan's `smoke`, repro.smoke) and the reproduction tests, whether the
# plan is targeted or not (a path nothing maps is the queue's to cover), and
# nothing when there are none; a suite whose command is not Playwright's
# own still runs whole.
#
# FLAKY_REPORT (#479): a command that is Playwright's own runs with one retry
# and the JSON reporter beside the list one, its report at FLAKY_REPORT: a
# test that fails and then passes on its retry is `flaky`, which does not
# fail the run, and scripts/flaky.py reports it with its spec and line. Any
# other command runs as it is: its retries and reporters are its own.
#
# SHARD (#1179, `<i>/<N>`, plugin-tests-wp.yml's e2e-shards): the suite runs
# its share alone, `--shard=<i>/<N>` after its command, which must then be
# Playwright's own (any other fails, naming it); the reproduction tests run on
# shard 1 only. `e2e-run.sh aggregate` (NAME, the suite; SHARDS, N; DIR, the
# folder of the shards' markers) is the check "E2E (<name>)": it fails naming
# each shard with no marker of success (failed, cancelled, skipped or never
# run), and passes when all N have one.
set -euo pipefail

# Whether a suite's command is Playwright's own, alone: flags may follow it.
playwright_own() {
  [[ "$1" =~ ^[[:space:]]*(([A-Z_][A-Z0-9_]*=[^[:space:]]*[[:space:]]+)*)npx[[:space:]]+playwright[[:space:]]+test([[:space:]]|$) ]] && [[ "$1" != *[\;\&\|\`\$\(\)\<\>]* ]] && [[ "$1" != *$'\n'* ]]
}

# The suite's command, $1, with the flags after it ($2...), and one retry
# with the JSON report where FLAKY_REPORT says, when it is Playwright's own.
suite() {
  local run=$1; shift
  [ -z "${SHARD:-}" ] || set -- "$@" "--shard=$SHARD"
  if [ -n "${FLAKY_REPORT:-}" ] && playwright_own "$run"; then
    mkdir -p "$(dirname "$FLAKY_REPORT")"
    PLAYWRIGHT_JSON_OUTPUT_NAME=$FLAKY_REPORT bash -c "$run $* --retries=1 --reporter=list,json"
  else
    bash -c "$run${*:+ $*}"
  fi
}

run() {
  local run=${RUN:?} plan=${TARGETED:-} site=${SITE:-single} central=${CENTRAL:-.dx-central} level=${LEVEL:-}
  local tests=() repro=()
  if [ -n "${SHARD:-}" ] && ! playwright_own "$run"; then
    echo "::error::The suite runs in shards (e2e-shards), but its command is not Playwright's own, which alone takes --shard: $run"; return 1
  fi
  if [ "$level" = pr ]; then
    mapfile -t tests < <(jq -r '((.tests // []) + (.smoke // [])) | unique[]' <<<"${plan:-{\}}" 2>/dev/null || true)
    mapfile -t repro < <(jq -r '(.repro // [])[]' <<<"${plan:-{\}}" 2>/dev/null || true)
    echo "Pull request level (#479): ${tests[*]:-no mapped or smoke tests}; ${repro[*]:-no reproduction tests}. The merge queue is the merge's gate."
  elif [ "$level" = whole ]; then
    echo "Whole (#1146): every test of the suite."
    suite "$run"; return
  elif [ "$level" = queue ] && [ "$(jq -r '.mapped // .targeted // false' <<<"${plan:-{\}}" 2>/dev/null)" = true ]; then
    mapfile -t tests < <(jq -r '((.tests // []) + (.smoke // [])) | unique[]' <<<"$plan")
    mapfile -t repro < <(jq -r '(.repro // [])[]' <<<"$plan")
    echo "The merge's gate (#1146): ${tests[*]:-no mapped or smoke tests}; ${repro[*]:-no reproduction tests}."
  elif [ -z "$plan" ] || [ "$(jq -r '.targeted // false' <<<"$plan" 2>/dev/null)" != true ]; then
    suite "$run"; return
  else
    mapfile -t tests < <(jq -r '.tests[]' <<<"$plan")
    mapfile -t repro < <(jq -r '.repro[]' <<<"$plan")
    echo "Targeted (#352): ${tests[*]:-no mapped tests}; ${repro[*]:-no reproduction tests}."
  fi
  if [ "${#tests[@]}" -gt 0 ]; then
    if playwright_own "$run"; then
      suite "$run" --pass-with-no-tests "$(printf '%q ' "${tests[@]}")"
    else
      echo "The suite's command is not Playwright's own, so it runs whole: $run"
      suite "$run"
    fi
  fi
  if [ "${#repro[@]}" -gt 0 ] && [ "$site" = single ] && { [ -z "${SHARD:-}" ] || [ "${SHARD%%/*}" = 1 ]; }; then
    cp "$central/kinds/wordpress-plugin/playwright.dx-repro.config.ts" playwright.dx-repro.config.ts
    npx playwright test -c playwright.dx-repro.config.ts --project=chromium "${repro[@]}"
  fi
}

self_test() {
  local d fail=0 log
  d=$(mktemp -d)
  log="$d/log"
  mkdir -p "$d/bin" "$d/central/kinds/wordpress-plugin"
  : > "$d/central/kinds/wordpress-plugin/playwright.dx-repro.config.ts"
  printf '#!/bin/sh\necho "npx $*" >> %s\n' "$log" > "$d/bin/npx"
  printf '#!/bin/sh\necho "npm $*" >> %s\n' "$log" > "$d/bin/npm"
  chmod +x "$d/bin/npx" "$d/bin/npm"
  t() {
    local name=$1 want=$2 nowant=${3:-}
    : > "$log"
    (cd "$d" && PATH="$d/bin:$PATH" CENTRAL="$d/central" run >/dev/null 2>&1) || true
    if { [ "$want" = EMPTY ] && [ ! -s "$log" ]; } || { grep -qE -- "$want" "$log" && { [ -z "$nowant" ] || ! grep -qE -- "$nowant" "$log"; }; }; then echo "ok   $name"; else echo "FAIL $name"; cat "$log"; fail=1; fi
  }
  plan='{"targeted":true,"tests":["tests/e2e/specs/layout.spec.ts"],"repro":["tests/e2e/repro/issue-69.spec.ts"]}'
  RUN="npx playwright test" TARGETED="" t "no plan runs the whole suite" "^npx playwright test$"
  RUN="npx playwright test" TARGETED='{"targeted":false}' t "a plan that is not targeted runs the whole suite" "^npx playwright test$"
  RUN="npx playwright test" TARGETED=$plan SITE=single t "C5 the mapped tests through the suite's command" "playwright test --pass-with-no-tests tests/e2e/specs/layout.spec.ts"
  RUN="npx playwright test" TARGETED=$plan SITE=single t "C5 and the reproduction test, in chromium" "-c playwright.dx-repro.config.ts --project=chromium tests/e2e/repro/issue-69.spec.ts"
  RUN="npx playwright test -c playwright.network.config.ts" TARGETED=$plan SITE=network t "C5 the network suite runs the mapped tests, not the reproduction" "network.config.ts --pass-with-no-tests" "dx-repro"
  RUN="DU_SNAPSHOTS=1 npx playwright test --project=visual" TARGETED=$plan SITE=single t "a command with variables first is still Playwright's" "--project=visual --pass-with-no-tests"
  RUN="npm run test:e2e" TARGETED=$plan SITE=single t "an npm script runs whole, its arguments untouched" "^npm run test:e2e$" "npm run test:e2e --pass"
  RUN=$'npx playwright test\nnpm run report' TARGETED=$plan SITE=single t "a command on several lines runs whole" "^npx playwright test$" "pass-with-no-tests"
  RUN="npx playwright test && npm run report" TARGETED=$plan SITE=single t "a compound command runs whole, the flags on no part of it" "^npx playwright test$" "pass-with-no-tests"
  # #479 C3: a pull request where the queue runs every suite.
  local pr_plan='{"targeted":false,"tests":["tests/e2e/specs/layout.spec.ts"],"repro":[],"smoke":["tests/e2e/specs/smoke.spec.ts","tests/e2e/specs/layout.spec.ts"]}'
  RUN="npx playwright test" TARGETED=$pr_plan LEVEL=pr t "C3 a queue's pull request runs the mapped specs and the smoke set, each once, even untargeted" \
    "playwright test --pass-with-no-tests tests/e2e/specs/layout.spec.ts tests/e2e/specs/smoke.spec.ts" "^npx playwright test$"
  RUN="npx playwright test" TARGETED='{"targeted":false,"tests":[],"repro":[],"smoke":[]}' LEVEL=pr t "C3 nothing mapped and no smoke set runs nothing, never the whole suite" EMPTY
  RUN="npx playwright test" TARGETED='' LEVEL=pr t "C3 no plan at the pull request level runs nothing" EMPTY
  RUN="npx playwright test" TARGETED=$pr_plan t "C3 without the level, an untargeted plan still runs the whole suite (the queue's group, a push)" "^npx playwright test$" "pass-with-no-tests"
  # #479 C4: one retry and the JSON report, for Playwright's own command.
  printf '#!/bin/sh\necho "npx $* json=$PLAYWRIGHT_JSON_OUTPUT_NAME" >> %s\n' "$log" > "$d/bin/npx"
  RUN="npx playwright test" TARGETED='' FLAKY_REPORT=build/dx-e2e.json t "C4 a whole run retries once, the JSON report beside the list one" \
    "^npx playwright test --retries=1 --reporter=list,json json=build/dx-e2e.json$"
  RUN="npx playwright test" TARGETED=$plan SITE=network FLAKY_REPORT=build/dx-e2e.json t "C4 a targeted run too, after its filters" \
    "pass-with-no-tests tests/e2e/specs/layout.spec.ts +--retries=1 --reporter=list,json json=build/dx-e2e.json"
  RUN="npm run test:e2e" TARGETED='' FLAKY_REPORT=build/dx-e2e.json t "C4 another command keeps its own retries and reporters" "^npm run test:e2e$" "retries"
  RUN="npx playwright test" TARGETED='' t "C4 without FLAKY_REPORT, nothing is added" "^npx playwright test json=$" "retries"
  # #1146: the merge's gate and the whole level.
  printf '#!/bin/sh\necho "npx $*" >> %s\n' "$log" > "$d/bin/npx"
  local q_plan='{"targeted":true,"tests":["tests/e2e/specs/layout.spec.ts"],"repro":[],"smoke":["tests/e2e/specs/smoke.spec.ts"]}'
  RUN="npx playwright test" TARGETED=$q_plan LEVEL=queue t "#1146 C3 the queue's group, targeted, runs the mapped specs and the smoke set" \
    "playwright test --pass-with-no-tests tests/e2e/specs/layout.spec.ts tests/e2e/specs/smoke.spec.ts" "^npx playwright test$"
  RUN="npx playwright test" TARGETED='{"targeted":false,"mapped":true,"tests":[],"repro":[],"smoke":["tests/e2e/specs/smoke.spec.ts"]}' LEVEL=queue t "#1146 C3 the queue's group, every path mapped to no spec, runs the smoke set alone" \
    "^npx playwright test --pass-with-no-tests tests/e2e/specs/smoke.spec.ts"
  RUN="npx playwright test" TARGETED='{"targeted":false,"tests":[],"repro":[],"smoke":["tests/e2e/specs/smoke.spec.ts"]}' LEVEL=queue t "#1146 C2 the queue's group, with a path nothing maps, runs the whole suite" \
    "^npx playwright test$" "pass-with-no-tests"
  RUN="npx playwright test" TARGETED=$q_plan LEVEL=whole t "#1146 C4 the whole level runs the whole suite, whatever the plan" "^npx playwright test$" "pass-with-no-tests"
  rm -rf "$d"
  if [ "$fail" -eq 0 ]; then echo "all tests passed"; else return 1; fi
}

# The check "E2E (<name>)" of a suite in shards (#1179): each shard's marker
# holds "<name> <i>/<N> <its job's status>", uploaded by the shard's job on
# every attempt; only `success` passes.
aggregate() {
  local name=${NAME:?} n=${SHARDS:?} dir=${DIR:?} i missing=()
  for ((i = 1; i <= n; i++)); do
    [ "$(cat "$dir/e2e-shard-$name-$i" 2>/dev/null)" = "$name $i/$n success" ] || missing+=("shard $i/$n")
  done
  if [ "${#missing[@]}" -gt 0 ]; then
    echo "::error::E2E ($name): ${missing[*]} did not pass (failed, cancelled, skipped or never ran): its job says why."
    return 1
  fi
  echo "E2E ($name): all $n shards passed."
}

self_test_shards() {
  local d fail=0 log
  d=$(mktemp -d)
  log="$d/log"
  mkdir -p "$d/bin" "$d/central/kinds/wordpress-plugin" "$d/m"
  : > "$d/central/kinds/wordpress-plugin/playwright.dx-repro.config.ts"
  printf '#!/bin/sh\necho "npx $*" >> %s\n' "$log" > "$d/bin/npx"
  printf '#!/bin/sh\necho "npm $*" >> %s\n' "$log" > "$d/bin/npm"
  chmod +x "$d/bin/npx" "$d/bin/npm"
  s() {
    local name=$1 want=$2 nowant=${3:-} rc=0
    : > "$log"
    (cd "$d" && PATH="$d/bin:$PATH" CENTRAL="$d/central" run >"$d/out" 2>&1) || rc=$?
    if { [ "$want" = FAILS ] && [ "$rc" -ne 0 ] && grep -q "not Playwright's own" "$d/out"; } \
      || { [ "$want" != FAILS ] && grep -qE -- "$want" "$log" && { [ -z "$nowant" ] || ! grep -qE -- "$nowant" "$log"; }; }; then echo "ok   $name"; else echo "FAIL $name"; cat "$log" "$d/out"; fail=1; fi
  }
  local plan='{"targeted":true,"tests":["tests/e2e/specs/layout.spec.ts"],"repro":["tests/e2e/repro/issue-69.spec.ts"]}'
  RUN="npx playwright test" TARGETED="" SHARD=2/3 s "#1179 a shard runs its share of the whole suite" "^npx playwright test --shard=2/3$"
  RUN="npx playwright test" TARGETED=$plan SITE=single SHARD=1/3 s "#1179 shard 1 runs the reproduction tests" "dx-repro"
  RUN="npx playwright test" TARGETED=$plan SITE=single SHARD=2/3 s "#1179 another shard does not, its mapped tests in shards" "pass-with-no-tests tests/e2e/specs/layout.spec.ts +--shard=2/3" "dx-repro"
  RUN="npm run test:e2e" TARGETED="" SHARD=1/2 s "#1179 a command that is not Playwright's own fails in shards, naming it" FAILS
  RUN="npx playwright test" TARGETED="" s "#1179 without SHARD, nothing is added" "^npx playwright test$" "shard"
  a() {
    local name=$1 want=$2 rc=0
    NAME=single SHARDS=3 DIR="$d/m" aggregate >"$d/out" 2>&1 || rc=$?
    if [ "$rc:$(grep -c "shard 2/3" "$d/out")" = "$want" ]; then echo "ok   $name"; else echo "FAIL $name ($rc)"; cat "$d/out"; fail=1; fi
  }
  for i in 1 3; do echo "single $i/3 success" > "$d/m/e2e-shard-single-$i"; done
  a "#1179 C5 a shard with no marker fails the check, named" "1:1"
  echo "single 2/3 failure" > "$d/m/e2e-shard-single-2"
  a "#1179 C5 a marker that does not say success is none" "1:1"
  echo "single 2/3 success" > "$d/m/e2e-shard-single-2"
  a "#1179 C5 every shard's marker passes the check" "0:0"
  rm -rf "$d"
  if [ "$fail" -eq 0 ]; then echo "all tests passed"; else return 1; fi
}

case "${1:-}" in
  run) run ;;
  aggregate) aggregate ;;
  --test) self_test && self_test_shards ;;
  *) echo "usage: e2e-run.sh run | aggregate | --test" >&2; exit 2 ;;
esac
