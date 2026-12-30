#!/usr/bin/env bash
# Runs ONE reproduction test of a way that is a command (#352): a browser
# test on wp-env, a command's output, an API. issue-repro.yml's run job, on
# a GitHub runner with no secret and a read-only token. The test was written
# from an outsider's report, so it is untrusted code:
#   1. the way's `setup` runs first, with the network, before the test is in
#      the tree (installing the repository's own tools, starting its site),
#      and then `theme`, when the report named one (a slug, nothing else);
#   2. the test is copied into place and the network is cut for it: the
#      command runs with no environment (none of the runner's variables, its
#      tokens among them) as a user of its own, `dxrepro`, with no sudo, who
#      can read the checkout and write only build/, and whose packets reach
#      only this machine (loopback and Docker's own networks); the site's
#      containers reach nothing outside either (DOCKER-USER). The runner's
#      own user could sudo its way around all of that, so it never runs the
#      test. Once the test and its teardown are done, those rules come out
#      again for what the job runs next (#409). A way with `relay:` (#1047)
#      has its wp-env's `run cli|tests-cli` calls, and only those, made for
#      the test by a relay the runner's user starts (relay_start);
#   3. the verdict is the way's JUnit report (scripts/repro-ways.py verdict):
#      outcome=reproduced|passed|broken (a run that writes no report is
#      broken: a test written wrong), or `limit` when setup failed, a way
#      with `relay:` ended its run before any test reported (no JUnit
#      report: the test could not reach wp-env, #1047; its teardown runs
#      once the checkout's .npmrc, package.json and .wp-env*.json, which a
#      relayed command can rewrite, are put back as they were, as the
#      copy's `stop` with a PATH that holds nothing of the checkout), the
#      repository's own test setup (or its teardown, when the test reached
#      no verdict) failed around the test, or setup and run took longer than
#      the way's `minutes`: the environment, not the bug, so no verdict (its
#      reason in DIR/reason.txt). A `runs-step` way's test that runs no step
#      is broken whatever its report says, its reason in DIR/reason.txt and
#      first in DIR/output-tail.txt (#841). The test is handed the site's addresses
#      (WP_BASE_URL, WP_NETWORK_URL, WP_ENV_PORT, WP_ENV_TESTS_PORT) only
#      when they are set, so the repository's configuration keeps its own
#      defaults otherwise.
# The command's last lines are kept in DIR/output-tail.txt (untrusted text),
# and the way's JUnit report in DIR/junit.xml, for a job that runs nothing of
# the repository's to read the verdict again (G7, auto-merge.yml, #397).
#
#   repro-run.sh run SRC DIR   SPEC (the way, JSON from repro-ways.py
#                              resolve), TEST (where the test goes), THEME,
#                              RUN_BY (#1965, optional: epoch seconds, a
#                              whole number) an end before the way's
#                              `minutes` do, never after them: the "Test
#                              first" check's second run of a file, which
#                              shares its first one's minutes
#   repro-run.sh run-ref REF PATH [DIR]
#                              the test at PATH as committed at REF, run the
#                              same way against a clean copy of REF's tree
#                              (git archive: no uncommitted change, no .git,
#                              the test taken out until setup is done), in a
#                              folder named as the checkout's own (#1072), with
#                              the working tree's vendor/ when REF has none
#                              (installed by the caller, as the run job of
#                              issue-repro.yml does) and its .dx-central/
#                              (#409), and beside it each folder of BESIDE
#                              (#1506, the plugins it requires); SPEC or REPRO_SPEC,
#                              THEME or REPRO_THEME; RUN_BY, as for run;
#                              TEST_REF (default REF), the ref the test file
#                              is read from, placed at
#                              its own path over REF's copy: the "Test
#                              first" check (#734, scripts/test-first.py)
#                              runs a pull request's test at its base. The
#                              bugfix-reproduced
#                              lane (#397): the autopilot against its fix,
#                              and gate G7 at the pull request's head
#                              (auto-merge.yml), as repro-sandbox.sh run-ref
#                              does for a unit test
#   repro-run.sh --test        self-test (no network change, no Docker)
#
# It refuses a self-hosted runner, as scripts/repro-sandbox.sh does.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

say() {
  echo "outcome=$1"
  if [ -n "${GITHUB_OUTPUT:-}" ]; then echo "outcome=$1" >> "$GITHUB_OUTPUT"; fi
}

# The dxrepro user: no sudo, the checkout and the browsers readable (every
# folder above them traversable), build/ writable, and its packets to this
# machine only. The runner keeps its own network (it reports the job), and
# so does everything else on it.
isolate() {
  local uid p
  id dxrepro >/dev/null 2>&1 || sudo useradd --create-home --shell /bin/bash dxrepro
  uid=$(id -u dxrepro)
  for p in "$PWD" "$PLAYWRIGHT_BROWSERS_PATH"; do
    while [ "$p" != / ]; do sudo chmod o+x "$p"; p=$(dirname "$p"); done
  done
  chmod -R o+rX . "$PLAYWRIGHT_BROWSERS_PATH" 2>/dev/null || true
  sudo iptables -I OUTPUT 1 -m owner --uid-owner "$uid" -j REJECT
  sudo iptables -I OUTPUT 1 -m owner --uid-owner "$uid" -d 172.16.0.0/12 -j ACCEPT
  sudo iptables -I OUTPUT 1 -m owner --uid-owner "$uid" -o lo -j ACCEPT
  sudo ip6tables -I OUTPUT 1 -m owner --uid-owner "$uid" -j REJECT 2>/dev/null || true
  sudo ip6tables -I OUTPUT 1 -m owner --uid-owner "$uid" -o lo -j ACCEPT 2>/dev/null || true
  # The site's containers: their own networks and nothing else.
  if sudo iptables -L DOCKER-USER -n >/dev/null 2>&1; then
    sudo iptables -I DOCKER-USER 1 -i br-+ ! -d 172.16.0.0/12 -j REJECT
    sudo iptables -I DOCKER-USER 1 -i docker0 ! -d 172.16.0.0/12 -j REJECT
  fi
}

# The same rules taken out once the test is done, so that whatever the job
# runs next reaches the network again (#409).
release() {
  local uid
  uid=$(id -u dxrepro)
  while sudo iptables -D OUTPUT -m owner --uid-owner "$uid" -o lo -j ACCEPT 2>/dev/null; do :; done
  while sudo iptables -D OUTPUT -m owner --uid-owner "$uid" -d 172.16.0.0/12 -j ACCEPT 2>/dev/null; do :; done
  while sudo iptables -D OUTPUT -m owner --uid-owner "$uid" -j REJECT 2>/dev/null; do :; done
  while sudo ip6tables -D OUTPUT -m owner --uid-owner "$uid" -o lo -j ACCEPT 2>/dev/null; do :; done
  while sudo ip6tables -D OUTPUT -m owner --uid-owner "$uid" -j REJECT 2>/dev/null; do :; done
  if sudo iptables -L DOCKER-USER -n >/dev/null 2>&1; then
    while sudo iptables -D DOCKER-USER -i docker0 ! -d 172.16.0.0/12 -j REJECT 2>/dev/null; do :; done
    while sudo iptables -D DOCKER-USER -i br-+ ! -d 172.16.0.0/12 -j REJECT 2>/dev/null; do :; done
  fi
}

# What a test may see of this environment: the site's addresses, and only
# when they are set. An empty WP_BASE_URL is not unset to a configuration
# that reads `process.env.WP_BASE_URL ?? 'http://localhost:8892'`: it would
# take the empty one, and every page.goto would fail.
passed_env() {
  local v
  for v in WP_BASE_URL WP_NETWORK_URL WP_ENV_PORT WP_ENV_TESTS_PORT; do
    [ -z "${!v:-}" ] || printf '%s=%s\n' "$v" "${!v}"
  done
}

# The way's `relay:` (#1047): {bin, script}. Its `script` (the
# wordpress-plugin kind's wp-env-relay.py) is started as the runner's user,
# on a unix socket in a fresh folder only the runner and dxrepro can open,
# and a shim takes the place of `bin` (node_modules/.bin/wp-env) that hands
# each call to it. The relay runs only `run <cli|tests-cli> <command...>`,
# inside wp-env's containers, for at most the way's remaining time, and logs
# each command. Those containers can write the checkout as the runner, so
# the relay never runs what is in it: before the test is in place, the
# runner's copy of `bin`'s package and every package it loads goes to a
# folder of the runner's alone outside the checkout (RELAY_REAL, 0700,
# `wp-env-relay.py snapshot`), and the relay runs that copy. relay_stop
# stops the relay and makes `bin` a link to that copy, never to what the
# checkout holds now: right after the run, and on any exit. The way's
# teardown then runs as that copy's `stop`, with relay_path's PATH, never
# through npx from the checkout. Each step returns 1 when it fails: this runs as
# `relay_start ... || ...`, where errexit is off.
RELAY_BIN='' RELAY_PID='' RELAY_DIR='' RELAY_REAL='' RELAY_COPY='' RELAY_TAINTED=''
# What npm and wp-env read from the checkout's top when the teardown runs
# `npx wp-env stop` as the runner (a `.npmrc` with `script-shell` or
# `node-options` runs what it names): a relayed command can rewrite them
# (#1047, the review of #1050), so relay_keep saves them before the run and
# relay_restore puts them back, a link or a folder in their place removed
# first, a file there was none of removed. RELAY_TAINTED when it could not:
# the teardown is then not run.
RELAY_KEPT=(.npmrc package.json .wp-env.json .wp-env.override.json)
relay_keep() {
  local f
  mkdir -p -- "$RELAY_REAL/kept" || return 1
  for f in "${RELAY_KEPT[@]}"; do
    if [ -f "$f" ]; then cp -L -- "$f" "$RELAY_REAL/kept/$f" || return 1; fi
  done
}
relay_restore() {
  local f
  for f in "${RELAY_KEPT[@]}"; do
    if [ -e "$f" ] || [ -L "$f" ]; then
      rm -rf -- "$f" 2>/dev/null || sudo -n rm -rf -- "$f" 2>/dev/null || return 1
    fi
    if [ -f "$RELAY_REAL/kept/$f" ]; then cp -- "$RELAY_REAL/kept/$f" "$f" || return 1; fi
  done
}
# The runner's PATH without an entry that is relative or in the checkout
# (the working directory), which a relayed command can write.
relay_path() {
  local top d real out='' parts
  top=$(pwd -P)
  IFS=: read -ra parts <<<"$PATH"
  for d in "${parts[@]}"; do
    case "$d" in /*) ;; *) continue ;; esac
    real=$(cd -- "$d" 2>/dev/null && pwd -P) || real=$d
    case "$real/" in "$top"/*) continue ;; esac
    out=${out:+$out:}$d
  done
  printf '%s' "$out"
}
relay_start() {
  local spec=$1 deadline=$2 log=$3 bin script uid p
  RELAY_COPY='' RELAY_TAINTED=''
  bin=$(jq -r '.relay.bin // empty' <<<"$spec") || return 1
  [ -n "$bin" ] || return 0
  script=$(jq -r '.relay.script // empty' <<<"$spec") || return 1
  case "$bin" in /* | *..* ) echo "::error::Not a relay path: $bin" >&2; return 1 ;; esac
  if [ ! -e "$bin" ] || [ ! -f "$script" ]; then
    echo "::warning::No $bin (or no relay script) after the way's setup: its calls are not relayed." >&2; return 0
  fi
  RELAY_REAL=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/dx-relay-real.XXXXXX") || return 1
  chmod 0700 "$RELAY_REAL" || return 1
  RELAY_COPY=$(python3 "$script" snapshot "$bin" "$RELAY_REAL/copy") || { echo "::error::Could not copy $bin out of the checkout." >&2; return 1; }
  relay_keep || { echo "::error::Could not keep the checkout's npm and wp-env configuration." >&2; return 1; }
  RELAY_DIR=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/dx-relay.XXXXXX") || return 1
  # A unix socket's path holds at most 107 bytes.
  if [ "${#RELAY_DIR}" -gt 90 ]; then rmdir -- "$RELAY_DIR" || return 1; RELAY_DIR=$(mktemp -d /tmp/dx-relay.XXXXXX) || return 1; fi
  cp -- "$script" "$RELAY_DIR/relay.py" || return 1
  chmod 0644 "$RELAY_DIR/relay.py" || return 1
  if [ "${DX_REPRO_UNCONFINED:-}" = 1 ]; then
    uid=$(id -u) || return 1
    chmod 0700 "$RELAY_DIR" || return 1
  else
    id dxrepro >/dev/null 2>&1 || sudo useradd --create-home --shell /bin/bash dxrepro || return 1
    uid=$(id -u dxrepro) || return 1
    # Its group dxrepro, kept by the socket made in it (setgid): the runner
    # and dxrepro open it, nobody else.
    sudo chgrp dxrepro "$RELAY_DIR" || return 1
    sudo chmod 2750 "$RELAY_DIR" || return 1
    p=$(dirname "$RELAY_DIR")
    while [ "$p" != / ]; do sudo chmod o+x "$p" || return 1; p=$(dirname "$p"); done
  fi
  RELAY_BIN=$bin
  trap relay_stop EXIT
  rm -f -- "$bin" || return 1
  printf '#!/bin/sh\nexec python3 %s call %s "$@"\n' "$RELAY_DIR/relay.py" "$RELAY_DIR/s" > "$bin" || return 1
  chmod 0755 "$bin" || return 1
  python3 "$RELAY_DIR/relay.py" serve "$RELAY_DIR/s" "$RELAY_COPY" "$uid" "$deadline" 2>>"$log" &
  RELAY_PID=$!
  for _ in $(seq 100); do [ -S "$RELAY_DIR/s" ] && break; sleep 0.1; done
  [ -S "$RELAY_DIR/s" ] || echo "::warning::The wp-env relay did not start: its calls fail." >&2
  echo "wp-env relay: $bin's \`run cli|tests-cli\` relayed for the test"
}

relay_stop() {
  [ -n "$RELAY_BIN" ] || return 0
  if [ -n "$RELAY_PID" ]; then kill "$RELAY_PID" 2>/dev/null || true; wait "$RELAY_PID" 2>/dev/null || true; fi
  rm -f -- "$RELAY_BIN"
  # The copy made before the test, never the checkout's: a relayed command
  # may have rewritten that. The copy stays for the teardown, in RUNNER_TEMP.
  ln -s -- "$RELAY_COPY" "$RELAY_BIN" 2>/dev/null || true
  # And the configuration npm and wp-env read, as it was before the test.
  relay_restore || { RELAY_TAINTED=1; echo "::warning::Could not put the checkout's npm and wp-env configuration back: the way's teardown is not run." >&2; }
  rm -rf -- "$RELAY_DIR" 2>/dev/null || sudo -n rm -rf -- "$RELAY_DIR" 2>/dev/null || true
  RELAY_BIN='' RELAY_PID='' RELAY_DIR=''
}

# #1287: the Docker images the repository's kind lists (its pack's
# images.yml: wp-env's, and the image dx.mk runs composer, php and wp in),
# pulled from the organisation's mirror and tagged under their Docker Hub
# names before the way's setup runs its first docker or wp-env command:
# Docker Hub rate-limits anonymous pulls per IP, shared by GitHub's runners.
# One the mirror lacks is pulled from Docker Hub as before, with a warning
# that names it (images.sh pull). The kind is `kind:` in the tree's
# .github/review-policy.yml; one with no images.sh pulls nothing.
# DX_IMAGES_PULL, true when unset, set to anything else pulls nothing (a
# test whose Docker is a stub). Never fails the way.
mirror_images() {
  local kind images
  [ "${DX_IMAGES_PULL-true}" = true ] || return 0
  kind=$(sed -n 's/^kind:[[:space:]]*\([A-Za-z0-9_-]*\).*/\1/p' .github/review-policy.yml 2>/dev/null | head -n 1 || true)
  images=$HERE/../kinds/$kind/images.sh
  [ -n "$kind" ] && [ -f "$images" ] || return 0
  echo "::group::The images from the organisation's mirror"
  DX_IMAGES_PULL=true bash "$images" pull < /dev/null \
    || echo "::warning::The images could not be pulled from the mirror: Docker pulls them from Docker Hub, whose anonymous pulls are rate-limited."
  echo "::endgroup::"
}

# Run CMD as dxrepro with no environment but what a test needs.
confined() {
  local cmd=$1 secs=$2 extra=()
  mapfile -t extra < <(passed_env)
  if [ "${DX_REPRO_UNCONFINED:-}" = 1 ]; then
    timeout "$secs" env -i PATH="$PATH" HOME="${HOME:-/tmp}" CI=1 "${extra[@]}" bash -c "$cmd"; return
  fi
  sudo -u dxrepro timeout "$secs" env -i PATH="$PATH" HOME=/home/dxrepro CI=1 \
    PLAYWRIGHT_BROWSERS_PATH="$PLAYWRIGHT_BROWSERS_PATH" "${extra[@]}" \
    bash -c "cd $(printf '%q' "$PWD") && $cmd"
}

run() {
  local src=$1 dir=$2 spec=${SPEC:?} test=${TEST:?} theme=${THEME:-} minutes deadline left rc=0 cmd junit v case
  mkdir -p "$dir"
  : > "$dir/output-tail.txt"
  if [ "${RUNNER_ENVIRONMENT:-}" = self-hosted ]; then
    echo "::error::A reproduction test runs on GitHub's runners only, not on a self-hosted one." >&2; return 2
  fi
  case "$test" in /* | *..* | "") echo "::error::Not a test path: $test" >&2; return 2 ;; esac
  [ -f "$src" ] || { echo "::error::No test at $src" >&2; return 2; }
  [[ "${RUN_BY:-0}" =~ ^[0-9]{1,15}$ ]] || { echo "::error::RUN_BY is not a whole number of seconds: $RUN_BY" >&2; return 2; }
  minutes=$(jq -r '.minutes // 15' <<<"$spec")
  deadline=$(( $(date +%s) + minutes * 60 ))
  # #1965: an earlier end the caller gives; 10#, as a leading 0 is octal.
  if [ -n "${RUN_BY:-}" ] && [ "$((10#$RUN_BY))" -lt "$deadline" ]; then deadline=$((10#$RUN_BY)); fi
  remaining() { left=$(( deadline - $(date +%s) )); [ "$left" -gt 0 ] || left=1; }
  limit() { printf '%s\n' "$1" > "$dir/reason.txt"; echo "$1"; say limit; }

  # Shared with the confined user: Playwright's browsers outside $HOME.
  export PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH:-${RUNNER_TEMP:-/tmp}/dx-browsers}
  mkdir -p "$PLAYWRIGHT_BROWSERS_PATH"

  # 1. Setup, with the network, before the test is anywhere near: the
  # images first (#1287).
  mirror_images
  while IFS= read -r cmd; do
    [ -n "$cmd" ] || continue
    remaining
    echo "::group::$cmd"
    # Stdin from /dev/null: a step that reads it (`npx wp-env run`, through
    # docker compose) would swallow the steps after it (#1262).
    rc=0; timeout "$left" bash -c "$cmd" < /dev/null > "$dir/setup.log" 2>&1 || rc=$?
    if [ "$rc" -ne 0 ]; then
      tail -n 40 "$dir/setup.log" | tee -a "$dir/output-tail.txt"
      echo "::endgroup::"
      if [ "$rc" -eq 124 ]; then limit "Setting up took longer than the way's $minutes minutes ($cmd)."
      else limit "Setting up the way failed ($cmd, exit $rc): the repository's environment, not the report."; fi
      return 0
    fi
    tail -n 5 "$dir/setup.log"
    echo "::endgroup::"
  done < <(jq -r '(.setup // []) | if type == "array" then .[] else . end' <<<"$spec")
  if [ -n "$theme" ]; then
    if [[ "$theme" =~ ^[a-z0-9][a-z0-9-]{0,60}$ ]] && cmd=$(jq -r '.theme // empty' <<<"$spec") && [ -n "$cmd" ]; then
      remaining
      timeout "$left" bash -c "${cmd//\{theme\}/$theme}" < /dev/null > "$dir/setup.log" 2>&1 \
        || { tail -n 20 "$dir/setup.log" >> "$dir/output-tail.txt"; limit "The theme the report names ($theme) could not be installed."; return 0; }
    else
      echo "::warning::Not a theme slug, or no way to install one: $theme"
    fi
  fi

  # 2. The test, in place; the network cut for it.
  mkdir -p "$(dirname "$test")"
  cp "$src" "$test"
  junit=$(jq -r '.junit' <<<"$spec")
  rm -f "$junit"
  mkdir -p build "$(dirname "$junit")"
  chmod -R a+rwX build "$(dirname "$junit")"
  : > "$dir/relay.log"
  relay_start "$spec" "$deadline" "$dir/relay.log" || { limit "The way's relay could not be set up."; return 0; }
  [ "${DX_REPRO_UNCONFINED:-}" = 1 ] || isolate
  remaining
  cmd=$(jq -r '.run' <<<"$spec")
  set +e
  confined "$cmd" "$left" > "$dir/run.log" 2>&1
  rc=$?
  set -e
  relay_stop
  tail -c 6000 "$dir/run.log" >> "$dir/output-tail.txt"
  tail -n 60 "$dir/run.log"
  if [ -s "$dir/relay.log" ]; then echo "::group::wp-env relay"; tail -n 100 "$dir/relay.log"; echo "::endgroup::"; fi

  # 3. The verdict.
  # The repository's own setup or teardown failing around the test is the
  # environment, not a test written wrong: no verdict, said as such.
  if [ "$rc" -eq 124 ]; then
    limit "The test took longer than the way's $minutes minutes, setup included."
  elif [ ! -f "$junit" ] && [ -n "$(jq -r '.relay.bin // empty' <<<"$spec")" ]; then
    # #1047: a way with a relay, whose run reaches wp-env only through it:
    # nothing reported means the run died before any test (the repository's
    # own setup project, wp-env that could not be reached). No verdict,
    # said as such; its last lines are in the tail. Every other way keeps
    # `broken` for it: a test written wrong (issue-repro.yml retries it
    # once, the fix round has the agent repair it).
    limit "The run ended before any test reported (no JUnit report): the test could not run."
  else
    # What the report names the test by: the way's `case`, else its file.
    case=$(jq -r '.case // empty' <<<"$spec"); [ -n "$case" ] || case=$(basename "$test")
    v=$(python3 "$HERE/repro-ways.py" verdict "$junit" "$case" "$(jq -r '.assertion // empty' <<<"$spec")" 2>"$dir/verdict.err")
    cp -- "$junit" "$dir/junit.xml" 2>/dev/null || true
    # What failed, from the report the verdict came from (#1098): the way's
    # own output is cut and nothing is uploaded, so the log is where a
    # person, or the autopilot's next round, reads the failed assertion.
    if [ "$v" != passed ]; then
      echo "::group::What failed, from the JUnit report"
      python3 "$HERE/repro-ways.py" failures "$junit" || true
      echo "::endgroup::"
    fi
    # Why the way's gate decided it (#841, "the test runs no step"): in
    # reason.txt, and first in the tail, which the retry comment quotes.
    # Only the verdict's own reason line, never another line on its stderr.
    reason=$(sed -n 's/^dx-reason: //p' "$dir/verdict.err" | head -n 1)
    if [ -n "$reason" ]; then
      printf '%s\n' "$reason" > "$dir/reason.txt"
      { printf '%s\n' "$reason"; cat "$dir/output-tail.txt"; } > "$dir/output-tail.new" && mv -- "$dir/output-tail.new" "$dir/output-tail.txt"
    fi
    rm -f -- "$dir/verdict.err"
    if [ "$v" = environment ]; then
      limit "The repository's own test setup failed around the test (its setup or teardown project, before or after it): the environment, not the test or the report."
    else
      say "$v"
    fi
  fi
  cmd=$(jq -r '.teardown // empty' <<<"$spec")
  if [ -n "$RELAY_TAINTED" ]; then
    echo "::warning::The way's teardown is not run: the checkout's npm or wp-env configuration could not be put back."
  elif [ -n "$cmd" ] && [ -n "$RELAY_COPY" ]; then
    # A way whose relay ran: its teardown (`npx wp-env stop`) would run as
    # the runner what the checkout holds, which a relayed command can
    # write: npm puts node_modules/.bin first on PATH, where a `node` it
    # wrote is what wp-env's `#!/usr/bin/env node` finds (the review of
    # #1050). wp-env is stopped by the copy instead, with a PATH that holds
    # nothing of the checkout.
    timeout 120 env PATH="$(relay_path)" "$RELAY_COPY" stop >/dev/null 2>&1 || true
  elif [ -n "$cmd" ]; then
    timeout 120 bash -c "$cmd" >/dev/null 2>&1 || true
  fi
  [ "${DX_REPRO_UNCONFINED:-}" = 1 ] || release
}

# Remove what a run left: the confined user and the site's containers write
# files of their own in it, which only sudo removes; whatever still stays is
# said and never changes the verdict (#421).
discard() {
  rm -rf -- "$@" 2>/dev/null || sudo -n rm -rf -- "$@" 2>/dev/null \
    || echo "::warning::Could not remove all of $* after the run." >&2
}

# The name of the folder REF's tree goes in: the checkout's own, or `tree`
# when it has none a folder can take (#1072).
tree_name() {
  local name
  # #1136: the folder the kind names (TREE_NAME, test-first.py: a plugin's
  # slug), else the checkout's own.
  if [[ "${TREE_NAME:-}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$ ]]; then printf '%s\n' "$TREE_NAME"; return; fi
  name=$(basename -- "$1")
  case "$name" in "" | / | . | ..) name=tree ;; esac
  printf '%s\n' "$name"
}

# The test at PATH as committed at REF, run against REF's own tree, never
# the working tree (#397). The tree is in a folder named as the checkout's
# own (the repository's name in Actions), inside a temporary one: wp-env
# mounts a plugin from the folder it runs in, and a plugin under another
# name (repro-tree.XXXXXX) is another plugin to WordPress (#1072).
# The pull request's other files under tests/ (helpers, fixtures), as
# committed at TEST_REF, written over REF's tree (#1121): the test then runs
# at the base with the support it was written against, and fails there on
# what the change fixes, not on a helper the base lacks. TEST_SUPPORT holds
# them, one path per line (scripts/test-first.py); each is a plain path
# under tests/, any other is refused.
overlay_support() {
  local tree=$1 p paths=()
  [ -n "${TEST_REF:-}" ] && [ -n "${TEST_SUPPORT:-}" ] || return 0
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    case "$p" in tests/*) ;; *) echo "::error::Not a test support path: $p" >&2; return 2 ;; esac
    case "$p" in *..* | *//* | *[!A-Za-z0-9_@+./-]*) echo "::error::Not a test support path: $p" >&2; return 2 ;; esac
    paths+=("$p")
  done <<<"$TEST_SUPPORT"
  # git archive keeps each file's mode and a symlink as a symlink.
  [ "${#paths[@]}" -eq 0 ] || git archive --format=tar "$TEST_REF" -- "${paths[@]}" | tar -x -C "$tree"
}

# The plugins the plugin requires (#1506, `requires-plugins-from`), which
# the caller fetched into BESIDE (scripts/required-plugins.sh beside: one
# folder per repository): each copied into the tree's temporary parent,
# beside the tree, so `../<repo>` (a Pro plugin's .wp-env.json) is there when
# the way's setup starts wp-env. Never over the tree's own folder; nothing
# when BESIDE is empty or unset.
beside() {
  local parent=$1 own=$2 f name
  [ -n "${BESIDE:-}" ] && [ -d "$BESIDE" ] || return 0
  for f in "$BESIDE"/*/; do
    [ -d "$f" ] || continue
    name=$(basename -- "$f")
    [ "$name" != "$own" ] && [ ! -e "$parent/$name" ] || continue
    cp -a "$f" "$parent/$name"
  done
}

run_ref() {
  local ref=$1 path=$2 dir=${3:-} tmp base tree rc=0 work=$PWD keep=yes
  case "$path" in /* | *..* | "") echo "::error::Not a test path: $path" >&2; return 2 ;; esac
  export SPEC=${SPEC:-${REPRO_SPEC:-}} THEME=${THEME:-${REPRO_THEME:-}}
  [ -n "$SPEC" ] || { echo "::error::No way to run it: SPEC (or REPRO_SPEC) is empty." >&2; return 2; }
  if [ "$(jq -r '.test // empty' <<<"$SPEC")" != "$path" ]; then echo "::error::$path is not the way's test." >&2; return 2; fi
  tmp=$(mktemp "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/repro-test.XXXXXX")
  base=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/repro-tree.XXXXXX")
  tree="$base/$(tree_name "$work")"
  mkdir "$tree"
  [ -n "$dir" ] || { dir="$base.out"; keep=no; }
  git show "${TEST_REF:-$ref}:$path" > "$tmp"
  git archive --format=tar "$ref" | tar -x -C "$tree"
  overlay_support "$tree" || { discard "$tmp" "$base"; return 2; }
  # Out of the tree until the way's setup is done, as in the reproduction.
  rm -f "$tree/$path"
  if [ -d "$work/vendor" ] && [ ! -e "$tree/vendor" ]; then cp -a "$work/vendor" "$tree/vendor"; fi
  # The organisation's files a way's setup reads (the browser way copies its
  # Playwright configuration from them): left out by git archive (#409).
  if [ -d "$work/.dx-central" ] && [ ! -e "$tree/.dx-central" ]; then cp -a "$work/.dx-central" "$tree/.dx-central"; fi
  beside "$base" "${tree##*/}"
  (cd "$tree" && TEST=$path run "$tmp" "$dir") || rc=$?
  discard "$tmp" "$base"
  [ "$keep" = yes ] || discard "$dir"
  return "$rc"
}

self_test() {
  local d fail=0 got
  d=$(mktemp -d)
  cd "$d"
  printf 'x\n' > src.ts
  t() {
    local name=$1 want=$2 spec=$3
    got=$(DX_REPRO_UNCONFINED=1 SPEC=$spec TEST=tests/e2e/repro/issue-1.spec.ts THEME=${THEME:-} GITHUB_OUTPUT='' run "$d/src.ts" "$d/out" 2>/dev/null | grep '^outcome=' | tail -1)
    if [ "$got" = "outcome=$want" ]; then echo "ok   $name"; else echo "FAIL $name (want $want, got $got)"; fail=1; fi
  }
  pass='<testsuites><testsuite><testcase name="x" classname="issue-1.spec.ts"/></testsuite></testsuites>'
  fails='<testsuites><testsuite><testcase name="x" classname="issue-1.spec.ts"><failure message="expect(a).toBe(b)"/></testcase></testsuite></testsuites>'
  t "C1 a failing assertion reproduces" reproduced "$(jq -nc --arg x "$fails" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml; exit 1"), junit: "build/j.xml", minutes: 1}')"
  gofail='<testsuites><testsuite><testcase name="TestIssue1" classname="example.com/m/repro"><failure message="Failed">issue1_test.go:9: got 1, want 2</failure></testcase></testsuite></testsuites>'
  t "#377 a report that names the test by the way's case (Go's TestIssue1) reproduces" reproduced "$(jq -nc --arg x "$gofail" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml; exit 1"), junit: "build/j.xml", case: "TestIssue1", assertion: "_test\\.go:[0-9]+: ", minutes: 1}')"
  t "#377 without the case, the failure is no test of its own: no verdict (limit)" limit "$(jq -nc --arg x "$gofail" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml; exit 1"), junit: "build/j.xml", minutes: 1}')"
  # #1098 C2: a run that is not passed says what failed; one that passed, nothing.
  got=$(SPEC=$(jq -nc --arg x "$fails" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml; exit 1"), junit: "build/j.xml", minutes: 1}') TEST=tests/e2e/repro/issue-1.spec.ts GITHUB_OUTPUT='' DX_REPRO_UNCONFINED=1 run "$d/src.ts" "$d/out" 2>/dev/null)
  if grep -q '^::group::What failed' <<<"$got" && grep -q ' › ' <<<"$got"; then echo "ok   #1098 C2 a test that is not passed: the log says what failed"; else echo "FAIL #1098 C2 what failed is not in the log"; fail=1; fi
  got=$(SPEC=$(jq -nc --arg x "$pass" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}') TEST=tests/e2e/repro/issue-1.spec.ts GITHUB_OUTPUT='' DX_REPRO_UNCONFINED=1 run "$d/src.ts" "$d/out" 2>/dev/null)
  if ! grep -q 'What failed' <<<"$got"; then echo "ok   #1098 C2 a passing test: nothing said"; else echo "FAIL #1098 C2 a passing test printed what failed"; fail=1; fi
  t "a passing test passes" passed "$(jq -nc --arg x "$pass" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}')"
  if grep -q 'classname="issue-1.spec.ts"' "$d/out/junit.xml" 2>/dev/null; then echo "ok   #397 the JUnit report is kept in DIR, for G7 to read again"; else echo "FAIL #397 the JUnit report is kept in DIR"; fail=1; fi
  t "C8 a setup that fails is no verdict (limit)" limit '{"setup":["exit 3"],"run":"true","junit":"build/j.xml","minutes":1}'
  t "C8 a run past the way's minutes is no verdict (limit)" limit '{"run":"sleep 5","junit":"build/j.xml","minutes":0}'
  t "C8 a setup past the way's minutes is no verdict (limit)" limit '{"setup":["sleep 5"],"run":"true","junit":"build/j.xml","minutes":0}'
  if grep -q "longer than" "$d/out/reason.txt"; then echo "ok   C8 its reason names the time"; else echo "FAIL C8 its reason names the time"; fail=1; fi
  # #1965: RUN_BY ends a run before the way's minutes do, never after them.
  local slow='{"setup":["sleep 5"],"run":"true","junit":"build/j.xml","minutes":1}'
  RUN_BY=$(( $(date +%s) - 1 )) t "#1965 a run whose RUN_BY is past is no verdict (limit)" limit "$slow"
  if grep -qF "longer than the way's 1 minutes" "$d/out/reason.txt"; then echo "ok   #1965 its reason names the way's minutes"; else echo "FAIL #1965 its reason names the way's minutes"; fail=1; fi
  RUN_BY=$(( $(date +%s) + 3600 )) t "#1965 a RUN_BY after the way's minutes does not lengthen the run" limit "$(jq -c '.minutes = 0' <<<"$slow")"
  RUN_BY=$(( $(date +%s) + 3600 )) t "#1965 nor changes one that ends in time" passed "$(jq -nc --arg x "$pass" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}')"
  for got in soon 1.5 -1; do
    if (DX_REPRO_UNCONFINED=1 RUN_BY=$got SPEC=$slow TEST=a/b run "$d/src.ts" "$d/out" >/dev/null 2>"$d/err") || ! grep -q "RUN_BY is not a whole number" "$d/err"; then
      echo "FAIL #1965 a RUN_BY of $got is refused"; fail=1; else echo "ok   #1965 a RUN_BY of $got is refused"; fi
  done
  # #841: a `runs-step` way's test that runs no step is broken whatever its
  # report says, and the reason leads what the retry comment quotes.
  t "#841 a runs-step way's test that runs no step is broken" broken "$(jq -nc --arg x "$fails" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml; exit 1"), junit: "build/j.xml", minutes: 1, "runs-step": true, test: "tests/e2e/repro/issue-1.spec.ts"}')"
  if head -c 2500 "$d/out/output-tail.txt" | grep -q "the test runs no step" && grep -q "the test runs no step" "$d/out/reason.txt"; then echo "ok   #841 its reason opens the output's tail and is in reason.txt"; else echo "FAIL #841 its reason opens the output's tail and is in reason.txt"; fail=1; fi
  # #841: only the verdict's own reason line is the reason, never another
  # line Python writes on its stderr (a warning, a site's hook).
  mkdir -p "$d/noise" && printf 'import sys\nprint("noise on stderr", file=sys.stderr)\n' > "$d/noise/sitecustomize.py"
  PYTHONPATH="$d/noise" t "#841 a verdict with stderr noise still runs" broken "$(jq -nc --arg x "$fails" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml; exit 1"), junit: "build/j.xml", minutes: 1, "runs-step": true, test: "tests/e2e/repro/issue-1.spec.ts"}')"
  if [ "$(cat "$d/out/reason.txt")" = "the test runs no step" ] && ! grep -q "noise" "$d/out/output-tail.txt"; then echo "ok   #841 only the verdict's reason line is the reason, not its stderr"; else echo "FAIL #841 only the verdict's reason line is the reason ($(cat "$d/out/reason.txt"))"; fail=1; fi
  rm -f "$d/out/reason.txt"
  PYTHONPATH="$d/noise" t "#841 stderr noise with no reason" reproduced "$(jq -nc --arg x "$fails" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml; exit 1"), junit: "build/j.xml", minutes: 1}')"
  if [ ! -e "$d/out/reason.txt" ] && ! grep -q "noise" "$d/out/output-tail.txt"; then echo "ok   #841 stderr with no reason line writes no reason"; else echo "FAIL #841 stderr with no reason line wrote a reason"; fail=1; fi
  # #841: a lane issue already in flight was sealed with the way as it was
  # then (the PRD's REPRO_SPEC, with no `runs-step`): its test that only
  # greps keeps the report's verdict, as before.
  t "#841 a test sealed before runs-step (its way without the key) keeps the report's verdict" reproduced "$(jq -nc --arg x "$fails" '{run: ("printf %s " + ($x|@sh) + " > build/j.xml; exit 1"), junit: "build/j.xml", minutes: 1, test: "tests/e2e/repro/issue-1.spec.ts"}')"
  t "a run that writes no report is broken (a test written wrong: the lane retries it once)" broken '{"run":"true","junit":"build/j.xml","minutes":1}'
  t "#1047 a way with a relay whose run writes no report is no verdict (limit)" limit '{"run":"echo \"Error [ERR_SOCKET_CLOSED_BEFORE_CONNECTION]\"; exit 1","junit":"build/j.xml","minutes":1,"relay":{"bin":"node_modules/.bin/wp-env","script":"none.py"}}'
  if grep -q "the test could not run" "$d/out/reason.txt" && grep -q "ERR_SOCKET_CLOSED" "$d/out/output-tail.txt"; then echo "ok   #1047 its reason says it could not run, and the tail keeps its last lines"; else echo "FAIL #1047 its reason says it could not run"; fail=1; fi
  t "the test is in place when the command runs" passed "$(jq -nc --arg x "$pass" '{run: ("test -f tests/e2e/repro/issue-1.spec.ts && printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}')"
  t "but not while setup runs" limit '{"setup":["test ! -f tests/e2e/repro/issue-1.spec.ts && exit 9"],"run":"true","junit":"build/j.xml","minutes":1}'
  rm -rf tests build
  # #352: an unset address stays unset (an empty one breaks a config that
  # falls back with ??), and a set one reaches the test.
  t "an unset site address is not handed over empty" passed "$(jq -nc --arg x "$pass" '{run: ("[ -z \"${WP_BASE_URL+set}\" ] && printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}')"
  WP_BASE_URL=http://localhost:8892 t "a set site address reaches the test" passed "$(jq -nc --arg x "$pass" '{run: ("[ \"$WP_BASE_URL\" = http://localhost:8892 ] && printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}')"
  t "C8 the repository's setup failing around the test is the environment (limit)" limit "$(jq -nc '{run: "printf %s \"<testsuites><testsuite><testcase name=\\\"s\\\" classname=\\\"global.setup.ts\\\"><failure message=\\\"page.goto: Invalid URL\\\"/></testcase></testsuite></testsuites>\" > build/j.xml; exit 1", junit: "build/j.xml", minutes: 1}')"
  if grep -q "test setup failed" "$d/out/reason.txt"; then echo "ok   C8 and its reason says the environment"; else echo "FAIL C8 and its reason says the environment"; fail=1; fi
  t "the command sees none of the runner's variables" passed "$(jq -nc --arg x "$pass" '{run: ("[ -z \"${GH_TOKEN:-}\" ] && printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}')"
  THEME='x; rm -rf /' t "a theme that is not a slug is not installed" passed "$(jq -nc --arg x "$pass" '{theme: "exit 7", run: ("printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}')"
  THEME=astra t "a theme that cannot be installed is no verdict" limit "$(jq -nc --arg x "$pass" '{theme: "exit 7", run: ("printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1}')"
  # #397 run-ref: the test as committed at REF, against REF's own tree.
  local repo="$d/repo" spec_ref
  mkdir -p "$repo/src" "$repo/tests/repro" && cd "$repo"
  git init -q . && printf 'committed\n' > src/code.txt && printf 'x\n' > tests/repro/issue-1.spec.ts
  git add -A && git -c commit.gpgsign=false -c core.hooksPath=/dev/null -c user.name=t -c user.email=t@t commit -qm "test: base"
  printf 'uncommitted\n' > src/code.txt
  spec_ref=$(jq -nc --arg x "$pass" '{setup: ["test ! -e tests/repro/issue-1.spec.ts && test ! -e .git"], run: ("grep -qx committed src/code.txt && test -f tests/repro/issue-1.spec.ts && printf %s " + ($x|@sh) + " > build/j.xml"), junit: "build/j.xml", minutes: 1, test: "tests/repro/issue-1.spec.ts"}')
  got=$(DX_REPRO_UNCONFINED=1 REPRO_SPEC=$spec_ref GITHUB_OUTPUT='' run_ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=passed" ]; then echo "ok   #397 run-ref runs the committed test against REF's tree, out of it during setup, no .git"; else echo "FAIL #397 run-ref ($got)"; fail=1; fi
  got=$(DX_REPRO_UNCONFINED=1 SPEC=$(jq -c '.run = ("grep -qx uncommitted src/code.txt; exit 1")' <<<"$spec_ref") GITHUB_OUTPUT='' run_ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=broken" ]; then echo "ok   #397 run-ref never sees the working tree's uncommitted change"; else echo "FAIL #397 run-ref saw the working tree ($got)"; fail=1; fi
  # #1072: the way runs in a folder named as the checkout's own (wp-env
  # mounts the plugin under that name), and its temporary parent goes.
  local rt="$d/rt"
  mkdir -p "$rt"
  got=$(RUNNER_TEMP=$rt DX_REPRO_UNCONFINED=1 SPEC=$(jq -c '.run = ("[ \"$(basename \"$PWD\")\" = repo ] && " + .run)' <<<"$spec_ref") GITHUB_OUTPUT='' run_ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=passed" ] && ! ls -A "$rt" | grep -q '^repro-'; then echo "ok   #1072 run-ref runs the way in a folder named as the checkout, and removes its parent"; else echo "FAIL #1072 run-ref's folder ($got, left: $(ls -A "$rt"))"; fail=1; fi
  got=$(RUNNER_TEMP=$rt TREE_NAME=wpm-user-sync DX_REPRO_UNCONFINED=1 SPEC=$(jq -c '.run = ("[ \"$(basename \"$PWD\")\" = wpm-user-sync ] && " + .run)' <<<"$spec_ref") GITHUB_OUTPUT='' run_ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=passed" ]; then echo "ok   #1136 run-ref runs the way in the folder TREE_NAME names"; else echo "FAIL #1136 run-ref's TREE_NAME folder ($got)"; fail=1; fi
  got=$(RUNNER_TEMP=$rt TREE_NAME='../x' DX_REPRO_UNCONFINED=1 SPEC=$(jq -c '.run = ("[ \"$(basename \"$PWD\")\" = repo ] && " + .run)' <<<"$spec_ref") GITHUB_OUTPUT='' run_ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=passed" ]; then echo "ok   #1136 a TREE_NAME that is no plain name keeps the checkout's"; else echo "FAIL #1136 an unsafe TREE_NAME ($got)"; fail=1; fi
  # #1506: BESIDE's folders beside the tree (never over it), none without it.
  mkdir -p "$d/beside/free-plugin" "$d/beside/repo" && printf 'f\n' > "$d/beside/free-plugin/free.php" && printf 'p\n' > "$d/beside/repo/planted"
  got=$(RUNNER_TEMP=$rt BESIDE="$d/beside" DX_REPRO_UNCONFINED=1 SPEC=$(jq -c '.setup += ["test -f ../free-plugin/free.php && test ! -e planted"]' <<<"$spec_ref") GITHUB_OUTPUT='' run_ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=passed" ]; then echo "ok   #1506 run-ref puts BESIDE's folders beside the tree, never over it"; else echo "FAIL #1506 run-ref with BESIDE ($got)"; fail=1; fi
  got=$(RUNNER_TEMP=$rt BESIDE= DX_REPRO_UNCONFINED=1 SPEC=$(jq -c '.setup += ["[ \"$(ls -A ..)\" = repo ]"]' <<<"$spec_ref") GITHUB_OUTPUT='' run_ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=passed" ]; then echo "ok   #1506 run-ref with no BESIDE: the tree alone in its parent"; else echo "FAIL #1506 run-ref with no BESIDE ($got)"; fail=1; fi
  if [ "$(tree_name /x/diluxone-users)|$(tree_name /)" = "diluxone-users|tree" ]; then echo "ok   #1072 the tree's folder takes the checkout's name, or tree"; else echo "FAIL #1072 tree_name"; fail=1; fi
  # #734: TEST_REF, the test of another commit (the head) against REF's
  # tree (the base), placed at its own path over REF's copy.
  local base_sha
  base_sha=$(git rev-parse HEAD)
  printf 'changed\n' > src/code.txt && printf 'y\n' > tests/repro/issue-1.spec.ts
  git add -A && git -c commit.gpgsign=false -c core.hooksPath=/dev/null -c user.name=t -c user.email=t@t commit -qm "fix: head"
  got=$(DX_REPRO_UNCONFINED=1 TEST_REF=HEAD SPEC=$(jq -c '.run = ("grep -qx committed src/code.txt && grep -qx y tests/repro/issue-1.spec.ts && " + .run)' <<<"$spec_ref") GITHUB_OUTPUT='' run_ref "$base_sha" tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=passed" ]; then echo "ok   #734 TEST_REF: the head's test runs against the base's tree, at its own path"; else echo "FAIL #734 TEST_REF ($got)"; fail=1; fi
  git reset -q --hard "$base_sha"
  printf 'uncommitted\n' > src/code.txt
  # #421: a file the runner's user cannot remove stays in the tree, and the
  # run still ends with its verdict and exit 0.
  got=$(DX_REPRO_UNCONFINED=1 SPEC=$(jq -c '.run = "mkdir -p build/locked && : > build/locked/f && chmod 500 build/locked && " + .run' <<<"$spec_ref") GITHUB_OUTPUT='' bash "$HERE/repro-run.sh" run-ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null; echo "rc=$?")
  if grep -qx 'outcome=passed' <<<"$got" && grep -qx 'rc=0' <<<"$got"; then echo "ok   #421 a file left that cannot be removed changes neither the verdict nor the exit"; else echo "FAIL #421 the cleanup changed the outcome ($(tr '\n' ' ' <<<"$got"))"; fail=1; fi
  find "${TMPDIR:-/tmp}" -maxdepth 4 -path '*repro-tree.*/build/locked' -exec chmod 700 {} + 2>/dev/null || true
  mkdir -p .dx-central && printf 'org\n' > .dx-central/conf && printf '/.dx-central/\n' >> .git/info/exclude
  got=$(DX_REPRO_UNCONFINED=1 SPEC=$(jq -c '.setup += ["test -f .dx-central/conf"]' <<<"$spec_ref") GITHUB_OUTPUT='' run_ref HEAD tests/repro/issue-1.spec.ts 2>/dev/null | grep '^outcome=' | tail -1)
  if [ "$got" = "outcome=passed" ]; then echo "ok   #409 run-ref's tree has the working tree's .dx-central/, which git archive leaves out"; else echo "FAIL #409 run-ref's tree lacks .dx-central/ ($got)"; fail=1; fi
  if (DX_REPRO_UNCONFINED=1 SPEC=$spec_ref run_ref HEAD tests/repro/other.spec.ts >/dev/null 2>&1); then echo "FAIL #397 run-ref refuses a test that is not the way's"; fail=1; else echo "ok   #397 run-ref refuses a test that is not the way's"; fi
  if (DX_REPRO_UNCONFINED=1 SPEC= REPRO_SPEC= run_ref HEAD tests/repro/issue-1.spec.ts >/dev/null 2>&1); then echo "FAIL #397 run-ref refuses to run with no way"; fail=1; else echo "ok   #397 run-ref refuses to run with no way"; fi
  if (DX_REPRO_UNCONFINED=1 SPEC=$spec_ref run_ref HEAD ../x >/dev/null 2>&1); then echo "FAIL #397 run-ref refuses a path outside the tree"; fail=1; else echo "ok   #397 run-ref refuses a path outside the tree"; fi
  # #409: every rule isolate adds, release takes out.
  local added removed
  added=$(sed -n '/^isolate() {/,/^}/p' "$HERE/repro-run.sh" | grep -o 'tables -I [A-Z-]* 1 .* -j [A-Z]*' | sed 's/ -I \([A-Z-]*\) 1 / \1 /' | sort)
  removed=$(sed -n '/^release() {/,/^}/p' "$HERE/repro-run.sh" | grep -o 'tables -D [A-Z-]* .* -j [A-Z]*' | sed 's/ -D / /' | sort)
  if [ -n "$added" ] && [ "$added" = "$removed" ]; then echo "ok   #409 release takes out every rule isolate adds"; else echo "FAIL #409 release does not take out every rule isolate adds"; fail=1; fi
  cd "$d"
  if (DX_REPRO_UNCONFINED=1 SPEC='{}' TEST=../x run "$d/src.ts" "$d/out" >/dev/null 2>&1); then echo "FAIL a path outside the checkout is refused"; fail=1; else echo "ok   a path outside the checkout is refused"; fi
  if (RUNNER_ENVIRONMENT=self-hosted DX_REPRO_UNCONFINED=1 SPEC='{}' TEST=a/b run "$d/src.ts" "$d/out" >/dev/null 2>&1); then echo "FAIL a self-hosted runner is refused"; fail=1; else echo "ok   a self-hosted runner is refused"; fi
  cd / && rm -rf "$d"
  if [ "$fail" -eq 0 ]; then echo "all tests passed"; else return 1; fi
}

case "${1:-}" in
  run) shift; run "$@" ;;
  run-ref) shift; run_ref "$@" ;;
  --test) GH_TOKEN=secret self_test ;;
  *) echo "usage: repro-run.sh run SRC DIR | run-ref REF PATH [DIR] | --test" >&2; exit 2 ;;
esac
